-- Service 1 (HQ transport): receive quantities per unit.
-- quantities = [{"unit": "กล่อง", "qty": 3}, {"unit": "ถัง", "qty": 100}]
-- Legacy box_count is kept untouched (rounds, photos, events and round_id unchanged);
-- legacy rows are backfilled as a single "กล่อง" entry (the API also derives it on read).

alter table hq_receive.transport_rounds
  add column if not exists quantities jsonb;

update hq_receive.transport_rounds
set quantities = jsonb_build_array(jsonb_build_object('unit', 'กล่อง', 'qty', box_count))
where quantities is null and box_count is not null;

notify pgrst, 'reload schema';
