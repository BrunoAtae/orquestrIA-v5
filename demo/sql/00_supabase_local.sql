-- MODO DEMO: o mínimo do Supabase para as migrações (SECRETARIO_ENGINE/nuvem/0xx.sql) rodarem num Postgres comum,
-- atrás de um PostgREST local. Mesmos papéis do Supabase: anon, authenticated, service_role.
-- `authenticator` é o papel com que o PostgREST entra no banco; ele só "vira" um dos três papéis acima, conforme o
-- passe (JWT) de cada pedido. A senha abaixo NÃO é segredo: o banco só existe na rede interna do docker compose.
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'service_role') then
    create role service_role nologin bypassrls;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticator') then
    create role authenticator login noinherit password 'demo-local-sem-segredo';
  end if;
end $$;
grant anon, authenticated, service_role to authenticator;

create extension if not exists pgcrypto;
create schema if not exists auth;
create table if not exists auth.users (id uuid primary key, email text);
-- PostgREST 12 grava as declarações do passe em `request.jwt.claims` (JSON); o Supabase usa o mesmo formato
create or replace function auth.uid() returns uuid language sql stable as $$
  select nullif(coalesce(current_setting('request.jwt.claim.sub', true),
                         (nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')), '')::uuid
$$;
grant usage on schema public, auth to anon, authenticated, service_role;
grant execute on function auth.uid() to anon, authenticated, service_role;
alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
alter default privileges in schema public grant all on sequences to anon, authenticated, service_role;

-- Storage do Supabase: só a forma que o 014_maestro_entregas.sql usa (o demo não guarda arquivos do Maestro)
create schema if not exists storage;
create table if not exists storage.buckets (id text primary key, name text not null, public boolean default false);
create table if not exists storage.objects (
  id uuid primary key default gen_random_uuid(), bucket_id text references storage.buckets (id), name text
);
alter table storage.objects enable row level security;
create or replace function storage.foldername(name text) returns text[] language sql immutable as
  $$ select (string_to_array(name, '/'))[1:array_length(string_to_array(name, '/'), 1) - 1] $$;
