-- Mirror of supabase/migrations/20261223160000_hq_receive_claim_credit.sql
-- Settle an open warranty claim with a credit note (vendor issued ใบลดหนี้
-- instead of replacement). qty_credited is the claimed qty closed by KCCN
-- without a second stock cut. Replacement receive still uses qty_received.

alter table hq_receive.claim_lines
  add column if not exists qty_credited numeric not null default 0;

alter table hq_receive.claim_lines
  drop constraint if exists hq_receive_claim_lines_qty_check;

alter table hq_receive.claim_lines
  add constraint hq_receive_claim_lines_qty_check
    check (
      qty_claimed > 0
      and qty_received >= 0
      and qty_credited >= 0
      and qty_received + qty_credited <= qty_claimed
    );

notify pgrst, 'reload schema';
