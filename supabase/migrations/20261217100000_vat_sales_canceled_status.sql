-- VAT V2 still lists cancelled PARTS9 sales bills, and now returns their
-- cancel flag so the register can show สถานะยกเลิก. Book amounts stay on
-- the row; post-adjustment totals continue to omit accounting_unused lines.

create or replace function public.fn_vat_register_json(
  p_from date,
  p_to date,
  p_branch text default null,
  p_side text default null,
  p_expense text default 'created'
)
returns jsonb
language sql
stable
security definer
set search_path to 'public', 'curated_kcw', 'raw_kcw', 'billgen', 'ops'
as $function$
  with books as materialized (
    select r.*
    from public.fn_vat_register(p_from, p_to, p_expense) r
    where (p_branch is null or r.branch = p_branch)
      and (p_side is null or r.side = p_side)
  ),
  purchase_notes as materialized (
    select distinct on (upper(btrim(p."BILLNO")))
      upper(btrim(p."BILLNO")) as bill_no,
      nullif(btrim(p."NOTENO"), '') as noteno,
      upper(btrim(coalesce(p."PAID", ''))) as paid,
      coalesce(nullif(btrim(p."CANCELED"), ''), 'N') as canceled
    from raw_kcw.raw_hq_pimas_purchase_bills p
    where p."BILLDATE" >= (p_from - 45)::text
      and p."BILLDATE" < (p_to + 1 + 45)::text
      and nullif(btrim(p."BILLNO"), '') is not null
    order by
      upper(btrim(p."BILLNO")),
      (curated_kcw.fn_vat_num(p."TAX") = 0),
      p._ingested_at desc nulls last
  ),
  sales_notes as materialized (
    select distinct on (upper(btrim(s."BILLNO")))
      upper(btrim(s."BILLNO")) as bill_no,
      nullif(btrim(s."NOTENO"), '') as noteno
    from curated_kcw.fact_sales_bills_all s
    where s."BILLDATE" >= p_from::text
      and s."BILLDATE" < (p_to + 1)::text
      and nullif(btrim(s."BILLNO"), '') is not null
      and nullif(btrim(s."NOTENO"), '') is not null
    order by upper(btrim(s."BILLNO"))
  ),
  sales_canceled as materialized (
    select distinct on (upper(btrim(s."BILLNO")))
      upper(btrim(s."BILLNO")) as bill_no,
      upper(btrim(coalesce(s."CANCELED", 'N'))) = 'Y' as canceled
    from curated_kcw.fact_sales_bills_all s
    where s."BILLDATE" >= (p_from - 45)::text
      and s."BILLDATE" < (p_to + 1 + 45)::text
      and nullif(btrim(s."BILLNO"), '') is not null
    order by upper(btrim(s."BILLNO"))
  ),
  reminder_keys as materialized (
    select lower(btrim(note_id)) as note_key, count(*)::int as note_count
    from public.payment_reminder
    where nullif(btrim(note_id), '') is not null
    group by 1
  ),
  paid_reminders as materialized (
    select
      lower(btrim(r.note_id)) as note_key,
      nullif(lower(btrim(py.party_name)), '') as party_key,
      r.payment_date,
      k.note_count
    from public.payment_reminder r
    join reminder_keys k on k.note_key = lower(btrim(r.note_id))
    left join public.party py on py.party_uuid = r.party_uuid
    where r.payment_date is not null
      and nullif(btrim(r.note_id), '') is not null
  ),
  paid_pvmas as materialized (
    select distinct on (upper(btrim(v."NOTENO")))
      lower(btrim(v."NOTENO")) as note_key,
      nullif(btrim(v."VOUCDATE"), '')::date as payment_date
    from raw_kcw.raw_hq_pvmas_notes_vouchers v
    where coalesce(nullif(btrim(v."CANCELED"), ''), 'N') <> 'Y'
      and upper(btrim(coalesce(v."PAID", ''))) = 'Y'
      and nullif(btrim(v."NOTENO"), '') is not null
      and nullif(btrim(v."VOUCDATE"), '') is not null
    order by upper(btrim(v."NOTENO")), v._ingested_at desc nulls last
  ),
  line_keys as materialized (
    select
      b.line_key,
      lower(b.bill_no) as note_key,
      nullif(lower(btrim(b.party_name)), '') as party_key
    from books b
    where nullif(btrim(b.bill_no), '') is not null

    union all

    select
      b.line_key,
      lower(pn.noteno),
      nullif(lower(btrim(b.party_name)), '')
    from books b
    join purchase_notes pn
      on b.side = 'purchase'
     and b.source = 'parts9'
     and pn.bill_no = b.bill_no
    where pn.noteno is not null

    union all

    select
      b.line_key,
      lower(sn.noteno),
      nullif(lower(btrim(b.party_name)), '')
    from books b
    join sales_notes sn
      on b.side = 'sales'
     and b.source = 'parts9'
     and sn.bill_no = b.bill_no
    where sn.noteno is not null

    union all

    select
      b.line_key,
      lower(b.remark),
      nullif(lower(btrim(b.party_name)), '')
    from books b
    where b.source = 'expense'
      and nullif(btrim(b.remark), '') is not null
  ),
  matched as materialized (
    select distinct on (u.line_key)
      u.line_key,
      u.payment_date
    from (
      select
        k.line_key,
        pr.payment_date
      from line_keys k
      join paid_reminders pr on pr.note_key = k.note_key
      where pr.note_count = 1
         or (
           k.party_key is not null
           and pr.party_key = k.party_key
         )

      union all

      select
        b.line_key,
        pv.payment_date
      from books b
      join purchase_notes pn
        on b.side = 'purchase'
       and b.source = 'parts9'
       and pn.bill_no = b.bill_no
      join paid_pvmas pv on pv.note_key = lower(pn.noteno)
      where pn.noteno is not null
        and pn.paid = 'Y'
        and pn.canceled <> 'Y'
    ) u
    order by u.line_key, u.payment_date desc nulls last
  ),
  files as materialized (
    select
      line_key,
      min(uploaded_at) as first_uploaded_at,
      max(uploaded_at) as last_uploaded_at,
      min(uploaded_at) filter (where kind = 'invoice') as first_invoice_uploaded_at,
      min(uploaded_at) filter (where kind = 'receipt') as first_receipt_uploaded_at,
      max(uploaded_at) filter (where kind = 'receipt') as last_receipt_uploaded_at,
      count(*) filter (where kind = 'invoice')::int as invoice_count,
      count(*) filter (where kind = 'receipt')::int as receipt_count
    from ops.vat_line_files
    group by line_key
  )
  select coalesce(
    jsonb_agg(
      (
        to_jsonb(b) || jsonb_build_object(
          'paid_status', case
            when e.paid_status = 'paid' or rem.payment_date is not null then 'paid'
            else 'unpaid'
          end,
          'paid_on', case
            when e.paid_status = 'paid' and e.paid_on is not null then e.paid_on
            when rem.payment_date is not null then rem.payment_date::date
            else e.paid_on
          end,
          'paid_from_reminder', rem.payment_date is not null,
          'note', e.note,
          'accounting_unused', coalesce(e.accounting_unused, false),
          'canceled', coalesce(sc.canceled, false),
          'doc_month', e.doc_month,
          'watch_invoice', coalesce(e.watch_invoice, false),
          'watch_receipt', coalesce(e.watch_receipt, false),
          'first_uploaded_at', f.first_uploaded_at,
          'last_uploaded_at', f.last_uploaded_at,
          'first_invoice_uploaded_at', f.first_invoice_uploaded_at,
          'first_receipt_uploaded_at', f.first_receipt_uploaded_at,
          'last_receipt_uploaded_at', f.last_receipt_uploaded_at,
          'receipt_date', coalesce(
            e.receipt_date,
            case
              when f.first_receipt_uploaded_at is not null
                then (f.first_receipt_uploaded_at at time zone 'Asia/Bangkok')::date
              else null
            end
          ),
          'before_vat', coalesce(e.override_before_vat, b.before_vat),
          'vat', coalesce(e.override_vat, b.vat),
          'after_vat', coalesce(e.override_after_vat, b.after_vat),
          'book_before_vat', b.before_vat,
          'book_vat', b.vat,
          'book_after_vat', b.after_vat,
          'amount_overridden', e.override_after_vat is not null,
          'accounting_month', ops.vat_register_accounting_month(
            e.doc_month,
            f.first_invoice_uploaded_at,
            b.sheet,
            b.bill_date,
            false
          ),
          'invoice_count', coalesce(f.invoice_count, 0),
          'receipt_count', coalesce(f.receipt_count, 0)
        )
      )
      order by b.bill_date, b.bill_no
    ),
    '[]'::jsonb
  )
  from books b
  left join ops.vat_line_evidence e on e.line_key = b.line_key
  left join files f on f.line_key = b.line_key
  left join matched rem on rem.line_key = b.line_key
  left join sales_canceled sc
    on b.side = 'sales'
   and b.source = 'parts9'
   and sc.bill_no = b.bill_no;
