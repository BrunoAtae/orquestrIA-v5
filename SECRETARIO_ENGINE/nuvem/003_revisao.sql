-- OrquestrIA v3 · Revisão de 03/12/2026 (P-56). Rodar DEPOIS do 002_conversa.sql.
-- Colar inteiro no Supabase > SQL Editor > New query e clicar em Run. Pode rodar de novo sem estragar nada.
--
-- 1. Tamanho da caixa: o limite era 4000 BYTES, mas a mensagem do app vai até 2000 letras; com acento e
--    emoji (2 a 4 bytes cada) uma mensagem longa era recusada. Passa para 16000 bytes.
-- 2. Painel ganha o bloco 'batimento' (o PC diz "estou vivo" a cada minuto; o app avisa se parar).

do $$
declare r record;
begin
  for r in select conrelid::regclass as tabela, conname from pg_constraint
           where contype = 'c'
             and ((conrelid = 'public.caixa_entrada'::regclass and pg_get_constraintdef(oid) like '%octet_length%')
               or (conrelid = 'public.painel'::regclass and pg_get_constraintdef(oid) like '%chave%'))
  loop
    execute format('alter table %s drop constraint %I', r.tabela, r.conname);
  end loop;
end $$;

alter table public.caixa_entrada add constraint caixa_entrada_dados_check
  check (octet_length(dados::text) <= 16000);

alter table public.painel add constraint painel_chave_check
  check (chave in ('quadro', 'humor', 'metas', 'financas', 'conversa', 'batimento'));
