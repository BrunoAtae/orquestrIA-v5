-- 016: dá ao servidor (chave de serviço) e ao app (login) a permissão nas tabelas dos arquivos 010 a 015, 018 e 019.
--
-- Por quê: projetos novos do Supabase não dão mais permissão sozinhos às tabelas criadas pelo SQL Editor.
-- Sem isto, o servidor no Railway mostra "permission denied for table pedidos" (código 42501).
-- As regras RLS continuam valendo: o app (authenticated) só enxerga as linhas do próprio dono.
--
-- Pode rodar quantas vezes quiser. Tabela que ainda não existe é pulada (rode de novo depois de criar).
-- Rode por último, depois do 015. Se rodar de novo algum arquivo de 010 a 015, rode este 016 outra vez.

grant usage on schema public to service_role, authenticated;

do $$
declare
  t text;
  -- o servidor lê e escreve tudo
  do_servidor text[] := array[
    'espacos', 'membros', 'pedidos', 'contador_pedidos', 'idempotencia', 'efeitos', 'aprovacoes',
    'registro_operacao', 'registro_custo',
    'pcs', 'trabalhos_pc', 'config_admin',
    'lembretes', 'contas', 'aniversarios', 'compras', 'notas', 'preferencias_avisos', 'avisos_enviados',
    'credenciais_integracao', 'conexoes', 'oauth_states',
    'memoria_trechos', 'preferencias', 'memoria_controle',
    'perfil_aprendido', 'aprendizado_propostas', 'presets', 'aprendizado_feito', 'licoes_maestro'];
  -- o app só lê, e a RLS limita às linhas do dono
  do_app text[] := array[
    'espacos', 'membros', 'pedidos', 'aprovacoes', 'registro_operacao', 'registro_auditoria', 'registro_custo',
    'pcs', 'trabalhos_pc',
    'lembretes', 'contas', 'aniversarios', 'compras', 'notas', 'preferencias_avisos', 'avisos_enviados',
    'conexoes',
    'memoria_trechos', 'preferencias',
    'perfil_aprendido', 'aprendizado_propostas', 'presets'];
begin
  foreach t in array do_servidor loop
    if to_regclass('public.' || t) is not null then
      execute format('grant select, insert, update, delete on public.%I to service_role', t);
    end if;
  end loop;

  -- auditoria só cresce: o servidor lê e acrescenta, nunca muda nem apaga
  if to_regclass('public.registro_auditoria') is not null then
    grant select, insert on public.registro_auditoria to service_role;
    revoke update, delete on public.registro_auditoria from public, anon, authenticated, service_role;
  end if;

  foreach t in array do_app loop
    if to_regclass('public.' || t) is not null then
      execute format('grant select on public.%I to authenticated', t);
    end if;
  end loop;
end $$;

-- números automáticos (colunas "id") usados pelo servidor
grant usage, select on all sequences in schema public to service_role;
