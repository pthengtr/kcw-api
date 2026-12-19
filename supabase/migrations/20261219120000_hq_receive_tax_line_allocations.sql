-- Line-level DO → tax invoice qty allocations (partial invoice / multi-DO).
-- Used by hq-receive JOURMODE=0 match; see docs/hq-receive-gr-jm0.md.

alter table hq_receive.tax_invoice_allocations
  add column if not exists line_allocations jsonb not null default '[]'::jsonb;

notify pgrst, 'reload schema';
