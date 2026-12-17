-- One-off and future credit-note cancels keep the PARTS9 bill number and
-- record why, who, and when. Search/print read this after SIMAS.CANCELED='Y'.

create table if not exists online_sale.bill_cancellations (
  billno text primary key,
  kind text not null,
  reason text not null,
  canceled_by text not null,
  canceled_at timestamptz not null default now(),
  stock_bcode text null,
  stock_before numeric null,
  stock_after numeric null,
  snapshot jsonb not null default '{}'::jsonb,
  constraint online_sale_bill_cancellations_kind_check
    check (kind in ('tad', 'cntad')),
  constraint online_sale_bill_cancellations_reason_check
    check (char_length(btrim(reason)) > 0),
  constraint online_sale_bill_cancellations_actor_check
    check (char_length(btrim(canceled_by)) > 0)
);

grant select on online_sale.bill_cancellations to authenticated;
grant all on online_sale.bill_cancellations to service_role;
