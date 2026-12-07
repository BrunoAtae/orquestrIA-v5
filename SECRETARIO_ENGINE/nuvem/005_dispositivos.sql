-- OrquestrIA v3 · Aviso no celular (push), 03/12/2026 (P-56). Rodar DEPOIS do 003_revisao.sql.
-- Colar inteiro no Supabase > SQL Editor > New query e clicar em Run. Pode rodar de novo sem estragar nada.
--
--   Celular ──> dispositivos (o "endereço" do aviso deste aparelho; cada um mexe só nos seus)
--   PC ──> lê os endereços do dono (chave secreta, só no PC) e manda o aviso pelo Firebase (FCM)
--
-- O aviso nunca leva o texto da conversa: só "O Secretário respondeu" ou "🔐 Um pedido precisa do seu OK".
-- A nuvem nunca chama o PC: é o PC que lê esta tabela quando tem algo para avisar.

create table if not exists public.dispositivos (
  dono          uuid not null default auth.uid() references auth.users (id) on delete cascade,
  token         text not null check (length(token) between 20 and 4096),
  criado_em     timestamptz not null default now(),
  atualizado_em timestamptz not null default now(),
  primary key (dono, token)
);

alter table public.dispositivos enable row level security;

drop policy if exists "dono le os proprios aparelhos" on public.dispositivos;
create policy "dono le os proprios aparelhos" on public.dispositivos
  for select to authenticated
  using (dono = (select auth.uid()));

drop policy if exists "dono grava os proprios aparelhos" on public.dispositivos;
create policy "dono grava os proprios aparelhos" on public.dispositivos
  for insert to authenticated
  with check (dono = (select auth.uid()));

drop policy if exists "dono atualiza os proprios aparelhos" on public.dispositivos;
create policy "dono atualiza os proprios aparelhos" on public.dispositivos
  for update to authenticated
  using (dono = (select auth.uid()))
  with check (dono = (select auth.uid()));

drop policy if exists "dono apaga os proprios aparelhos" on public.dispositivos;
create policy "dono apaga os proprios aparelhos" on public.dispositivos
  for delete to authenticated
  using (dono = (select auth.uid()));

-- ---------------------------------------------------------------- quem pode o quê
revoke all on public.dispositivos from anon, authenticated;
grant select, insert, update, delete on public.dispositivos to authenticated;
grant all on public.dispositivos to service_role;
