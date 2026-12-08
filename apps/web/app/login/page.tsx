"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { apiRequest } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    apiRequest("/api/v1/auth/me")
      .then(() => router.replace("/users"))
      .catch(() => undefined);
  }, [router]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      await apiRequest("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      router.replace("/users");
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Administrator login failed.",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-5 py-12">
      <section className="w-full max-w-md rounded-3xl border border-[#dce4df] bg-white p-7 shadow-[0_24px_70px_-46px_rgba(24,59,50,0.38)] sm:p-9">
        <Link className="flex items-center gap-3" href="/">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#123b32] text-sm font-bold text-white">
            RI
          </span>
          <span className="text-sm font-semibold text-[#183b32]">
            RERA Intelligence
          </span>
        </Link>
        <p className="mt-10 text-xs font-semibold uppercase tracking-[0.18em] text-[#8a6c38]">
          Administrator console
        </p>
        <h1 className="mt-3 text-3xl font-semibold tracking-tight text-[#183b32]">
          Sign in securely
        </h1>
        <p className="mt-3 text-sm leading-6 text-[#62766d]">
          Use the temporary administrator credentials configured on the API
          server. Credentials are never stored in this browser.
        </p>

        <form className="mt-8 space-y-5" onSubmit={submit}>
          <div>
            <label
              className="mb-2 block text-sm font-semibold text-[#29463d]"
              htmlFor="admin-email"
            >
              Administrator email
            </label>
            <input
              autoComplete="username"
              className="h-12 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-4 text-sm outline-none focus:border-[#32745e] focus:ring-4 focus:ring-[#32745e]/10"
              id="admin-email"
              onChange={(event) => setEmail(event.target.value)}
              required
              type="email"
              value={email}
            />
          </div>
          <div>
            <label
              className="mb-2 block text-sm font-semibold text-[#29463d]"
              htmlFor="admin-password"
            >
              Password
            </label>
            <input
              autoComplete="current-password"
              className="h-12 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-4 text-sm outline-none focus:border-[#32745e] focus:ring-4 focus:ring-[#32745e]/10"
              id="admin-password"
              onChange={(event) => setPassword(event.target.value)}
              required
              type="password"
              value={password}
            />
          </div>
          {error && (
            <p
              className="rounded-lg border border-[#e9c6bf] bg-[#fff5f2] px-4 py-3 text-sm text-[#923f31]"
              role="alert"
            >
              {error}
            </p>
          )}
          <button
            className="h-12 w-full rounded-lg bg-[#1d5b48] px-5 text-sm font-semibold text-white transition-colors hover:bg-[#164735] disabled:cursor-not-allowed disabled:opacity-65"
            disabled={loading}
            type="submit"
          >
            {loading ? "Signing in..." : "Sign in"}
          </button>
        </form>
        <Link
          className="mt-6 inline-flex min-h-10 items-center text-sm font-medium text-[#1d5b48] underline"
          href="/"
        >
          Return to RERA lookup
        </Link>
      </section>
    </main>
  );
}
