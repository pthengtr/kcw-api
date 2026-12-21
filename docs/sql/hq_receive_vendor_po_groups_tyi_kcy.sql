-- Seed sibling AP codes that share open PO / ICLOW (lookup pool only).
-- Bill still posts to the selected vendor_acctno; amend may move ACCTNO later.
-- Explicit mapping — no name/prefix inference.
-- Mirror of supabase/migrations/20261221120000_hq_receive_vendor_po_groups_tyi_kcy.sql

insert into hq_receive.vendor_po_groups (vendor_acctno, group_key)
values
  ('7TYI', '7TYI'),
  ('7TYI2', '7TYI'),
  ('KCY', 'KCY'),
  ('7KCY', 'KCY')
on conflict (vendor_acctno) do update
  set group_key = excluded.group_key;

notify pgrst, 'reload schema';
