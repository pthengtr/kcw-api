-- HQ receiving v0.4 overlay tables. PARTS9 PIMAS/PIDET remain source of truth
-- for Stock/AP/VAT/BI; this schema only holds drafts, audit, and workflows.

create schema if not exists hq_receive;

-- Extend receipts with document / VAT / calc fields (idempotent)
alter table if exists hq_receive.receipts
  add column if not exists doc_type text not null default 'tax_invoice',
  add column if not exists doc_no text,
  add column if not exists doc_date date,
  add column if not exists vat_mode text not null default 'inclusive',
  add column if not exists calc_mode text not null default 'reverse',
  add column if not exists header_discount_type text not null default 'baht',
  add column if not exists header_discount_value numeric not null default 0,
  add column if not exists rounding_adj numeric not null default 0,
  add column if not exists confirm_token text,
  add column if not exists provisional_amount numeric;

-- Convert status check to include confirming (idempotent)
alter table if exists hq_receive.receipts
  drop constraint if exists hq_receive_receipts_status_check;
alter table if exists hq_receive.receipts
  add constraint hq_receive_receipts_status_check
    check (status in ('draft', 'confirming', 'dry_run', 'confirmed', 'canceled'));

create unique index if not exists hq_receive_receipts_vendor_bill_uq
  on hq_receive.receipts (vendor_acctno, vendor_billno)
  where vendor_billno is not null and vendor_billno <> '' and status in ('confirmed', 'confirming');

-- Extend lines with v0.4 fields
alter table if exists hq_receive.lines
  add column if not exists free_qty numeric not null default 0,
  add column if not exists entry_total_inc_vat numeric,
  add column if not exists entry_total_ex_vat numeric,
  add column if not exists unit_cost_4dp numeric,
  add column if not exists line_discount_type text,
  add column if not exists line_discount_value numeric,
  add column if not exists line_base_2dp numeric,
  add column if not exists line_vat_2dp numeric,
  add column if not exists quarantine_qty numeric not null default 0,
  add column if not exists po_close_remaining boolean not null default false,
  add column if not exists is_free_separate boolean not null default false;

-- Spacing of qty constraints: qty is bill qty; free/received tracked separately.
alter table if exists hq_receive.lines
  drop constraint if exists hq_receive_lines_qty_check;

-- PO line ledger (ordered original qty preserved)
create table if not exists hq_receive.po_line_ledger (
  iclow_id bigint primary key,
  po_docno text,
  bcode text,
  vendor_acctno text,
  ordered_orig_qty numeric not null default 0,
  received_cum_qty numeric not null default 0,
  canceled_qty numeric not null default 0,
  closed_reason text,
  closed_by text,
  closed_at timestamptz,
  updated_at timestamptz not null default now()
);

-- Vendor preferences
create table if not exists hq_receive.vendor_prefs (
  vendor_acctno text primary key,
  default_vat_mode text not null default 'inclusive',
  default_credit_days int,
  updated_by text,
  updated_at timestamptz not null default now()
);

-- Sticker size preferences (small | large | none)
create table if not exists hq_receive.sticker_prefs (
  bcode text primary key,
  label_size text not null check (label_size in ('small', 'large', 'none')),
  updated_by text,
  updated_at timestamptz not null default now()
);

