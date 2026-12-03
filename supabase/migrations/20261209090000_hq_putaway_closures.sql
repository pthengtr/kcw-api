-- Close barcode-print / putaway backlog without inventing history.
-- A closure only hides a receipt from the print/putaway backlog; it never writes
-- putaway_logs / barcode_print_jobs and never touches receipts, stock, AP or PO.

create table if not exists hq_receive.putaway_closures (
  receipt_id uuid primary key references hq_receive.receipts (receipt_id) on delete cascade,
  reason text not null,
  closed_by text,
  closed_at timestamptz not null default now()
);

grant all on hq_receive.putaway_closures to anon, authenticated, service_role;
alter table hq_receive.putaway_closures enable row level security;

-- Trial-run bills BN691200211..BN691200215: already stored outside the system.
insert into hq_receive.putaway_closures (receipt_id, reason, closed_by)
select r.receipt_id, 'จัดเก็บเรียบร้อยก่อนเริ่มใช้งานระบบใหม่', 'support'
from hq_receive.receipts r
where r.status = 'confirmed'
  and r.pimas_billno in ('BN691200211', 'BN691200212', 'BN691200213', 'BN691200214', 'BN691200215')
on conflict (receipt_id) do nothing;

notify pgrst, 'reload schema';
