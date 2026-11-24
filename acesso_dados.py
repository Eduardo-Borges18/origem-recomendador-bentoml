"""Consultas ao catálogo sintético e registro dos acessos."""

import json
import os
from datetime import UTC, datetime
from functools import cached_property
from hashlib import sha256
from pathlib import Path
from threading import Lock
from uuid import UUID


RAIZ = Path(__file__).resolve().parent
CAMPOS_TEXTO = ("nome", "preco", "categoria", "regiao", "imagemPrincipal")
BLOQUEIO_LOG = Lock()


class CatalogoIndisponivel(Exception):
    pass


class LogAcessosIndisponivel(Exception):
    pass


def caminho_log_acessos() -> Path:
    return Path(os.environ.get("ORIGEM_LOG_ACESSOS", RAIZ / "logs" / "acessos.jsonl"))


def _produto_valido(produto: object) -> bool:
    if not isinstance(produto, dict):
        return False

    identificador = produto.get("id")
    if not isinstance(identificador, str):
        return False
    try:
        if str(UUID(identificador)) != identificador:
            return False
    except ValueError:
        return False

    nota = produto.get("notaMedia")
    return (
        all(isinstance(produto.get(campo), str) for campo in CAMPOS_TEXTO)
        and type(produto.get("ativo")) is bool
        and type(produto.get("estoque")) is int
        and type(produto.get("vendas")) is int
        and "notaMedia" in produto
        and (nota is None or (type(nota) in (int, float) and 0 <= nota <= 5))
    )


def carregar_catalogo() -> list[dict]:
    caminho = Path(os.environ.get("ORIGEM_CATALOGO", RAIZ / "catalogo.json"))
    try:
        produtos = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise CatalogoIndisponivel from exc

    if not isinstance(produtos, list) or not all(_produto_valido(produto) for produto in produtos):
        raise CatalogoIndisponivel
    return produtos


class Catalogo:
    def __init__(self, *, origem: str):
        self._origem = origem
        self._caminho_log = caminho_log_acessos()

    @cached_property
    def _produtos(self) -> list[dict]:
        return carregar_catalogo()

    def _ler(self, funcao: str, parametros: dict) -> list[dict]:
        try:
            return self._produtos
        except CatalogoIndisponivel:
            self._registrar(funcao, parametros, [], codigo_erro="CATALOGO_INDISPONIVEL")
            raise

    def buscar_produto(self, produto_id: str) -> dict | None:
        funcao = "buscar_produto"
        parametros = {"produto_id": None}
        produtos = self._ler(funcao, parametros)
        produto = next((registro for registro in produtos if registro["id"] == produto_id), None)
        if produto is None:
            parametros["referencia_consulta"] = sha256(produto_id.encode("utf-8")).hexdigest()
            self._registrar(funcao, parametros, [], codigo_erro="PRODUTO_NAO_ENCONTRADO")
            return None

        self._registrar(funcao, {"produto_id": produto["id"]}, [produto])
        return produto

    def listar_produtos_elegiveis(
        self, *, excluir_id: str | None = None, categoria: str | None = None,
    ) -> list[dict]:
        funcao = "listar_produtos_elegiveis"
        parametros = {
            "excluir_produto_id": excluir_id,
            "escopo": "geral" if categoria is None else "categoria",
        }
        vistos = set()
        candidatos = []
        for produto in self._ler(funcao, parametros):
            identificador = produto["id"]
            if (
                not produto["ativo"] or produto["estoque"] <= 0
                or identificador == excluir_id or identificador in vistos
            ):
                continue
            vistos.add(identificador)
            if categoria is None or produto["categoria"] == categoria:
                candidatos.append(produto)

        self._registrar(funcao, parametros, candidatos)
        return candidatos

    def _registrar(
        self, funcao: str, parametros: dict, produtos: list[dict], *, codigo_erro: str | None = None,
    ) -> None:
        evento = {
            "data_hora": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "funcao": funcao,
            "origem": self._origem,
            "parametros": parametros,
            "quantidade": len(produtos),
            "ids_retornados": [produto["id"] for produto in produtos],
            "status": "sucesso" if codigo_erro is None else "erro",
        }
        if codigo_erro is not None:
            evento["codigo_erro"] = codigo_erro

        linha = json.dumps(evento) + "\n"
        try:
            self._caminho_log.parent.mkdir(parents=True, exist_ok=True)
            with BLOQUEIO_LOG, self._caminho_log.open("a", encoding="utf-8", newline="\n") as arquivo:
                arquivo.write(linha)
        except OSError as exc:
            raise LogAcessosIndisponivel from exc
