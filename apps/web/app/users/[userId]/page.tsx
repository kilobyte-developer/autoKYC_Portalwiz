"use client";

import Link from "next/link";
import { ChangeEvent, FormEvent, useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { Suspense } from "react";

import {
  apiRequest,
  KycOverview,
  UserRecord,
} from "@/lib/api";

function readableStatus(value: string) {
  return value.replaceAll("_", " ");
}

function StatusPill({ value }: { value: string }) {
  const style =
    value === "verified"
      ? "bg-[#dcebe1] text-[#286344]"
      : value === "rejected"
        ? "bg-[#fff0ed] text-[#923f31]"
        : "bg-[#f1eadb] text-[#805c20]";
  return (
    <span className={`inline-flex rounded-full px-3 py-1 text-xs font-semibold capitalize ${style}`}>
      {readableStatus(value)}
    </span>
  );
}

function UserProfileContent() {
  const params = useParams<{ userId: string }>();
  const userId = params.userId;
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
    }
  }

  async function uploadFile(
    event: ChangeEvent<HTMLInputElement>,
    type: "pan" | "photo",
  ) {
    const file = event.target.files?.[0];
    if (!file) return;
    const data = new FormData();
    data.append("file", file);
    await runAction(
      () =>
        apiRequest(`/api/v1/users/${userId}/documents/${type}`, {
          method: "POST",
          body: data,
        }),
      `${type.toUpperCase()} document uploaded. It will be automatically eligible for deletion in 24 hours.`,
    );
    event.target.value = "";
  }

  async function openDocument(documentId: string) {
    const documentWindow = window.open("about:blank", "_blank");
    if (!documentWindow) {
      setError("Allow pop-ups to open this private document.");
      return;
    }
    documentWindow.opener = null;
    let opened = false;
    await runAction(async () => {
      const result = await apiRequest<{ url: string; expires_in: number }>(
        `/api/v1/users/${userId}/documents/${documentId}/signed-url`,
      );
      documentWindow.location.replace(result.url);
      opened = true;
    }, "Private document link created; it expires in 60 seconds.");
    if (!opened) documentWindow.close();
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
                  Aadhaar verification and uploads are on hold. PAN remains unverified until an authorized provider is configured. No format check is presented as government verification.
                </p>
              </section>
            </section>

            <section className="mt-6 rounded-2xl border border-[#dce4df] bg-white p-5 sm:p-7">
              <h2 className="text-lg font-semibold text-[#183b32]">Documents</h2>
              <p className="mt-1 text-sm leading-6 text-[#718078]">
                Files are configured to expire within 24 hours. The deployment must schedule the cleanup endpoint for physical deletion; until then, expired files cannot be opened but may remain in private storage. Only metadata is shown here.
              </p>
              <div className="mt-5 grid gap-5 md:grid-cols-2">
                {(["pan", "photo"] as const).map((type) => (
                  <label className="rounded-xl border border-dashed border-[#b8c8bf] bg-[#fbfcfa] p-5" key={type}>
                    <span className="block font-semibold capitalize text-[#29463d]">{type} document</span>
                    <span className="mt-1 block text-xs leading-5 text-[#718078]">
                      {type === "photo" ? "JPEG, PNG or WebP image" : "JPEG, PNG, WebP or PDF"}
                    </span>
                    <input
                      accept={type === "photo" ? "image/jpeg,image/png,image/webp" : "image/jpeg,image/png,image/webp,application/pdf"}
                      className="mt-4 block w-full text-sm text-[#52655c] file:mr-3 file:min-h-10 file:rounded-lg file:border-0 file:bg-[#e8eee8] file:px-3 file:font-semibold file:text-[#29463d]"
                      disabled={busy}
                      onChange={(event) => uploadFile(event, type)}
                      type="file"
                    />
                  </label>
                ))}
              </div>
              {overview.documents.length ? (
                <ul className="mt-5 divide-y divide-[#edf0ec] rounded-xl border border-[#e7ece8]">
                  {overview.documents.map((document) => (
                    <li className="flex flex-wrap items-center justify-between gap-3 p-4" key={document.id}>
                      <div>
                        <p className="text-sm font-semibold capitalize text-[#29463d]">
                          {document.document_type} · {document.original_filename}
                        </p>
                        <p className="mt-1 text-xs text-[#718078]">
                          Expires {new Date(document.expires_at).toLocaleString()} · {(document.file_size / 1024).toFixed(0)} KB
                        </p>
                      </div>
                      <div className="flex items-center gap-3">
                        <StatusPill value={document.document_status} />
                        <button className="text-sm font-medium text-[#1d5b48] underline disabled:opacity-50" disabled={busy} onClick={() => openDocument(document.id)} type="button">
                          Temporary access
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-5 rounded-xl bg-[#f7f8f4] p-4 text-sm text-[#718078]">
                  Not available. No documents have been uploaded.
                </p>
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
