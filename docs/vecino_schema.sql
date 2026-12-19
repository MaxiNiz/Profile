-- Che, Vecino: tablas y bucket de fotos en Supabase.
-- Pegar completo en Supabase > SQL Editor > New query > Run. Se puede correr más de una vez.
--
-- La app se conecta directo a Postgres (VECINO_DATABASE_URL, Session pooler) y sube fotos con la clave secreta.
-- La API pública de Supabase (anon key) NO puede leer ni escribir nada: RLS activo, sin políticas.

-- ---------------------------------------------------------------- Reportes
create table if not exists public.vecino_reports (
    id             text primary key check (char_length(id) between 6 and 20),
    category       text not null check (category in ('bache','anegada','luz','agua','basural','cloaca','otro')),
    lat            double precision not null check (lat between -90 and 90),
    lon            double precision not null check (lon between -180 and 180),
    description    text check (description is null or char_length(description) <= 280),
    address        text check (address is null or char_length(address) <= 80),
    photo_key      text check (photo_key is null or char_length(photo_key) <= 120),
    status         text not null default 'abierto' check (status in ('abierto','resuelto')),
    hidden         boolean not null default false,
    hidden_reason  text,
    me_too         integer not null default 0 check (me_too >= 0),
    resolve_votes  integer not null default 0 check (resolve_votes >= 0),
    flags          integer not null default 0 check (flags >= 0),
    reporter_key   text,  -- HMAC anónimo del dispositivo, no identifica a la persona
    created_at     timestamptz not null default now(),
    updated_at     timestamptz not null default now(),
    resolved_at    timestamptz
);

create index if not exists idx_vecino_reports_geo on public.vecino_reports (lat, lon);
create index if not exists idx_vecino_reports_status on public.vecino_reports (status, hidden);
create index if not exists idx_vecino_reports_top on public.vecino_reports (me_too desc) where status = 'abierto' and not hidden;

-- ---------------------------------------------------------------- Votos ("a mí también", "ya lo arreglaron", denuncias)
create table if not exists public.vecino_votes (
    report_id   text not null references public.vecino_reports(id) on delete cascade,
    voter_key   text not null,
    kind        text not null check (kind in ('metoo','resolved','flag')),
    created_at  timestamptz not null default now(),
    primary key (report_id, voter_key, kind)
);

-- ---------------------------------------------------------------- Cuentas (apodo + contraseña cifrada; sin mail ni teléfono)
create table if not exists public.vecino_users (
    id           text primary key check (char_length(id) between 8 and 40),
    username     text not null check (char_length(username) between 3 and 20),
    username_lc  text not null unique,
    pass_hash    text not null,                -- scrypt con sal; nunca la contraseña
    zone_lat     double precision check (zone_lat is null or zone_lat between -90 and 90),
    zone_lon     double precision check (zone_lon is null or zone_lon between -180 and 180),
    zone_radius  integer check (zone_radius is null or zone_radius between 100 and 10000),
    last_seen    timestamptz,
    banned       boolean not null default false,
    created_at   timestamptz not null default now()
);

-- Columnas nuevas de los reportes (versión con cuentas). "add column if not exists" no rompe si ya están.
alter table public.vecino_reports add column if not exists user_id text references public.vecino_users(id) on delete set null;
alter table public.vecino_reports add column if not exists official_ref text check (official_ref is null or char_length(official_ref) <= 30);
alter table public.vecino_reports add column if not exists comments integer not null default 0;
alter table public.vecino_reports add column if not exists source_name text check (source_name is null or char_length(source_name) <= 60);
alter table public.vecino_reports add column if not exists photo_by text references public.vecino_users(id) on delete set null;
alter table public.vecino_reports add column if not exists barrio text check (barrio is null or char_length(barrio) <= 60);
alter table public.vecino_reports add column if not exists localidad text check (localidad is null or char_length(localidad) <= 60);
create index if not exists idx_vecino_reports_lugar on public.vecino_reports (localidad, barrio) where not hidden;
alter table public.vecino_reports add column if not exists source_url text check (source_url is null or char_length(source_url) <= 400);
create index if not exists idx_vecino_reports_user on public.vecino_reports (user_id);
create index if not exists idx_vecino_reports_created on public.vecino_reports (created_at desc) where not hidden;

-- ---------------------------------------------------------------- Comentarios
create table if not exists public.vecino_comments (
    id          bigint generated always as identity primary key,
    report_id   text not null references public.vecino_reports(id) on delete cascade,
    user_id     text not null references public.vecino_users(id) on delete cascade,
    body        text not null check (char_length(body) between 2 and 500),
    hidden      boolean not null default false,
    flags       integer not null default 0 check (flags >= 0),
    created_at  timestamptz not null default now()
);
create index if not exists idx_vecino_comments_report on public.vecino_comments (report_id, created_at);
create index if not exists idx_vecino_comments_flags on public.vecino_comments (flags) where flags > 0 or hidden;

create table if not exists public.vecino_comment_flags (
    comment_id  bigint not null references public.vecino_comments(id) on delete cascade,
    user_id     text not null,
    primary key (comment_id, user_id)
);

-- ---------------------------------------------------------------- Seguridad
alter table public.vecino_reports       enable row level security;
alter table public.vecino_votes         enable row level security;
alter table public.vecino_users         enable row level security;
alter table public.vecino_comments      enable row level security;
alter table public.vecino_comment_flags enable row level security;

do $$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on public.vecino_reports, public.vecino_votes, public.vecino_users,
                       public.vecino_comments, public.vecino_comment_flags from anon;
    end if;
    if exists (select 1 from pg_roles where rolname = 'authenticated') then
        revoke all on public.vecino_reports, public.vecino_votes, public.vecino_users,
                       public.vecino_comments, public.vecino_comment_flags from authenticated;
    end if;
end $$;

-- ---------------------------------------------------------------- Avisos push (diciembre 2026)
create table if not exists public.vecino_push_subs (
    endpoint     text primary key,
    p256dh       text not null,
    auth         text not null,
    user_id      text references public.vecino_users(id) on delete cascade,
    device_key   text,
    last_zone_at timestamptz,
    created_at   timestamptz not null default now()
);
create index if not exists vecino_push_user_idx   on public.vecino_push_subs (user_id);
create index if not exists vecino_push_device_idx on public.vecino_push_subs (device_key);
create table if not exists public.vecino_push_log (
    key        text primary key,
    created_at timestamptz not null default now()
);
alter table public.vecino_push_subs enable row level security;
alter table public.vecino_push_log  enable row level security;
do $$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on public.vecino_push_subs, public.vecino_push_log from anon;
    end if;
    if exists (select 1 from pg_roles where rolname = 'authenticated') then
        revoke all on public.vecino_push_subs, public.vecino_push_log from authenticated;
    end if;
end $$;

-- ---------------------------------------------------------------- Bucket de fotos
-- Público solo para LEER por URL (las fotos se ven en el mapa). Subir, listar y borrar: solo el servidor.
-- Límite de 2 MB por foto y solo JPEG (la app ya las comprime y las re-codifica).
do $$
begin
    if exists (select 1 from information_schema.tables where table_schema = 'storage' and table_name = 'buckets') then
        insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
        values ('reportes', 'reportes', true, 2097152, array['image/jpeg'])
        on conflict (id) do update
            set public = true, file_size_limit = 2097152, allowed_mime_types = array['image/jpeg'];
    end if;
end $$;
