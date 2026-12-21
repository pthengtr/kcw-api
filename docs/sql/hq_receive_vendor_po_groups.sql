-- HQ receive: vendor groups that share a PO / ICLOW ค้างรับ pool.
-- Bill still posts to the selected bill vendor (PIMAS.ACCTNO); only open-PO
-- lookup expands to sibling members. Explicit mapping — no name/prefix guess.

create table if not exists hq_receive.vendor_po_groups (
  vendor_acctno text primary key,
  group_key text not null,
  created_at timestamptz not null default now(),
  constraint hq_receive_vendor_po_groups_acct_chk check (btrim(vendor_acctno) <> ''),
  constraint hq_receive_vendor_po_groups_key_chk check (btrim(group_key) <> '')
);

create index if not exists hq_receive_vendor_po_groups_group_key_idx
  on hq_receive.vendor_po_groups (group_key);

alter table hq_receive.vendor_po_groups enable row level security;

grant all on table hq_receive.vendor_po_groups to anon, authenticated, service_role;

-- Known shared-PO pairs (same supplier, separate AP codes)
insert into hq_receive.vendor_po_groups (vendor_acctno, group_key)
values
  ('7SCL', '7SCL'),
  ('7SCL5', '7SCL'),
  ('7TYI', '7TYI'),
  ('7TYI2', '7TYI'),
  ('KCY', 'KCY'),
  ('7KCY', 'KCY')
on conflict (vendor_acctno) do update
  set group_key = excluded.group_key;

notify pgrst, 'reload schema';
