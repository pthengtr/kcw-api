-- PARTS9 Explorer: extra part numbers (เบอร์เพิ่มเติม) per product BCODE.
-- ICMAS only has PCODE (เบอร์แท้) and MCODE (เบอร์โรงงาน); extras live here so the
-- legacy POS schema stays untouched. part_norm = upper-case, dash/space-stripped.

create schema if not exists catalog;

create table if not exists catalog.product_extra_numbers (
  id bigint generated always as identity primary key,
  bcode text not null,
  part_no text not null,
  part_norm text not null,
  sort_rank int not null default 0,
  created_by text null,
  created_at timestamptz not null default now(),
  constraint product_extra_numbers_bcode_part_key unique (bcode, part_norm)
);

create index if not exists product_extra_numbers_bcode_idx
  on catalog.product_extra_numbers (bcode);

create index if not exists product_extra_numbers_part_norm_idx
  on catalog.product_extra_numbers (part_norm text_pattern_ops);

grant usage on schema catalog to anon, authenticated, service_role;

grant all on all tables in schema catalog to anon, authenticated, service_role;
grant all on all sequences in schema catalog to anon, authenticated, service_role;
