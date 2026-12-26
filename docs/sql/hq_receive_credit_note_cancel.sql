-- Mirror of supabase/migrations/20261226100000_hq_receive_credit_note_cancel.sql
-- Cancel a mistaken HQ purchase credit note without deleting the overlay row.
-- reopen_po records whether a goods return re-opened ICLOW so cancel can restore PO.

alter table hq_receive.credit_notes
  add column if not exists cancel_reason text null,
  add column if not exists canceled_by text null,
  add column if not exists canceled_at timestamptz null,
  add column if not exists reopen_po boolean not null default false;

notify pgrst, 'reload schema';
