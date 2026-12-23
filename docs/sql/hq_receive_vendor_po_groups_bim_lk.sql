-- Add 7BIM to the existing 7LK PO / ICLOW lookup pool (same salesperson).
-- Keep LK in the 7LK group. Bill still posts to the selected vendor_acctno;
-- AP balances stay on the billed creditor. Explicit mapping — no name inference.
-- Mirror of supabase/migrations/20261223130000_hq_receive_vendor_po_groups_bim_lk.sql

insert into hq_receive.vendor_po_groups (vendor_acctno, group_key)
values
  ('7LK', '7LK'),
  ('LK', '7LK'),
  ('7BIM', '7LK')
on conflict (vendor_acctno) do update
  set group_key = excluded.group_key;

notify pgrst, 'reload schema';
