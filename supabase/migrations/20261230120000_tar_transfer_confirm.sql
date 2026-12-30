-- Track daily TAR transfer confirmation for HQ and SYP.
-- Amounts are snapshots of the existing TAR net; calculation is unchanged.

create table if not exists ops.tar_transfer_confirm (
  bill_date date not null,
  branch text not null,
  amount numeric(14, 2) not null,
  confirmed_at timestamptz null,
  confirmed_by_line_user_id text null,
  confirmed_by_name text null,
  created_at timestamptz not null default now(),
  primary key (bill_date, branch),
  constraint ops_tar_transfer_confirm_branch_check
    check (branch in ('hq', 'syp'))
);

create index if not exists ops_tar_transfer_confirm_pending_idx
  on ops.tar_transfer_confirm (bill_date, branch)
  where confirmed_at is null;

create table if not exists ops.tar_transfer_notice (
  send_day date not null,
  kind text not null,
  sent_at timestamptz not null default now(),
  primary key (send_day, kind),
  constraint ops_tar_transfer_notice_kind_check
    check (kind in ('remind', 'followup'))
);

grant select on ops.tar_transfer_confirm to authenticated;
grant all on ops.tar_transfer_confirm to service_role;
grant select on ops.tar_transfer_notice to authenticated;
grant all on ops.tar_transfer_notice to service_role;
