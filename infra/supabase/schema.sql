-- ChainState Supabase PostgreSQL Schema & Row Level Security (RLS)
-- Run this in Supabase SQL Editor.

create extension if not exists "pgcrypto";

-- 1. Projects
create table if not exists public.projects (
    id uuid primary key default gen_random_uuid(),
    owner_id uuid not null references auth.users(id) on delete cascade,
    name text not null,
    source_type text not null check (source_type in ('github', 'zip', 'existing')),
    repo_full_name text,
    default_branch text not null default 'main',
    ownership_confirmed boolean not null default false,
    scan_on_push boolean not null default true,
    deploy_on_push boolean not null default false,
    auto_fix_mode text not null default 'ask' check (auto_fix_mode in ('alert_only', 'ask', 'auto_low_risk')),
    monitoring_enabled boolean not null default false,
    status text not null default 'connected' check (status in ('connected', 'scanned', 'monitored', 'protected')),
    aws_role_arn text,
    aws_region text default 'us-east-1',
    created_at timestamptz not null default now()
);

-- 2. Project Team Members & Roles
create table if not exists public.project_members (
    id uuid primary key default gen_random_uuid(),
    project_id uuid not null references public.projects(id) on delete cascade,
    user_id uuid not null references auth.users(id) on delete cascade,
    role text not null check (role in ('owner', 'security_engineer', 'developer', 'auditor')),
    created_at timestamptz not null default now(),
    unique (project_id, user_id)
);

-- 3. Scans
create table if not exists public.scans (
    id uuid primary key default gen_random_uuid(),
    project_id uuid not null references public.projects(id) on delete cascade,
    trigger_type text not null check (trigger_type in ('initial', 'push', 'pull_request', 'scheduled', 'manual')),
    commit_sha text,
    commit_author text,
    branch text,
    status text not null default 'queued' check (status in ('queued', 'running', 'completed', 'failed')),
    findings_count integer not null default 0,
    started_at timestamptz not null default now(),
    completed_at timestamptz
);

-- 4. Findings
create table if not exists public.findings (
    id uuid primary key default gen_random_uuid(),
    scan_id uuid not null references public.scans(id) on delete cascade,
    project_id uuid not null references public.projects(id) on delete cascade,
    file_path text not null,
    line_number integer not null default 1,
    issue text not null,
    reason text not null,
    severity text not null check (severity in ('critical', 'high', 'medium', 'low')),
    ml_confidence double precision not null default 0.0,
    reference text,
    suggested_fix text,
    status text not null default 'open' check (status in ('open', 'fixed', 'ignored')),
    created_at timestamptz not null default now()
);

-- 5. Append-Only Hash-Chained Audit Logs
create table if not exists public.audit_logs (
    id uuid primary key default gen_random_uuid(),
    project_id uuid references public.projects(id) on delete set null,
    user_id uuid references auth.users(id) on delete set null,
    user_role text,
    action text not null,
    finding_id uuid,
    commit_sha text,
    ip_address text,
    result text not null,
    details jsonb not null default '{}'::jsonb,
    prev_hash text not null,
    record_hash text not null unique,
    merkle_root text,
    tx_hash text,
    created_at timestamptz not null default now()
);

-- 6. ML Model Training Runs (AutoML history)
create table if not exists public.model_training_runs (
    id uuid primary key default gen_random_uuid(),
    source_repo text not null,
    extraction_method text not null,
    learning_mode text not null,
    learning_reason text,
    dataset_rows integer not null,
    attack_rows integer not null,
    benign_rows integer not null,
    winner_model text not null,
    winner_score double precision not null,
    candidates jsonb not null default '[]'::jsonb,
    trained_at timestamptz not null default now()
);

-- Prevent UPDATE or DELETE on audit_logs (immutable append-only)
create or replace function public.prevent_audit_mutation()
returns trigger language plpgsql as $$
begin
    raise exception 'audit_logs is append-only; updates and deletes are forbidden';
end;
$$;

drop trigger if exists trg_audit_no_update on public.audit_logs;
create trigger trg_audit_no_update
before update or delete on public.audit_logs
for each row execute function public.prevent_audit_mutation();

-- Enable Row Level Security on every table
alter table public.projects enable row level security;
alter table public.project_members enable row level security;
alter table public.scans enable row level security;
alter table public.findings enable row level security;
alter table public.audit_logs enable row level security;

-- Helper: check if current user is owner or member of a project
create or replace function public.has_project_access(p_id uuid)
returns boolean language sql stable security definer as $$
    select exists (
        select 1 from public.projects p
        where p.id = p_id and p.owner_id = auth.uid()
    ) or exists (
        select 1 from public.project_members m
        where m.project_id = p_id and m.user_id = auth.uid()
    );
$$;

-- RLS Policies
drop policy if exists "projects_select" on public.projects;
create policy "projects_select" on public.projects
    for select using (public.has_project_access(id));
drop policy if exists "projects_insert" on public.projects;
create policy "projects_insert" on public.projects
    for insert with check (owner_id = auth.uid());
drop policy if exists "projects_update" on public.projects;
create policy "projects_update" on public.projects
    for update using (owner_id = auth.uid());
drop policy if exists "projects_delete" on public.projects;
create policy "projects_delete" on public.projects
    for delete using (owner_id = auth.uid());

drop policy if exists "members_select" on public.project_members;
create policy "members_select" on public.project_members
    for select using (public.has_project_access(project_id));
drop policy if exists "members_manage" on public.project_members;
create policy "members_manage" on public.project_members
    for all using (
        exists (select 1 from public.projects p where p.id = project_id and p.owner_id = auth.uid())
    );

drop policy if exists "scans_select" on public.scans;
create policy "scans_select" on public.scans
    for select using (public.has_project_access(project_id));
drop policy if exists "scans_insert" on public.scans;
create policy "scans_insert" on public.scans
    for insert with check (public.has_project_access(project_id));

drop policy if exists "findings_select" on public.findings;
create policy "findings_select" on public.findings
    for select using (public.has_project_access(project_id));
drop policy if exists "findings_modify" on public.findings;
create policy "findings_modify" on public.findings
    for all using (public.has_project_access(project_id));

drop policy if exists "audit_select" on public.audit_logs;
create policy "audit_select" on public.audit_logs
    for select using (project_id is null or public.has_project_access(project_id));
drop policy if exists "audit_insert" on public.audit_logs;
create policy "audit_insert" on public.audit_logs
    for insert with check (auth.uid() is not null);
