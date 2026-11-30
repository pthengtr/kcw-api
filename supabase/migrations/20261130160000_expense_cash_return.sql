-- Cash-advance returns (คืนเงินเบิก): deposit leftover advance cash via Tiger.
-- Linked to public.expense_cash_request; does not alter original request amount/status.
-- Physical cash-in lands on tiger_pay.payment_attempt / payment_transaction;
-- synthetic pos_bill_id expense-cash-return:{uuid} keeps it off sales write-back.

create table if not exists public.expense_cash_return (
    id uuid primary key default gen_random_uuid(),
    short_code bigserial unique not null,
    source_request_id uuid not null
        references public.expense_cash_request (id),
    amount numeric(18, 2) not null,
    status text not null default 'pending',
    returner_line_user_id text not null,
    returner_name text null,
    payment_attempt_id text null,
    tiger_payment_id bigint null,
    tiger_payment_no text null,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    returned_at timestamptz null,
    constraint expense_cash_return_amount_positive check (amount > 0),
    constraint expense_cash_return_status_check check (
        status in ('pending', 'awaiting_tiger', 'returned', 'cancelled', 'failed')
    )
);

create index if not exists expense_cash_return_source_request_id_idx
    on public.expense_cash_return (source_request_id, created_at desc);

create index if not exists expense_cash_return_status_idx
    on public.expense_cash_return (status);

create index if not exists expense_cash_return_payment_attempt_id_idx
    on public.expense_cash_return (payment_attempt_id)
    where payment_attempt_id is not null;

create unique index if not exists expense_cash_return_one_active_payment_attempt_uidx
    on public.expense_cash_return (payment_attempt_id)
    where payment_attempt_id is not null
      and status in ('awaiting_tiger', 'returned');

comment on table public.expense_cash_return is
  'LINE คืนเงินเบิก deposits via Tiger cash-in; amount booked only when status=returned';

-- Match expense_cash_request: RLS on; LINE bot uses postgres (bypasses RLS).
alter table public.expense_cash_return enable row level security;

grant select, insert, update, delete on table public.expense_cash_return to service_role;

do $$
declare
  seq_name text;
begin
  seq_name := pg_get_serial_sequence('public.expense_cash_return', 'short_code');
  if seq_name is not null then
    execute format('grant usage, select on sequence %s to service_role', seq_name);
  end if;
end $$;
