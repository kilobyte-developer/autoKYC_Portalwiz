"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";

type VerificationResponse = {
  verification_run_id: string;
  status: "mock_data" | "completed";
  project: {
    rera_number: string;
    state: string;
    project_name: string;
    promoter_name: string | null;
    registration_date: string | null;
    completion_date: string | null;
    registration_status: string;
  };
  provider: {
    name: string;
    is_mock: boolean;
    source_description: string;
  };
  checks: {
    check_name: string;
    passed: boolean;
    details: string;
  }[];
  evidence: {
    source_name: string;
    source_url: string | null;
    retrieved_at: string;
    published_at: string | null;
    document_path: string | null;
  }[];
  verified_at: string;
  saved: boolean;
  official_source_url: string;
};

const apiBaseUrl = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");
const officialSearchUrl =
  "https://www.maharera.maharashtra.gov.in/projects-search-result";

function getErrorMessage(payload: unknown, status: number): string {
  if (
    typeof payload === "object" &&
    payload !== null &&
    "detail" in payload &&
    typeof payload.detail === "string"
  ) {
    return payload.detail;
  }
  return `Verification request failed (${status}).`;
}

export default function Home() {
  const [reraNumber, setReraNumber] = useState("");
  const [state, setState] = useState("Maharashtra");
  const [result, setResult] = useState<VerificationResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    setResult(null);

    try {
      const response = await fetch(`${apiBaseUrl}/api/v1/rera/verify`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ rera_number: reraNumber, state }),
      });
      const payload: unknown = await response.json();
      if (!response.ok) {
        throw new Error(getErrorMessage(payload, response.status));
      }
      setResult(payload as VerificationResponse);
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Unable to contact the verification API.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="min-h-screen px-5 py-8 sm:px-8 lg:px-12">
      <div className="mx-auto max-w-6xl">
        <header className="flex items-center justify-between border-b border-[#dce4df] pb-5">
          <Link className="flex items-center gap-3" href="/" aria-label="RERA Intelligence home">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#123b32] text-sm font-bold text-white">
              RI
            </span>
            <span className="text-sm font-semibold tracking-tight text-[#183b32]">
              RERA Intelligence
            </span>
          </Link>
          <span className="hidden text-xs font-medium uppercase tracking-[0.16em] text-[#62766d] sm:block">
            Maharashtra project verification
          </span>
          <Link
            className="min-h-10 inline-flex items-center rounded-lg border border-[#cbd8d1] px-4 text-sm font-medium text-[#29463d] hover:bg-white"
            href="/login"
          >
            Admin console
          </Link>
        </header>

        <section className="grid gap-12 pb-16 pt-12 lg:grid-cols-[1fr_0.88fr] lg:gap-20 lg:pt-20">
          <div className="flex flex-col justify-center">
            <p className="mb-5 text-xs font-semibold uppercase tracking-[0.2em] text-[#8a6c38]">
              Clear records. Confident decisions.
            </p>
            <h1 className="max-w-xl text-4xl font-semibold leading-[1.08] tracking-[-0.045em] text-[#183b32] sm:text-5xl lg:text-6xl">
              Know what&apos;s behind a RERA number.
            </h1>
            <p className="mt-6 max-w-lg text-base leading-7 text-[#62766d]">
              Review project details, registration information, and verification
              checks in one structured place.
            </p>

            <form
              className="mt-9 rounded-2xl border border-[#dce4df] bg-white p-5 shadow-[0_20px_60px_-40px_rgba(24,59,50,0.28)] sm:p-7"
              onSubmit={handleSubmit}
            >
              <label
                className="mb-2 block text-sm font-semibold text-[#29463d]"
                htmlFor="rera-number"
              >
                RERA registration number
              </label>
              <input
                autoComplete="off"
                className="h-12 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-4 font-mono text-sm text-[#183b32] outline-none transition focus:border-[#32745e] focus:ring-4 focus:ring-[#32745e]/10"
                id="rera-number"
                maxLength={32}
                minLength={6}
                onChange={(event) => setReraNumber(event.target.value)}
                placeholder="e.g. P52100012345"
                required
                value={reraNumber}
              />
              <label
                className="mb-2 mt-5 block text-sm font-semibold text-[#29463d]"
                htmlFor="state"
              >
                State
              </label>
              <select
                className="h-12 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-4 text-sm text-[#183b32] outline-none focus:border-[#32745e] focus:ring-4 focus:ring-[#32745e]/10"
                id="state"
                onChange={(event) => setState(event.target.value)}
                value={state}
              >
                <option value="Maharashtra">Maharashtra</option>
              </select>
              <button
                className="mt-6 flex h-12 w-full items-center justify-center rounded-lg bg-[#1d5b48] px-5 text-sm font-semibold text-white transition hover:bg-[#164735] disabled:cursor-not-allowed disabled:opacity-65"
                disabled={loading}
                type="submit"
              >
                {loading ? "Checking registration..." : "Verify project"}
              </button>
              <p className="mt-4 text-xs leading-5 text-[#718078]">
                Results use the server-configured provider. Mock data requires
                explicit development opt-in; third-party data is not official.
              </p>
              <a
                className="mt-3 inline-flex min-h-10 items-center text-sm font-medium text-[#1d5b48] underline"
                href={officialSearchUrl}
                rel="noreferrer"
                target="_blank"
              >
                Search the official MahaRERA register
              </a>
            </form>

            {error && (
              <p
                className="mt-4 rounded-lg border border-[#e9c6bf] bg-[#fff5f2] px-4 py-3 text-sm text-[#923f31]"
                role="alert"
              >
                {error}
              </p>
            )}
          </div>

          <aside className="self-center rounded-3xl bg-[#e8eee8] p-6 sm:p-8 lg:p-10">
            <div className="mb-8 flex items-center justify-between">
              <span className="text-xs font-semibold uppercase tracking-[0.17em] text-[#62766d]">
                Verification snapshot
              </span>
              <span className="rounded-full border border-[#cbd8d1] bg-white/70 px-3 py-1 text-[11px] font-medium text-[#62766d]">
                {result ? "Latest result" : "Preview"}
              </span>
            </div>
            {result ? (
              <div aria-live="polite">
                <div className="mb-6 rounded-2xl bg-white p-5">
                  <p className="text-xs text-[#718078]">Registration number</p>
                  <p className="mt-1 font-mono text-lg font-semibold text-[#183b32]">
                    {result.project.rera_number}
                  </p>
                  <h2 className="mt-5 text-xl font-semibold text-[#183b32]">
                    {result.project.project_name}
                  </h2>
                  <p className="mt-1 text-sm text-[#62766d]">
                    {result.project.promoter_name ?? "Promoter not provided by source"}
                  </p>
                  <div className="mt-5 flex flex-wrap gap-2">
                    <span className="rounded-full bg-[#fff0d6] px-3 py-1 text-xs font-semibold text-[#805c20]">
                      {result.provider.is_mock
                        ? "Fictional test data"
                        : "Independent provider data"}
                    </span>
                    <span className="rounded-full bg-[#eef2ee] px-3 py-1 text-xs font-medium text-[#52655c]">
                      {result.project.registration_status}
                    </span>
                  </div>
                </div>
                <dl className="mb-7 grid grid-cols-2 gap-3">
                  <div className="rounded-xl bg-white/75 p-4">
                    <dt className="text-xs text-[#718078]">State</dt>
                    <dd className="mt-1 text-sm font-medium text-[#29463d]">
                      {result.project.state}
                    </dd>
                  </div>
                  <div className="rounded-xl bg-white/75 p-4">
                    <dt className="text-xs text-[#718078]">Registration date</dt>
                    <dd className="mt-1 text-sm font-medium text-[#29463d]">
                      {result.project.registration_date ?? "Unavailable"}
                    </dd>
                  </div>
                  <div className="rounded-xl bg-white/75 p-4">
                    <dt className="text-xs text-[#718078]">Completion date</dt>
                    <dd className="mt-1 text-sm font-medium text-[#29463d]">
                      {result.project.completion_date ?? "Unavailable"}
                    </dd>
                  </div>
                  <div className="rounded-xl bg-white/75 p-4">
                    <dt className="text-xs text-[#718078]">Provider</dt>
                    <dd className="mt-1 text-sm font-medium text-[#29463d]">
                      {result.provider.name}
                    </dd>
                  </div>
                </dl>
                <h3 className="mb-3 text-sm font-semibold text-[#29463d]">
                  Verification checks
                </h3>
                <ul className="space-y-3">
                  {result.checks.map((check) => (
                    <li
                      className="flex gap-3 rounded-xl bg-white/75 p-4"
                      key={check.check_name}
                    >
                      <span
                        aria-hidden="true"
                        className={`mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                          check.passed
                            ? "bg-[#dcebe1] text-[#286344]"
                            : "bg-[#fff0d6] text-[#805c20]"
                        }`}
                      >
                        {check.passed ? "✓" : "!"}
                      </span>
                      <span>
                        <span className="block text-sm font-semibold text-[#29463d]">
                          {check.check_name.replaceAll("_", " ")}
                        </span>
                        <span className="mt-1 block text-xs leading-5 text-[#718078]">
                          {check.details}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
                <h3 className="mb-2 mt-6 text-sm font-semibold text-[#29463d]">
                  Evidence sources
                </h3>
                {result.evidence.length > 0 ? (
                  <ul className="space-y-2">
                    {result.evidence.map((evidence) => (
                      <li
                        className="rounded-xl bg-white/75 p-4 text-sm text-[#52655c]"
                        key={`${evidence.source_name}-${evidence.retrieved_at}`}
                      >
                        {evidence.source_url ? (
                          <a
                            className="font-medium text-[#1d5b48] underline"
                            href={evidence.source_url}
                            rel="noreferrer"
                            target="_blank"
                          >
                            {evidence.source_name}
                          </a>
                        ) : (
                          evidence.source_name
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="rounded-xl bg-white/75 p-4 text-xs leading-5 text-[#718078]">
                    No source evidence is available for this result.
                  </p>
                )}
                <p className="mt-4 text-xs leading-5 text-[#718078]">
                  {result.provider.source_description}
                </p>
                {!result.provider.is_mock && (
                  <p className="mt-3 rounded-xl border border-[#d7dfd8] bg-white/75 p-4 text-xs leading-5 text-[#52655c]">
                    This third-party result is not an official MahaRERA
                    confirmation.{" "}
                    <a
                      className="font-semibold text-[#1d5b48] underline"
                      href={result.official_source_url || officialSearchUrl}
                      rel="noreferrer"
                      target="_blank"
                    >
                      Confirm on the official register
                    </a>
                    .
                  </p>
                )}
                <p className="mt-2 break-all font-mono text-[10px] text-[#718078]">
                  Verification run: {result.verification_run_id}
                </p>
              </div>
            ) : (
              <>
                <div className="rounded-2xl bg-white p-5 sm:p-6">
                  <div className="flex items-center justify-between">
                    <div className="h-2 w-24 rounded-full bg-[#dce4df]" />
                    <div className="h-6 w-20 rounded-full bg-[#f1eadb]" />
                  </div>
                  <div className="mt-8 h-5 w-3/4 rounded bg-[#e8eee8]" />
                  <div className="mt-3 h-3 w-1/2 rounded bg-[#eef2ee]" />
                  <div className="my-7 border-t border-[#edf0ec]" />
                  <div className="space-y-4">
                    <div className="h-12 rounded-lg bg-[#f5f7f4]" />
                    <div className="h-12 rounded-lg bg-[#f5f7f4]" />
                    <div className="h-12 rounded-lg bg-[#f5f7f4]" />
                  </div>
                </div>
                <p className="mt-5 text-sm leading-6 text-[#62766d]">
                  A provider result will include its source and checks. Confirm
                  current registration details directly with MahaRERA.
                </p>
              </>
            )}
          </aside>
      </section>
      <footer className="border-t border-[#dce4df] py-5 text-xs text-[#718078]">
        RERA Intelligence · Development preview · Not an official government service
      </footer>
      </div>
    </main>
  );
}
