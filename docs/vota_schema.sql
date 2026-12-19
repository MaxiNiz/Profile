-- Votá Informado: tablas para Supabase (Postgres).
-- Pegar completo en Supabase > SQL Editor > New query > Run. Se puede correr más de una vez.
--
-- La app se conecta directo a Postgres con DATABASE_URL (Session pooler), como dueña de las tablas.
-- La API pública de Supabase (la que usa la "anon key") NO debe poder leer ni escribir estas tablas:
-- por eso se activa RLS sin políticas y se quitan los permisos a anon y authenticated.

-- ---------------------------------------------------------------- Desafíos
create table if not exists public.challenges (
    code          text primary key check (char_length(code) between 6 and 16),
    creator       text not null check (char_length(creator) between 2 and 20),
    question_ids  jsonb not null check (jsonb_typeof(question_ids) = 'array'),
    created_at    timestamptz not null default now()
);

-- ---------------------------------------------------------------- Partidas de cada desafío
create table if not exists public.plays (
    id          bigint generated always as identity primary key,
    code        text not null references public.challenges(code) on delete cascade,
    alias       text not null check (char_length(alias) between 2 and 20),
    correct     integer not null check (correct >= 0),
    points      integer not null check (points >= 0),
    seconds     integer not null check (seconds >= 0),
    created_at  timestamptz not null default now()
);

create index if not exists idx_plays_code on public.plays (code);
create index if not exists idx_plays_created on public.plays (created_at desc);

-- ---------------------------------------------------------------- Resultados para compartir (/r/<id>)
create table if not exists public.results (
    id          text primary key check (char_length(id) between 6 and 16),
    mode        text not null check (mode in ('solo', 'desafio', 'decide', 'diaria', 'liga')),
    category    text,
    correct     integer not null check (correct >= 0),
    total       integer not null check (total > 0 and correct <= total),
    points      integer not null default 0 check (points >= 0),
    alias       text check (alias is null or char_length(alias) between 2 and 20),
    code        text references public.challenges(code) on delete set null,
    created_at  timestamptz not null default now()
);

create index if not exists idx_results_created on public.results (created_at desc);

-- ---------------------------------------------------------------- Qué respondió la gente (anónimo)
create table if not exists public.answer_stats (
    question_id  integer not null,
    option_idx   integer not null check (option_idx between 0 and 9),
    n            integer not null default 0 check (n >= 0),
    primary key (question_id, option_idx)
);

-- Migración desde versiones anteriores (la tabla results ya existía con otros modos).
alter table public.results drop constraint if exists results_mode_check;
alter table public.results add constraint results_mode_check
    check (mode in ('solo', 'desafio', 'decide', 'diaria', 'liga'));

-- Avisos push (diciembre 2026)
create table if not exists public.vota_push_subs (
    endpoint   text primary key,
    p256dh     text not null,
    auth       text not null,
    created_at timestamptz not null default now()
);
create table if not exists public.vota_push_log (
    key        text primary key,
    created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------- Seguridad
alter table public.vota_push_subs enable row level security;
alter table public.vota_push_log  enable row level security;
alter table public.answer_stats enable row level security;
alter table public.challenges enable row level security;
alter table public.plays      enable row level security;
alter table public.results    enable row level security;

do $$
begin
    if exists (select 1 from pg_roles where rolname = 'anon') then
        revoke all on public.challenges, public.plays, public.results, public.answer_stats,
                       public.vota_push_subs, public.vota_push_log from anon;
    end if;
    if exists (select 1 from pg_roles where rolname = 'authenticated') then
        revoke all on public.challenges, public.plays, public.results, public.answer_stats,
                       public.vota_push_subs, public.vota_push_log from authenticated;
    end if;
end $$;
