-- OrquestrIA v3 · F5 · Secretário na nuvem (lembretes, contas, aniversários, compras, notas e avisos).
-- Rodar DEPOIS do 010_corpo.sql. Colar inteiro no Supabase > SQL Editor > New query e clicar em Run.
-- Pode rodar de novo sem estragar nada.
--
-- Cada linha tem dono e espaço. Quem ESCREVE é só o servidor (chave de serviço). O app só LÊ o que é seu (RLS).
-- request_id + ordem: o mesmo pedido gravado duas vezes não duplica (um pedido pode criar vários itens, ex.:
-- "comprar leite e pão" = ordem 0 e 1).

-- ============================================================ lembretes (e remédios)
create table if not exists public.lembretes (
  id         bigint generated always as identity primary key,
  dono       uuid not null references auth.users (id) on delete cascade,
  espaco     uuid not null references public.espacos (id) on delete cascade,
  request_id text not null,
  ordem      smallint not null default 0,
  texto      text not null check (length(texto) between 1 and 300),
  tipo       text not null default 'lembrete' check (tipo in ('lembrete', 'remedio')),
  quando     timestamptz not null,          -- a próxima vez
  repeticao  jsonb,                         -- {"hora": "HH:MM", "dias": [0..6]} ou null (uma vez só)
  ativo      boolean not null default true,
  criado_em  timestamptz not null default now(),
  unique (request_id, ordem)
);
create index if not exists lembretes_ativos on public.lembretes (dono, ativo, quando);

-- ============================================================ contas a pagar
create table if not exists public.contas (
  id              bigint generated always as identity primary key,
  dono            uuid not null references auth.users (id) on delete cascade,
  espaco          uuid not null references public.espacos (id) on delete cascade,
  request_id      text not null,
  ordem           smallint not null default 0,
  descricao       text not null check (length(descricao) between 1 and 120),
  centavos        bigint not null check (centavos > 0),
  vencimento      date not null,
  linha_digitavel text check (linha_digitavel is null or linha_digitavel ~ '^[0-9]{47,48}$'),
  paga            boolean not null default false,
  criado_em       timestamptz not null default now(),
  unique (request_id, ordem)
);
create index if not exists contas_abertas on public.contas (dono, paga, vencimento);

-- ============================================================ aniversários
create table if not exists public.aniversarios (
  id         bigint generated always as identity primary key,
  dono       uuid not null references auth.users (id) on delete cascade,
  espaco     uuid not null references public.espacos (id) on delete cascade,
  request_id text not null,
  ordem      smallint not null default 0,
  nome       text not null check (length(nome) between 1 and 80),
  dia        smallint not null check (dia between 1 and 31),
  mes        smallint not null check (mes between 1 and 12),
  ano        int check (ano is null or ano between 1900 and 2200),
  criado_em  timestamptz not null default now(),
  unique (request_id, ordem)
);
create index if not exists aniversarios_dono on public.aniversarios (dono, mes, dia);

-- ============================================================ lista de compras
create table if not exists public.compras (
  id         bigint generated always as identity primary key,
  dono       uuid not null references auth.users (id) on delete cascade,
  espaco     uuid not null references public.espacos (id) on delete cascade,
  request_id text not null,
  ordem      smallint not null default 0,
  texto      text not null check (length(texto) between 1 and 120),
  secao      text not null default 'outros' check (length(secao) between 1 and 40),
  situacao   text not null default 'lista' check (situacao in ('lista', 'carrinho', 'tirado')),
  criado_em  timestamptz not null default now(),
  unique (request_id, ordem)
);
create index if not exists compras_dono on public.compras (dono, situacao);

-- ============================================================ notas
create table if not exists public.notas (
  id         bigint generated always as identity primary key,
  dono       uuid not null references auth.users (id) on delete cascade,
  espaco     uuid not null references public.espacos (id) on delete cascade,
  request_id text not null,
  ordem      smallint not null default 0,
  assunto    text not null check (length(assunto) between 1 and 80),
  texto      text not null check (length(texto) between 1 and 4000),
  criado_em  timestamptz not null default now(),
  unique (request_id, ordem)
);
create index if not exists notas_dono on public.notas (dono, id desc);

-- ============================================================ preferências de aviso (uma linha por pessoa)
create table if not exists public.preferencias_avisos (
  dono            uuid primary key references auth.users (id) on delete cascade,
  fuso            text not null default 'America/Sao_Paulo' check (length(fuso) between 1 and 60),
  silencio_inicio time not null default '22:00',
  silencio_fim    time not null default '06:00',
  desligados      text[] not null default '{}',
  atualizado_em   timestamptz not null default now()
);

-- ============================================================ avisos já mandados (nunca repetir)
create table if not exists public.avisos_enviados (
  id         bigint generated always as identity primary key,
  dono       uuid not null references auth.users (id) on delete cascade,
  espaco     uuid not null references public.espacos (id) on delete cascade,
  item_tipo  text not null check (item_tipo in ('lembrete', 'remedio', 'conta', 'aniversario')),
  item_id    bigint not null,
  marco      text not null check (length(marco) between 1 and 20),
  alvo       date not null,
  enviado_em timestamptz not null default now(),
  situacao   text not null default 'enviado' check (situacao in ('enviado', 'perdido')),
  unique (item_tipo, item_id, marco, alvo)
);
create index if not exists avisos_enviados_dono on public.avisos_enviados (dono, enviado_em desc);

-- ============================================================ segurança: o app só lê o que é seu
alter table public.lembretes enable row level security;
alter table public.contas enable row level security;
alter table public.aniversarios enable row level security;
alter table public.compras enable row level security;
alter table public.notas enable row level security;
alter table public.preferencias_avisos enable row level security;
alter table public.avisos_enviados enable row level security;

revoke insert, update, delete on public.lembretes from anon, authenticated;
revoke insert, update, delete on public.contas from anon, authenticated;
revoke insert, update, delete on public.aniversarios from anon, authenticated;
revoke insert, update, delete on public.compras from anon, authenticated;
revoke insert, update, delete on public.notas from anon, authenticated;
revoke insert, update, delete on public.preferencias_avisos from anon, authenticated;
revoke insert, update, delete on public.avisos_enviados from anon, authenticated;

drop policy if exists "dono le os proprios lembretes" on public.lembretes;
create policy "dono le os proprios lembretes" on public.lembretes
  for select to authenticated using (dono = (select auth.uid()));

drop policy if exists "dono le as proprias contas" on public.contas;
create policy "dono le as proprias contas" on public.contas
  for select to authenticated using (dono = (select auth.uid()));

drop policy if exists "dono le os proprios aniversarios" on public.aniversarios;
create policy "dono le os proprios aniversarios" on public.aniversarios
  for select to authenticated using (dono = (select auth.uid()));

drop policy if exists "dono le as proprias compras" on public.compras;
create policy "dono le as proprias compras" on public.compras
  for select to authenticated using (dono = (select auth.uid()));

drop policy if exists "dono le as proprias notas" on public.notas;
create policy "dono le as proprias notas" on public.notas
  for select to authenticated using (dono = (select auth.uid()));

drop policy if exists "dono le as proprias preferencias" on public.preferencias_avisos;
create policy "dono le as proprias preferencias" on public.preferencias_avisos
  for select to authenticated using (dono = (select auth.uid()));

drop policy if exists "dono le os proprios avisos" on public.avisos_enviados;
create policy "dono le os proprios avisos" on public.avisos_enviados
  for select to authenticated using (dono = (select auth.uid()));
