-- Audit trail when an AR receipt voucher is canceled so the billing note
-- can return to รอรับชำระ and be settled again without recreating the note.

create table if not exists receive_note.receipt_cancel (
  id uuid primary key default gen_random_uuid(),
  acctno text not null,
  noteno text not null,
  voucno text not null,
  reason text not null,
  canceled_by text null,
  canceled_at timestamptz not null default now(),
  snapshot jsonb not null default '{}'::jsonb
);

create index if not exists receive_note_receipt_cancel_note_idx
  on receive_note.receipt_cancel (acctno, noteno, canceled_at desc);

create index if not exists receive_note_receipt_cancel_voucno_idx
  on receive_note.receipt_cancel (voucno, canceled_at desc);

comment on table receive_note.receipt_cancel is
  'History of canceled AR receipt vouchers (KSS BRDET soft-canceled; note returned to pending)';
