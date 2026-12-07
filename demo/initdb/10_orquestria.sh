#!/bin/sh
# MODO DEMO: roda UMA vez, quando o volume do banco nasce (docker-entrypoint-initdb.d do Postgres).
# Ordem: base local do Supabase -> migrações do projeto (as MESMAS que vão para o Supabase) -> pessoas do demo.
set -eu
aplicar() {
  echo "demo: aplicando $1"
  psql -v ON_ERROR_STOP=1 -q --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f "$1"
}
aplicar /demo/sql/00_supabase_local.sql
for arquivo in /migracoes/0*.sql; do
  aplicar "$arquivo"
done
aplicar /demo/sql/90_usuarios_demo.sql
# O PostgREST relê o esquema ao ligar; este aviso cobre quem já estava ligado
psql -q --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -c "notify pgrst, 'reload schema'"
echo "demo: banco pronto"
