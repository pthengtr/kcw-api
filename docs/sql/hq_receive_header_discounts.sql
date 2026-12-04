-- HQ receive: cascading end-of-bill discounts (e.g. 7HHT: 15% then 2.73%).
-- header_discount_type/value keep step 1; this column holds the full chain
-- [{"type":"pct"|"baht","value":n}, ...] when a bill has more than one step.

alter table if exists hq_receive.receipts
  add column if not exists header_discounts jsonb;

notify pgrst, 'reload schema';
