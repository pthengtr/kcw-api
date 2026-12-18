-- Audit trail for waiting-list actions (dismiss / cancel / edit L).
-- PARTS9 ICLOW/ICMAS have no actor columns; this records who did what in hq-po.

create schema if not exists hq_po;

create table if not exists hq_po.waiting_action_audit (
  audit_id uuid primary key default gen_random_uuid(),
  acted_at timestamptz not null default now(),
  action text not null,
  bcode text not null,
  iclow_id bigint null,
  line_user_id text null,
  display_name text null,
  source text not null default 'hq-po',
  before jsonb not null default '{}'::jsonb,
  after jsonb not null default '{}'::jsonb,
  constraint hq_po_waiting_action_audit_action_check
    check (action in ('dismiss_waiting', 'cancel_waiting', 'edit_qtymin'))
);

create index if not exists hq_po_waiting_action_audit_bcode_idx
  on hq_po.waiting_action_audit (bcode, acted_at desc);

create index if not exists hq_po_waiting_action_audit_acted_at_idx
  on hq_po.waiting_action_audit (acted_at desc);

grant all on hq_po.waiting_action_audit to anon, authenticated, service_role;

alter table hq_po.waiting_action_audit enable row level security;
-- Access is via service_role (Supabase client in staff/host apps); no anon policy.

notify pgrst, 'reload schema';
