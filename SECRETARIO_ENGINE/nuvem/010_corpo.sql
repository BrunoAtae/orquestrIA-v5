-- OrquestrIA v3 · F1 Corpo (multiusuário), 04/12/2026. Rodar DEPOIS do 005_dispositivos.sql.
-- Colar inteiro no Supabase > SQL Editor > New query e clicar em Run. Pode rodar de novo sem estragar nada.
--
--   espacos + membros ── cada pessoa ganha o espaço "pessoal" no 1º cadastro (papéis da aba FAMÍLIA: só estrutura)
--   pedidos ── o estado de cada pedido (o TaskRequest inteiro em `dados`), com `versao` para não sobrescrever
--   contador_pedidos ── o número REQ-AAAAMMDD-NNNN sai de um contador atômico (nunca repete)
--   idempotencia, efeitos, aprovacoes ── o que hoje são pastas de arquivos no PC
--   registro_operacao / registro_auditoria / registro_custo ── a Central de Atividades, a auditoria e o custo
--
-- Quem ESCREVE é só o servidor (chave de serviço). O app só LÊ o que é do próprio usuário (RLS).
-- A auditoria só aceita inserção: ninguém muda nem apaga (nem o servidor).

-- ============================================================ espaços e membros
create table if not exists public.espacos (
  id         uuid primary key default gen_random_uuid(),
  tipo       text not null check (tipo in ('pessoal', 'familia')),
  nome       text not null check (length(nome) between 1 and 80),
  criado_por uuid references auth.users (id) on delete set null,
  criado_em  timestamptz not null default now()
);

create table if not exists public.membros (
  espaco    uuid not null references public.espacos (id) on delete cascade,
  usuario   uuid not null references auth.users (id) on delete cascade,
  papel     text not null check (papel in ('dono', 'membro', 'leitor')),
  criado_em timestamptz not null default now(),
  primary key (espaco, usuario)
);
create index if not exists membros_usuario on public.membros (usuario);

alter table public.espacos enable row level security;
alter table public.membros enable row level security;

drop policy if exists "membro le o espaco" on public.espacos;
create policy "membro le o espaco" on public.espacos
  for select to authenticated
  using (exists (select 1 from public.membros m where m.espaco = espacos.id and m.usuario = (select auth.uid())));

drop policy if exists "usuario le as proprias participacoes" on public.membros;
create policy "usuario le as proprias participacoes" on public.membros
  for select to authenticated
  using (usuario = (select auth.uid()));

-- 1º cadastro: cria o espaço pessoal e a linha de membro (papel dono)
create or replace function public.criar_espaco_pessoal() returns trigger
  language plpgsql security definer set search_path = '' as $$
declare
  novo uuid;
begin
  if exists (select 1 from public.membros m join public.espacos e on e.id = m.espaco
             where m.usuario = new.id and e.tipo = 'pessoal') then
    return new;
  end if;
  insert into public.espacos (tipo, nome, criado_por) values ('pessoal', 'Pessoal', new.id) returning id into novo;
  insert into public.membros (espaco, usuario, papel) values (novo, new.id, 'dono');
  return new;
end $$;
revoke execute on function public.criar_espaco_pessoal() from public, anon, authenticated;

drop trigger if exists criar_espaco_pessoal on auth.users;
create trigger criar_espaco_pessoal after insert on auth.users
  for each row execute function public.criar_espaco_pessoal();

-- quem já tinha conta antes deste arquivo também ganha o espaço pessoal
do $$
declare
  u record;
  novo uuid;
begin
  for u in select id from auth.users x
           where not exists (select 1 from public.membros m join public.espacos e on e.id = m.espaco
                             where m.usuario = x.id and e.tipo = 'pessoal') loop
    insert into public.espacos (tipo, nome, criado_por) values ('pessoal', 'Pessoal', u.id) returning id into novo;
    insert into public.membros (espaco, usuario, papel) values (novo, u.id, 'dono');
  end loop;
end $$;

