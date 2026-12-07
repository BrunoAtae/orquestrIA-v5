-- 018: aprendizado da noite (05/12/2026, decisão do usuário).
-- Uma vez por noite, o servidor lê as conversas do dia de cada usuário e aprende com elas:
--   * perfil: o jeito da pessoa falar e ser atendida (texto curto que entra no contexto do Secretário e do Maestro);
--   * fatos: vão para a memória pesquisável (memoria_trechos, origem 'aprendido');
--   * propostas: presets (pedido repetido que passa a ser resolvido sem IA) e sugestões de iniciativa.
--     Proposta só vale depois do OK do próprio usuário (situacao 'aprovada').
--
-- Rode depois do 015 e do 016. Pode rodar quantas vezes quiser. Depois dele, rode o 016 de novo (permissões).
-- Tudo é por dono: o app (login) só LÊ as próprias linhas; quem escreve é o servidor.

-- a memória aceita a nova origem 'aprendido' (fatos tirados das conversas pelo aprendizado da noite)
-- (sem o 015 rodado, este passo é pulado: rode o 018 de novo depois do 015)
do $$
begin
  if to_regclass('public.memoria_trechos') is not null then
    alter table public.memoria_trechos drop constraint if exists memoria_trechos_origem_check;
    alter table public.memoria_trechos add constraint memoria_trechos_origem_check
      check (origem in ('nota', 'preferencia', 'vault', 'aprendido'));
  end if;
end $$;

-- ============================================================ perfil aprendido (uma linha por pessoa)
create table if not exists public.perfil_aprendido (
  dono          uuid primary key references auth.users (id) on delete cascade,
  espaco        uuid not null,
  texto         text not null check (char_length(texto) between 1 and 1500),
  atualizado_em timestamptz not null default now()
);

-- ============================================================ propostas que esperam o OK do usuário
create table if not exists public.aprendizado_propostas (
  id           bigint generated always as identity primary key,
  dono         uuid not null references auth.users (id) on delete cascade,
  espaco       uuid not null,
  tipo         text not null check (tipo in ('preset', 'iniciativa')),
  chave        text not null check (char_length(chave) between 1 and 200),   -- não repete a mesma proposta
  resumo       text not null check (char_length(resumo) between 1 and 300),  -- o que o usuário lê
  dados        jsonb not null check (octet_length(dados::text) <= 4096),
  situacao     text not null default 'pendente' check (situacao in ('pendente', 'aprovada', 'recusada')),
  criado_em    timestamptz not null default now(),
  decidido_em  timestamptz,
  unique (dono, tipo, chave)
);
create index if not exists aprendizado_propostas_dono on public.aprendizado_propostas (dono, situacao, id desc);

-- ============================================================ presets aprovados (o Python responde sem IA)
create table if not exists public.presets (
  id          bigint generated always as identity primary key,
  dono        uuid not null references auth.users (id) on delete cascade,
  espaco      uuid not null,
  gatilho     text not null check (char_length(gatilho) between 1 and 200),  -- a frase, sem acento e minúscula
  task_type   text not null check (char_length(task_type) between 1 and 60),
  payload     jsonb not null check (octet_length(payload::text) <= 2048),
  proposta_id bigint,
  criado_em   timestamptz not null default now(),
  unique (dono, gatilho)
);

-- ============================================================ marca: o último dia aprendido de cada pessoa (só o servidor)
create table if not exists public.aprendizado_feito (
  dono     uuid primary key references auth.users (id) on delete cascade,
  dia      date not null,
  situacao text not null check (situacao in ('ok', 'falhou')),
  em       timestamptz not null default now()
);

alter table public.perfil_aprendido enable row level security;
alter table public.aprendizado_feito enable row level security;   -- sem política: só o servidor
alter table public.aprendizado_propostas enable row level security;
alter table public.presets enable row level security;

drop policy if exists "perfil_le_o_proprio" on public.perfil_aprendido;
create policy "perfil_le_o_proprio" on public.perfil_aprendido
  for select to authenticated using (dono = auth.uid());

drop policy if exists "propostas_le_as_proprias" on public.aprendizado_propostas;
create policy "propostas_le_as_proprias" on public.aprendizado_propostas
  for select to authenticated using (dono = auth.uid());

drop policy if exists "presets_le_os_proprios" on public.presets;
create policy "presets_le_os_proprios" on public.presets
  for select to authenticated using (dono = auth.uid());

-- permissões (as mesmas regras do 016: o servidor lê e escreve; o app só lê, limitado pela RLS)
grant select, insert, update, delete on public.perfil_aprendido, public.aprendizado_propostas, public.presets,
  public.aprendizado_feito to service_role;
revoke all on public.perfil_aprendido, public.aprendizado_propostas, public.presets, public.aprendizado_feito
  from anon, authenticated;
grant select on public.perfil_aprendido, public.aprendizado_propostas, public.presets to authenticated;
grant usage, select on all sequences in schema public to service_role;
