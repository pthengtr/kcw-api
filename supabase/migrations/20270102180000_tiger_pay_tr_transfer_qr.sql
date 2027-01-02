-- TR transfer K SHOP QR: locally generated Thai QR for HQ TR bills keyed as
-- CHKAMT. The QR has no bank callback, so it stays pending until staff attach
-- payment evidence, which is stored as an external_transfer row (category tr_qr).
-- Mirror: docs/sql/tiger_pay_tr_transfer_qr.sql

create table if not exists tiger_pay.tr_transfer_qr (
    id text primary key,
    pos_bill_id text not null,
    pos_bill_number text not null,
    amount numeric(18, 2) not null,
    qr_payload text not null,
    status text not null default 'pending',
    external_transfer_id text null,
    submitted_by text null,
    submitted_by_name text null,
    created_at timestamptz not null default now(),
    paid_at timestamptz null,
    cancelled_at timestamptz null,
    cancelled_by text null,
    cancelled_by_name text null,
    cancel_reason text null,
    constraint tr_transfer_qr_amount_positive check (amount > 0),
    constraint tr_transfer_qr_status_check
        check (status in ('pending', 'paid', 'cancelled')),
    constraint tr_transfer_qr_paid_has_evidence
        check (status <> 'paid' or external_transfer_id is not null)
);

create unique index if not exists tr_transfer_qr_one_active_per_bill_idx
    on tiger_pay.tr_transfer_qr (pos_bill_id)
    where status in ('pending', 'paid');

create index if not exists tr_transfer_qr_created_at_idx
    on tiger_pay.tr_transfer_qr (created_at desc);

alter table tiger_pay.external_transfer
    add column if not exists category text not null default 'external',
    add column if not exists tr_qr_id text null;

alter table tiger_pay.external_transfer
    drop constraint if exists external_transfer_category_check;
alter table tiger_pay.external_transfer
    add constraint external_transfer_category_check
        check (category in ('external', 'tr_qr'));

create index if not exists external_transfer_tr_qr_idx
    on tiger_pay.external_transfer (created_at desc)
    where category = 'tr_qr';

comment on table tiger_pay.tr_transfer_qr is
  'Companion QR โอนบิล TR (K SHOP): pending until payment evidence is attached';

grant usage on schema tiger_pay to service_role, authenticated;
grant all on table tiger_pay.tr_transfer_qr to service_role;
grant select on table tiger_pay.tr_transfer_qr to authenticated;
