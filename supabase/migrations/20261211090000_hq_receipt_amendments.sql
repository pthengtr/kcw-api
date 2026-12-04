-- Edit history for confirmed HQ goods receipts (รับสินค้าเข้า → ประวัติ → แก้ไขบิล).
-- One row per amendment: who, when, why, what changed, before/after snapshot and the
-- PARTS9 effect (stock deltas, cost changes). Append-only; never touches receipts itself.

create table if not exists hq_receive.receipt_amendments (
  amendment_id uuid primary key default gen_random_uuid(),
  receipt_id uuid not null references hq_receive.receipts (receipt_id) on delete cascade,
  pimas_billno text,
  amended_by text not null,
  amended_at timestamptz not null default now(),
  reason text,
  changes jsonb not null default '[]'::jsonb,
  before jsonb not null default '{}'::jsonb,
  after jsonb not null default '{}'::jsonb,
  parts9 jsonb not null default '{}'::jsonb,
  sticker_increase boolean not null default false
);

create index if not exists hq_receive_receipt_amendments_receipt_idx
  on hq_receive.receipt_amendments (receipt_id, amended_at desc);

grant all on hq_receive.receipt_amendments to anon, authenticated, service_role;
alter table hq_receive.receipt_amendments enable row level security;

notify pgrst, 'reload schema';
