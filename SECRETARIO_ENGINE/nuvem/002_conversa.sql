-- OrquestrIA v3 · Chat do app (P-56, 03/12/2026). Rodar DEPOIS do 001_caixa_e_painel.sql.
-- Colar inteiro no Supabase > SQL Editor > New query e clicar em Run. Pode rodar de novo sem estragar nada.
--
--   App ──> caixa_entrada (tipo 'mensagem': {"id", "texto"})  ──> PC responde pelo mesmo chat do Telegram
--   App ──> caixa_entrada (tipo 'acao': botões das telas)    ──> PC confere e cria o pedido
--   PC  ──> painel (chave 'conversa': as últimas 25 trocas)    ──> o app mostra
--
-- O PC apaga o texto da mensagem da caixa assim que lê. As regras de quem lê e escreve (RLS) não mudam.

-- Tira a regra antiga de cada coluna pelo conteúdo (não pelo nome, que o banco escolhe sozinho) e põe a nova.
do $$
declare r record;
begin
  for r in select conrelid::regclass as tabela, conname from pg_constraint
           where contype = 'c'
             and ((conrelid = 'public.caixa_entrada'::regclass and pg_get_constraintdef(oid) like '%tipo%')
               or (conrelid = 'public.painel'::regclass and pg_get_constraintdef(oid) like '%chave%'))
  loop
    execute format('alter table %s drop constraint %I', r.tabela, r.conname);
  end loop;
end $$;

alter table public.caixa_entrada add constraint caixa_entrada_tipo_check
  check (tipo in ('notificacao_banco', 'mensagem', 'acao'));

alter table public.painel add constraint painel_chave_check
  check (chave in ('quadro', 'humor', 'metas', 'financas', 'conversa'));
