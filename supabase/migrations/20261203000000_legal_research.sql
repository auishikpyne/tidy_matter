-- Legal research library (docs/legal-research.md).
--
-- Two tables:
--   research_sources   one row per source: an official text (firm_id null) or a firm's own document
--   research_passages  the words, one row per paragraph, with its exact citation
--
-- Official rows are written only by the loader (verdikt.research.load, service role).
-- Staff read official law and their own firm's documents. Clients read nothing.

create extension if not exists vector with schema extensions;

create table verdikt.research_sources (
  id               text primary key,                    -- 'usc-title8', 'ecfr-8-204.2', 'firm-<uuid>'
  firm_id          uuid references verdikt.firms (id) on delete cascade,   -- null = official law
  title            text not null,
  publisher        text,                                -- official sources
  version          text not null,                       -- release point / eCFR date / uploaded file version
  download_url     text,
  download_sha256  text not null,                       -- of the downloaded or uploaded file
  copied_on        date not null,
  file_name        text,                                -- firm documents
  uploaded_by      uuid references auth.users (id),
  created_at       timestamptz not null default now(),
  check ((firm_id is null and publisher is not null and download_url is not null)
      or (firm_id is not null and file_name is not null))
);

create table verdikt.research_passages (
  id               bigint generated always as identity primary key,
  source_id        text not null references verdikt.research_sources (id) on delete cascade,
  firm_id          uuid references verdikt.firms (id) on delete cascade,   -- same as the source's
  position         int not null,                        -- reading order within the library
  citation         text not null,                       -- stored exactly; never built at search time
  ina              text,
  section          text not null,
  section_heading  text not null default '',
  heading          text not null default '',
  lead_in          text,
  text             text not null,                       -- shown: the whole official text, parts included
  own_text         text not null,                       -- searched: only this paragraph's own words
                                                        --   (its parts are searched as their own rows)
  footnotes        jsonb not null default '[]',
  read_url         text,
  page             int,                                 -- firm documents
  sha256           text not null,                       -- of text; checked again before it is shown
  words            tsvector generated always as (
                     setweight(to_tsvector('english', citation || ' ' || coalesce(ina, '')), 'A') ||
                     setweight(to_tsvector('english', section_heading || ' ' || heading), 'B') ||
                     setweight(to_tsvector('english', own_text), 'C')) stored,
  embedding        extensions.vector(384),             -- meaning, from a local model
  unique (source_id, position)
);

create index research_passages_words on verdikt.research_passages using gin (words);
create index research_passages_meaning on verdikt.research_passages
  using hnsw (embedding extensions.vector_cosine_ops);
create index research_passages_citation on verdikt.research_passages (citation);
create index research_passages_ina on verdikt.research_passages (ina);
create index research_passages_firm on verdikt.research_passages (firm_id);

-- A passage always belongs to the same firm (or none) as its source.
create function verdikt.research_passage_firm() returns trigger
language plpgsql set search_path = '' as $$
begin
  select firm_id into new.firm_id from verdikt.research_sources where id = new.source_id;
  return new;
end $$;
create trigger research_passage_firm before insert or update on verdikt.research_passages
  for each row execute function verdikt.research_passage_firm();

-- Access: staff only (my_firm_ids is staff membership). Official law to every staff
-- member; a firm's documents to that firm only. No insert/update/delete rule for users.
alter table verdikt.research_sources  enable row level security;
alter table verdikt.research_passages enable row level security;

create policy research_sources_staff_read on verdikt.research_sources for select to authenticated
  using ((firm_id is null and exists (select 1 from verdikt.my_firm_ids()))
         or firm_id in (select verdikt.my_firm_ids()));
create policy research_passages_staff_read on verdikt.research_passages for select to authenticated
  using ((firm_id is null and exists (select 1 from verdikt.my_firm_ids()))
         or firm_id in (select verdikt.my_firm_ids()));

grant select on verdikt.research_sources, verdikt.research_passages to authenticated;
grant all on verdikt.research_sources, verdikt.research_passages to service_role;

-- =============================================================================
-- Firm documents: a firm's own legal documents (memos, guides, practice notes).
-- Admins and attorneys add and remove them; all of the firm's staff read them.
-- Written as the signed-in user, so these rules apply and the audit log names them.
-- =============================================================================
alter table verdikt.research_sources
  add column storage_path text,                       -- the original file, in the private bucket
  add column mime_type    text,
  add column size_bytes   bigint;
create unique index research_sources_one_copy on verdikt.research_sources (firm_id, download_sha256)
  where firm_id is not null;                          -- the same file is added once

create policy research_sources_lawyer_add on verdikt.research_sources for insert to authenticated
  with check (firm_id is not null and uploaded_by = auth.uid()
              and verdikt.my_role(firm_id) in ('admin', 'attorney'));
create policy research_sources_lawyer_remove on verdikt.research_sources for delete to authenticated
  using (firm_id is not null and verdikt.my_role(firm_id) in ('admin', 'attorney'));
create policy research_passages_lawyer_add on verdikt.research_passages for insert to authenticated
  with check (firm_id is not null and verdikt.my_role(firm_id) in ('admin', 'attorney'));

grant insert, delete on verdikt.research_sources to authenticated;
grant insert on verdikt.research_passages to authenticated;

-- Who added or removed a firm document (official law is loaded by the service, not audited here).
create trigger research_sources_audit_add after insert on verdikt.research_sources
  for each row when (new.firm_id is not null) execute function verdikt.write_audit();
create trigger research_sources_audit_remove after delete on verdikt.research_sources
  for each row when (old.firm_id is not null) execute function verdikt.write_audit();

-- Firm documents' original files: their own private bucket (not the case documents bucket).
-- No browser access; the backend issues short-lived signed links. Path: <firm_id>/research/<source_id>/<file>
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'research-documents', 'research-documents', false, 26214400,
  array['application/pdf', 'text/plain',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document']
)
on conflict (id) do nothing;
