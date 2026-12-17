-- Tiger Pay external transfer (โอนนอกระบบ).
-- Mirror of supabase/migrations/20261202130000_tiger_pay_external_transfer.sql
-- Paste into Supabase Dashboard → SQL Editor if applying manually.

create schema if not exists tiger_pay;

create table if not exists tiger_pay.external_transfer (
    id text primary key,
    pos_bill_id text not null,
    pos_bill_number text not null,
    bill_amount numeric(18, 2) not null,
    slip_amount numeric(18, 2) null,
    amount_match boolean not null default false,
    amount_diff numeric(18, 2) null,
    ai_status text not null default 'ok',
    ai_confidence text null,
    ai_transfer_date text null,
    ai_reference text null,
    ai_warnings jsonb not null default '[]'::jsonb,
    slip_path text null,
    slip_sha256 text null,
    note text null,
    status text not null default 'recorded',
    submitted_by text null,
    submitted_by_name text null,
    created_at timestamptz not null default now(),
    cancelled_at timestamptz null,
    cancelled_by text null,
    cancelled_by_name text null,
    cancel_reason text null,
    admin_confirmed_at timestamptz null,
    admin_confirmed_by text null,
    admin_confirmed_by_name text null,
    admin_confirm_note text null,
    constraint external_transfer_bill_amount_non_negative check (bill_amount >= 0),
    constraint external_transfer_status_check
        check (status in ('recorded', 'cancelled')),
    constraint external_transfer_ai_status_check
        check (ai_status in ('ok', 'unavailable', 'unreadable')),
    constraint external_transfer_ai_warnings_array
        check (jsonb_typeof(ai_warnings) = 'array')
);

create unique index if not exists external_transfer_one_recorded_per_bill_idx
    on tiger_pay.external_transfer (pos_bill_id)
    where status = 'recorded';

create index if not exists external_transfer_created_at_idx
    on tiger_pay.external_transfer (created_at desc);

create index if not exists external_transfer_pos_bill_number_idx
    on tiger_pay.external_transfer (pos_bill_number);

create index if not exists external_transfer_ai_reference_idx
    on tiger_pay.external_transfer (ai_reference)
    where ai_reference is not null;

create index if not exists external_transfer_slip_sha256_idx
    on tiger_pay.external_transfer (slip_sha256)
    where slip_sha256 is not null;

comment on table tiger_pay.external_transfer is
  'Companion โอนนอกระบบ: transfer slip recorded against a POS bill, outside Tiger box / cloud QR';

grant usage on schema tiger_pay to service_role, authenticated;
grant all on table tiger_pay.external_transfer to service_role;
grant select on table tiger_pay.external_transfer to authenticated;

-- Existing databases: admin confirm (see
-- supabase/migrations/20261217210000_tiger_pay_external_transfer_admin_confirm.sql)
alter table tiger_pay.external_transfer
    add column if not exists admin_confirmed_at timestamptz null,
    add column if not exists admin_confirmed_by text null,
    add column if not exists admin_confirmed_by_name text null,
    add column if not exists admin_confirm_note text null;
