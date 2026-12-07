alter table public.rera_projects
    drop constraint if exists rera_projects_rera_number_key;

alter table public.rera_projects
    add column state_lgd integer,
    add column normalized_rera_number text
        generated always as (upper(btrim(rera_number))) stored,
    add column provider_project_id text,
    add column authority text,
    add column project_type text,
    add column address text,
    add column locality text,
    add column pincode text,
    add column start_date date,
    add column revised_completion_date date,
    add column units integer,
    add column area_sqm numeric,
    add column survey_numbers jsonb,
    add column unit_inventory jsonb,
    add column court_cases jsonb,
    add column town jsonb,
    add column village jsonb,
    add column district jsonb,
    add column state_metadata jsonb,
    add column other_data jsonb,
    add column source_url text,
    add column source_read_at timestamptz,
    add column source_note text,
    add column raw_provider_response jsonb not null default '{}'::jsonb;

update public.rera_projects
set state_lgd = 27
where state_lgd is null;

alter table public.rera_projects
    alter column state_lgd set default 27,
    alter column state_lgd set not null;

create unique index rera_projects_state_registration_uidx
    on public.rera_projects (state_lgd, normalized_rera_number);
create index rera_projects_provider_project_id_idx
    on public.rera_projects (provider_project_id)
    where provider_project_id is not null;
create index rera_projects_source_read_at_idx
    on public.rera_projects (source_read_at desc);
create index rera_projects_district_gin_idx
    on public.rera_projects using gin (district jsonb_path_ops);

alter table public.verification_runs
    alter column project_id drop not null,
    add column state_lgd integer not null default 27,
    add column provider_response_status integer,
    add column retrieved_at timestamptz,
    add column data_age_seconds integer,
    add column source_url text,
    add column source_read_at timestamptz,
    add column provider_error text,
    add column raw_provider_response jsonb;

update public.verification_runs
set retrieved_at = verified_at
where retrieved_at is null;

create index verification_runs_state_registration_idx
    on public.verification_runs (state_lgd, upper(btrim(rera_number)), verified_at desc);
create index verification_runs_provider_status_idx
    on public.verification_runs (provider_name, status, verified_at desc);
