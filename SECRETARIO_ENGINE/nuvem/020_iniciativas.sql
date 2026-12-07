-- 020: iniciativas aprovadas que o Secretário faz sozinho, no horário (05/12/2026).
-- O aviso de cada iniciativa (uma vez por dia) é gravado em avisos_enviados, com a mesma chave única dos outros
-- avisos: dois servidores nunca mandam o mesmo. Este arquivo só deixa a tabela aceitar o tipo 'iniciativa'.
-- Rode depois do 012. Pode rodar quantas vezes quiser.

alter table public.avisos_enviados drop constraint if exists avisos_enviados_item_tipo_check;
alter table public.avisos_enviados add constraint avisos_enviados_item_tipo_check
  check (item_tipo in ('lembrete', 'remedio', 'conta', 'aniversario', 'iniciativa'));
