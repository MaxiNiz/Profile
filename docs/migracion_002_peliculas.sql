-- Migración 002: géneros elegidos por cada persona en la sala de películas.
-- Supabase > SQL Editor > New query > pegar TODO > Run. Es segura de correr más de una vez.
alter table sesion_usuarios add column if not exists generos text[] not null default '{}';

-- Hace que la API de Supabase vea la columna nueva sin esperar (evita el error PGRST204 "schema cache").
notify pgrst, 'reload schema';
