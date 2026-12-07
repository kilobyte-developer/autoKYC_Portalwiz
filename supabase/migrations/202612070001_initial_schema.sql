create table public.rera_projects (
    id uuid primary key default gen_random_uuid(),
    rera_number text not null unique
        check (rera_number ~ '^[A-Z0-9][A-Z0-9/-]{5,31}$'),
    state text not null default 'Maharashtra',
    project_name text,
    promoter_name text,
    registration_date date,
    completion_date date,
    registration_status text not null default 'unknown',
    provider_name text not null,
    provider_is_mock boolean not null default true,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint completion_not_before_registration
        check (
            registration_date is null
            or completion_date is null
            or completion_date >= registration_date
        )
);

create table public.verification_runs (
    id uuid primary key default gen_random_uuid(),
    project_id uuid not null references public.rera_projects(id) on delete cascade,
    rera_number text not null,
    provider_name text not null,
    is_mock boolean not null default true,
    status text not null,
    verified_at timestamptz not null default now(),
    created_at timestamptz not null default now()
);

create table public.verification_checks (
    id uuid primary key default gen_random_uuid(),
    verification_run_id uuid not null
        references public.verification_runs(id) on delete cascade,
    check_name text not null,
    passed boolean not null,
    details text not null,
    created_at timestamptz not null default now()
);

create table public.verification_evidence (
    id uuid primary key default gen_random_uuid(),
    verification_run_id uuid not null
        references public.verification_runs(id) on delete cascade,
    verification_check_id uuid
        references public.verification_checks(id) on delete set null,
    source_name text not null,
    source_url text,
    retrieved_at timestamptz not null,
    published_at timestamptz,
    document_path text,
    created_at timestamptz not null default now()
);

create index verification_runs_project_verified_idx
    on public.verification_runs (project_id, verified_at desc);
create index verification_checks_run_idx
    on public.verification_checks (verification_run_id);
create index verification_evidence_run_idx
    on public.verification_evidence (verification_run_id);
create index verification_evidence_check_idx
    on public.verification_evidence (verification_check_id);

create or replace function public.update_rera_project_timestamp()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

create trigger rera_projects_updated_at
before update on public.rera_projects
for each row
execute function public.update_rera_project_timestamp();

alter table public.rera_projects enable row level security;
alter table public.verification_runs enable row level security;
alter table public.verification_checks enable row level security;
alter table public.verification_evidence enable row level security;

insert into storage.buckets (id, name, public)
values
    ('rera-documents', 'rera-documents', false),
    ('verification-reports', 'verification-reports', false)
on conflict (id) do nothing;
