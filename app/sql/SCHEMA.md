# Inventário de tabelas (staging Azure SQL)

Fonte de verdade do schema: [`01_create_tables.sql`](01_create_tables.sql).
Pós-BCP: [`02_post_upload_receita.sql`](02_post_upload_receita.sql).
Cutover: [`07_cutover.md`](07_cutover.md).

Tabelas “a mais” em relação ao dump cru da Receita (KML, geografias IBGE, CNAE hierárquico, UASG) **fazem parte do contrato anual/mensal** deste pipeline.

## Ordem de carga

`01_create_tables` + seed → IBGE (yearly API/KML/enrich ou monthly copy) → **BCP Receita** → UASG → `02` (só se Receita carregou) → `03` → `04` full-text (autocommit, exige PKs) → `06_validate`.

## Receita BCP (zip mensal)

| Tabela | Papel |
|--------|--------|
| `empresas` | CNPJ-base, razão social, natureza, porte, capital |
| `estabelecimento` | Filiais/matriz, fantasia, CNAE, endereço, situação |
| `socios_original` | Heap BCP de sócios; vira `socios` no `02` |
| `simples` | Simples/MEI |
| `cnae` | CNAE plano Receita (código + descrição) |
| `motivo` | Motivo da situação cadastral |
| `municipio` | Município TOM 4 dígitos (≠ IBGE) |
| `natureza_juridica` | Natureza jurídica |
| `pais` | País Receita |
| `qualificacao_socio` | Qualificação do sócio |

## Seed CSV

| Tabela | Papel |
|--------|--------|
| `porte_empresa` | Domínio porte (`00/01/03/05`) |
| `matriz_filial` | `1` Matriz / `2` Filial |

## Pós-BCP (`02`)

| Artefato | Origem |
|----------|--------|
| `estabelecimento.cnpj` | Coluna computada persistida `NVARCHAR(14)` (`basico+ordem+dv`) |
| `empresas.capital_social` | Normalizado localmente e carregado diretamente em `DECIMAL(18,2)` |
| `estabelecimento_cnae` | CSV local de CNAEs primários/secundários, deduplicados por estabelecimento; `02` cria os índices |
| `socios` | `socios_original` ⋈ estabelecimento matriz; drop `socios_original` |

## IBGE API (yearly) / cópia monthly

Geografias (quatro níveis no município: meso, micro, intermediária, imediata):

| Tabela | Código |
|--------|--------|
| `pais_ibge` | 3 |
| `macrorregioes_ibge` | 1 |
| `uf_ibge` | 2 |
| `mesorregioes_ibge` | 4 (legado) |
| `microrregioes_ibge` | 5 (legado) |
| `regioes_intermediarias_ibge` | 4 (RGINT vigente) |
| `regioes_imediatas_ibge` | 6 (RGI vigente) |
| `municipios_ibge` | 7 + FKs das quatro geografias |

Hierarquia CNAE IBGE (não confundir com `cnae` da Receita):
`Secao_cnae`, `Divisao_cnae`, `Grupo_cnae`, `Classe_cnae`, `Subclasse_cnae`, `SubclasseAtividade_cnae`.

## IBGE enrichments (arquivos anuais)

Colunas em `municipios_ibge`: `codigo_tom`, `codigo_tse`, `prefeito`, `partido`, `populacao`, `pib`, `latitude`, `longitude`.

Tabela `municipios_alteracoes`: mudanças toponímicas.

## KML anual (`localidades_ibge`)

Não é tabela da Receita. Pontos de localidade IBGE 2022:

`cd_localidade`, `nome`, `categoria`, `subcategoria`, `codigo_municipio`, `latitude`, `longitude`.

Sede municipal atualiza lat/lon em `municipios_ibge`. Skip KML (`--skip ibge_kml`) deixa a tabela vazia sem falhar o pipeline.

## UASG (Compras.gov)

Tabela `uasg`. Identificadores `cnpjCpf*` são `NVARCHAR(14)` sem máscara (alinhados a `estabelecimento.cnpj`). FK `FK_uasg_estabelecimento` em `03`, `WITH NOCHECK` (CPF / CNPJ ausente na Receita).

Colunas extras vs legado: `usoSisg`, `adesaoSiasg`, `codigoUnidadeEspelho`, `nomeUnidadeEspelho`, `uasgCadastradora`, `cnpjCpfUasg`, `codigoSiorg`, `statusUasg`, `dataImplantacaoSidec`, `dataHoraMovimento`.

## Contrato de carga Receita v2

- `manifest.json` inclui `format_version: 2`, mês, linhas e bytes por tabela.
- Blobs usam `{BLOB_PREFIX}/v2/{YYYY-MM}/{tabela}.csv`. CSVs/blobs anteriores devem ser regenerados e reenviados; retry/continue rejeitam manifest antigo, ausente ou arquivos com tamanho divergente antes de limpar SQL.
- `empresas.csv` mantém sete campos; o quinto é decimal com ponto, arredondamento para duas casas e NULL para vazio/inválido/overflow. O schema antigo é reconstruído vazio por `01b` quando necessário.
- `estabelecimento_cnae.csv` contém `cnpj|codigo_cnae|is_primario`. Gerado no mesmo streaming de estabelecimento; primário prevalece e secundários repetidos são removidos por linha. CNAEs não vazios devem ter sete dígitos; valores inválidos interrompem a geração. Duplicatas de CNPJ continuam sendo detectadas pela PK na pós-carga.
- A preparação trunca as cinco tabelas grandes e remove todos os índices e PK/UQ (inclusive índices desabilitados), antes de importar. Uma verificação de catálogo aborta se restarem índices. Não há fallback para DELETE nessa preparação.
- `02` preserva o CNPJ computado persistido, constrói PKs/índices e deriva sócios. Não executa UPDATE de capital nem STRING_SPLIT/DISTINCT de CNAEs.
- Contagens exatas de validação permanecem após a carga, inclusive para o CSV derivado. Nenhuma consulta de progresso foi acrescentada durante o bulk.
- Implantação exige uma nova carga completa no staging. Não usar os novos scripts para finalizar uma carga parcial feita com o formato antigo.
