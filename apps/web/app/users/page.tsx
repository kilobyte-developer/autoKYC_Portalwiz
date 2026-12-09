"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { apiRequest, UserRecord } from "@/lib/api";

type UserList = {
  items: UserRecord[];
  total: number;
  page: number;
  page_size: number;
};

function StatusBadge({ value }: { value: string }) {
  const calm = value === "verified";
  return (
    <span
      className={`inline-flex rounded-full px-3 py-1 text-xs font-semibold ${
        calm
          ? "bg-[#dcebe1] text-[#286344]"
          : "bg-[#f1eadb] text-[#805c20]"
      }`}
    >
      {value.replaceAll("_", " ")}
    </span>
  );
}

export default function UsersPage() {
  const router = useRouter();
  const [users, setUsers] = useState<UserList | null>(null);
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [showForm, setShowForm] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams({ page: "1", page_size: "50" });
    if (query) params.set("search", query);
    apiRequest<UserList>(`/api/v1/users?${params}`)
      .then((result) => {
        if (active) setUsers(result);
      })
      .catch((requestError: unknown) => {
        if (!active) return;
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
            : "Unable to load users.",
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [query, router]);

  async function createUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setCreating(true);
    setFormError(null);
    const formData = new FormData(event.currentTarget);
    try {
      const created = await apiRequest<UserRecord>("/api/v1/users", {
        method: "POST",
        body: JSON.stringify({
          full_name: formData.get("full_name"),
          email: formData.get("email"),
          phone: formData.get("phone"),
          user_category: formData.get("user_category"),
          address: formData.get("address") || null,
        }),
      });
      router.push(`/users/${created.id}`);
    } catch (requestError) {
      setFormError(
        requestError instanceof Error
          ? requestError.message
          : "Unable to create user.",
      );
    } finally {
      setCreating(false);
    }
  }

  async function logout() {
    try {
      await apiRequest("/api/v1/auth/logout", { method: "POST" });
      router.replace("/login");
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Unable to sign out.",
      );
    }
  }

  return (
    <main className="min-h-screen px-5 py-8 sm:px-8 lg:px-12">
      <div className="mx-auto max-w-6xl">
        <header className="flex flex-wrap items-center justify-between gap-4 border-b border-[#dce4df] pb-5">
          <Link className="flex items-center gap-3" href="/">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#123b32] text-sm font-bold text-white">
              RI
            </span>
            <span className="text-sm font-semibold text-[#183b32]">
              RERA Intelligence
            </span>
          </Link>
          <div className="flex items-center gap-3">
            <span className="text-xs font-medium uppercase tracking-[0.14em] text-[#62766d]">
              Administrator
            </span>
            <button
              className="min-h-10 rounded-lg border border-[#cbd8d1] px-4 text-sm font-medium text-[#29463d] hover:bg-white"
              onClick={logout}
              type="button"
            >
              Sign out
            </button>
          </div>
        </header>

        <section className="py-10 sm:py-14">
          <div className="flex flex-wrap items-end justify-between gap-5">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[#8a6c38]">
                Secure administration
              </p>
              <h1 className="mt-3 text-3xl font-semibold tracking-tight text-[#183b32] sm:text-4xl">
                Users &amp; KYC
              </h1>
              <p className="mt-3 max-w-xl text-sm leading-6 text-[#62766d]">
                Manage profiles, consent, documents, and recorded verification
                history. Unconfigured providers are never marked as verified.
              </p>
            </div>
            <button
              className="min-h-11 rounded-lg bg-[#1d5b48] px-5 text-sm font-semibold text-white hover:bg-[#164735]"
              onClick={() => setShowForm((visible) => !visible)}
              type="button"
            >
              {showForm ? "Close form" : "Add user"}
            </button>
          </div>

          {showForm && (
            <form
              className="mt-8 grid gap-4 rounded-2xl border border-[#dce4df] bg-white p-5 sm:grid-cols-2 sm:p-7"
              onSubmit={createUser}
            >
              <div className="sm:col-span-2">
                <h2 className="text-lg font-semibold text-[#183b32]">
                  Create a user profile
                </h2>
                <p className="mt-1 text-sm text-[#718078]">
                  Identity details are only available to authenticated admins.
                </p>
              </div>
              <label className="text-sm font-medium text-[#29463d]">
                Full name
                <input
                  className="mt-2 h-11 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 font-normal outline-none focus:border-[#32745e] focus:ring-4 focus:ring-[#32745e]/10"
                  maxLength={160}
                  name="full_name"
                  required
                />
              </label>
              <label className="text-sm font-medium text-[#29463d]">
                Email
                <input
                  className="mt-2 h-11 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 font-normal outline-none focus:border-[#32745e] focus:ring-4 focus:ring-[#32745e]/10"
                  name="email"
                  required
                  type="email"
                />
              </label>
              <label className="text-sm font-medium text-[#29463d]">
                Phone
                <input
                  className="mt-2 h-11 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 font-normal outline-none focus:border-[#32745e] focus:ring-4 focus:ring-[#32745e]/10"
                  maxLength={24}
                  name="phone"
                  required
                />
              </label>
              <label className="text-sm font-medium text-[#29463d]">
                User category
                <select
                  className="mt-2 h-11 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 font-normal outline-none focus:border-[#32745e]"
                  name="user_category"
                >
                  <option value="individual">Individual</option>
                  <option value="business">Business</option>
                  <option value="agent">Agent</option>
                  <option value="promoter">Promoter</option>
                  <option value="other">Other</option>
                </select>
              </label>
              <label className="text-sm font-medium text-[#29463d] sm:col-span-2">
                Address <span className="font-normal text-[#718078]">(optional)</span>
                <textarea
                  className="mt-2 min-h-20 w-full rounded-lg border border-[#cbd8d1] bg-[#fbfcfa] px-3 py-2 font-normal outline-none focus:border-[#32745e]"
                  maxLength={500}
                  name="address"
                />
              </label>
              {formError && (
                <p className="text-sm text-[#923f31] sm:col-span-2" role="alert">
                  {formError}
                </p>
              )}
              <div className="sm:col-span-2">
                <button
                  className="min-h-11 rounded-lg bg-[#1d5b48] px-5 text-sm font-semibold text-white disabled:opacity-60"
                  disabled={creating}
                  type="submit"
                >
                  {creating ? "Creating..." : "Create user"}
                </button>
              </div>
            </form>
          )}

          <form
            className="mt-8 flex flex-col gap-3 sm:flex-row"
            onSubmit={(event) => {
              event.preventDefault();
              setQuery(search.trim());
            }}
          >
            <label className="sr-only" htmlFor="user-search">
              Search users
            </label>
            <input
              className="h-12 min-w-0 flex-1 rounded-lg border border-[#cbd8d1] bg-white px-4 text-sm outline-none focus:border-[#32745e] focus:ring-4 focus:ring-[#32745e]/10"
              id="user-search"
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search name, email, phone, or user ID"
              value={search}
            />
            <button
              className="h-12 rounded-lg border border-[#cbd8d1] bg-white px-5 text-sm font-semibold text-[#29463d] hover:bg-[#eef2ee]"
              type="submit"
            >
              Search
            </button>
          </form>

          {error && (
            <p
              className="mt-5 rounded-lg border border-[#e9c6bf] bg-[#fff5f2] px-4 py-3 text-sm text-[#923f31]"
              role="alert"
            >
              {error}
            </p>
          )}
          <section className="mt-6 overflow-hidden rounded-2xl border border-[#dce4df] bg-white">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#e7ece8] px-5 py-4">
              <h2 className="font-semibold text-[#29463d]">Registered users</h2>
              <p className="text-xs text-[#718078]">
                {loading ? "Loading..." : `${users?.total ?? 0} users`}
              </p>
            </div>
            {loading ? (
              <p className="px-5 py-10 text-sm text-[#718078]" aria-live="polite">
                Loading user records...
              </p>
            ) : users?.items.length ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[700px] text-left text-sm">
                  <thead className="bg-[#f7f8f4] text-xs uppercase tracking-wide text-[#718078]">
                    <tr>
                      <th className="px-5 py-3 font-semibold">User</th>
                      <th className="px-5 py-3 font-semibold">Category</th>
                      <th className="px-5 py-3 font-semibold">KYC status</th>
                      <th className="px-5 py-3 font-semibold">Created</th>
                      <th className="px-5 py-3"><span className="sr-only">Open</span></th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#edf0ec]">
                    {users.items.map((user) => (
                      <tr className="hover:bg-[#fbfcfa]" key={user.id}>
                        <td className="px-5 py-4">
                          <Link
                            className="font-semibold text-[#1d5b48] hover:underline"
                            href={`/users/${user.id}`}
                          >
                            {user.full_name}
                          </Link>
                          <p className="mt-1 text-xs text-[#718078]">
                            {user.email} · {user.user_code}
                          </p>
                        </td>
                        <td className="px-5 py-4 capitalize text-[#52655c]">
                          {user.user_category}
                        </td>
                        <td className="px-5 py-4">
                          <StatusBadge value={user.overall_kyc_status} />
                        </td>
                        <td className="px-5 py-4 text-[#52655c]">
                          {new Date(user.created_at).toLocaleDateString()}
                        </td>
                        <td className="px-5 py-4 text-right">
                          <Link
                            className="font-medium text-[#1d5b48] underline"
                            href={`/users/${user.id}`}
                          >
                            View profile
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="px-5 py-12 text-center">
                <p className="font-semibold text-[#29463d]">
                  {query ? "No matching users" : "No users yet"}
                </p>
                <p className="mt-2 text-sm text-[#718078]">
                  {query
                    ? "Try a different search term."
                    : "Create a user profile to begin recording consent and KYC activity."}
                </p>
              </div>
            )}
          </section>
        </section>
      </div>
    </main>
  );
}
