-- HQ receive: multi-step line discounts (e.g. "1+0.50" or "10+5+2").
-- line_discount_value keeps the effective numeric (combined %); this column
-- keeps the discount exactly as keyed so it can be checked against the vendor bill.

alter table if exists hq_receive.lines
  add column if not exists line_discount_text text;

notify pgrst, 'reload schema';
