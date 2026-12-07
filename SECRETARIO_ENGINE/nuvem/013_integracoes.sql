-- OrquestrIA v3 · F7 · Integrações (Google Agenda, Gmail e Spotify de CADA usuário). Rodar DEPOIS do 010_corpo.sql.
-- Colar inteiro no Supabase > SQL Editor > New query e clicar em Run. Pode rodar de novo sem estragar nada.
--
--   credenciais_integracao ── os segredos de cada conta conectada, CIFRADOS pelo servidor (chave Fernet que fica
--                             só no Railway). Ninguém lê pelo app: sem nenhuma política.
--   conexoes               ── o que o app mostra: "Google conectado como fulano@gmail.com" (nada de token).
--   oauth_states           ── o bilhete de uso único do "Conectar" (vale 10 min). Só o servidor usa.

-- ============================================================ segredos (cifrados)
create table if not exists public.credenciais_integracao (
  dono          uuid not null references auth.users (id) on delete cascade,
  espaco        uuid not null references public.espacos (id) on delete cascade,
  provedor      text not null check (provedor in ('google', 'spotify')),
  chave         text not null check (length(chave) between 1 and 60),
  valor_cifrado text not null check (length(valor_cifrado) <= 8000),
  atualizado_em timestamptz not null default now(),
  primary key (dono, provedor, chave)
);

alter table public.credenciais_integracao enable row level security;
revoke all on public.credenciais_integracao from anon, authenticated;

-- ============================================================ conexões (o que o app mostra)
create table if not exists public.conexoes (
  dono           uuid not null references auth.users (id) on delete cascade,
  espaco         uuid not null references public.espacos (id) on delete cascade,
  provedor       text not null check (provedor in ('google', 'spotify')),
  conta_exibicao text check (conta_exibicao is null or length(conta_exibicao) <= 200),
  escopos        text[] not null default '{}',
  conectado_em   timestamptz not null default now(),
  situacao       text not null default 'ok' check (situacao in ('ok', 'reconectar')),
  primary key (dono, provedor)
);

alter table public.conexoes enable row level security;
revoke insert, update, delete on public.conexoes from anon, authenticated;

drop policy if exists "dono le as proprias conexoes" on public.conexoes;
create policy "dono le as proprias conexoes" on public.conexoes
  for select to authenticated
  using (dono = (select auth.uid()));

-- ============================================================ bilhete do "Conectar" (uso único)
create table if not exists public.oauth_states (
  nonce     text primary key check (length(nonce) between 16 and 100),
  dono      uuid not null references auth.users (id) on delete cascade,
  provedor  text not null check (provedor in ('google', 'spotify')),
  verificador text not null check (length(verificador) between 43 and 128),
  expira_em timestamptz not null,
  usado     boolean not null default false
);
create index if not exists oauth_states_expira on public.oauth_states (expira_em);

alter table public.oauth_states enable row level security;
revoke all on public.oauth_states from anon, authenticated;
