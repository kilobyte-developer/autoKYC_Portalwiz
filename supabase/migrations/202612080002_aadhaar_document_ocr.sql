alter table public.kyc_documents
    drop constraint if exists kyc_documents_document_type_check;

alter table public.kyc_documents
    add constraint kyc_documents_document_type_check
        check (document_type in ('aadhaar', 'pan', 'photo'));
