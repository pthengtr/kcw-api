-- Mirror of supabase/migrations/20261216100000_hq_receive_claims.sql
-- Warranty claim (เคลม): KCWN stock-out expecting replacement, then KCDN stock-in.
-- Separate from credit_notes (money KCCN shortfall/return).

create table if not exists hq_receive.claims (
  claim_id uuid primary key,
  receipt_id uuid not null,
  source_pimas_billno text not null,
  wn_billno text not null,
  vendor_acctno text null,
  vendor_name text null,
  is_vat boolean not null default false,
  status text not null default 'open',
  reason text null,
  receives jsonb not null default '[]'::jsonb,
  created_by text null,
  updated_by text null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  closed_at timestamptz null,
  constraint hq_receive_claims_status_check
    check (status in ('open', 'partial', 'closed', 'canceled'))
);

create table if not exists hq_receive.claim_lines (
  claim_line_id uuid primary key,
  claim_id uuid not null references hq_receive.claims (claim_id) on delete cascade,
  line_no int not null,
  bcode text not null,
  descr text null,
  ui text null,
  mtp numeric null,
  qty_claimed numeric not null,
  qty_received numeric not null default 0,
  unit_cost numeric not null default 0,
  iclow_id bigint null,
  constraint hq_receive_claim_lines_qty_check
    check (qty_claimed > 0 and qty_received >= 0 and qty_received <= qty_claimed)
);

create unique index if not exists hq_receive_claims_wn_billno_uidx
  on hq_receive.claims (wn_billno);

create index if not exists hq_receive_claims_receipt_idx
  on hq_receive.claims (receipt_id);

create index if not exists hq_receive_claims_status_idx
  on hq_receive.claims (status);

create index if not exists hq_receive_claim_lines_claim_idx
  on hq_receive.claim_lines (claim_id);

create unique index if not exists hq_receive_claim_lines_claim_line_uidx
  on hq_receive.claim_lines (claim_id, line_no);

alter table hq_receive.claims enable row level security;
alter table hq_receive.claim_lines enable row level security;

grant select, insert, update, delete on hq_receive.claims to service_role;
grant select, insert, update, delete on hq_receive.claim_lines to service_role;

notify pgrst, 'reload schema';
