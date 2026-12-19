-- Counter sale overlays: drafts, special_order soft SKUs/orders, backorder holds.

CREATE SCHEMA IF NOT EXISTS counter_sale;
CREATE SCHEMA IF NOT EXISTS special_order;
CREATE SCHEMA IF NOT EXISTS backorder;

CREATE TABLE IF NOT EXISTS counter_sale.drafts (
  id uuid PRIMARY KEY,
  branch text NOT NULL DEFAULT 'HQ',
  sale_kind text NOT NULL DEFAULT 'cash',
  status text NOT NULL DEFAULT 'open',
  idempotency_key text,
  posted_billno text,
  unlocked_lines jsonb NOT NULL DEFAULT '[]'::jsonb,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS drafts_branch_status_idx
  ON counter_sale.drafts (branch, status, updated_at DESC);

CREATE TABLE IF NOT EXISTS special_order.products (
  id uuid PRIMARY KEY,
  sku text NOT NULL UNIQUE,
  descr text NOT NULL DEFAULT '',
  supplier_hint text,
  last_quote numeric,
  photos jsonb NOT NULL DEFAULT '[]'::jsonb,
  status text NOT NULL DEFAULT 'active',
  promoted_bcode text,
  promoted_at timestamptz,
  promoted_by text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS special_products_status_idx
  ON special_order.products (status, updated_at DESC);

CREATE TABLE IF NOT EXISTS special_order.orders (
  id uuid PRIMARY KEY,
  branch text NOT NULL DEFAULT 'HQ',
  product_id uuid REFERENCES special_order.products(id),
  acctno text,
  customer_name text,
  qty numeric NOT NULL DEFAULT 1,
  price numeric,
  vat_intent text NOT NULL DEFAULT 'non_vat',
  sale_kind text NOT NULL DEFAULT 'cash',
  supplier text,
  po_ref text,
  eta date,
  deposit numeric NOT NULL DEFAULT 0,
  notes text,
  owner_line_user_id text,
  status text NOT NULL DEFAULT 'pending',
  posted_billno text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS special_orders_branch_status_idx
  ON special_order.orders (branch, status, updated_at DESC);

CREATE TABLE IF NOT EXISTS backorder.holds (
  id uuid PRIMARY KEY,
  branch text NOT NULL DEFAULT 'HQ',
  bcode text NOT NULL,
  descr text,
  qty numeric NOT NULL DEFAULT 1,
  price numeric,
  acctno text,
  customer_name text,
  fulfill text NOT NULL DEFAULT 'pickup',
  notes text,
  owner_line_user_id text,
  source text NOT NULL DEFAULT 'manual',
  po_ref text,
  iclow_id text,
  eta date,
  deposit numeric NOT NULL DEFAULT 0,
  status text NOT NULL DEFAULT 'waiting',
  restock_notified_at timestamptz,
  purchasing_notified_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS backorder_holds_branch_status_idx
  ON backorder.holds (branch, status, updated_at DESC);
CREATE INDEX IF NOT EXISTS backorder_holds_bcode_idx
  ON backorder.holds (bcode, status);
