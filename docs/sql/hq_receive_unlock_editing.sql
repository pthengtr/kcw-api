-- Soft-unlock confirmed HQ goods receipts for key-in edit (admin/exec only).
-- Mirror of supabase/migrations/20261211120000_hq_receive_unlock_editing.sql

alter table hq_receive.receipts
  add column if not exists unlocked_at timestamptz,
  add column if not exists unlocked_by text,
  add column if not exists unlock_reason text;

comment on column hq_receive.receipts.unlocked_at is
  'When admin/exec soft-unlocked a confirmed bill into status editing';
comment on column hq_receive.receipts.unlocked_by is
  'Actor who unlocked (display name / LINE id)';
comment on column hq_receive.receipts.unlock_reason is
  'Reason given at unlock; preferred default for amend reason on save';

notify pgrst, 'reload schema';
