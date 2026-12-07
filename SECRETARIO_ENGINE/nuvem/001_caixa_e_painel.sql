-- OrquestrIA v3 · Fase 3 (P-56, 02/12/2026): a ponte do celular pelo Supabase.
-- Colar inteiro no Supabase > SQL Editor > New query e clicar em Run. Pode rodar de novo sem estragar nada.
--
--   Celular ──> caixa_entrada (só escreve e lê o que é dele)
--   PC ──> busca a caixa (chave secreta, só no PC), vira pedido, APAGA o texto e marca como processado
--   PC ──> painel (quadro, humor, metas, finanças) ──> celular só lê
--
-- O celular nunca muda nem apaga nada: quem marca e apaga o texto é só o PC. Ninguém sem login entra.

-- ---------------------------------------------------------------- caixa de entrada (celular -> PC)
create table if not exists public.caixa_entrada (
  id            bigint generated always as identity primary key,
  dono          uuid not null default auth.uid() references auth.users (id) on delete cascade,
  criado_em     timestamptz not null default now(),
  tipo          text not null check (tipo in ('notificacao_banco')),
  dados         jsonb not null check (octet_length(dados::text) <= 4000),
  processado_em timestamptz,
  resultado     text
);
create index if not exists caixa_entrada_pendentes on public.caixa_entrada (dono, id) where processado_em is null;

alter table public.caixa_entrada enable row level security;

drop policy if exists "dono escreve na propria caixa" on public.caixa_entrada;
create policy "dono escreve na propria caixa" on public.caixa_entrada
  for insert to authenticated
  with check (dono = (select auth.uid()) and processado_em is null and resultado is null);

drop policy if exists "dono le a propria caixa" on public.caixa_entrada;
create policy "dono le a propria caixa" on public.caixa_entrada
  for select to authenticated
  using (dono = (select auth.uid()));

-- ---------------------------------------------------------------- painel (PC -> celular)
create table if not exists public.painel (
  dono          uuid not null references auth.users (id) on delete cascade,
  chave         text not null check (chave in ('quadro', 'humor', 'metas', 'financas')),
  dados         jsonb not null,
  atualizado_em timestamptz not null default now(),
  primary key (dono, chave)
);

alter table public.painel enable row level security;

drop policy if exists "dono le o proprio painel" on public.painel;
create policy "dono le o proprio painel" on public.painel
  for select to authenticated
  using (dono = (select auth.uid()));

-- ---------------------------------------------------------------- quem pode o quê
revoke all on public.caixa_entrada from anon, authenticated;
revoke all on public.painel from anon, authenticated;
grant select, insert on public.caixa_entrada to authenticated;
grant select on public.painel to authenticated;
grant all on public.caixa_entrada, public.painel to service_role;
