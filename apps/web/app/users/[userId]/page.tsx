"use client";

import Link from "next/link";
import { ChangeEvent, FormEvent, useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { Suspense } from "react";

import {
  apiRequest,
  DocumentOcrResult,
  KycOverview,
  UserRecord,
} from "@/lib/api";

function readableStatus(value: string) {
  return value.replaceAll("_", " ");
}

function StatusPill({ value }: { value: string }) {
  const style =
    value === "verified" || value === "completed" || value === "reviewed"
      ? "bg-[#dcebe1] text-[#286344]"
      : value === "rejected" || value === "failed"
        ? "bg-[#fff0ed] text-[#923f31]"
        : value === "processing" || value === "queued"
          ? "bg-[#eaf1f5] text-[#315d72]"
        : "bg-[#f1eadb] text-[#805c20]";
  return (
    <span className={`inline-flex rounded-full px-3 py-1 text-xs font-semibold capitalize ${style}`}>
      {readableStatus(value)}
    </span>
  );
}

function hasCurrentConsent(overview: KycOverview, documentType: string) {
  const consent = overview.consents.find(
    (entry) => entry.verification_type === documentType,
  );
  return Boolean(consent?.consent_given && !consent.consent_withdrawn_at);
}

function UserProfileContent() {
  const params = useParams<{ userId: string }>();
  return <UserProfileData key={params.userId} userId={params.userId} />;
}

function UserProfileData({ userId }: { userId: string }) {
  const router = useRouter();
  const [overview, setOverview] = useState<KycOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [photoDecision, setPhotoDecision] = useState<"verified" | "rejected">("verified");
  const [photoReason, setPhotoReason] = useState("");
  const [consentAttestation, setConsentAttestation] = useState<
    Record<"aadhaar" | "pan" | "photo", boolean>
  >({ aadhaar: false, pan: false, photo: false });
  const [ocrResults, setOcrResults] = useState<Record<string, DocumentOcrResult>>({});
  const [ocrDrafts, setOcrDrafts] = useState<Record<string, Record<string, string>>>({});
  const [preview, setPreview] = useState<{
    id: string;
    url: string;
    mimeType: string;
  } | null>(null);
  const [previewZoom, setPreviewZoom] = useState(1);
  const [previewRotation, setPreviewRotation] = useState(0);
  const [uploadingType, setUploadingType] = useState<
    "aadhaar" | "pan" | "photo" | null
  >(null);
  const [searchText, setSearchText] = useState("");
  const [searchResults, setSearchResults] = useState<{
    document_id: string;
    detected_document_type: string;
    review_status: string;
    extracted_text_redacted: string;
  }[]>([]);

  const loadProfile = useCallback(async () => {
    try {
      setOverview(await apiRequest<KycOverview>(`/api/v1/users/${userId}/kyc`));
    } catch (requestError) {
      if (
        requestError instanceof Error &&
        requestError.message.toLowerCase().includes("administrator")
      ) {
        router.replace("/login");
        return;
      }
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Unable to load the user profile.",
      );
    } finally {
      setLoading(false);
    }
  }, [router, userId]);

  useEffect(() => {
    let active = true;
    apiRequest<KycOverview>(`/api/v1/users/${userId}/kyc`)
      .then((result) => {
        if (active) setOverview(result);
      })
      .catch((requestError: unknown) => {
        if (!active) return;
        setOverview(null);
        if (
          requestError instanceof Error &&
          requestError.message.toLowerCase().includes("administrator")
        ) {
          router.replace("/login");
          return;
        }
        setError(
          requestError instanceof Error
            ? requestError.message
            : "Unable to load the user profile.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [router, userId]);

  useEffect(() => {
    if (!overview?.documents.some((document) =>
      document.ocr_status === "queued" || document.ocr_status === "processing"
    )) {
      return;
    }
    const timer = window.setInterval(() => {
      void loadProfile();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [loadProfile, overview?.documents]);

  async function runAction(action: () => Promise<unknown>, success: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(success);
      await loadProfile();
    } catch (requestError) {
      setError(
        requestError instanceof Error ? requestError.message : "The action failed.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    await runAction(
      () =>
        apiRequest<UserRecord>(`/api/v1/users/${userId}`, {
          method: "PATCH",
          body: JSON.stringify({
            full_name: form.get("full_name"),
            email: form.get("email"),
            phone: form.get("phone"),
            user_category: form.get("user_category"),
            address: form.get("address") || null,
          }),
        }),
      "Profile saved.",
    );
  }

  async function consent(type: "aadhaar" | "pan" | "photo", given: boolean) {
    await runAction(
      () =>
        apiRequest(`/api/v1/users/${userId}/consents`, {
          method: "POST",
          body: JSON.stringify({
            verification_type: type,
            consent_given: given,
            consent_version: "2026-12-07",
            consent_confirmed: given,
          }),
        }),
      given ? `${type.toUpperCase()} consent recorded.` : `${type.toUpperCase()} consent withdrawn.`,
    );
    if (given) {
      setConsentAttestation((current) => ({ ...current, [type]: false }));
    } else {
      const withdrawnDocuments = new Set(
        overview?.documents
          .filter((document) => document.document_type === type)
          .map((document) => document.id) ?? [],
      );
      setOcrResults((current) =>
        Object.fromEntries(
          Object.entries(current).filter(([documentId]) => !withdrawnDocuments.has(documentId)),
        ),
      );
      setOcrDrafts((current) =>
        Object.fromEntries(
          Object.entries(current).filter(([documentId]) => !withdrawnDocuments.has(documentId)),
        ),
      );
      setSearchResults([]);
      setPreview((current) =>
        current && withdrawnDocuments.has(current.id) ? null : current,
      );
    }
  }

  async function uploadFile(
    event: ChangeEvent<HTMLInputElement>,
    type: "aadhaar" | "pan" | "photo",
  ) {
    const file = event.target.files?.[0];
    if (!file) return;
    const data = new FormData();
    data.append("file", file);
    setUploadingType(type);
    try {
      await runAction(
        () =>
          apiRequest(`/api/v1/users/${userId}/documents/${type}`, {
            method: "POST",
            body: data,
          }),
        `${type.toUpperCase()} document uploaded. OCR is queued automatically.`,
      );
    } finally {
      setUploadingType(null);
      event.target.value = "";
    }
  }

  async function openDocument(documentId: string) {
    setError(null);
    try {
      const result = await apiRequest<{ url: string; expires_in: number }>(
        `/api/v1/users/${userId}/documents/${documentId}/signed-url`,
      );
      const document = overview?.documents.find((entry) => entry.id === documentId);
      if (!document) return;
      setPreview({ id: documentId, url: result.url, mimeType: document.mime_type });
      setPreviewZoom(1);
      setPreviewRotation(0);
      setNotice("Private preview link created; it expires in 60 seconds.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Unable to open document.");
    }
  }

  async function loadOcr(documentId: string) {
    setError(null);
    try {
      const result = await apiRequest<DocumentOcrResult>(
        `/api/v1/users/${userId}/documents/${documentId}/ocr`,
      );
      setOcrResults((current) => ({ ...current, [documentId]: result }));
      setOcrDrafts((current) => ({
        ...current,
        [documentId]: Object.keys(result.reviewed_fields).length
          ? result.reviewed_fields
          : result.extracted_fields,
      }));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Unable to load OCR result.");
    }
  }

  async function searchDocuments(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      const results = await apiRequest<typeof searchResults>(
        `/api/v1/users/${userId}/documents/search?query=${encodeURIComponent(searchText)}`,
      );
      setSearchResults(results);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Unable to search OCR text.");
    }
  }

  async function saveOcrReview(documentId: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const result = await apiRequest<DocumentOcrResult>(
        `/api/v1/users/${userId}/documents/${documentId}/ocr/review`,
        {
          method: "PATCH",
          body: JSON.stringify({ reviewed_fields: ocrDrafts[documentId] ?? {} }),
        },
      );
      setOcrResults((current) => ({ ...current, [documentId]: result }));
      setNotice("OCR corrections saved as reviewed data. The original extraction is unchanged.");
      await loadProfile();
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Unable to save OCR review.");
    } finally {
      setBusy(false);
    }
  }

  async function copyOcrText(documentId: string) {
    const text = ocrResults[documentId]?.extracted_text_redacted;
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setNotice("Redacted OCR text copied.");
    } catch {
      setError("Clipboard access is unavailable in this browser.");
    }
  }

  function downloadOcrText(documentId: string) {
    const text = ocrResults[documentId]?.extracted_text_redacted;
    if (text === undefined) return;
    const link = window.document.createElement("a");
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
    link.href = url;
    link.download = `document-${documentId}-ocr.txt`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function deleteDocument(documentId: string) {
    await runAction(
      () => apiRequest(`/api/v1/users/${userId}/documents/${documentId}`, { method: "DELETE" }),
      "Document and its OCR data were deleted from private storage.",
    );
    if (preview?.id === documentId) setPreview(null);
    setOcrResults((current) => {
      const remaining = { ...current };
      delete remaining[documentId];
      return remaining;
    });
    setOcrDrafts((current) => {
      const remaining = { ...current };
      delete remaining[documentId];
      return remaining;
    });
  }

  async function reviewPhoto(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await runAction(
      () =>
        apiRequest(`/api/v1/users/${userId}/photo-review`, {
          method: "POST",
          body: JSON.stringify({
            decision: photoDecision,
            reason: photoReason,
          }),
        }),
      "Photo review saved to verification history.",
    );
    setPhotoReason("");
  }

  if (loading || (overview !== null && overview.user.id !== userId)) {
    return (
      <main className="mx-auto max-w-5xl px-5 py-14 text-sm text-[#718078]" aria-live="polite">
        Loading protected user profile...
      </main>
    );
  }

  return (
    <main className="min-h-screen px-5 py-8 sm:px-8 lg:px-12">
      <div className="mx-auto max-w-5xl">
        <header className="flex items-center justify-between border-b border-[#dce4df] pb-5">
          <Link className="flex items-center gap-3" href="/users">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#123b32] text-sm font-bold text-white">
              RI
            </span>
            <span className="text-sm font-semibold text-[#183b32]">
              Users &amp; KYC
            </span>
          </Link>
          <Link className="min-h-10 inline-flex items-center text-sm font-medium text-[#1d5b48] underline" href="/users">
            All users
          </Link>
        </header>

        {error && (
          <p className="mt-6 rounded-lg border border-[#e9c6bf] bg-[#fff5f2] px-4 py-3 text-sm text-[#923f31]" role="alert">
            {error}
          </p>
        )}
        {notice && (
          <p className="mt-6 rounded-lg border border-[#cfe0d3] bg-[#edf6ef] px-4 py-3 text-sm text-[#286344]" role="status">
            {notice}
          </p>
        )}
        {!overview ? (
          <section className="py-12">
            <h1 className="text-2xl font-semibold text-[#183b32]">Profile unavailable</h1>
            <p className="mt-2 text-sm text-[#62766d]">The user record could not be loaded.</p>
          </section>
        ) : (
          <>
            <section className="flex flex-wrap items-start justify-between gap-5 py-9">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#8a6c38]">
                  User profile · {overview.user.user_code}
                </p>
                <h1 className="mt-3 text-3xl font-semibold tracking-tight text-[#183b32] sm:text-4xl">
                  {overview.user.full_name}
                </h1>
                <p className="mt-2 text-sm text-[#62766d]">
                  Created {new Date(overview.user.created_at).toLocaleString()}
                </p>
              </div>
              <div className="flex items-center gap-3">
                <span className="text-xs font-medium uppercase tracking-wide text-[#718078]">Overall KYC</span>
                <StatusPill value={overview.case.overall_status} />
              </div>
            </section>

            <section className="grid gap-6 lg:grid-cols-[1fr_0.85fr]">
              <form className="rounded-2xl border border-[#dce4df] bg-white p-5 sm:p-7" onSubmit={saveProfile}>
                <h2 className="text-lg font-semibold text-[#183b32]">Profile details</h2>
                <p className="mt-1 text-sm text-[#718078]">Personal information is visible only to signed-in administrators.</p>
                <div className="mt-5 grid gap-4 sm:grid-cols-2">
                  <label className="text-sm font-medium text-[#29463d]">
                    Full name
                    <input className="mt-2 h-11 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 font-normal" defaultValue={overview.user.full_name} maxLength={160} name="full_name" required />
                  </label>
                  <label className="text-sm font-medium text-[#29463d]">
                    Email
                    <input className="mt-2 h-11 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 font-normal" defaultValue={overview.user.email} name="email" required type="email" />
                  </label>
                  <label className="text-sm font-medium text-[#29463d]">
                    Phone
                    <input className="mt-2 h-11 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 font-normal" defaultValue={overview.user.phone} maxLength={24} name="phone" required />
                  </label>
                  <label className="text-sm font-medium text-[#29463d]">
                    Category
                    <select className="mt-2 h-11 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 font-normal" defaultValue={overview.user.user_category} name="user_category">
                      <option value="individual">Individual</option>
                      <option value="business">Business</option>
                      <option value="agent">Agent</option>
                      <option value="promoter">Promoter</option>
                      <option value="other">Other</option>
                    </select>
                  </label>
                  <label className="text-sm font-medium text-[#29463d] sm:col-span-2">
                    Address
                    <textarea className="mt-2 min-h-20 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 py-2 font-normal" defaultValue={overview.user.address ?? ""} maxLength={500} name="address" />
                  </label>
                </div>
                <button className="mt-5 min-h-11 rounded-lg bg-[#1d5b48] px-5 text-sm font-semibold text-white disabled:opacity-60" disabled={busy} type="submit">
                  Save profile
                </button>
              </form>

              <section className="rounded-2xl border border-[#dce4df] bg-white p-5 sm:p-7">
                <h2 className="text-lg font-semibold text-[#183b32]">Consent &amp; verification</h2>
                <p className="mt-1 text-sm leading-6 text-[#718078]">
                  Record explicit consent before any document upload or verification action. Consent can be withdrawn at any time.
                </p>
                <div className="mt-5 space-y-4">
                  {(["pan", "photo", "aadhaar"] as const).map((type) => {
                    const latest = overview.consents.find((entry) => entry.verification_type === type);
                    const consented = Boolean(latest?.consent_given && !latest.consent_withdrawn_at);
                    const currentStatus = type === "aadhaar" ? overview.case.aadhaar_status : type === "pan" ? overview.case.pan_status : overview.case.photo_status;
                    return (
                      <div className="rounded-xl bg-[#f7f8f4] p-4" key={type}>
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <div>
                            <p className="font-semibold capitalize text-[#29463d]">{type} consent</p>
                            <p className="mt-1 text-xs text-[#718078]">
                              {consented ? "Consent is currently active." : "No active consent recorded."}
                            </p>
                          </div>
                          <button
                            className="min-h-10 rounded-lg border border-[#cbd8d1] bg-white px-3 text-xs font-semibold text-[#29463d] disabled:opacity-50"
                            disabled={busy || (!consented && !consentAttestation[type])}
                            onClick={() => consent(type, !consented)}
                            type="button"
                          >
                            {consented ? "Withdraw" : "Record consent"}
                          </button>
                        </div>
                        {!consented && (
                          <label className="mt-3 flex cursor-pointer items-start gap-2 text-xs leading-5 text-[#52655c]">
                            <input
                              checked={consentAttestation[type]}
                              className="mt-1 accent-[#1d5b48]"
                              onChange={(event) =>
                                setConsentAttestation((current) => ({
                                  ...current,
                                  [type]: event.target.checked,
                                }))
                              }
                              type="checkbox"
                            />
                            I confirm the user has explicitly provided consent for this check.
                          </label>
                        )}
                        <div className="mt-3 flex items-center justify-between">
                          <span className="text-xs text-[#718078]">Current status</span>
                          <StatusPill value={currentStatus} />
                        </div>
                      </div>
                    );
                  })}
                </div>
                <p className="mt-4 rounded-xl border border-[#eadcb8] bg-[#fff9eb] p-4 text-xs leading-5 text-[#735b2a]">
                  Aadhaar cards can be processed for OCR only after explicit consent. OCR runs locally, fully masks Aadhaar numbers, and does not verify identity. PAN remains unverified until an authorized provider is configured.
                </p>
              </section>
            </section>

            <section className="mt-6 rounded-2xl border border-[#dce4df] bg-white p-5 sm:p-7">
              <h2 className="text-lg font-semibold text-[#183b32]">Documents</h2>
              <p className="mt-1 text-sm leading-6 text-[#718078]">
                Files are configured to expire within 24 hours. The deployment must schedule the cleanup endpoint for physical deletion; until then, expired files cannot be opened but may remain in private storage. Only metadata is shown here.
              </p>
              <div className="mt-5 grid gap-5 md:grid-cols-2">
                {(["aadhaar", "pan", "photo"] as const).map((type) => {
                  const hasConsent = hasCurrentConsent(overview, type);
                  return (
                    <label className="rounded-xl border border-dashed border-[#b8c8bf] bg-[#fbfcfa] p-5" key={type}>
                      <span className="block font-semibold capitalize text-[#29463d]">
                        {type === "aadhaar" ? "Aadhaar card" : `${type} document`}
                      </span>
                      <span className="mt-1 block text-xs leading-5 text-[#718078]">
                        {type === "photo" ? "JPEG, PNG or WebP image" : "JPEG, PNG, WebP or PDF"}
                      </span>
                      <input
                        accept={type === "photo" ? "image/jpeg,image/png,image/webp" : "image/jpeg,image/png,image/webp,application/pdf"}
                        className="mt-4 block w-full text-sm text-[#52655c] file:mr-3 file:min-h-10 file:rounded-lg file:border-0 file:bg-[#e8eee8] file:px-3 file:font-semibold file:text-[#29463d]"
                        disabled={busy || !hasConsent}
                        onChange={(event) => uploadFile(event, type)}
                        type="file"
                      />
                      {!hasConsent && (
                        <span className="mt-2 block text-xs text-[#718078]">
                          Record explicit {type} consent before uploading.
                        </span>
                      )}
                    </label>
                  );
                })}
              </div>
              <p className="mt-3 text-xs leading-5 text-[#718078]">
                Aadhaar source files stay private and access expires within 24 hours; physical deletion depends on the scheduled cleanup or admin deletion. OCR results contain no full Aadhaar number or VID and are deleted when consent is withdrawn.
              </p>
              {uploadingType && (
                <p className="mt-4 rounded-lg bg-[#edf6ef] px-4 py-3 text-sm text-[#286344]" role="status" aria-live="polite">
                  Uploading {uploadingType.toUpperCase()} document and queueing local OCR…
                </p>
              )}
              <form className="mt-5 flex flex-wrap gap-3" onSubmit={searchDocuments}>
                <label className="sr-only" htmlFor="document-ocr-search">Search redacted OCR text</label>
                <input
                  className="h-11 min-w-0 flex-1 rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 text-sm"
                  id="document-ocr-search"
                  maxLength={120}
                  onChange={(event) => setSearchText(event.target.value)}
                  placeholder="Search redacted OCR text"
                  required
                  value={searchText}
                />
                <button className="min-h-11 rounded-lg border border-[#cbd8d1] px-4 text-sm font-semibold text-[#29463d] disabled:opacity-50" disabled={busy} type="submit">Search documents</button>
              </form>
              {searchResults.length > 0 && (
                <ul className="mt-3 space-y-2" aria-label="OCR search results">
                  {searchResults.map((result) => (
                    <li className="rounded-lg bg-[#f7f8f4] p-3" key={result.document_id}>
                      <p className="text-xs font-semibold capitalize text-[#29463d]">
                        {result.detected_document_type.replaceAll("_", " ")} · {readableStatus(result.review_status)}
                      </p>
                      <p className="mt-1 line-clamp-2 text-xs text-[#718078]">{result.extracted_text_redacted}</p>
                      <button className="mt-2 text-xs font-medium text-[#1d5b48] underline" onClick={() => {
                        document.getElementById(`document-${result.document_id}`)?.scrollIntoView({ behavior: "smooth" });
                        void loadOcr(result.document_id);
                      }} type="button">Open OCR result</button>
                    </li>
                  ))}
                </ul>
              )}
              {searchText && searchResults.length === 0 && (
                <p className="mt-3 text-xs text-[#718078]">No matching OCR text.</p>
              )}
              {overview.documents.length ? (
                <ul className="mt-5 divide-y divide-[#edf0ec] overflow-hidden rounded-xl border border-[#e7ece8]">
                  {overview.documents.map((document) => (
                    <li className="scroll-mt-6 p-4 sm:p-5" id={`document-${document.id}`} key={document.id}>
                      <div className="flex flex-wrap items-center justify-between gap-4">
                        <div>
                          <p className="text-sm font-semibold capitalize text-[#29463d]">
                            {document.document_type} · {document.original_filename}
                          </p>
                          <p className="mt-1 text-xs text-[#718078]">
                            Uploaded {new Date(document.uploaded_at).toLocaleString()} · {(document.file_size / 1024).toFixed(0)} KB · expires {new Date(document.expires_at).toLocaleString()}
                          </p>
                          {document.ocr_error && document.ocr_status === "failed" && (
                            <p className="mt-1 text-xs text-[#923f31]" role="status">{document.ocr_error}</p>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-3">
                          <StatusPill value={document.document_status} />
                          <span className="text-xs font-medium text-[#718078]">OCR</span>
                          <StatusPill value={document.ocr_status} />
                          <button className="text-sm font-medium text-[#1d5b48] underline disabled:opacity-50" disabled={busy || !hasCurrentConsent(overview, document.document_type)} onClick={() => void openDocument(document.id)} type="button">
                            Preview
                          </button>
                          {document.ocr_status === "completed" && hasCurrentConsent(overview, document.document_type) ? (
                            <button className="text-sm font-medium text-[#1d5b48] underline disabled:opacity-50" disabled={busy} onClick={() => void loadOcr(document.id)} type="button">
                              {ocrResults[document.id] ? "Refresh OCR" : "View OCR"}
                            </button>
                          ) : document.ocr_status === "failed" && hasCurrentConsent(overview, document.document_type) ? (
                            <button className="text-sm font-medium text-[#923f31] underline disabled:opacity-50" disabled={busy} onClick={() => void runAction(
                              () => apiRequest(`/api/v1/users/${userId}/documents/${document.id}/ocr/retry`, { method: "POST" }),
                              "OCR retry queued.",
                            )} type="button">
                              Retry OCR
                            </button>
                          ) : !hasCurrentConsent(overview, document.document_type) ? (
                            <span className="text-xs text-[#718078]">Consent required for access</span>
                          ) : null}
                          <button className="text-sm font-medium text-[#923f31] underline disabled:opacity-50" disabled={busy} onClick={() => void deleteDocument(document.id)} type="button">
                            Delete
                          </button>
                        </div>
                      </div>
                      {ocrResults[document.id] && (
                        <section className="mt-5 grid gap-5 border-t border-[#edf0ec] pt-5 lg:grid-cols-2" aria-label={`${document.document_type} OCR result`}>
                          <div>
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <h3 className="font-semibold text-[#29463d]">Extracted text</h3>
                              <div className="flex gap-3 text-xs">
                                <button className="font-medium text-[#1d5b48] underline" onClick={() => void copyOcrText(document.id)} type="button">Copy</button>
                                <button className="font-medium text-[#1d5b48] underline" onClick={() => downloadOcrText(document.id)} type="button">Download TXT</button>
                              </div>
                            </div>
                            <p className="mt-2 text-xs text-[#718078]">
                              {ocrResults[document.id].detected_document_type.replaceAll("_", " ")} · {ocrResults[document.id].detected_language} · {Math.round(ocrResults[document.id].confidence_score * 100)}% average confidence · {ocrResults[document.id].ocr_engine}
                            </p>
                            <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap rounded-xl bg-[#f7f8f4] p-4 text-xs leading-5 text-[#29463d]">{ocrResults[document.id].extracted_text_redacted || "No readable text was detected."}</pre>
                          </div>
                          <div>
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <h3 className="font-semibold text-[#29463d]">Structured fields</h3>
                              <StatusPill value={ocrResults[document.id].review_status} />
                            </div>
                            {Object.keys({
                              ...ocrResults[document.id].extracted_fields,
                              ...ocrDrafts[document.id],
                            }).length ? (
                              <div className="mt-3 space-y-3">
                                {Object.keys({
                                  ...ocrResults[document.id].extracted_fields,
                                  ...ocrDrafts[document.id],
                                }).map((field) => (
                                  <label className="block text-xs font-medium capitalize text-[#52655c]" key={field}>
                                    {field.replaceAll("_", " ")} · {Math.round((ocrResults[document.id].field_confidence[field] ?? 0) * 100)}% confidence
                                    <input
                                      className="mt-1 h-10 w-full rounded-lg border border-[#cbd8d1] bg-white px-3 text-sm font-normal text-[#29463d]"
                                      maxLength={500}
                                      onChange={(event) => setOcrDrafts((current) => ({
                                        ...current,
                                        [document.id]: { ...current[document.id], [field]: event.target.value },
                                      }))}
                                      value={ocrDrafts[document.id]?.[field] ?? ""}
                                    />
                                  </label>
                                ))}
                                <button className="min-h-10 rounded-lg bg-[#1d5b48] px-4 text-xs font-semibold text-white disabled:opacity-50" disabled={busy} onClick={() => void saveOcrReview(document.id)} type="button">
                                  Save corrections &amp; mark reviewed
                                </button>
                                {ocrResults[document.id].reviewed_by && (
                                  <p className="text-xs text-[#718078]">Reviewed by {ocrResults[document.id].reviewed_by} on {new Date(ocrResults[document.id].reviewed_at ?? "").toLocaleString()}</p>
                                )}
                              </div>
                            ) : (
                              <div className="mt-3 rounded-xl bg-[#f7f8f4] p-4">
                                <p className="text-sm text-[#718078]">No structured fields were detected. Review the redacted text before relying on it.</p>
                                <button className="mt-3 min-h-10 rounded-lg bg-[#1d5b48] px-4 text-xs font-semibold text-white disabled:opacity-50" disabled={busy} onClick={() => void saveOcrReview(document.id)} type="button">
                                  Mark text reviewed
                                </button>
                              </div>
                            )}
                          </div>
                        </section>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-5 rounded-xl bg-[#f7f8f4] p-4 text-sm text-[#718078]">
                  Not available. No documents have been uploaded.
                </p>
              )}
              {preview && (
                <section className="mt-5 overflow-hidden rounded-xl border border-[#dce4df]" aria-label="Private document preview">
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#e7ece8] bg-[#f7f8f4] px-4 py-3">
                    <h3 className="text-sm font-semibold text-[#29463d]">Document preview</h3>
                    <div className="flex flex-wrap items-center gap-3 text-xs">
                      {preview.mimeType.startsWith("image/") && (
                        <>
                          <button className="underline" onClick={() => setPreviewZoom((zoom) => Math.max(0.5, zoom - 0.25))} type="button">Zoom out</button>
                          <button className="underline" onClick={() => setPreviewZoom((zoom) => Math.min(2, zoom + 0.25))} type="button">Zoom in</button>
                          <button className="underline" onClick={() => setPreviewRotation((rotation) => rotation + 90)} type="button">Rotate</button>
                        </>
                      )}
                      <a className="font-medium text-[#1d5b48] underline" href={preview.url} rel="noreferrer" target="_blank" download>Download</a>
                      <button className="underline" onClick={() => setPreview(null)} type="button">Close</button>
                    </div>
                  </div>
                  <div className="grid gap-4 p-4 lg:grid-cols-2">
                    <div className="flex min-h-72 items-center justify-center overflow-auto bg-[#edf0ec] p-4">
                      {preview.mimeType.startsWith("image/") ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img alt="Private KYC document preview" className="max-h-[70vh] max-w-full object-contain" src={preview.url} style={{ transform: `scale(${previewZoom}) rotate(${previewRotation}deg)` }} />
                      ) : (
                        <iframe className="h-[70vh] w-full bg-white" src={preview.url} title="Private PDF document preview" />
                      )}
                    </div>
                    <div className="min-h-72 overflow-auto rounded-xl bg-[#f7f8f4] p-4">
                      {ocrResults[preview.id] ? (
                        <>
                          <h3 className="font-semibold text-[#29463d]">OCR review</h3>
                          <p className="mt-1 text-xs text-[#718078]">
                            {ocrResults[preview.id].detected_document_type.replaceAll("_", " ")} · {Math.round(ocrResults[preview.id].confidence_score * 100)}% confidence · {readableStatus(ocrResults[preview.id].review_status)}
                          </p>
                          <pre className="mt-3 max-h-40 overflow-auto whitespace-pre-wrap text-xs leading-5 text-[#29463d]">{ocrResults[preview.id].extracted_text_redacted || "No readable text was detected."}</pre>
                          <div className="mt-3 space-y-2">
                            {Object.entries(ocrDrafts[preview.id] ?? ocrResults[preview.id].extracted_fields).map(([field, value]) => (
                              <p className="text-xs text-[#52655c]" key={field}>
                                <span className="font-semibold capitalize">{field.replaceAll("_", " ")}:</span> {value}
                              </p>
                            ))}
                          </div>
                          <button className="mt-4 text-xs font-medium text-[#1d5b48] underline" onClick={() => document.getElementById(`document-${preview.id}`)?.scrollIntoView({ behavior: "smooth" })} type="button">
                            Edit OCR fields
                          </button>
                        </>
                      ) : (
                        <p className="text-sm text-[#718078]">
                          {overview.documents.find((entry) => entry.id === preview.id)?.ocr_status === "completed"
                            ? "Open the OCR result to view extracted text and fields."
                            : "OCR is pending or unavailable for this document."}
                        </p>
                      )}
                    </div>
                  </div>
                  <p className="border-t border-[#e7ece8] px-4 py-2 text-xs text-[#718078]">This temporary private link expires shortly. OCR output is redacted and is not identity verification.</p>
                </section>
              )}
            </section>

            <section className="mt-6 grid gap-6 lg:grid-cols-2">
              <section className="rounded-2xl border border-[#dce4df] bg-white p-5 sm:p-7">
                <h2 className="text-lg font-semibold text-[#183b32]">Verification actions</h2>
                <p className="mt-1 text-sm leading-6 text-[#718078]">Each attempt is retained in history, including provider-not-configured outcomes.</p>
                <div className="mt-5 flex flex-wrap gap-3">
                  <button className="min-h-11 rounded-lg border border-[#cbd8d1] px-4 text-sm font-semibold text-[#29463d] disabled:opacity-50" disabled={busy} onClick={() => runAction(() => apiRequest(`/api/v1/users/${userId}/verify/pan`, { method: "POST" }), "PAN verification outcome recorded.")} type="button">
                    Check PAN provider status
                  </button>
                  <button className="min-h-11 rounded-lg border border-[#cbd8d1] px-4 text-sm font-semibold text-[#29463d] disabled:opacity-50" disabled={busy} onClick={() => runAction(() => apiRequest(`/api/v1/users/${userId}/verify/photo`, { method: "POST" }), "Photo queued for manual review.")} type="button">
                    Queue photo for review
                  </button>
                </div>
                {overview.case.photo_status === "pending_manual_review" && (
                  <form className="mt-6 border-t border-[#edf0ec] pt-5" onSubmit={reviewPhoto}>
                    <h3 className="font-semibold text-[#29463d]">Manual photo review</h3>
                    <label className="mt-4 block text-sm font-medium text-[#29463d]">
                      Decision
                      <select className="mt-2 h-11 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3" onChange={(event) => setPhotoDecision(event.target.value as "verified" | "rejected")} value={photoDecision}>
                        <option value="verified">Accept photo</option>
                        <option value="rejected">Reject photo</option>
                      </select>
                    </label>
                    <label className="mt-4 block text-sm font-medium text-[#29463d]">
                      Review reason (required)
                      <textarea className="mt-2 min-h-20 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 py-2" minLength={5} onChange={(event) => setPhotoReason(event.target.value)} required value={photoReason} />
                    </label>
                    <button className="mt-4 min-h-11 rounded-lg bg-[#1d5b48] px-5 text-sm font-semibold text-white disabled:opacity-50" disabled={busy} type="submit">
                      Save review
                    </button>
                  </form>
                )}
              </section>

              <section className="rounded-2xl border border-[#dce4df] bg-white p-5 sm:p-7">
                <h2 className="text-lg font-semibold text-[#183b32]">Verification history</h2>
                {overview.attempts.length ? (
                  <ol className="mt-5 space-y-4">
                    {overview.attempts.map((attempt) => (
                      <li className="border-l-2 border-[#cbd8d1] pl-4" key={attempt.id}>
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-sm font-semibold capitalize text-[#29463d]">{attempt.document_type} · {readableStatus(attempt.verification_status)}</p>
                          <time className="text-xs text-[#718078]" dateTime={attempt.created_at}>{new Date(attempt.created_at).toLocaleString()}</time>
                        </div>
                        <p className="mt-1 text-xs text-[#718078]">Provider: {attempt.provider_name}</p>
                        {attempt.failure_reason && <p className="mt-2 text-xs leading-5 text-[#805c20]">{attempt.failure_reason}</p>}
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p className="mt-5 rounded-xl bg-[#f7f8f4] p-4 text-sm text-[#718078]">Not available. No verification attempts are recorded.</p>
                )}
              </section>
            </section>
          </>
        )}
      </div>
    </main>
  );
}

export default function UserProfilePage() {
  return (
    <Suspense
      fallback={
        <main className="mx-auto max-w-5xl px-5 py-14 text-sm text-[#718078]">
          Loading protected user profile...
        </main>
      }
    >
      <UserProfileContent />
    </Suspense>
  );
}
