-- Run once in Supabase: SQL Editor -> New query -> paste -> Run.
create table if not exists dc_documents (
  id text primary key,
  ticker text not null,
  sha256 text not null,
  data jsonb not null,
  unique (ticker, sha256)
);
create table if not exists dc_statements (
  id text primary key,
  ticker text not null,
  stmt_type text not null,
  period_end text not null,
  period_type text not null,
  consolidation text not null,
  version int not null,
  status text not null,
  data jsonb not null,
  unique (ticker, stmt_type, period_end, period_type, consolidation, version)
);
create table if not exists dc_kv (
  key text primary key,
  data jsonb not null
);
create index if not exists dc_statements_ticker on dc_statements (ticker);

-- Lock the tables: no public policies, so only the service_role key can read/write.
alter table dc_documents  enable row level security;
alter table dc_statements enable row level security;
alter table dc_kv         enable row level security;

-- Private bucket for the downloaded filings.
insert into storage.buckets (id, name, public) values ('datacenter-docs', 'datacenter-docs', false)
on conflict (id) do nothing;
