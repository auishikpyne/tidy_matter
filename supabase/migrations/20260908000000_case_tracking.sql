-- Create the table for tracked USCIS cases
create table uscis_tracked_cases (
  id uuid default uuid_generate_v4() primary key,
  user_id uuid references profiles(id) on delete cascade not null,
  receipt_number text not null,
  current_status text,
  status_details text,
  last_checked_at timestamp with time zone default timezone('utc'::text, now()) not null,
  created_at timestamp with time zone default timezone('utc'::text, now()) not null,
  UNIQUE(user_id, receipt_number)
);

-- Enable RLS
alter table uscis_tracked_cases enable row level security;

-- Create Policies
create policy "Users can view own tracked cases." on uscis_tracked_cases
  for select using (auth.uid() = user_id);

create policy "Users can insert own tracked cases." on uscis_tracked_cases
  for insert with check (auth.uid() = user_id);

create policy "Users can update own tracked cases." on uscis_tracked_cases
  for update using (auth.uid() = user_id);

create policy "Users can delete own tracked cases." on uscis_tracked_cases
  for delete using (auth.uid() = user_id);