-- Tax invoice docs (DO -> TI)
create table if not exists hq_receive.tax_invoice_docs (
  tax_doc_id uuid primary key default gen_random_uuid(),
  vendor_acctno text not null default '',
  tax_inv_no text not null,
  tax_inv_date date,
  received_date date,
  tax_month text,
  doc_base numeric not null default 0,
  doc_vat numeric not null default 0,
  doc_net numeric not null default 0,
  proof_paths jsonb not null default '[]'::jsonb,
  status text not null default 'matched' check (status in ('matched', 'variance_review', 'adjusted', 'canceled')),
  created_by text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create unique index if not exists hq_receive_tax_docs_vendor_no_uq
  on hq_receive.tax_invoice_docs (vendor_acctno, tax_inv_no)
  where status <> 'canceled';

create table if not exists hq_receive.tax_invoice_allocations (
  alloc_id uuid primary key default gen_random_uuid(),
  tax_doc_id uuid not null references hq_receive.tax_invoice_docs (tax_doc_id) on delete cascade,
  receipt_id uuid not null references hq_receive.receipts (receipt_id) on delete cascade,
  allocated_base numeric not null default 0,
  allocated_vat numeric not null default 0,
  allocated_net numeric not null default 0,
  created_by text,
  created_at timestamptz not null default now()
);
create index if not exists hq_receive_tax_alloc_tax_idx on hq_receive.tax_invoice_allocations (tax_doc_id);
create index if not exists hq_receive_tax_alloc_receipt_idx on hq_receive.tax_invoice_allocations (receipt_id);

-- Unified follow-up queue
create table if not exists hq_receive.follow_ups (
  id uuid primary key default gen_random_uuid(),
  kind text not null default 'other',
  receipt_id uuid references hq_receive.receipts (receipt_id) on delete set null,
  line_no int,
  credit_note_id uuid,
  status text not null default 'open' check (status in ('open', 'resolved', 'canceled')),
  payload jsonb not null default '{}'::jsonb,
  resolved_by text,
  resolved_at timestamptz,
  created_by text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists hq_receive_follow_ups_status_idx on hq_receive.follow_ups (status, kind);

-- Putaway logs (Service 3) — never touches QTYOH2
create table if not exists hq_receive.putaway_logs (
  log_id uuid primary key default gen_random_uuid(),
  receipt_id uuid not null references hq_receive.receipts (receipt_id) on delete cascade,
  line_no int not null,
  bcode text not null,
  qty_stored numeric not null check (qty_stored >= 0),
  location1 text,
  stored_by text,
  stored_at timestamptz not null default now(),
  note text,
  created_at timestamptz not null default now()
);
create index if not exists hq_receive_putaway_receipt_idx on hq_receive.putaway_logs (receipt_id);
create index if not exists hq_receive_putaway_rcpt_line_idx on hq_receive.putaway_logs (receipt_id, line_no);

-- Service 1: transport rounds (standalone — no FK to receipts/PO/KSS)
create table if not exists hq_receive.transport_rounds (
  round_id uuid primary key default gen_random_uuid(),
  branch text not null default 'HQ',
  box_count int,
  note text,
  received_by text,
  received_by_id text,
  received_at timestamptz not null default now(),
  status text not null default 'open' check (status in ('open', 'closed')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists hq_receive_transport_rounds_at_idx on hq_receive.transport_rounds (received_at desc);

create table if not exists hq_receive.transport_round_photos (
  photo_id uuid primary key default gen_random_uuid(),
  round_id uuid not null references hq_receive.transport_rounds (round_id) on delete cascade,
  storage_path text not null,
  mime text,
  sha256 text,
  size_bytes bigint,
  created_at timestamptz not null default now()
);
create index if not exists hq_receive_transport_photos_round_idx on hq_receive.transport_round_photos (round_id);

-- Grants & RLS (service_role only via kcw-hq-receive backend; no anon access)
grant usage on schema hq_receive to anon, authenticated, service_role;
grant all on all tables in schema hq_receive to anon, authenticated, service_role;
grant all on all sequences in schema hq_receive to anon, authenticated, service_role;

alter table hq_receive.po_line_ledger enable row level security;
alter table hq_receive.vendor_prefs enable row level security;
alter table hq_receive.sticker_prefs enable row level security;
alter table hq_receive.tax_invoice_docs enable row level security;
alter table hq_receive.tax_invoice_allocations enable row level security;
alter table hq_receive.follow_ups enable row level security;
alter table hq_receive.putaway_logs enable row level security;
alter table hq_receive.transport_rounds enable row level security;
alter table hq_receive.transport_round_photos enable row level security;

-- Private storage bucket for Service 1 / DO / TI / CN proofs (signed URLs only)
insert into storage.buckets (id, name, public)
values ('hq-receive-proofs', 'hq-receive-proofs', false)
on conflict (id) do nothing;

notify pgrst, 'reload schema';
