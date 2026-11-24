# Origem Recomenda | AV2

Serviço BentoML de recomendação do marketplace Origem.

**Grupo 3, Squad Origem, turma AdsA-Regular**

**Integrantes**

- Eduardo Borges Cordeiro de Oliveira Carlos
- Eliziane Mota
- Pedro Iranildo
- Ricardo Severiano
- Sérgio Chousinho

## 1. Instalação e execução

Use Python 3.11 ou superior e `curl`. Execute na raiz da cópia da AV2.

**Linux ou macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/bentoml serve service:RecomendadorOrigem --host 127.0.0.1 --port 3000 --do-not-track
```

**Windows PowerShell com Python 3.12**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\bentoml.exe serve service:RecomendadorOrigem --host 127.0.0.1 --port 3000 --do-not-track
```

A rota `GET /recomendacoes` aceita `produtoId` ou `usuarioId`. Informe exatamente um UUID. O `limite` varia de 1 a 8. O padrão é 8.

Para rodar os testes, use o Python da `.venv` com `-m unittest discover -s tests -v`.

## 2. Dicionário de dados

O arquivo [catalogo.json](catalogo.json) contém 13 produtos fictícios. O brinco `013` é o único produto em Biojoias. Os exemplos abreviam os UUIDs pelos três últimos dígitos.

| Campo | Significado no Origem |
| --- | --- |
| `id` | UUID público do produto no catálogo. |
| `nome` | Nome da peça exibido na vitrine. |
| `preco` | Preço em reais, como texto com duas casas decimais. |
| `categoria` | Tipo de artesanato usado na busca de peças relacionadas. |
| `regiao` | Localidade do artesão usada na prioridade regional. |
| `imagemPrincipal` | URL da foto exibida na vitrine. |
| `notaMedia` | Média das avaliações. `null` indica ausência de avaliações. |
| `vendas` | Unidades vendidas usadas para ordenar por popularidade. |
| `ativo` | Indica se o produto está disponível na vitrine. |
| `estoque` | Unidades disponíveis para venda. Zero impede a recomendação. |

## 3. Funções de acesso

- `buscar_produto(produto_id)` consulta a referência por UUID. A referência fornece categoria e região. Devolve `None` quando o produto estiver ausente.
- `listar_produtos_elegiveis(excluir_id, categoria)` devolve candidatos ativos, com estoque e sem duplicatas. Os filtros são opcionais. Devolve `[]` se nenhum item atender aos filtros.

As funções compartilham uma leitura do catálogo por requisição. A rota ordena os candidatos e devolve campos públicos.

### Experimento com vendas

Faça este experimento depois de conferir o resumo. Pare o serviço com `Ctrl+C`. Copie `catalogo.json` para `.venv/catalogo-experimento.json`.

Execute o mesmo comando de inicialização com estas variáveis.

| Variável | Valor |
| --- | --- |
| `ORIGEM_CATALOGO` | `.venv/catalogo-experimento.json` |
| `ORIGEM_LOG_ACESSOS` | `.venv/acessos-experimento.jsonl` |

Use `export NOME=valor` no Linux ou macOS. No PowerShell, use `$env:NOME = 'valor'`.

Execute a primeira chamada abaixo. A ordem inicial é `003`, `002`, `004`. Na cópia, mude `vendas` de `20` para `21` no produto `002`. Salve e repita a primeira chamada. A ordem muda para `002`, `003`, `004`.

## 4. Três chamadas para gerar o log

Abra outro terminal na raiz do projeto. Mantenha o serviço rodando. No PowerShell, use `curl.exe` no lugar de `curl`.

```bash
curl -fsS -w '\n' 'http://127.0.0.1:3000/recomendacoes?produtoId=00000000-0000-4000-8000-000000000001&limite=3'
curl -fsS -w '\n' 'http://127.0.0.1:3000/recomendacoes?produtoId=00000000-0000-4000-8000-000000000013&limite=2'
curl -fsS -w '\n' 'http://127.0.0.1:3000/recomendacoes?produtoId=00000000-0000-4000-8000-000000000099&limite=2'
```

| Chamada | Resposta HTTP 200 | Novas linhas |
| --- | --- | --- |
| `001`, cerâmica | `categoria_regiao_vendas_avaliacao_v1` com `003`, `002`, `004` | 2 |
| `013`, categoria sem semelhantes | `popularidade_geral_v1` com `007`, `004` | 3 |
| `099`, UUID inexistente | `popularidade_geral_v1` com `007`, `004` | 2 |

Abra `logs/acessos.jsonl`. Use `cat logs/acessos.jsonl` no Linux ou macOS. No PowerShell, use `Get-Content -Encoding utf8 logs/acessos.jsonl`.

Cada linha registra horário UTC, função e rota. Também inclui parâmetros resumidos, quantidade, IDs retornados e status. O log inclui o código quando há erro. Só produtos confirmados aparecem com o UUID original. Para produtos ausentes, `referencia_consulta` guarda o hash SHA-256 do UUID normalizado. Buscas pelo mesmo UUID geram a mesma referência.

Um log novo terá sete linhas após as três chamadas. Repetir o roteiro acrescenta outras sete ao mesmo arquivo. Use `ORIGEM_LOG_ACESSOS` para escolher outro arquivo por execução. O log operacional da resposta continua no terminal.

## 5. Resumo do uso dos dados

Execute na raiz do projeto.

```bash
.venv/bin/python resumo_acessos.py
```

No PowerShell, execute `.\.venv\Scripts\python.exe resumo_acessos.py`. Se configuradas, use as mesmas variáveis do serviço.

O roteiro gera três buscas e quatro listagens. O resumo exibirá um erro `PRODUTO_NAO_ENCONTRADO`. Cada ID retornado conta uma consulta por linha. Os candidatos entram na contagem antes do limite HTTP.

## 6. Respostas sobre as três chamadas

- **(a)** Os produtos `001` a `004` apareceram três vezes cada.
- **(b)** O filtro excluiu `005` inativo e `006` esgotado.
- **(c)** A busca do UUID `099` falhou e acionou popularidade.

## 7. Uso de IA generativa

O Codex auxiliou no código, nos testes e na documentação. A recomendação segue regras determinísticas do catálogo.

## Referências da AV1

- [Especificação da AV1](https://drive.google.com/file/d/1lbBPER6xpXVq9lHPlZKDtRiMVHZKAAT0/view)
- [Requisitos](https://drive.google.com/file/d/1aIMPG_Qj_mqCTpK6WkdECas2pMCqzEZX/view)
- [Design](https://drive.google.com/file/d/1SDQ5GDwK_6XM377B6QJoTgSXGcjCYAdr/view)
- [Produto](https://drive.google.com/file/d/1p_Y_C7UoktB2OKV9zfE3EUpcdFNfCnLW/view)
- [README da AV1 com a validação do mockup](https://github.com/Eduardo-Borges18/origem-recomendador-bentoml/blob/f2a1047/README.md)
- [Documentação do BentoML sobre aplicações ASGI](https://docs.bentoml.com/en/latest/build-with-bentoml/asgi.html)
