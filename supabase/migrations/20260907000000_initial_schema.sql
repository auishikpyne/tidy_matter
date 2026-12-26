create table profiles (
  id uuid references auth.users on delete cascade not null primary key,
  email text unique not null,
  created_at timestamp with time zone default timezone('utc'::text, now()) not null
);

create table cases (
  id uuid default uuid_generate_v4() primary key,
  user_id uuid references profiles(id) on delete cascade not null,
  form_type text not null, -- e.g., 'I-130'
  status text not null default 'draft', -- 'draft', 'ready_for_review', 'filed'
  created_at timestamp with time zone default timezone('utc'::text, now()) not null,
  updated_at timestamp with time zone default timezone('utc'::text, now()) not null
);

create table form_i130_data (
  id uuid default uuid_generate_v4() primary key,
  case_id uuid references cases(id) on delete cascade not null unique,
  data jsonb not null default '{}'::jsonb, -- This stores our JSON state machine
  created_at timestamp with time zone default timezone('utc'::text, now()) not null,
  updated_at timestamp with time zone default timezone('utc'::text, now()) not null
);

-- Row Level Security (RLS)
alter table profiles enable row level security;
alter table cases enable row level security;
alter table form_i130_data enable row level security;

-- Policies
create policy "Users can view own profile." on profiles
  for select using (auth.uid() = id);

create policy "Users can update own profile." on profiles
  for update using (auth.uid() = id);

create policy "Users can view own cases." on cases
  for select using (auth.uid() = user_id);

create policy "Users can insert own cases." on cases
  for insert with check (auth.uid() = user_id);

create policy "Users can update own cases." on cases
  for update using (auth.uid() = user_id);

create policy "Users can view own form data." on form_i130_data
  for select using (
    exists (
      select 1 from cases
      where cases.id = form_i130_data.case_id
      and cases.user_id = auth.uid()
    )
  );

create policy "Users can insert own form data." on form_i130_data
  for insert with check (
    exists (
      select 1 from cases
      where cases.id = form_i130_data.case_id
      and cases.user_id = auth.uid()
    )
  );

create policy "Users can update own form data." on form_i130_data
  for update using (
    exists (
      select 1 from cases
      where cases.id = form_i130_data.case_id
      and cases.user_id = auth.uid()
    )
  );
