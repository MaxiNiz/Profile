-- =====================================================================
-- Migración 003: analítica propia + RLS en TODAS las tablas
-- Correr una sola vez en Supabase → SQL Editor → New query → Run.
-- Se puede volver a correr sin romper nada.
--
-- ANTES DE CORRER: en Render → tu servicio → Environment, la variable SUPABASE_KEY
-- tiene que empezar con sb_secret_ (o ser la clave service_role). Esa clave saltea RLS,
-- así que la app sigue funcionando. Con la clave pública (sb_publishable_ / anon),
-- activar RLS deja a la app sin acceso.
-- =====================================================================

-- ---------- tablas nuevas ----------
create table if not exists visitas (
    id          bigint generated always as identity primary key,
    fecha       timestamptz not null default now(),
    ruta        text not null,
    ref         text,          -- etiqueta ?ref= de los links que compartís
    origen      text,          -- sitio que mandó la visita (solo el dominio)
    pais        text,
    idioma      text,
    dispositivo text,
    navegador   text,
    visitante   text           -- hash diario, no reversible; NO es la IP
);
create index if not exists visitas_fecha_idx on visitas (fecha);

create table if not exists eventos_uso (
    id    bigint generated always as identity primary key,
    fecha timestamptz not null default now(),
    tipo  text not null
);
create index if not exists eventos_uso_tipo_idx on eventos_uso (tipo);

create table if not exists opiniones (
    id          bigint generated always as identity primary key,
    fecha       timestamptz not null default now(),
    herramienta text not null,
    util        boolean not null,
    comentario  text check (char_length(comentario) <= 300)
);

-- ---------- RLS en todas las tablas del esquema public ----------
-- Esto resuelve el aviso "rls_disabled_in_public" de Supabase. Sin políticas, nadie puede
-- leer ni escribir con la clave pública; la app usa la clave secreta, que no pasa por RLS.
do $$
declare t record;
begin
    for t in select tablename from pg_tables where schemaname = 'public' loop
        execute format('alter table public.%I enable row level security', t.tablename);
    end loop;
end $$;

-- ---------- verificación: tiene que listar todas tus tablas con rls_activo = true ----------
select tablename, rowsecurity as rls_activo from pg_tables where schemaname = 'public' order by tablename;

notify pgrst, 'reload schema';
