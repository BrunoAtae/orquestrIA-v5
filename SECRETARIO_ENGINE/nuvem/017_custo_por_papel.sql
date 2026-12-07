-- 017: junção F1 ↔ F2 (Gateway). O custo de cada chamada de IA passa a dizer o PAPEL (secretario,
-- maestro_planejador, maestro_executor, maestro_revisor) e o servidor ganha uma soma pronta no banco.
--
-- Por quê: o Gateway precisa somar "quanto este usuário gastou do Maestro no mês" (cota) e "quantas chamadas do
-- Secretário hoje" (trava). Somar no banco evita trazer milhares de linhas para o servidor.
--
-- Rode depois do 016. Pode rodar quantas vezes quiser. Depois dele, rode o 016 de novo (permissões).

alter table public.registro_custo add column if not exists papel text;
create index if not exists registro_custo_dono_papel on public.registro_custo (dono, papel, em desc);

-- Soma o custo e conta as chamadas desde uma data. p_dono nulo = todos os usuários (alerta ao dono do sistema).
-- p_papeis nulo = todos os papéis. Só o servidor (chave de serviço) pode chamar.
create or replace function public.somar_custo(p_dono uuid, p_desde timestamptz, p_papeis text[])
  returns table (custo_micro_usd bigint, chamadas bigint)
  language sql stable security invoker set search_path = '' as $$
    select coalesce(sum(c.custo_micro_usd), 0)::bigint, count(*)::bigint
      from public.registro_custo c
     where c.em >= p_desde
       and (p_dono is null or c.dono = p_dono)
       and (p_papeis is null or c.papel = any (p_papeis));
$$;

revoke execute on function public.somar_custo(uuid, timestamptz, text[]) from public, anon, authenticated;
grant execute on function public.somar_custo(uuid, timestamptz, text[]) to service_role;
