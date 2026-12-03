-- Service 1 (HQ transport): receive flow v2
-- * rounds are created only on successful save (status 'received', >= 1 photo)
-- * cancel + edit history (transport_round_events); round_id kept for Service 2 linkage

alter table hq_receive.transport_rounds
  add column if not exists cancelled_at timestamptz,
  add column if not exists cancelled_by text,
  add column if not exists cancel_reason text;

alter table hq_receive.transport_rounds
  drop constraint if exists transport_rounds_status_check;
alter table hq_receive.transport_rounds
  add constraint transport_rounds_status_check
  check (status in ('open', 'received', 'closed', 'cancelled'));

create table if not exists hq_receive.transport_round_events (
  event_id uuid primary key default gen_random_uuid(),
  round_id uuid not null references hq_receive.transport_rounds (round_id) on delete cascade,
  action text not null,
  actor text,
  actor_id text,
  changes jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists hq_receive_transport_events_round_idx
  on hq_receive.transport_round_events (round_id, created_at);

-- Same photo must not be attached twice to one round (idempotent retries).
-- Legacy retries left duplicate metadata rows pointing at the same storage object:
-- keep the earliest row per (round_id, storage_path); the stored file is untouched.
delete from hq_receive.transport_round_photos p
using (
  select photo_id,
         row_number() over (partition by round_id, storage_path order by created_at, photo_id) as rn
  from hq_receive.transport_round_photos
) d
where p.photo_id = d.photo_id and d.rn > 1;

create unique index if not exists hq_receive_transport_photos_round_path_uidx
  on hq_receive.transport_round_photos (round_id, storage_path);

grant all on hq_receive.transport_round_events to anon, authenticated, service_role;
alter table hq_receive.transport_round_events enable row level security;

notify pgrst, 'reload schema';
