-- Mirror of supabase/migrations/20261212130000_hq_receive_status_editing.sql
-- Soft-unlock confirmed → editing. The unlock columns migration
-- (hq_receive_unlock_editing) omitted this CHECK update, so live unlock
-- failed with 23514 hq_receive_receipts_status_check.

alter table hq_receive.receipts
  drop constraint if exists hq_receive_receipts_status_check;

alter table hq_receive.receipts
  add constraint hq_receive_receipts_status_check
  check (status in ('draft', 'confirming', 'dry_run', 'confirmed', 'editing', 'canceled'));

notify pgrst, 'reload schema';