-- ============================================================ pedidos e fila
create table if not exists public.pedidos (
  request_id     text primary key check (request_id ~ '^REQ-[0-9]{8}-[0-9]{4,}$'),
  dono           uuid not null references auth.users (id) on delete cascade,
  espaco         uuid not null references public.espacos (id) on delete cascade,
  status         text not null,
  priority       text not null check (priority in ('low', 'normal', 'high')),
  task_type      text not null,
  created_at     timestamptz not null,
  updated_at     timestamptz not null,
  versao         int not null check (versao >= 0),          -- = tamanho do histórico (gravação desatualizada)
  arquivado      boolean not null default false,
  executando_por text,                                       -- processo do servidor que está rodando (F1, 4b)
  vivo_em        timestamptz,                                -- última batida desse processo
  dados          jsonb not null                              -- o TaskRequest inteiro
);
alter table public.pedidos add column if not exists executando_por text;
alter table public.pedidos add column if not exists vivo_em timestamptz;
create index if not exists pedidos_fila on public.pedidos (status, arquivado, priority, created_at);
create index if not exists pedidos_dono on public.pedidos (dono, created_at desc);

create table if not exists public.contador_pedidos (
  dia    date primary key,
  ultimo int not null
);

alter table public.pedidos enable row level security;
alter table public.contador_pedidos enable row level security;

drop policy if exists "dono le os proprios pedidos" on public.pedidos;
create policy "dono le os proprios pedidos" on public.pedidos
  for select to authenticated
  using (dono = (select auth.uid()));
revoke all on public.contador_pedidos from anon, authenticated;

-- número novo, atômico: dois pedidos no mesmo instante nunca recebem o mesmo
create or replace function public.novo_request_id(dia date) returns text
  language plpgsql security invoker set search_path = '' as $$
declare
  n int;
begin
  insert into public.contador_pedidos as c (dia, ultimo) values (novo_request_id.dia, 1)
    on conflict on constraint contador_pedidos_pkey do update set ultimo = c.ultimo + 1
    returning c.ultimo into n;
  return 'REQ-' || to_char(novo_request_id.dia, 'YYYYMMDD') || '-' || lpad(n::text, 4, '0');
end $$;

-- o próximo da fila: prioridade (high, normal, low), depois o mais antigo. Só DEVOLVE o pedido:
-- quem muda o status é o servidor, gravando com a `versao` (se outro pegou antes, a gravação é recusada).
create or replace function public.pegar_proximo_pedido() returns jsonb
  language sql security invoker set search_path = '' as $$
  select p.dados from public.pedidos p
   where p.status = 'queued' and not p.arquivado
   order by case p.priority when 'high' then 0 when 'normal' then 1 else 2 end, p.created_at, p.request_id
   limit 1
   for update skip locked
$$;

revoke execute on function public.novo_request_id(date) from public, anon, authenticated;
revoke execute on function public.pegar_proximo_pedido() from public, anon, authenticated;
grant execute on function public.novo_request_id(date) to service_role;
grant execute on function public.pegar_proximo_pedido() to service_role;

-- ============================================================ idempotência, efeitos e aprovações
create table if not exists public.idempotencia (
  dono         uuid not null references auth.users (id) on delete cascade,
  chave_hash   text not null check (length(chave_hash) between 8 and 128),   -- nunca o texto original
  request_id   text not null default '',                                     -- vazio = reservado agora
  reservado_em timestamptz not null default now(),
  primary key (dono, chave_hash)
);

create table if not exists public.efeitos (
  request_id text not null,
  passo      text not null check (length(passo) between 1 and 120),
  estado     text not null check (estado in ('iniciado', 'confirmado', 'descartado')),
  tentativas int not null default 0,
  resultado  jsonb,
  em         timestamptz not null default now(),
  primary key (request_id, passo)
);

create table if not exists public.aprovacoes (
  request_id text not null,
  rodada     int not null check (rodada >= 1),
  tipo       text not null check (tipo in ('pedido', 'decisao')),
  dados      jsonb not null,
  dono       uuid not null references auth.users (id) on delete cascade,
  espaco     uuid not null references public.espacos (id) on delete cascade,
  criado_em  timestamptz not null default now(),
  primary key (request_id, rodada, tipo)
);

