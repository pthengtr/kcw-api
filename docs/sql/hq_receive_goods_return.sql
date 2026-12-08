-- Post-confirm goods return: multiple KCCN/7KCCN per source BN.
-- shortfall = CN created at confirm (qty shortfall); return = คืนสินค้าหลังยืนยันรับเข้า.

alter table hq_receive.credit_notes
  add column if not exists kind text not null default 'shortfall',
  add column if not exists reason text null;

alter table hq_receive.credit_notes
  drop constraint if exists hq_receive_credit_notes_kind_check;

alter table hq_receive.credit_notes
  add constraint hq_receive_credit_notes_kind_check
    check (kind in ('shortfall', 'return'));

-- Allow many return CNs per source BN; keep at most one active shortfall CN.
drop index if exists hq_receive_credit_notes_active_source_uidx;

create unique index if not exists hq_receive_credit_notes_active_shortfall_uidx
  on hq_receive.credit_notes (source_pimas_billno)
  where status <> 'canceled' and kind = 'shortfall';

create index if not exists hq_receive_credit_notes_kind_idx
  on hq_receive.credit_notes (kind);

notify pgrst, 'reload schema';
