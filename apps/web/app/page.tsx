"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import {
  ProjectResult,
  type VerificationResponse,
} from "./components/project-result";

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
    const runId =
      "verification_run_id" in payload &&
      typeof payload.verification_run_id === "string"
        ? ` Verification run: ${payload.verification_run_id}.`
        : "";
    return `${payload.detail}${runId}`;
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
              Review project filings, location, land, unit inventory and source
              history from the configured provider.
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
                Provider results are not official MahaRERA confirmation. Source
                fields may be incomplete or unavailable.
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
              <ProjectResult
                result={result}
                officialSearchUrl={officialSearchUrl}
              />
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
