-- Mirror of supabase/migrations/20261219120000_hq_receive_tax_line_allocations.sql
alter table hq_receive.tax_invoice_allocations
  add column if not exists line_allocations jsonb not null default '[]'::jsonb;

notify pgrst, 'reload schema';
