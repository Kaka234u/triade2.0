# Atualização — administração FK e SecTest (revisada)

Base: Kaka234u/triade2.0, commit 9e5be3e74cf8565806c1db04635ba129be4eca83 (em 09/12/2026 ainda era o HEAD do GitHub; nenhuma alteração posterior a integrar).

## Corrigido nesta revisão
- Reiniciar a demonstração do SecTest agora limpa service_plan_visibility (e tabelas editoriais/atividade da cópia de demonstração).
- Busca por cliente passa a valer também para métricas, gráficos e visitas (antes só filtrava a tabela).
- Exportação de clientes: CSV e XLSX, com nome de usuário, nome completo, e-mail, ID interno, último acesso e valores numéricos.
- Tabela de clientes: colunas Último acesso e Cobrado.
- Administradores criados pelo comando criar-admin recebem nome de usuário.

## Testes
python -m pytest -q --basetemp=<pasta nova>  -> 48 passaram. tests/frontend.cjs (jsdom) -> OK.

## Pendente
Inspeção visual em navegador (computador/celular), publicação e verificação no Render.

## Implantação
1. Backup dos bancos e uploads. 2. Preserve SECRET_KEY e variáveis (SECTEST_ADMIN_PASSWORD, SECTEST_DB, SECTEST_UPLOAD_DIR). 3. Substitua apenas o código; não toque em bancos, uploads ou .session-secret. 4. Reinicie: a migração de username é idempotente. 5. Confira /kaka/admin/clientes e /sectest/admin/clientes.
Uploads do SecTest ficam em SECTEST_UPLOAD_DIR (padrão: pasta do banco); no Render exigem disco persistente.
