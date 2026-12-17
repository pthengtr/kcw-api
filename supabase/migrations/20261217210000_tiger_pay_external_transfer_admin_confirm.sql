-- Admin confirm for โอนนอกระบบ when the slip is missing / unreadable / mismatched.
-- Keeps the original slip evidence and AI result; confirmation only clears the
-- review queue. Does not create a second payment row or change bill_amount.

alter table tiger_pay.external_transfer
    add column if not exists admin_confirmed_at timestamptz null,
    add column if not exists admin_confirmed_by text null,
    add column if not exists admin_confirmed_by_name text null,
    add column if not exists admin_confirm_note text null;

comment on column tiger_pay.external_transfer.admin_confirmed_at is
  'When an admin confirmed the bank transfer after checking the account';
comment on column tiger_pay.external_transfer.admin_confirm_note is
  'Required admin note for confirming a flagged external transfer';
