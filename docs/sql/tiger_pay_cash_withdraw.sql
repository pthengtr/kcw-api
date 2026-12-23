-- Tiger manager cash withdrawals (device api/transaction type=withdraw).
-- These leave the hopper and are not payment_transaction rows.
-- Mirror: supabase/migrations/20261223110000_tiger_pay_cash_withdraw.sql

create table if not exists tiger_pay.cash_withdraw (
    tiger_transaction_id bigint primary key,
    transaction_no text not null,
    shop_code text not null default '1',
    amount numeric(18, 2) not null,
    status text not null,
    ref_no text null,
    note text null,
    username text null,
    submitted_by_name text null,
    tiger_created_at timestamptz null,
    tiger_updated_at timestamptz null,
    payload jsonb not null default '{}'::jsonb,
    last_synced_at timestamptz not null default now(),
    constraint cash_withdraw_amount_non_negative check (amount >= 0),
    constraint cash_withdraw_payload_object check (jsonb_typeof(payload) = 'object')
);

create unique index if not exists cash_withdraw_transaction_no_idx
    on tiger_pay.cash_withdraw (transaction_no);

create index if not exists cash_withdraw_created_at_idx
    on tiger_pay.cash_withdraw (tiger_created_at desc);

create index if not exists cash_withdraw_ref_no_idx
    on tiger_pay.cash_withdraw (ref_no)
    where ref_no is not null;

comment on table tiger_pay.cash_withdraw is
  'Tiger device manager withdrawals. Cash left the hopper; ref_no may name the payment being reversed.';

grant usage on schema tiger_pay to service_role, authenticated;
grant all on table tiger_pay.cash_withdraw to service_role;
grant select on table tiger_pay.cash_withdraw to authenticated;
