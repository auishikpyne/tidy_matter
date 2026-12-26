-- ==============================================================================
-- PHASE 1: B2B LAW FIRM AI COPILOT FOUNDATION
-- Multi-tenancy, RBAC, Core Case/Client/Document Models, and Audit Logs
-- ==============================================================================

-- 1. Create Enums
CREATE TYPE public.b2b_user_role AS ENUM ('owner', 'attorney', 'paralegal', 'assistant');
CREATE TYPE public.b2b_confidentiality_level AS ENUM ('standard', 'restricted', 'highly_confidential');
CREATE TYPE public.b2b_matter_status AS ENUM ('intake', 'preparation', 'review', 'filed', 'rfe', 'completed', 'closed');

-- 2. Organizations (Law Firms - The root tenant)
CREATE TABLE public.organizations (
    id UUID DEFAULT uuid_generate_v4() PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 3. Organization Users (RBAC Mapping)
CREATE TABLE public.organization_users (
    id UUID DEFAULT uuid_generate_v4() PRIMARY KEY,
    organization_id UUID REFERENCES public.organizations(id) ON DELETE CASCADE NOT NULL,
    user_id UUID REFERENCES auth.users(id) ON DELETE CASCADE NOT NULL,
    role public.b2b_user_role NOT NULL DEFAULT 'assistant',
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL,
    UNIQUE(organization_id, user_id)
);

-- 4. Clients
CREATE TABLE public.b2b_clients (
    id UUID DEFAULT uuid_generate_v4() PRIMARY KEY,
    organization_id UUID REFERENCES public.organizations(id) ON DELETE CASCADE NOT NULL,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    dob DATE,
    email TEXT,
    phone TEXT,
    immigration_history JSONB DEFAULT '{}'::jsonb,
    travel_history JSONB DEFAULT '[]'::jsonb,
    employment_history JSONB DEFAULT '[]'::jsonb,
    address_history JSONB DEFAULT '[]'::jsonb,
    criminal_history JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 5. Matters (Cases)
CREATE TABLE public.b2b_matters (
    id UUID DEFAULT uuid_generate_v4() PRIMARY KEY,
    organization_id UUID REFERENCES public.organizations(id) ON DELETE CASCADE NOT NULL,
    client_id UUID REFERENCES public.b2b_clients(id) ON DELETE CASCADE NOT NULL,
    title TEXT NOT NULL,
    matter_type TEXT NOT NULL, -- e.g., 'Marriage-Based AOS', 'N-400'
    status public.b2b_matter_status DEFAULT 'intake' NOT NULL,
    assigned_attorney_id UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    assigned_paralegal_id UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 6. Documents
CREATE TABLE public.b2b_documents (
    id UUID DEFAULT uuid_generate_v4() PRIMARY KEY,
    organization_id UUID REFERENCES public.organizations(id) ON DELETE CASCADE NOT NULL,
    client_id UUID REFERENCES public.b2b_clients(id) ON DELETE CASCADE NOT NULL,
    matter_id UUID REFERENCES public.b2b_matters(id) ON DELETE CASCADE,
    file_name TEXT NOT NULL,
    file_url TEXT NOT NULL,
    doc_type TEXT NOT NULL,
    document_date DATE,
    expiration_date DATE,
    confidentiality_level public.b2b_confidentiality_level DEFAULT 'standard' NOT NULL,
    ocr_text TEXT,
    structured_fields JSONB DEFAULT '{}'::jsonb,
    ai_analysis JSONB DEFAULT '{}'::jsonb,
    uploaded_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- 7. Audit Logs
CREATE TABLE public.audit_logs (
    id UUID DEFAULT uuid_generate_v4() PRIMARY KEY,
    organization_id UUID REFERENCES public.organizations(id) ON DELETE CASCADE NOT NULL,
    user_id UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL, -- e.g., 'document', 'matter', 'form'
    resource_id UUID NOT NULL,
    old_value JSONB,
    new_value JSONB,
    ai_generated BOOLEAN DEFAULT FALSE,
    ai_model TEXT,
    approval_required BOOLEAN DEFAULT FALSE,
    approved_by UUID REFERENCES auth.users(id) ON DELETE SET NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

-- ==============================================================================
-- ROW LEVEL SECURITY (RLS) & TENANT ISOLATION
-- ==============================================================================

ALTER TABLE public.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.b2b_clients ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.b2b_matters ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.b2b_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

-- Organizations Policy: Users can only view orgs they belong to
CREATE POLICY "Users can view their own organizations" ON public.organizations
    FOR SELECT USING (
        id IN (SELECT organization_id FROM public.organization_users WHERE user_id = auth.uid())
    );

-- Organization Users Policy: Users can view other users in their org
CREATE POLICY "Users can view members of their organization" ON public.organization_users
    FOR SELECT USING (
        organization_id IN (SELECT organization_id FROM public.organization_users WHERE user_id = auth.uid())
    );

-- Clients Policy: Strict Tenant Isolation
CREATE POLICY "Firm isolation for clients" ON public.b2b_clients
    FOR ALL USING (
        organization_id IN (SELECT organization_id FROM public.organization_users WHERE user_id = auth.uid())
    );

-- Matters Policy: Strict Tenant Isolation
CREATE POLICY "Firm isolation for matters" ON public.b2b_matters
    FOR ALL USING (
        organization_id IN (SELECT organization_id FROM public.organization_users WHERE user_id = auth.uid())
    );

-- Documents Policy: Strict Tenant Isolation
CREATE POLICY "Firm isolation for documents" ON public.b2b_documents
    FOR ALL USING (
        organization_id IN (SELECT organization_id FROM public.organization_users WHERE user_id = auth.uid())
    );

-- Audit Logs Policy: Strict Tenant Isolation
CREATE POLICY "Firm isolation for audit logs" ON public.audit_logs
    FOR SELECT USING (
        organization_id IN (SELECT organization_id FROM public.organization_users WHERE user_id = auth.uid())
    );
CREATE POLICY "Allow insertions to audit logs for firm" ON public.audit_logs
    FOR INSERT WITH CHECK (
        organization_id IN (SELECT organization_id FROM public.organization_users WHERE user_id = auth.uid())
    );

-- ==============================================================================
-- INDEXES FOR PERFORMANCE
-- ==============================================================================
CREATE INDEX idx_org_users_user_id ON public.organization_users(user_id);
CREATE INDEX idx_b2b_clients_org_id ON public.b2b_clients(organization_id);
CREATE INDEX idx_b2b_matters_org_client ON public.b2b_matters(organization_id, client_id);
CREATE INDEX idx_b2b_documents_org_matter ON public.b2b_documents(organization_id, matter_id);
CREATE INDEX idx_audit_logs_org_resource ON public.audit_logs(organization_id, resource_id);
