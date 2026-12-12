-- Guida museale - MVP DEMO
-- Da eseguire una volta in Supabase -> SQL Editor -> New query -> Run.
-- ATTENZIONE: per semplicita' tutte le tabelle sono aperte in lettura/scrittura
-- a chiunque abbia la chiave pubblica dell'app. Va bene solo per la demo.

-- ===== Tabelle =====

-- Opere con la loro scheda (contenuti verificati dal curatore)
create table if not exists public.opere (
  id uuid primary key default gen_random_uuid(),
  curatore_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  titolo text not null,
  autore text not null default '',
  epoca text not null default '',
  descrizione text not null default '',
  contesto text not null default '',
  image_url text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Voti "utile / non utile" dei visitatori sulla scheda (R12)
create table if not exists public.valutazioni_scheda (
  id uuid primary key default gen_random_uuid(),
  opera_id uuid not null references public.opere(id) on delete cascade,
  utile boolean not null,
  created_at timestamptz not null default now()
);

-- Domande al chatbot, risposta e voto (R10, R11, R13, R14)
create table if not exists public.domande (
  id uuid primary key default gen_random_uuid(),
  opera_id uuid not null references public.opere(id) on delete cascade,
  domanda text not null,
  risposta text not null,
  presente boolean not null default true, -- false = "informazione non presente nella scheda"
  utile boolean,                          -- null = non valutata
  created_at timestamptz not null default now()
);

create index if not exists opere_curatore_idx on public.opere (curatore_id);
create index if not exists domande_opera_idx on public.domande (opera_id, created_at desc);
create index if not exists valutazioni_opera_idx on public.valutazioni_scheda (opera_id);

-- ===== Permessi (aperti: SOLO DEMO) =====

grant select, insert, update, delete on public.opere, public.valutazioni_scheda, public.domande
  to anon, authenticated;

alter table public.opere enable row level security;
alter table public.valutazioni_scheda enable row level security;
alter table public.domande enable row level security;

drop policy if exists "demo_tutto" on public.opere;
create policy "demo_tutto" on public.opere
  for all to anon, authenticated using (true) with check (true);

drop policy if exists "demo_tutto" on public.valutazioni_scheda;
create policy "demo_tutto" on public.valutazioni_scheda
  for all to anon, authenticated using (true) with check (true);

drop policy if exists "demo_tutto" on public.domande;
create policy "demo_tutto" on public.domande
  for all to anon, authenticated using (true) with check (true);

-- ===== Storage per le immagini delle opere =====

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('immagini', 'immagini', true, 5242880, array['image/jpeg', 'image/png', 'image/webp'])
on conflict (id) do update
  set public = excluded.public,
      file_size_limit = excluded.file_size_limit,
      allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists "immagini_demo_lettura" on storage.objects;
create policy "immagini_demo_lettura" on storage.objects
  for select to anon, authenticated using (bucket_id = 'immagini');

drop policy if exists "immagini_demo_upload" on storage.objects;
create policy "immagini_demo_upload" on storage.objects
  for insert to anon, authenticated with check (bucket_id = 'immagini');
