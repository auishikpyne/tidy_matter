-- Each document on the list remembers the law that asks for it (an exact
-- citation in the source library), so the lawyer and the record can see why it
-- is there. Empty for documents from the firm's own list or added by hand.
alter table verdikt.checklist_items add column source_citation text;
