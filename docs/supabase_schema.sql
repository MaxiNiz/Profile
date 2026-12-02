-- Esquema de la base de datos para Supabase (PostgreSQL).
-- Pegalo en Supabase > SQL Editor > New query > Run.
-- Usa "if not exists": si las tablas ya existen, no se modifican ni se borran datos.

-- ============ DIVISOR DE GASTOS ============
create table if not exists grupos (
    id              uuid primary key default gen_random_uuid(),
    nombre          text not null,
    descripcion     text,
    creado_por      text not null,
    codigo_invite   text not null unique,
    fecha_creacion  timestamptz not null default now()
);

create table if not exists miembros (
    id          uuid primary key default gen_random_uuid(),
    grupo_id    uuid not null references grupos(id) on delete cascade,
    alias       text not null,
    alias_pago  text,
    fecha_union timestamptz not null default now()
);
create index if not exists miembros_grupo_idx on miembros(grupo_id);

create table if not exists gastos (
    id          uuid primary key default gen_random_uuid(),
    grupo_id    uuid not null references grupos(id) on delete cascade,
    nombre      text not null,
    monto       numeric(14,2) not null check (monto > 0),
    pagado_por  text not null,
    descripcion text,
    fecha       timestamptz not null default now()
);
create index if not exists gastos_grupo_idx on gastos(grupo_id);

create table if not exists participantes_gasto (
    id               uuid primary key default gen_random_uuid(),
    gasto_id         uuid not null references gastos(id) on delete cascade,
    miembro_alias    text not null,
    monto_individual numeric(14,2),
    es_pagador       boolean not null default false
);
create index if not exists participantes_gasto_idx on participantes_gasto(gasto_id);

-- ============ MATCH DE PELÍCULAS ============
create table if not exists usuarios_peliculas (
    id             uuid primary key default gen_random_uuid(),
    nombre         text not null,
    fecha_creacion timestamptz not null default now()
);

create table if not exists sesiones_match (
    id             uuid primary key default gen_random_uuid(),
    codigo_invite  text not null unique,
    creado_por     text not null,
    fecha_creacion timestamptz not null default now()
);

create table if not exists sesion_usuarios (
    id         uuid primary key default gen_random_uuid(),
    sesion_id  uuid not null references sesiones_match(id) on delete cascade,
    usuario_id uuid not null references usuarios_peliculas(id) on delete cascade,
    generos    text[] not null default '{}',
    unique (sesion_id, usuario_id)
);

create table if not exists peliculas_sugeridas (
    id             uuid primary key default gen_random_uuid(),
    sesion_id      uuid not null references sesiones_match(id) on delete cascade,
    titulo         text not null,
    anio           text,
    generos        text[] default '{}',
    poster_url     text,
    ya_match       boolean not null default false,
    fecha_creacion timestamptz not null default now()
);
create index if not exists peliculas_sesion_idx on peliculas_sugeridas(sesion_id);

create table if not exists votos_pelicula (
    id          uuid primary key default gen_random_uuid(),
    pelicula_id uuid not null references peliculas_sugeridas(id) on delete cascade,
    usuario_id  uuid not null references usuarios_peliculas(id) on delete cascade,
    voto        boolean not null,
    unique (pelicula_id, usuario_id)
);

create table if not exists matches_pelicula (
    id          uuid primary key default gen_random_uuid(),
    pelicula_id uuid not null references peliculas_sugeridas(id) on delete cascade,
    sesion_id   uuid not null references sesiones_match(id) on delete cascade,
    fecha       timestamptz not null default now()
);

-- ============ SEGURIDAD (opcional, recomendado) ============
-- La app accede a Supabase SOLO desde el servidor (FastAPI), nunca desde el navegador.
-- Para bloquear el acceso directo a las tablas con la anon key (que es pública por diseño):
--   1. En el .env del servidor, poné en SUPABASE_KEY la clave "service_role" (Settings > API).
--      Esa clave nunca se envía al navegador en esta app.
--   2. Recién después, descomentá y ejecutá estas líneas.
-- ¡Ojo! Si activás RLS y seguís usando la anon key, la app deja de poder leer y escribir.
--
-- alter table grupos               enable row level security;
-- alter table miembros             enable row level security;
-- alter table gastos               enable row level security;
-- alter table participantes_gasto  enable row level security;
-- alter table usuarios_peliculas   enable row level security;
-- alter table sesiones_match       enable row level security;
-- alter table sesion_usuarios      enable row level security;
-- alter table peliculas_sugeridas  enable row level security;
-- alter table votos_pelicula       enable row level security;
-- alter table matches_pelicula     enable row level security;
