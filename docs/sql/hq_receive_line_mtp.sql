-- HQ receive: pack multiplier for the chosen line UI (ICMAS MTP2 when UI2).
-- Primary unit (UI1) stays mtp = 1. Stock / ทุนต่อหน่วยหลัก = qty × mtp.

alter table if exists hq_receive.lines
  add column if not exists mtp numeric null;

notify pgrst, 'reload schema';