alter table public.idempotencia enable row level security;
alter table public.efeitos enable row level security;
alter table public.aprovacoes enable row level security;
revoke all on public.idempotencia from anon, authenticated;
revoke all on public.efeitos from anon, authenticated;

drop policy if exists "dono le as proprias aprovacoes" on public.aprovacoes;
create policy "dono le as proprias aprovacoes" on public.aprovacoes
  for select to authenticated
  using (dono = (select auth.uid()));

-- ============================================================ registros (Central de Atividades, auditoria, custo)
create table if not exists public.registro_operacao (
  id       bigint generated always as identity primary key,
  op_id    text not null check (length(op_id) between 1 and 120),
  dono     uuid not null references auth.users (id) on delete cascade,
  espaco   uuid not null references public.espacos (id) on delete cascade,
  tipo     text not null check (length(tipo) between 1 and 60),
  situacao text not null check (situacao in ('ok', 'falhou', 'andamento')),
  resumo   text not null check (length(resumo) between 1 and 300),
  detalhes jsonb check (detalhes is null or octet_length(detalhes::text) <= 8192),
  em       timestamptz not null default now()
);
create index if not exists registro_operacao_dono on public.registro_operacao (dono, id desc);

-- Sem chave estrangeira para auth.users de propósito: a auditoria não pode ser apagada em cascata.
create table if not exists public.registro_auditoria (
  id       bigint generated always as identity primary key,
  op_id    text,
  dono     uuid not null,
  espaco   uuid not null,
  ator     text not null check (length(ator) between 1 and 80),
  acao     text not null check (length(acao) between 1 and 60),
  alvo     text not null check (length(alvo) between 1 and 200),
  detalhes jsonb check (detalhes is null or octet_length(detalhes::text) <= 8192),
  em       timestamptz not null default now()
);
create index if not exists registro_auditoria_dono on public.registro_auditoria (dono, id desc);

create table if not exists public.registro_custo (
  id              bigint generated always as identity primary key,
  op_id           text not null,
  dono            uuid not null references auth.users (id) on delete cascade,
  espaco          uuid not null references public.espacos (id) on delete cascade,
  provedor        text not null,
  modelo          text not null,
  tokens_entrada  int not null check (tokens_entrada >= 0),
  tokens_saida    int not null check (tokens_saida >= 0),
  custo_micro_usd bigint not null check (custo_micro_usd >= 0),
  em              timestamptz not null default now()
);
create index if not exists registro_custo_dono on public.registro_custo (dono, em desc);

alter table public.registro_operacao enable row level security;
alter table public.registro_auditoria enable row level security;
alter table public.registro_custo enable row level security;

drop policy if exists "dono le as proprias atividades" on public.registro_operacao;
create policy "dono le as proprias atividades" on public.registro_operacao
  for select to authenticated
  using (dono = (select auth.uid()));

drop policy if exists "dono le a propria auditoria" on public.registro_auditoria;
create policy "dono le a propria auditoria" on public.registro_auditoria
  for select to authenticated
  using (dono = (select auth.uid()));

drop policy if exists "dono le o proprio custo" on public.registro_custo;
create policy "dono le o proprio custo" on public.registro_custo
  for select to authenticated
  using (dono = (select auth.uid()));

-- auditoria: só inserção (sem permissão E com gatilho, para valer até para a chave de serviço)
revoke update, delete on public.registro_auditoria from public, anon, authenticated, service_role;

create or replace function public.auditoria_so_insercao() returns trigger
  language plpgsql set search_path = '' as $$
begin
  raise exception 'registro_auditoria só aceita inserção';
end $$;

drop trigger if exists auditoria_so_insercao on public.registro_auditoria;
create trigger auditoria_so_insercao before update or delete on public.registro_auditoria
  for each row execute function public.auditoria_so_insercao();