$function$;

create or replace function public.fn_vat_register_accounting_json(
  p_month date,
  p_branch text default null,
  p_side text default null
)
returns jsonb
language sql
stable
security definer
set search_path to 'public', 'curated_kcw', 'raw_kcw', 'billgen', 'ops', 'to_bill'
set statement_timeout to '60s'
as $function$
  with p as (
    select
      p_month as month_start,
      (p_month + interval '1 month - 1 day')::date as month_end
  ),
  files as (
    select
      line_key,
      min(uploaded_at) as first_uploaded_at,
      max(uploaded_at) as last_uploaded_at,
      min(uploaded_at) filter (where kind = 'invoice') as first_invoice_uploaded_at,
      min(uploaded_at) filter (where kind = 'receipt') as first_receipt_uploaded_at,
      max(uploaded_at) filter (where kind = 'receipt') as last_receipt_uploaded_at,
      count(*) filter (where kind = 'invoice')::int as invoice_count,
      count(*) filter (where kind = 'receipt')::int as receipt_count
    from ops.vat_line_files
    group by line_key
  ),
  issued_to as (
    select distinct upper(btrim(tad_billno)) as tad_billno
    from to_bill.invoices
    where status = 'issued'
      and upper(btrim(docno)) ~ '^TO[0-9]{4}-[0-9]{3,}$'
  ),
  -- Lines that belong to this accounting month but were billed in another month.
  out_keys as (
    select e.line_key, e.bill_date
    from ops.vat_line_evidence e
    left join files f on f.line_key = e.line_key
    left join issued_to ito
      on ito.tad_billno = upper(btrim(e.bill_no))
     and upper(btrim(e.doc_type)) = 'TAD'
    cross join p
    where p.month_start is not null
      and e.bill_date is not null
      and (e.bill_date < p.month_start or e.bill_date > p.month_end)
      and ops.vat_register_accounting_month(
        e.doc_month,
        f.first_invoice_uploaded_at,
        e.doc_type,
        e.bill_date,
        ito.tad_billno is not null
      ) = p.month_start
  ),
  bounds as (
    select
      case
        when p.month_start is null then date '1900-01-01'
        else least(
          p.month_start,
          coalesce((select min(bill_date) from out_keys), p.month_start)
        )
      end as d_from,
      case
        when p.month_start is null then current_date
        else greatest(
          p.month_end,
          coalesce((select max(bill_date) from out_keys), p.month_end)
        )
      end as d_to
    from p
  ),
  books as (
    select r.*
    from bounds b
    cross join lateral public.fn_vat_register(b.d_from, b.d_to, 'created') r
  ),
  sales_canceled as (
    select distinct on (upper(btrim(s."BILLNO")))
      upper(btrim(s."BILLNO")) as bill_no,
      upper(btrim(coalesce(s."CANCELED", 'N'))) = 'Y' as canceled
    from curated_kcw.fact_sales_bills_all s
    cross join bounds b
    where s."BILLDATE" >= (b.d_from - 45)::text
      and s."BILLDATE" < (b.d_to + 1 + 45)::text
      and nullif(btrim(s."BILLNO"), '') is not null
    order by upper(btrim(s."BILLNO"))
  ),
  rows as (
    select
      b.line_key,
      b.report_month,
      b.branch,
      b.side,
      b.sheet,
      b.source,
      b.source_ref,
      b.bill_date,
      date_trunc('month', b.bill_date)::date as bill_month,
      b.bill_no,
      b.display_bill_no,
      b.party_name,
      b.tax_id,
      coalesce(e.override_before_vat, b.before_vat) as before_vat,
      coalesce(e.override_vat, b.vat) as vat,
      coalesce(e.override_after_vat, b.after_vat) as after_vat,
      b.before_vat as book_before_vat,
      b.vat as book_vat,
      b.after_vat as book_after_vat,
      (e.override_after_vat is not null) as amount_overridden,
      b.detail,
      b.remark,
      e.paid_status,
      e.paid_on,
      e.accounting_unused,
      coalesce(sc.canceled, false) as canceled,
      e.doc_month,
      ops.vat_register_accounting_month(
        e.doc_month,
        f.first_invoice_uploaded_at,
        b.sheet,
        b.bill_date,
        ito.tad_billno is not null
      ) as accounting_month,
      f.first_uploaded_at,
      f.last_uploaded_at,
      f.first_invoice_uploaded_at,
      f.first_receipt_uploaded_at,
      f.last_receipt_uploaded_at,
      coalesce(
        e.receipt_date,
        case
          when f.first_receipt_uploaded_at is not null
            then (f.first_receipt_uploaded_at at time zone 'Asia/Bangkok')::date
          else null
        end
      ) as receipt_date,
      coalesce(f.invoice_count, 0) as invoice_count,
      coalesce(f.receipt_count, 0) as receipt_count
    from books b
    left join ops.vat_line_evidence e on e.line_key = b.line_key
    left join files f on f.line_key = b.line_key
    left join issued_to ito
      on ito.tad_billno = upper(btrim(b.bill_no))
     and upper(btrim(b.sheet)) = 'TAD'
    left join sales_canceled sc
      on b.side = 'sales'
     and b.source = 'parts9'
     and sc.bill_no = b.bill_no
    cross join p
    where (p.month_start is null or ops.vat_register_accounting_month(
        e.doc_month,
        f.first_invoice_uploaded_at,
        b.sheet,
        b.bill_date,
        ito.tad_billno is not null
      ) = p.month_start)
      and (p_branch is null or b.branch = p_branch)
      and (p_side is null or b.side = p_side)
  )
  select coalesce(
    jsonb_agg(to_jsonb(r) order by r.bill_date, r.bill_no),
    '[]'::jsonb
  )
  from rows r;
$function$;

comment on function public.fn_vat_register_json(date, date, text, text, text) is
  'VAT register V2 rows. Cancelled PARTS9 sales bills stay listed with canceled=true.';

comment on function public.fn_vat_register_accounting_json(date, text, text) is
  'VAT accounting-month rows. Cancelled PARTS9 sales bills stay listed with canceled=true.';
