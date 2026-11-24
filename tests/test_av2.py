import asyncio
import json
import os
import shutil
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from service import app


RAIZ = Path(__file__).resolve().parents[1]
REFERENCIA = "00000000-0000-4000-8000-000000000001"
ISOLADO = "00000000-0000-4000-8000-000000000013"
INEXISTENTE = "00000000-0000-4000-8000-000000000099"


class RecomendacoesAV2Test(unittest.TestCase):
    def setUp(self):
        pasta = Path(self.enterContext(TemporaryDirectory()))
        self.catalogo = pasta / "catalogo.json"
        self.log = pasta / "logs" / "acessos.jsonl"
        shutil.copyfile(RAIZ / "catalogo.json", self.catalogo)
        self.enterContext(patch.dict(os.environ, {
            "ORIGEM_CATALOGO": str(self.catalogo),
            "ORIGEM_LOG_ACESSOS": str(self.log),
        }))

    def recomendar(self, **parametros):
        async def consultar():
            transporte = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transporte, base_url="http://teste") as cliente:
                return await cliente.get("/recomendacoes", params=parametros)

        return asyncio.run(consultar())

    def eventos(self):
        self.assertTrue(self.log.is_file(), "O serviço deve criar o log de acessos.")
        return [json.loads(linha) for linha in self.log.read_text(encoding="utf-8").splitlines()]

    def resumo(self):
        resultado = subprocess.run(
            [sys.executable, "-X", "utf8", "resumo_acessos.py"], cwd=RAIZ,
            capture_output=True, encoding="utf-8", timeout=10,
        )
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        return json.loads(resultado.stdout)

    def test_relacionados_registram_a_busca_e_os_candidatos(self):
        with self.assertLogs("origem.recomendacoes", level="INFO") as operacional:
            resposta = self.recomendar(produtoId=REFERENCIA, limite=3)

        self.assertEqual(resposta.status_code, 200)
        corpo = resposta.json()
        self.assertEqual(corpo["estrategia"], "categoria_regiao_vendas_avaliacao_v1")
        self.assertEqual([item["id"][-3:] for item in corpo["itens"]], ["003", "002", "004"])
        self.assertEqual(set(corpo["itens"][0]), {
            "id", "nome", "preco", "categoria", "imagemPrincipal", "notaMedia",
        })
        self.assertRegex(operacional.output[0], r"quantidade=3 duracao_ms=\d+\.\d+ status=200")

        busca, lista = self.eventos()
        self.assertEqual(busca["funcao"], "buscar_produto")
        self.assertEqual(busca["parametros"], {"produto_id": REFERENCIA})
        self.assertEqual(busca["ids_retornados"], [REFERENCIA])
        self.assertEqual(lista["funcao"], "listar_produtos_elegiveis")
        self.assertEqual(lista["parametros"], {"excluir_produto_id": REFERENCIA, "escopo": "categoria"})
        self.assertEqual([identificador[-3:] for identificador in lista["ids_retornados"]], ["002", "003", "004"])
        for evento in (busca, lista):
            self.assertEqual(evento["origem"], "GET /recomendacoes")
            self.assertEqual(evento["status"], "sucesso")
            self.assertEqual(evento["quantidade"], len(evento["ids_retornados"]))
            self.assertEqual(datetime.fromisoformat(evento["data_hora"]).utcoffset(), timedelta(0))

    def test_tres_chamadas_acrescentam_eventos_e_geram_resumo(self):
        self.assertEqual(self.recomendar(produtoId=REFERENCIA, limite=3).status_code, 200)
        prefixo_do_log = self.eventos()

        for produto in (ISOLADO, INEXISTENTE):
            with self.subTest(produto=produto):
                resposta = self.recomendar(produtoId=produto, limite=2)
                self.assertEqual(resposta.status_code, 200)
                self.assertEqual(resposta.json()["estrategia"], "popularidade_geral_v1")
                self.assertEqual([item["id"][-3:] for item in resposta.json()["itens"]], ["007", "004"])

        eventos = self.eventos()
        self.assertEqual(len(eventos), 7)
        self.assertEqual(eventos[:2], prefixo_do_log)
        self.assertEqual(eventos[2]["ids_retornados"], [ISOLADO])
        self.assertEqual(eventos[3]["status"], "sucesso")
        self.assertEqual(eventos[3]["quantidade"], 0)
        self.assertEqual(eventos[5]["status"], "erro")
        self.assertEqual(eventos[5]["codigo_erro"], "PRODUTO_NAO_ENCONTRADO")
        self.assertEqual(eventos[5]["quantidade"], 0)
        self.assertNotIn(INEXISTENTE, self.log.read_text(encoding="utf-8"))

        resumo = self.resumo()
        self.assertEqual(resumo["chamadas_por_funcao"], {
            "buscar_produto": 3, "listar_produtos_elegiveis": 4,
        })
        self.assertEqual(resumo["erros"], 1)
        self.assertEqual(resumo["erros_por_codigo"], {"PRODUTO_NAO_ENCONTRADO": 1})
        self.assertEqual([
            (registro["id"][-3:], registro["consultas"]) for registro in resumo["registros_mais_consultados"]
        ], [("001", 3), ("002", 3), ("003", 3), ("004", 3)])
        self.assertEqual([
            registro["id"][-3:] for registro in resumo["registros_nunca_consultados"]
        ], ["005", "006"])
        self.assertEqual(resumo["registros_nunca_consultados"][1]["nome"], "Caneca de cerâmica")

    def test_log_correlaciona_buscas_ausentes_sem_expor_os_uuids(self):
        outro_id = "00000000-0000-4000-8000-0000000000ab"
        for produto_id in (outro_id, outro_id.upper(), INEXISTENTE):
            self.assertEqual(self.recomendar(produtoId=produto_id).status_code, 200)

        buscas = [evento for evento in self.eventos() if evento["funcao"] == "buscar_produto"]
        self.assertEqual(len(buscas), 3)
        for evento in buscas:
            self.assertEqual(evento["codigo_erro"], "PRODUTO_NAO_ENCONTRADO")
            self.assertIn("referencia_consulta", evento["parametros"])

        primeira, repetida, diferente = [evento["parametros"]["referencia_consulta"] for evento in buscas]
        self.assertTrue(primeira)
        self.assertEqual(primeira, repetida)
        self.assertNotEqual(primeira, diferente)
        log = self.log.read_text(encoding="utf-8").lower()
        for produto_id in (outro_id, INEXISTENTE):
            self.assertNotIn(produto_id, log)
            self.assertNotIn(produto_id.replace("-", ""), log)

    def test_mudar_vendas_inverte_os_dois_primeiros_na_proxima_requisicao(self):
        original = self.recomendar(produtoId=REFERENCIA, limite=2).json()["itens"]
        produtos = json.loads(self.catalogo.read_text(encoding="utf-8"))
        next(produto for produto in produtos if produto["id"].endswith("002"))["vendas"] = 21
        self.catalogo.write_text(json.dumps(produtos), encoding="utf-8")

        alterado = self.recomendar(produtoId=REFERENCIA, limite=2).json()["itens"]
        self.assertEqual([item["id"][-3:] for item in original], ["003", "002"])
        self.assertEqual([item["id"][-3:] for item in alterado], ["002", "003"])

    def test_produto_sem_avaliacao_perde_desempate_e_preserva_nota_nula(self):
        produtos = json.loads(self.catalogo.read_text(encoding="utf-8"))
        next(produto for produto in produtos if produto["id"].endswith("003"))["notaMedia"] = None
        self.catalogo.write_text(json.dumps(produtos), encoding="utf-8")

        itens = self.recomendar(produtoId=REFERENCIA, limite=2).json()["itens"]
        self.assertEqual([item["id"][-3:] for item in itens], ["002", "003"])
        self.assertIsNone(itens[1]["notaMedia"])

    def test_usuario_aciona_fallback_sem_registrar_seu_id(self):
        usuario = "c48db8e4-09d1-46fc-931d-453fd0c20625"
        resposta = self.recomendar(usuarioId=usuario, limite=1)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json()["estrategia"], "popularidade_geral_v1")
        evento, = self.eventos()
        self.assertEqual(evento["funcao"], "listar_produtos_elegiveis")
        self.assertNotIn(usuario, self.log.read_text(encoding="utf-8"))

    def test_entradas_invalidas_nao_consultam_catalogo(self):
        for parametros, codigo in (
            ({}, "CONTEXTO_INVALIDO"),
            ({"produtoId": "comprador@example.invalid"}, "CONTEXTO_INVALIDO"),
            ({"produtoId": REFERENCIA, "usuarioId": INEXISTENTE}, "CONTEXTO_INVALIDO"),
            ({"produtoId": REFERENCIA, "limite": "9" * 4301}, "LIMITE_INVALIDO"),
        ):
            with self.subTest(codigo=codigo):
                resposta = self.recomendar(**parametros)
                self.assertEqual(resposta.status_code, 400)
                self.assertEqual(resposta.json()["error"]["code"], codigo)

        self.assertFalse(self.log.exists())

    def test_catalogo_invalido_retorna_500_e_registra_a_falha(self):
        self.catalogo.write_text("[{}]", encoding="utf-8")
        resposta = self.recomendar(produtoId=REFERENCIA)
        self.assertEqual(resposta.status_code, 500)
        self.assertEqual(resposta.json()["error"]["code"], "RECOMENDACAO_INDISPONIVEL")
        evento, = self.eventos()
        self.assertEqual(evento["status"], "erro")
        self.assertEqual(evento["codigo_erro"], "CATALOGO_INDISPONIVEL")
        self.assertEqual(evento["quantidade"], 0)

    def test_catalogo_vazio_retorna_lista_vazia_com_acesso_bem_sucedido(self):
        self.catalogo.write_text("[]", encoding="utf-8")
        resposta = self.recomendar(usuarioId=INEXISTENTE)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.json(), {"estrategia": "sem_resultados", "itens": []})
        evento, = self.eventos()
        self.assertEqual(evento["status"], "sucesso")
        self.assertEqual(evento["quantidade"], 0)

    def test_log_indisponivel_retorna_erro_operacional(self):
        self.log.mkdir(parents=True)
        with self.assertLogs("origem.recomendacoes", level="INFO") as operacional:
            resposta = self.recomendar(produtoId=REFERENCIA)

        self.assertEqual(resposta.status_code, 500)
        self.assertEqual(resposta.json()["error"]["code"], "RECOMENDACAO_INDISPONIVEL")
        self.assertRegex(operacional.output[0], r"quantidade=0 duracao_ms=\d+\.\d+ status=500")

    def test_requisicoes_concorrentes_preservam_todas_as_linhas(self):
        with ThreadPoolExecutor(max_workers=6) as executor:
            futuros = [executor.submit(self.recomendar, produtoId=REFERENCIA) for _ in range(12)]
            for futuro in futuros:
                self.assertEqual(futuro.result().status_code, 200)

        eventos = self.eventos()
        self.assertEqual(len(eventos), 24)
        self.assertEqual(sum(evento["funcao"] == "buscar_produto" for evento in eventos), 12)


if __name__ == "__main__":
    unittest.main()
