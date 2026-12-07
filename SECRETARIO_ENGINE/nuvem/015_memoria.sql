-- F8 Memória (04/12/2026): memória pesquisável por usuário (pgvector) e preferências.
-- Rodar no SQL Editor do Supabase DEPOIS do 010 (F1) ao 014 (F6). Pode rodar de novo.
-- A dimensão 384 vale para o modelo padrão (paraphrase-multilingual-MiniLM-L12-v2) e para o multilingual-e5-small.
-- Se a medição escolher outro tamanho, troque 384 ANTES de rodar.
--
-- Isolamento: o servidor (chave de serviço) sempre passa o dono; a função filtra por ele; o RLS é a segunda tranca.
-- A memória é PRIVADA: não vai para a aba FAMÍLIA (Etapa 3).

create extension if not exists vector;

create table if not exists public.memoria_trechos (
  id bigint generated always as identity primary key,
  dono uuid not null references auth.users (id) on delete cascade,
  espaco uuid not null,
  origem text not null check (origem in ('nota', 'preferencia', 'vault')),
  origem_id text not null,
  titulo text not null check (char_length(titulo) <= 300),
  texto text not null check (char_length(texto) <= 2000),
  hash text not null,
  modelo text not null,
  dimensao int not null,
  vetor vector(384) not null,
  busca tsvector generated always as (to_tsvector('portuguese', titulo || ' ' || texto)) stored,
  criado_em timestamptz not null default now(),
  atualizado_em timestamptz not null default now(),
  unique (dono, origem, origem_id, hash)
);

create index if not exists memoria_trechos_vetor on public.memoria_trechos using hnsw (vetor vector_cosine_ops);
create index if not exists memoria_trechos_busca on public.memoria_trechos using gin (busca);
create index if not exists memoria_trechos_dono on public.memoria_trechos (dono, espaco, modelo);

create table if not exists public.preferencias (
  id bigint generated always as identity primary key,
  dono uuid not null references auth.users (id) on delete cascade,
  espaco uuid not null,
  chave text not null check (char_length(chave) <= 80),
  valor text not null check (char_length(valor) <= 300),
  fonte text not null check (fonte in ('usuario', 'aprendida')),
  criado_em timestamptz not null default now(),
  atualizado_em timestamptz not null default now(),
  unique (dono, chave)
);

-- Marcas da rodada que indexa as notas (só o servidor).
create table if not exists public.memoria_controle (
  chave text primary key,
  valor text not null
);

alter table public.memoria_trechos enable row level security;
alter table public.preferencias enable row level security;
alter table public.memoria_controle enable row level security;

drop policy if exists "memoria_le_os_proprios" on public.memoria_trechos;
create policy "memoria_le_os_proprios" on public.memoria_trechos
  for select to authenticated using (dono = auth.uid());

drop policy if exists "preferencias_le_as_proprias" on public.preferencias;
create policy "preferencias_le_as_proprias" on public.preferencias
  for select to authenticated using (dono = auth.uid());
-- memoria_controle: sem política nenhuma = ninguém além do servidor lê ou escreve.

-- Busca híbrida: posição pelo vetor + posição pelas palavras, juntadas por RRF (k = 60).
create or replace function public.buscar_memoria(p_dono uuid, p_espaco uuid, p_vetor vector, p_texto text,
                                                 p_modelo text, p_k int)
returns table (origem text, origem_id text, titulo text, texto text, pontos double precision)
language sql stable security definer set search_path = public as $$
  with base as (
    select t.* from public.memoria_trechos t
    where t.dono = p_dono and t.espaco = p_espaco and t.modelo = p_modelo
  ),
  por_vetor as (
    select id, row_number() over (order by vetor <=> p_vetor) as pos from base
    order by vetor <=> p_vetor limit 50
  ),
  por_texto as (
    select id, row_number() over (order by ts_rank(busca, websearch_to_tsquery('portuguese', p_texto)) desc) as pos
    from base where busca @@ websearch_to_tsquery('portuguese', p_texto) limit 50
  ),
  junto as (
    select id, sum(1.0 / (60 + pos)) as pontos from (
      select id, pos from por_vetor union all select id, pos from por_texto) x
    group by id
  )
  select b.origem, b.origem_id, b.titulo, b.texto, j.pontos
  from junto j join base b on b.id = j.id
  order by j.pontos desc
  limit least(greatest(p_k, 1), 20);
$$;

revoke execute on function public.buscar_memoria(uuid, uuid, vector, text, text, int) from public, anon, authenticated;
grant execute on function public.buscar_memoria(uuid, uuid, vector, text, text, int) to service_role;
