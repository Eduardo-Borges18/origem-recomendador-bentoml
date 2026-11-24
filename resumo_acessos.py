"""Resume as consultas registradas no log do catálogo."""

import json
import sys
from collections import Counter

from acesso_dados import CatalogoIndisponivel, caminho_log_acessos, carregar_catalogo


def resumir_acessos() -> dict:
    catalogo = {produto["id"]: produto["nome"] for produto in carregar_catalogo()}
    chamadas = Counter()
    erros = Counter()
    consultas = Counter()

    try:
        with caminho_log_acessos().open(encoding="utf-8") as arquivo:
            for linha in arquivo:
                evento = json.loads(linha)
                chamadas[evento["funcao"]] += 1
                if evento["status"] == "erro":
                    erros[evento["codigo_erro"]] += 1
                consultas.update(set(evento["ids_retornados"]))
    except FileNotFoundError:
        pass

    maior_contagem = max(consultas.values(), default=0)
    return {
        "chamadas_por_funcao": dict(sorted(chamadas.items())),
        "erros": sum(erros.values()),
        "erros_por_codigo": dict(sorted(erros.items())),
        "registros_mais_consultados": [
            {"id": identificador, "nome": catalogo.get(identificador), "consultas": quantidade}
            for identificador, quantidade in sorted(consultas.items())
            if quantidade == maior_contagem
        ],
        "registros_nunca_consultados": [
            {"id": identificador, "nome": nome}
            for identificador, nome in sorted(catalogo.items())
            if identificador not in consultas
        ],
    }


def main() -> int:
    try:
        resumo = resumir_acessos()
    except CatalogoIndisponivel:
        print("Não foi possível ler o catálogo.", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError):
        print("Não foi possível ler o log de acessos.", file=sys.stderr)
        return 1

    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
