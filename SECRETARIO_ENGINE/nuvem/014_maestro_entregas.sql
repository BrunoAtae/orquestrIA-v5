-- F6 Maestro (04/12/2026): onde ficam os arquivos do Maestro no Supabase Storage.
-- Rodar no SQL Editor do Supabase DEPOIS do 010 (F1), 011 (F3), 012 (F5) e 013 (F7). Pode rodar de novo.
--
-- entregas: o que o Maestro produziu, em <dono>/<request_id>/<arquivo>
-- entradas: o arquivo que o usuário mandou para o Maestro (ex.: CSV de vendas), em <dono>/<arquivo>
-- Os dois são PRIVADOS. O usuário logado só LÊ o que está na pasta com o próprio id.
-- Quem grava é só o servidor (chave de serviço, que ignora o RLS e sempre filtra por dono no código).

insert into storage.buckets (id, name, public)
values ('entregas', 'entregas', false)
on conflict (id) do update set public = false;

insert into storage.buckets (id, name, public)
values ('entradas', 'entradas', false)
on conflict (id) do update set public = false;

drop policy if exists "maestro_le_as_proprias_entregas" on storage.objects;
create policy "maestro_le_as_proprias_entregas" on storage.objects
  for select to authenticated
  using (bucket_id in ('entregas', 'entradas') and (storage.foldername(name))[1] = auth.uid()::text);

-- Sem política de insert/update/delete para "authenticated" nem "anon" nestes buckets: só o servidor escreve.
