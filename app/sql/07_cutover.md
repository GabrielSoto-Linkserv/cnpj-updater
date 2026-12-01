# Cutover blue-green (manual)

Troca mensal do banco CNPJ sem downtime prolongado. Orquestração e switch são **manuais**. Inventário de tabelas: [`SCHEMA.md`](SCHEMA.md).

## Fluxo

1. **Criar** o banco novo (`nome_2`) no Azure SQL.
2. **Carregar** (orquestrador `python main.py --cadence yearly|monthly --month YYYY-MM`):
   - `01_create_tables.sql` + seed
   - **IBGE** (yearly: API + enrich + KML; monthly: `copy_ibge_from_live` — Azure SQL não permite `[outro_banco].dbo.*`, erro 40515)
   - **BCP Receita** (truncate + load). Pipeline aborta se `empresas` / `estabelecimento` ficarem vazios
   - **UASG**
   - `02_post_upload_receita.sql` (só se a Receita carregou)
   - `03_post_upload_indexes.sql`
   - `04_fulltext.sql` (**autocommit**; CREATE/DROP FULLTEXT não roda em transação de usuário)
   - `06_validate.sql`
3. Use `--skip ibge` (com `--skip schema` se o IBGE do staging não deve ser alterado) quando o live ainda não tem o schema novo.
4. **Validar** com `06_validate.sql` (contagens Receita/IBGE/CNAE hierarquia/UASG, CNAE primário, sample, keyset).
5. **Switch**: apontar a connection string da API para `nome_2`.
6. **Reciclar** o App Service / workers para pegar a nova string.
7. **Manter** `nome_1` (banco anterior) por **24–48h** para rollback.
8. **Drop** `nome_1` após a janela de segurança.

## Cadência

| Frequência | O quê |
|------------|--------|
| Mensal | Receita Federal (BCP) + UASG + cópia IBGE/CNAE hierarchy do live |
| Anual | Reextração IBGE (geografias, CNAE IBGE, lat/long, `localidades_ibge` KML, alterações) + Receita + UASG |

## Notas

- CEIS não entra neste banco.
- Cutover é manual: não há flip automático de DNS/connection string.
- Em caso de problema pós-switch, reverter a connection string para `nome_1` e reciclar o app.
- Skips: `--skip schema,ibge,ibge_api,ibge_cnae,ibge_enrich,ibge_kml,receita,uasg,post`.
- `--skip receita` não executa `02` nem `04` (dependem do BCP + PKs).
