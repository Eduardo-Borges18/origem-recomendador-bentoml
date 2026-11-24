"""Módulo de recomendação do Origem."""

import logging
import re
import time
from uuid import UUID

import bentoml
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from acesso_dados import Catalogo, CatalogoIndisponivel, LogAcessosIndisponivel


CAMPOS_PUBLICOS = ("id", "nome", "preco", "categoria", "imagemPrincipal", "notaMedia")
logger = logging.getLogger("origem.recomendacoes")
logger.setLevel(logging.INFO)
app = FastAPI(title="Origem — Recomendador", version="1.0.0")


def registrar(estrategia: str, quantidade: int, inicio: float, status: int) -> None:
    """Registra apenas dados operacionais, sem IDs ou dados pessoais."""
    logger.info(
        "estrategia=%s quantidade=%d duracao_ms=%.2f status=%d",
        estrategia, quantidade, (time.perf_counter() - inicio) * 1000, status,
    )


def erro(codigo: str, mensagem: str, inicio: float, *, status: int = 400) -> JSONResponse:
    registrar("erro_validacao" if status == 400 else "erro_tecnico", 0, inicio, status)
    return JSONResponse(
        status_code=status,
        content={"error": {"code": codigo, "message": mensagem, "details": {}}},
    )


def uuid_valido(valor: str) -> str | None:
    try:
        return str(UUID(valor))
    except (ValueError, AttributeError, TypeError):
        return None


def ordem_popularidade(produto: dict) -> tuple[int, float, str]:
    nota = produto["notaMedia"]
    return -produto["vendas"], -nota if nota is not None else float("inf"), produto["id"]


def ordenar_recomendacoes(catalogo: Catalogo, produto_id: str | None) -> tuple[str, list[dict]]:
    referencia = catalogo.buscar_produto(produto_id) if produto_id is not None else None
    excluir_id = referencia["id"] if referencia is not None else None
    if referencia is not None:
        relacionados = catalogo.listar_produtos_elegiveis(
            excluir_id=excluir_id, categoria=referencia["categoria"],
        )
        if relacionados:
            ordenados = sorted(
                relacionados,
                key=lambda produto: (produto["regiao"] != referencia["regiao"], *ordem_popularidade(produto)),
            )
            return "categoria_regiao_vendas_avaliacao_v1", ordenados

    candidatos = catalogo.listar_produtos_elegiveis(excluir_id=excluir_id)
    if candidatos:
        return "popularidade_geral_v1", sorted(candidatos, key=ordem_popularidade)
    return "sem_resultados", []


def publico(produto: dict) -> dict:
    return {campo: produto[campo] for campo in CAMPOS_PUBLICOS}


@app.get("/recomendacoes")
def recomendacoes(request: Request):
    inicio = time.perf_counter()
    parametros = request.query_params
    produtos = parametros.getlist("produtoId")
    usuarios = parametros.getlist("usuarioId")
    if len(produtos) + len(usuarios) != 1:
        return erro("CONTEXTO_INVALIDO", "Informe exatamente um contexto de recomendação.", inicio)

    contexto = produtos[0] if produtos else usuarios[0]
    contexto_id = uuid_valido(contexto)
    if contexto_id is None:
        return erro("CONTEXTO_INVALIDO", "O contexto deve ser um UUID válido.", inicio)

    limites = parametros.getlist("limite")
    if len(limites) > 1 or (limites and not re.fullmatch(r"[0-9]+", limites[0])):
        return erro("LIMITE_INVALIDO", "O limite deve ser inteiro entre 1 e 8.", inicio)
    try:
        limite = int(limites[0]) if limites else 8
    except ValueError:
        return erro("LIMITE_INVALIDO", "O limite deve ser inteiro entre 1 e 8.", inicio)
    if not 1 <= limite <= 8:
        return erro("LIMITE_INVALIDO", "O limite deve ser inteiro entre 1 e 8.", inicio)

    produto_id = contexto_id if produtos else None
    catalogo = Catalogo(origem="GET /recomendacoes")
    try:
        estrategia, ordenados = ordenar_recomendacoes(catalogo, produto_id)
    except (CatalogoIndisponivel, LogAcessosIndisponivel):
        return erro(
            "RECOMENDACAO_INDISPONIVEL", "Não foi possível gerar recomendações.", inicio, status=500,
        )

    itens = [publico(p) for p in ordenados[:limite]]
    registrar(estrategia, len(itens), inicio, 200)
    return {"estrategia": estrategia, "itens": itens}


@bentoml.service(workers=1)
@bentoml.asgi_app(app, path="/")
class RecomendadorOrigem:
    """Hospeda o contrato GET do Origem via BentoML."""
    pass
