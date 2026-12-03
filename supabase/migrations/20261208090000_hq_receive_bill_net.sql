-- HQ receive: keep the net printed on the vendor bill (ยอดสุทธิตามบิลบริษัท)
-- and any accepted เศษสตางค์ adjustment, so the posted PIMAS net always equals
-- what the operator keyed. PARTS9 remains the source of truth for Stock/AP/VAT/BI.

alter table if exists hq_receive.receipts
  add column if not exists bill_net numeric,
  add column if not exists net_adjust numeric not null default 0;

notify pgrst, 'reload schema';
