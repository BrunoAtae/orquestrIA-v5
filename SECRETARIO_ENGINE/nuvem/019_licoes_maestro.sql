-- 019: lições do Maestro, COMPARTILHADAS entre todos os usuários (05/12/2026, decisão do usuário:
-- "projetos complexos tendem a ter a mesma dificuldade").
--
-- Depois de cada trabalho do Maestro, o aprendizado da noite escreve lições GENÉRICAS (o problema, o que funcionou,
-- o que deu errado), sem nome, número, empresa nem dado pessoal. Como a lição vale para TODOS, ela só passa a ser
-- usada depois do OK do administrador (situacao 'aprovada'). O Maestro busca as aprovadas antes de planejar.
--
-- Não há coluna de dono de propósito: a lição não é de ninguém. `origem_pedido` existe só para o administrador
-- conferir de onde veio (o pedido continua preso ao dono dele, com as regras de sempre).
-- Ninguém além do servidor lê ou escreve (sem política RLS). Rode depois do 015 (precisa da extensão vector).
-- Pode rodar quantas vezes quiser. A dimensão 384 é a mesma da memória (015): troque nos dois juntos.

create extension if not exists vector;

create table if not exists public.licoes_maestro (
  id            bigint generated always as identity primary key,
  titulo        text not null check (char_length(titulo) between 1 and 120),
  texto         text not null check (char_length(texto) between 1 and 800),
  hash          text not null unique,
  modelo        text not null,
  dimensao      int not null,
  vetor         vector(384) not null,
  busca         tsvector generated always as (to_tsvector('portuguese', titulo || ' ' || texto)) stored,
  situacao      text not null default 'pendente' check (situacao in ('pendente', 'aprovada', 'recusada')),
  origem_pedido text check (origem_pedido is null or char_length(origem_pedido) <= 40),
  criado_em     timestamptz not null default now(),
  decidido_em   timestamptz
);

create index if not exists licoes_maestro_vetor on public.licoes_maestro using hnsw (vetor vector_cosine_ops);
create index if not exists licoes_maestro_busca on public.licoes_maestro using gin (busca);
create index if not exists licoes_maestro_situacao on public.licoes_maestro (situacao, id desc);

alter table public.licoes_maestro enable row level security;   -- sem política: só o servidor
revoke all on public.licoes_maestro from anon, authenticated;
grant select, insert, update, delete on public.licoes_maestro to service_role;
grant usage, select on all sequences in schema public to service_role;

-- Busca híbrida (vetor + palavras, RRF k = 60), SÓ nas aprovadas e do mesmo modelo de embeddings.
create or replace function public.buscar_licoes(p_vetor vector, p_texto text, p_modelo text, p_k int)
returns table (id bigint, titulo text, texto text, pontos double precision)
language sql stable security definer set search_path = public as $$
  with base as (
    select l.* from public.licoes_maestro l where l.situacao = 'aprovada' and l.modelo = p_modelo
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
  select b.id, b.titulo, b.texto, j.pontos
  from junto j join base b on b.id = j.id
  order by j.pontos desc
  limit least(greatest(p_k, 1), 10);
$$;

revoke execute on function public.buscar_licoes(vector, text, text, int) from public, anon, authenticated;
grant execute on function public.buscar_licoes(vector, text, text, int) to service_role;
