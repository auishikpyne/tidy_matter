-- A lawyer or paralegal may replace an answer that a colleague confirmed: the old answer is marked superseded and
-- keeps who confirmed it and when. Before this, only the person who confirmed an answer could replace it.
drop policy facts_staff_review on verdikt.facts;
create policy facts_staff_review on verdikt.facts for update to authenticated
  using (firm_id in (select verdikt.my_firm_ids()))
  with check (firm_id in (select verdikt.my_firm_ids())
              and (verified_by is null or verified_by = auth.uid() or status = 'superseded'));

-- Marking an answer superseded must not rewrite who confirmed it.
create or replace function verdikt.facts_superseded_keeps_reviewer() returns trigger language plpgsql as $$
begin
  if new.status = 'superseded'
     and (new.verified_by, new.verified_at) is distinct from (old.verified_by, old.verified_at) then
    raise exception 'A replaced answer keeps the name and time of the person who confirmed it.';
  end if;
  return new;
end $$;
create trigger superseded_keeps_reviewer before update on verdikt.facts
  for each row execute function verdikt.facts_superseded_keeps_reviewer();
