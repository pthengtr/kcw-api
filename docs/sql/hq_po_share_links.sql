-- PO share PDF links (HQ PO + SYP PO). Phase 1 stores immutable PDF
-- snapshots keyed by an opaque token hash; the server never re-renders.
-- Links are public-hosted on Railway (10-min in-memory stash replaced by
-- this table). local boxes generate, Railway streams.

create schema if not exists hq_po;

create table if not exists hq_po.share_links (
  link_id uuid primary key default gen_random_uuid(),
  token_hash text not null unique,
  doc_kind text not null default 'hq_po'
    constraint hq_po_share_links_doc_kind_check check (doc_kind in ('hq_po', 'syp_po')),
  site text not null default 'HQ',
  filename text not null,
  pdf_bytes bytea not null,
  content_type text not null default 'application/pdf',
  variant text not null default 'simple',
  docno text not null default '',
  expires_at timestamptz not null,
  revoked_at timestamptz null,
  created_by text null,
  created_at timestamptz not null default now()
);

create index if not exists hq_po_share_links_expires_idx
  on hq_po.share_links (expires_at);
create index if not exists hq_po_share_links_doc_idx
  on hq_po.share_links (doc_kind, docno, created_at desc);

grant all on hq_po.share_links to anon, authenticated, service_role;

alter table hq_po.share_links enable row level security;
-- Access is via service_role (Supabase client in staff/host apps); no anon policy.

notify pgrst, 'reload schema';
