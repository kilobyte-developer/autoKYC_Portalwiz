create table public.kyc_users (
    id uuid primary key default gen_random_uuid(),
    user_code text not null unique
        default ('USR-' || upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 12))),
    full_name text not null check (length(btrim(full_name)) between 1 and 160),
    email text not null check (email = lower(btrim(email))),
    phone text not null check (length(btrim(phone)) between 7 and 24),
    user_category text not null
        check (user_category in ('individual', 'business', 'agent', 'promoter', 'other')),
    address text check (address is null or length(address) <= 500),
    overall_kyc_status text not null default 'not_started'
        check (overall_kyc_status in (
            'not_started', 'in_progress', 'pending_review', 'verified',
            'rejected', 'partially_verified'
        )),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create unique index kyc_users_email_lower_uidx on public.kyc_users (lower(email));
create index kyc_users_status_created_idx
    on public.kyc_users (overall_kyc_status, created_at desc);
create index kyc_users_name_lower_idx on public.kyc_users (lower(full_name));

create table public.kyc_cases (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null unique references public.kyc_users(id) on delete cascade,
    overall_status text not null default 'not_started'
        check (overall_status in (
            'not_started', 'in_progress', 'pending_review', 'verified',
            'rejected', 'partially_verified'
        )),
    aadhaar_status text not null default 'provider_not_configured',
    pan_status text not null default 'not_started',
    photo_status text not null default 'not_started',
    started_at timestamptz,
    completed_at timestamptz,
    updated_at timestamptz not null default now(),
    created_at timestamptz not null default now()
);

create or replace function public.sync_kyc_status_to_user()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    update public.kyc_users
    set overall_kyc_status = new.overall_status
    where id = new.user_id;
    return new;
end;
$$;

create trigger kyc_cases_sync_user_status
after update of overall_status on public.kyc_cases
for each row
when (old.overall_status is distinct from new.overall_status)
execute function public.sync_kyc_status_to_user();

create index kyc_cases_status_idx on public.kyc_cases (overall_status, updated_at desc);

create table public.kyc_documents (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.kyc_users(id) on delete cascade,
    document_type text not null check (document_type in ('pan', 'photo')),
    storage_path text not null unique,
    original_filename text not null,
    mime_type text not null,
    file_size bigint not null check (file_size between 1 and 52428800),
    masked_identifier text,
    document_status text not null default 'document_uploaded',
    uploaded_at timestamptz not null default now(),
    expires_at timestamptz not null
        check (expires_at >= uploaded_at and expires_at <= uploaded_at + interval '24 hours'),
    deleted_at timestamptz,
    created_at timestamptz not null default now()
);

create index kyc_documents_user_uploaded_idx
    on public.kyc_documents (user_id, uploaded_at desc);
create index kyc_documents_expiry_idx
    on public.kyc_documents (expires_at)
    where deleted_at is null;

create table public.kyc_verification_attempts (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.kyc_users(id) on delete cascade,
    document_type text not null
        check (document_type in ('aadhaar', 'pan', 'photo')),
    provider_name text not null,
    verification_status text not null,
    provider_reference text,
    sanitized_response jsonb not null default '{}'::jsonb,
    failure_reason text,
    created_at timestamptz not null default now()
);

create index kyc_attempts_user_type_created_idx
    on public.kyc_verification_attempts (user_id, document_type, created_at desc);

create table public.kyc_consents (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.kyc_users(id) on delete cascade,
    verification_type text not null
        check (verification_type in ('aadhaar', 'pan', 'photo')),
    consent_given boolean not null,
    consent_confirmed boolean not null default false
        check (not consent_given or consent_confirmed),
    consent_version text not null check (length(consent_version) between 1 and 32),
    consent_timestamp timestamptz not null default now(),
    consent_withdrawn_at timestamptz,
    created_at timestamptz not null default now()
);

create index kyc_consents_user_type_created_idx
    on public.kyc_consents (user_id, verification_type, consent_timestamp desc);

create table public.kyc_audit_logs (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.kyc_users(id) on delete cascade,
    actor_id text not null,
    action text not null,
    previous_status text,
    new_status text,
    reason text,
    created_at timestamptz not null default now()
);

create index kyc_audit_user_created_idx
    on public.kyc_audit_logs (user_id, created_at desc);

create or replace function public.update_kyc_user_timestamp()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    new.updated_at = now();
    return new;
end;
$$;

create trigger kyc_users_updated_at
before update on public.kyc_users
for each row execute function public.update_kyc_user_timestamp();

create or replace function public.create_kyc_case_for_user()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
    insert into public.kyc_cases (user_id)
    values (new.id);
    return new;
end;
$$;

create trigger kyc_users_create_case
after insert on public.kyc_users
for each row execute function public.create_kyc_case_for_user();

alter table public.kyc_users enable row level security;
alter table public.kyc_cases enable row level security;
alter table public.kyc_documents enable row level security;
alter table public.kyc_verification_attempts enable row level security;
alter table public.kyc_consents enable row level security;
alter table public.kyc_audit_logs enable row level security;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
    'kyc-documents',
    'kyc-documents',
    false,
    52428800,
    array['image/jpeg', 'image/png', 'image/webp', 'application/pdf']
)
on conflict (id) do update
set
    public = false,
    file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;
