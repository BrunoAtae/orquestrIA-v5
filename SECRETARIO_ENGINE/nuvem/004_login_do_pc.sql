-- OrquestrIA v3 · O PC entra como você (P-56, 03/12/2026). Rodar DEPOIS do 003_revisao.sql.
-- Colar inteiro no Supabase > SQL Editor > New query e clicar em Run. Pode rodar de novo sem estragar nada.
-- Se um dia rodar o 001 de novo, rode este 004 depois: o 001 tira as permissões (revoke all) que este dá.
--
-- Antes: o PC usava a chave SECRETA, que passa por cima das regras (RLS) e enxerga os dados de TODAS as contas.
-- Agora:  o PC entra com o e-mail e a senha da SUA conta (como o app do celular) e as regras valem para ele também:
--
--   PC (login do dono) ──> caixa_entrada   lê só a sua; marca como processado e APAGA o texto só dos seus itens
--   PC (login do dono) ──> painel          grava e troca só os seus blocos
--
-- Atenção: o PC e o celular agora entram com a MESMA conta, então o banco não sabe quem é quem. O celular passa a
-- poder o mesmo que o PC sobre os SEUS dados (marcar um item seu como processado, gravar um bloco do seu painel).
-- A frase do 001 "o celular nunca muda nem apaga nada" deixa de valer; o que continua valendo: ninguém mexe nos
-- dados de outra conta, e ninguém sem login entra.
--
-- A chave secreta continua com acesso (grant ao service_role do 001) só para a passagem. Depois que o /nuvem do PC
-- mostrar "Entra: com o login da sua conta", apague a chave secreta no Supabase (Project Settings > API Keys).

-- ---------------------------------------------------------------- caixa de entrada: o PC marca e apaga o texto
-- `using`: só itens seus ainda não processados. `with check`: depois da troca, processado e sem o texto.
drop policy if exists "dono marca a propria caixa" on public.caixa_entrada;
create policy "dono marca a propria caixa" on public.caixa_entrada
  for update to authenticated
  using (dono = (select auth.uid()) and processado_em is null)
  with check (dono = (select auth.uid()) and processado_em is not null and dados = '{}'::jsonb);

-- Só estas 3 colunas podem mudar (o dono, o tipo e a data de chegada ficam como estão).
grant update (processado_em, resultado, dados) on public.caixa_entrada to authenticated;

-- ---------------------------------------------------------------- painel: o PC grava os seus blocos
-- O PC grava com "insere ou troca" (upsert): precisa poder inserir, trocar e ler (a leitura já vem do 001).
drop policy if exists "dono grava o proprio painel" on public.painel;
create policy "dono grava o proprio painel" on public.painel
  for insert to authenticated
  with check (dono = (select auth.uid()));

drop policy if exists "dono troca o proprio painel" on public.painel;
create policy "dono troca o proprio painel" on public.painel
  for update to authenticated
  using (dono = (select auth.uid()))
  with check (dono = (select auth.uid()));

grant insert, update on public.painel to authenticated;

-- ---------------------------------------------------------------- tabelas novas (para quem vier depois)
-- Tabela nova que o PC precise escrever: dê política "dono = (select auth.uid())" para `authenticated`,
-- não grant ao service_role: com o login, o PC não usa a chave secreta.
