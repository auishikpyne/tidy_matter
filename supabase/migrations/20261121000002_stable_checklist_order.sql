-- Items added together (the standard list) used to get the identical now()
-- timestamp, so their order was undefined and changed after edits.
-- clock_timestamp() advances within a transaction, keeping insertion order.
alter table verdikt.checklist_items alter column created_at set default clock_timestamp();
