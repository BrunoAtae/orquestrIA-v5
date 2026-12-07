-- MODO DEMO: duas pessoas fictícias. O gatilho do 010_corpo.sql cria o espaço pessoal de cada uma.
-- Os IDs são fixos para o login do demo (app/demo/login.py) achar a mesma pessoa a cada partida.
insert into auth.users (id, email) values
  ('00000000-0000-4000-8000-0000000000a1', 'alex@exemplo.invalid'),
  ('00000000-0000-4000-8000-0000000000b2', 'renata@exemplo.invalid')
on conflict (id) do nothing;
