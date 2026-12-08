alter table public.kyc_documents
    add column if not exists storage_bucket text not null default 'kyc-documents',
    add column if not exists file_checksum text,
    add column if not exists upload_status text not null default 'uploaded'
        check (upload_status in ('uploaded', 'failed')),
    add column if not exists ocr_status text not null default 'not_queued'
        check (ocr_status in (
            'not_queued', 'queued', 'processing', 'completed', 'failed'
        ));

create unique index if not exists kyc_documents_user_checksum_uidx
    on public.kyc_documents (user_id, file_checksum)
    where file_checksum is not null and deleted_at is null;
create index if not exists kyc_documents_ocr_status_idx
    on public.kyc_documents (ocr_status, uploaded_at desc);

create table if not exists public.document_ocr_jobs (
    id uuid primary key default gen_random_uuid(),
    document_id uuid not null unique
        references public.kyc_documents(id) on delete cascade,
    user_id uuid not null references public.kyc_users(id) on delete cascade,
    job_status text not null default 'queued'
        check (job_status in ('queued', 'processing', 'completed', 'failed')),
    attempts integer not null default 0 check (attempts between 0 and 3),
    last_error text,
    next_attempt_at timestamptz not null default now(),
    started_at timestamptz,
    completed_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists document_ocr_jobs_claim_idx
    on public.document_ocr_jobs (next_attempt_at, created_at)
    where job_status = 'queued';

create table if not exists public.document_ocr_results (
    id uuid primary key default gen_random_uuid(),
    document_id uuid not null unique
        references public.kyc_documents(id) on delete cascade,
    user_id uuid not null references public.kyc_users(id) on delete cascade,
    ocr_engine text not null,
    detected_language text not null,
    detected_document_type text not null,
    extracted_text_redacted text not null default '',
    text_regions jsonb not null default '[]'::jsonb,
    extracted_fields jsonb not null default '{}'::jsonb,
    reviewed_fields jsonb not null default '{}'::jsonb,
    confidence_score numeric(5, 4) not null
        check (confidence_score between 0 and 1),
    field_confidence jsonb not null default '{}'::jsonb,
    processing_duration numeric(10, 3) not null check (processing_duration >= 0),
    processed_at timestamptz not null default now(),
    review_status text not null default 'needs_manual_review'
        check (review_status in (
            'needs_manual_review', 'pending_review', 'reviewed'
        )),
    reviewed_by text,
    reviewed_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists document_ocr_results_user_idx
    on public.document_ocr_results (user_id, created_at desc);
create index if not exists document_ocr_results_document_type_idx
    on public.document_ocr_results (detected_document_type);
create index if not exists document_ocr_results_text_search_idx
    on public.document_ocr_results
    using gin (to_tsvector('simple', extracted_text_redacted));

alter table public.document_ocr_jobs enable row level security;
alter table public.document_ocr_results enable row level security;

alter table public.kyc_audit_logs
    add column if not exists document_id uuid
        references public.kyc_documents(id) on delete set null,
    add column if not exists details jsonb not null default '{}'::jsonb;

create index if not exists kyc_audit_document_created_idx
    on public.kyc_audit_logs (document_id, created_at desc)
    where document_id is not null;
