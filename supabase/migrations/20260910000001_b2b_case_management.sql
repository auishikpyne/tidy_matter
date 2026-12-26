-- ==============================================================================
-- PHASE 2: B2B CORE CASE MANAGEMENT
-- Tasks, Deadlines, and Timeline Events
-- ==============================================================================

-- 1. Create Enums
CREATE TYPE public.b2b_task_priority AS ENUM ('low', 'medium', 'high', 'urgent');
CREATE TYPE public.b2b_task_status AS ENUM ('todo', 'in_progress', 'in_review', 'completed');
CREATE TYPE public.b2b_deadline_status AS ENUM ('pending', 'met', 'missed', 'waived');

-- 2. Tasks
CREATE TABLE public.b2b_tasks (
    id UUID DEFAULT uuid_generate_v4() PRIMARY KEY,
    organization_id UUID REFERENCES public.organizations(id) ON DELETE CASCADE NOT NULL,
    matter_id UUID REFERENCES public.b2b_matters(id) ON DELETE CASCADE NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    assigned_to UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    priority public.b2b_task_priority DEFAULT 'medium' NOT NULL,
    due_date DATE,
    status public.b2b_task_status DEFAULT 'todo' NOT NULL,
    created_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 3. Deadlines
CREATE TABLE public.b2b_deadlines (
    id UUID DEFAULT uuid_generate_v4() PRIMARY KEY,
    organization_id UUID REFERENCES public.organizations(id) ON DELETE CASCADE NOT NULL,
    matter_id UUID REFERENCES public.b2b_matters(id) ON DELETE CASCADE NOT NULL,
    title TEXT NOT NULL,
    deadline_date DATE NOT NULL,
    priority public.b2b_task_priority DEFAULT 'high' NOT NULL,
    status public.b2b_deadline_status DEFAULT 'pending' NOT NULL,
    source_document_id UUID REFERENCES public.b2b_documents(id) ON DELETE SET NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 4. Timeline Events
CREATE TABLE public.b2b_timeline_events (
    id UUID DEFAULT uuid_generate_v4() PRIMARY KEY,
    organization_id UUID REFERENCES public.organizations(id) ON DELETE CASCADE NOT NULL,
    matter_id UUID REFERENCES public.b2b_matters(id) ON DELETE CASCADE NOT NULL,
    event_date DATE NOT NULL,
    event_type TEXT NOT NULL,
    description TEXT NOT NULL,
    source TEXT,
    confidence TEXT, -- e.g., 'high', 'medium', 'low'
    ai_generated BOOLEAN DEFAULT FALSE,
    created_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- ==============================================================================
-- ROW LEVEL SECURITY (RLS) & TENANT ISOLATION
-- ==============================================================================

ALTER TABLE public.b2b_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.b2b_deadlines ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.b2b_timeline_events ENABLE ROW LEVEL SECURITY;

-- Tasks Policy
CREATE POLICY "Firm isolation for tasks" ON public.b2b_tasks
    FOR ALL USING (
        organization_id IN (SELECT organization_id FROM public.organization_users WHERE user_id = auth.uid())
    );

-- Deadlines Policy
CREATE POLICY "Firm isolation for deadlines" ON public.b2b_deadlines
    FOR ALL USING (
        organization_id IN (SELECT organization_id FROM public.organization_users WHERE user_id = auth.uid())
    );

-- Timeline Policy
CREATE POLICY "Firm isolation for timeline events" ON public.b2b_timeline_events
    FOR ALL USING (
        organization_id IN (SELECT organization_id FROM public.organization_users WHERE user_id = auth.uid())
    );

-- ==============================================================================
-- INDEXES FOR PERFORMANCE
-- ==============================================================================
CREATE INDEX idx_b2b_tasks_org_matter ON public.b2b_tasks(organization_id, matter_id);
CREATE INDEX idx_b2b_tasks_assigned_to ON public.b2b_tasks(assigned_to);
CREATE INDEX idx_b2b_deadlines_org_matter ON public.b2b_deadlines(organization_id, matter_id);
CREATE INDEX idx_b2b_timeline_org_matter ON public.b2b_timeline_events(organization_id, matter_id);
