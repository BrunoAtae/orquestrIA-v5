-- OrquestrIA v3 · F3 · Mãos locais (o PC do usuário fazendo trabalho pedido pela nuvem). Rodar DEPOIS do 010_corpo.sql.
-- Colar inteiro no Supabase > SQL Editor > New query e clicar em Run. Pode rodar de novo sem estragar nada.
--
--   pcs          ── os PCs cadastrados (cada um do seu dono). "permitido" é o botão no app do PC.
--   trabalhos_pc ── a fila de trabalho do PC. O PC BUSCA (a nuvem nunca chama o PC).
--   config_admin ── a chave geral "maos_locais_todos" (só o administrador muda, pelo servidor).
--
-- Quem ESCREVE é só o servidor (chave de serviço). O app só LÊ o que é do próprio usuário (RLS).

-- ============================================================ PCs
create table if not exists public.pcs (
  pc_id     uuid primary key default gen_random_uuid(),
  dono      uuid not null references auth.users (id) on delete cascade,
  espaco    uuid not null references public.espacos (id) on delete cascade,
  nome      text not null check (length(nome) between 1 and 60),
  permitido boolean not null default false,
  criado_em timestamptz not null default now(),
  visto_em  timestamptz
);
create index if not exists pcs_dono on public.pcs (dono);

alter table public.pcs enable row level security;
revoke insert, update, delete on public.pcs from anon, authenticated;

drop policy if exists "dono le os proprios pcs" on public.pcs;
create policy "dono le os proprios pcs" on public.pcs
  for select to authenticated
  using (dono = (select auth.uid()));

-- ============================================================ fila de trabalho do PC
create table if not exists public.trabalhos_pc (
  id          bigint generated always as identity primary key,
  pc_id       uuid not null references public.pcs (pc_id) on delete cascade,
  dono        uuid not null references auth.users (id) on delete cascade,
  espaco      uuid not null references public.espacos (id) on delete cascade,
  request_id  text,
  tipo        text not null check (length(tipo) between 1 and 60),
  payload     jsonb not null default '{}'::jsonb check (octet_length(payload::text) <= 16384),
  estado      text not null default 'aguardando' check (estado in ('aguardando', 'entregue', 'feito', 'falhou')),
  resumo      text check (resumo is null or length(resumo) <= 500),
  criado_em   timestamptz not null default now(),
  entregue_em timestamptz,
  feito_em    timestamptz,
  avisado_em  timestamptz          -- "seu PC parece desligado" já foi avisado (uma vez por trabalho)
);
create index if not exists trabalhos_pc_fila on public.trabalhos_pc (pc_id, dono, estado, id);
create index if not exists trabalhos_pc_dono on public.trabalhos_pc (dono, id desc);

alter table public.trabalhos_pc enable row level security;
revoke insert, update, delete on public.trabalhos_pc from anon, authenticated;

drop policy if exists "dono le os proprios trabalhos" on public.trabalhos_pc;
create policy "dono le os proprios trabalhos" on public.trabalhos_pc
  for select to authenticated
  using (dono = (select auth.uid()));

-- ============================================================ chave geral do administrador
create table if not exists public.config_admin (
  chave text primary key check (length(chave) between 1 and 60),
  valor jsonb not null
);
insert into public.config_admin (chave, valor) values ('maos_locais_todos', 'false'::jsonb)
  on conflict (chave) do nothing;

alter table public.config_admin enable row level security;
-- Sem política nenhuma: nem o app lê nem escreve. Só o servidor (chave de serviço, que passa por cima da RLS).
revoke all on public.config_admin from anon, authenticated;

-- ============================================================ entregar um trabalho por vez
-- Marca o PC como visto e entrega o trabalho aguardando mais antigo DAQUELE PC E DAQUELE DONO.
-- "for update skip locked": dois pedidos ao mesmo tempo nunca pegam o mesmo trabalho.
create or replace function public.pegar_trabalho_pc(p_pc uuid, p_dono uuid) returns jsonb
  language sql security invoker set search_path = '' as $$
  with visto as (
    update public.pcs set visto_em = now() where pc_id = p_pc and dono = p_dono returning 1
  ), alvo as (
    select t.id from public.trabalhos_pc t
     where t.pc_id = p_pc and t.dono = p_dono and t.estado = 'aguardando'
     order by t.id
     limit 1
     for update skip locked
  ), entregue as (
    update public.trabalhos_pc t set estado = 'entregue', entregue_em = now()
      from alvo where t.id = alvo.id
    returning t.id, t.request_id, t.tipo, t.payload
  )
  select jsonb_build_object('id', e.id, 'request_id', e.request_id, 'tipo', e.tipo, 'payload', e.payload)
    from entregue e
$$;

revoke execute on function public.pegar_trabalho_pc(uuid, uuid) from public, anon, authenticated;
grant execute on function public.pegar_trabalho_pc(uuid, uuid) to service_role;
