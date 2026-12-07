-- HQ putaway: undo a stored line (soft) so a confirmed bill can be amended.
-- Undone rows stay for audit; every reader skips rows with undone_at set.
-- Undo never touches stock, AP, PO or ICMAS.LOCATION1.

alter table if exists hq_receive.putaway_logs
  add column if not exists undone_at timestamptz,
  add column if not exists undone_by text,
  add column if not exists undo_reason text;

notify pgrst, 'reload schema';
