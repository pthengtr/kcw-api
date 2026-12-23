-- One in-flight Companion action per POS bill (cash, QR, cloud QR, slip transfer).
-- Mirror of supabase/migrations/20261223103000_tiger_pay_bill_process_lock.sql

create table if not exists tiger_pay.bill_process_lock (
    pos_bill_id text primary key,
    lock_token text not null,
    action text not null,
    locked_by text null,
    locked_by_name text null,
    created_at timestamptz not null default now(),
    expires_at timestamptz not null
);

create index if not exists bill_process_lock_expires_at_idx
    on tiger_pay.bill_process_lock (expires_at);

comment on table tiger_pay.bill_process_lock is
  'Short lease so two Companion operators cannot pay and record a transfer on the same bill at once';

grant usage on schema tiger_pay to service_role;
grant all on table tiger_pay.bill_process_lock to service_role;
