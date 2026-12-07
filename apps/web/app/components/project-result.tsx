"use client";

type JsonValue =
  | null
  | boolean
  | number
  | string
  | JsonValue[]
  | { [key: string]: JsonValue };

export type VerificationResponse = {
  verification_run_id: string;
  status: "mock_data" | "completed";
  project: {
    rera_number: string;
    state: string;
    project_name: string;
    promoter_name: string | null;
    registration_date: string | null;
    start_date?: string | null;
    completion_date: string | null;
    revised_completion_date?: string | null;
    registration_status: string;
    provider_project_id?: string | null;
    authority?: string | null;
    project_type?: string | null;
    address?: string | null;
    locality?: string | null;
    pincode?: string | null;
    district?: JsonValue;
    state_metadata?: JsonValue;
    town?: JsonValue;
    village?: JsonValue;
    survey_numbers?: JsonValue;
    units?: number | null;
    area_sqm?: number | null;
    unit_inventory?: JsonValue[] | null;
    court_cases?: JsonValue[] | null;
    other?: JsonValue;
    source?: {
      read_on?: string | null;
      url?: string | null;
      note?: string | null;
    };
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
  retrieved_at?: string;
  provider_response_status?: number | null;
  saved: boolean;
  persistence_status?: string;
  raw_provider_response?: Record<string, JsonValue>;
  source_read_at?: string | null;
  data_age_seconds?: number | null;
  verification_history?: Record<string, JsonValue>[];
  official_source_url: string;
};

function hasValue(value: JsonValue | undefined): boolean {
  if (value === undefined || value === null || value === "") return false;
  if (Array.isArray(value)) return value.length > 0;
  if (typeof value === "object") return Object.keys(value).length > 0;
  return true;
}

function labelFor(key: string): string {
  return key
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function safeExternalUrl(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" ? url.href : null;
  } catch {
    return null;
  }
}

function ReadableValue({ value }: { value: JsonValue | undefined }) {
  if (value === undefined || value === null || value === "") {
    return <span className="text-[#829087]">Not available in source</span>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span>None supplied</span>;
    return (
      <ul className="mt-1 list-inside list-disc space-y-1">
        {value.map((item, index) => (
          <li key={index}>
            <ReadableValue value={item} />
          </li>
        ))}
      </ul>
    );
  }
  if (typeof value === "object") {
    const entries = Object.entries(value);
    if (entries.length === 0) return <span>None supplied</span>;
    return (
      <details className="mt-1">
        <summary className="min-h-8 cursor-pointer text-sm font-medium text-[#1d5b48]">
          {entries.length} fields
        </summary>
        <dl className="mt-2 grid gap-2 border-l border-[#dce4df] pl-3 sm:grid-cols-2">
          {entries.map(([key, child]) => (
            <div key={key} className="min-w-0">
              <dt className="text-xs text-[#718078]">{labelFor(key)}</dt>
              <dd className="mt-0.5 break-words text-sm text-[#29463d]">
                <ReadableValue value={child} />
              </dd>
            </div>
          ))}
        </dl>
      </details>
    );
  }
  return <span>{String(value)}</span>;
}

function Field({
  label,
  value,
}: {
  label: string;
  value: JsonValue | undefined;
}) {
  return (
    <div className="min-w-0 rounded-xl bg-white/75 p-4">
      <dt className="text-xs text-[#718078]">{label}</dt>
      <dd className="mt-1 break-words text-sm font-medium text-[#29463d]">
        <ReadableValue value={value} />
      </dd>
    </div>
  );
}

function DataSection({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <section className="mt-5 rounded-2xl bg-white/55 p-4 sm:p-5">
      <h3 className="mb-3 text-sm font-semibold text-[#29463d]">{title}</h3>
      {children}
    </section>
  );
}

function ReadableData({ value }: { value: JsonValue | undefined }) {
  return <ReadableValue value={value} />;
}

export function ProjectResult({
  result,
  officialSearchUrl,
}: {
  result: VerificationResponse;
  officialSearchUrl: string;
}) {
  const { project } = result;
  const locationFields: [string, JsonValue | undefined][] = [
    ["Address", project.address],
    ["Locality", project.locality],
    ["Pincode", project.pincode],
    ["District", project.district],
    ["State", project.state_metadata ?? project.state],
    ["Town", project.town],
    ["Village", project.village],
  ];
  const timelineFields: [string, JsonValue | undefined][] = [
    ["Registered on", project.registration_date],
    ["Start date", project.start_date],
    ["Original completion", project.completion_date],
    ["Revised completion", project.revised_completion_date],
  ];
  const sourceReadAt = result.source_read_at ?? project.source?.read_on ?? null;
  const providerSourceUrl = safeExternalUrl(project.source?.url);
  const inventory = project.unit_inventory;
  const history = result.verification_history ?? [];

  return (
    <div aria-live="polite">
      <div className="rounded-2xl bg-white p-5">
        <p className="text-xs text-[#718078]">Project overview · IPR-supplied data</p>
        <p className="mt-1 font-mono text-lg font-semibold text-[#183b32]">
          {project.rera_number}
        </p>
        <h2 className="mt-3 text-xl font-semibold text-[#183b32]">
          {project.project_name}
        </h2>
        <div className="mt-4 flex flex-wrap gap-2">
          <span className="rounded-full bg-[#fff0d6] px-3 py-1 text-xs font-semibold text-[#805c20]">
            {result.provider.is_mock ? "Fictional test data" : "India Property Register"}
          </span>
          <span className="rounded-full bg-[#eef2ee] px-3 py-1 text-xs font-medium text-[#52655c]">
            {project.registration_status || "Unknown"}
          </span>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-3">
          <Field label="Authority" value={project.authority} />
          <Field label="Project type" value={project.project_type} />
          <Field label="Provider project ID" value={project.provider_project_id} />
        </dl>
      </div>

      <DataSection title="Promoter details">
        <Field label="Promoter" value={project.promoter_name} />
      </DataSection>

      <DataSection title="Registration timeline">
        <dl className="grid grid-cols-2 gap-3">
          {timelineFields.map(([label, value]) => (
            <Field key={label} label={label} value={value} />
          ))}
        </dl>
      </DataSection>

      {locationFields.some(([, value]) => hasValue(value)) && (
        <DataSection title="Project location">
          <dl className="grid gap-3 sm:grid-cols-2">
            {locationFields.map(([label, value]) => (
              <Field key={label} label={label} value={value} />
            ))}
          </dl>
        </DataSection>
      )}

      {hasValue(project.survey_numbers) && (
        <DataSection title="Land information">
          <Field label="Survey numbers" value={project.survey_numbers} />
        </DataSection>
      )}

      {project.court_cases && project.court_cases.length > 0 && (
        <DataSection title="IPR-linked promoter court records">
          <p className="mb-3 text-xs leading-5 text-[#718078]">
            These are provider-linked records, not a legal finding or assessment.
          </p>
          <ReadableData value={project.court_cases} />
        </DataSection>
      )}

      <DataSection title="Project statistics">
        <dl className="grid grid-cols-2 gap-3">
          <Field label="Total units" value={project.units} />
          <Field label="Area (sq. m.)" value={project.area_sqm} />
        </dl>
      </DataSection>

      <DataSection title="Unit inventory">
        {inventory && inventory.length > 0 ? (
          <div className="space-y-3">
            {inventory.map((item, index) => {
              const label =
                typeof item === "object" && item !== null && !Array.isArray(item)
                  ? item.type ?? item.kind ?? `Inventory item ${index + 1}`
                  : `Inventory item ${index + 1}`;
              return (
                <details className="rounded-xl bg-white/80 p-4" key={index}>
                  <summary className="min-h-8 cursor-pointer text-sm font-semibold text-[#29463d]">
                    {String(label)}
                  </summary>
                  <ReadableData value={item} />
                </details>
              );
            })}
          </div>
        ) : (
          <p className="text-sm text-[#718078]">Not available in source</p>
        )}
      </DataSection>

      {hasValue(project.other) && (
        <DataSection title="Additional filing · promoter/source-provided">
          <details>
            <summary className="min-h-8 cursor-pointer text-sm font-medium text-[#1d5b48]">
              Expand additional filing fields
            </summary>
            <ReadableData value={project.other} />
          </details>
        </DataSection>
      )}

      <DataSection title="Source information">
        <dl className="grid gap-3 sm:grid-cols-2">
          <Field label="Provider" value={result.provider.name} />
          <Field label="Source read date" value={sourceReadAt} />
          <Field label="Retrieved at" value={result.retrieved_at ?? result.verified_at} />
          <Field
            label="Provider HTTP status"
            value={result.provider_response_status}
          />
          <Field label="Data age (seconds)" value={result.data_age_seconds} />
        </dl>
        <p className="mt-3 text-xs leading-5 text-[#718078]">
          {result.provider.source_description} Provider-supplied fields are not
          represented as independently verified.
        </p>
        {providerSourceUrl && (
          <a
            className="mt-3 inline-flex min-h-10 items-center text-sm font-medium text-[#1d5b48] underline"
            href={providerSourceUrl}
            rel="noreferrer"
            target="_blank"
          >
            Open provider source record
          </a>
        )}
        {project.source?.note && (
          <p className="mt-2 rounded-lg bg-white/80 p-3 text-sm text-[#52655c]">
            {project.source.note}
          </p>
        )}
        {result.evidence.length > 0 && (
          <ul className="mt-3 space-y-2">
            {result.evidence.map((evidence) => {
              const evidenceUrl = safeExternalUrl(evidence.source_url);
              return (
                <li
                  className="rounded-lg bg-white/80 p-3 text-sm text-[#52655c]"
                  key={`${evidence.source_name}-${evidence.retrieved_at}`}
                >
                  {evidenceUrl ? (
                    <a
                      className="font-medium text-[#1d5b48] underline"
                      href={evidenceUrl}
                      rel="noreferrer"
                      target="_blank"
                    >
                      {evidence.source_name}
                    </a>
                  ) : (
                    evidence.source_name
                  )}
                </li>
              );
            })}
          </ul>
        )}
        <a
          className="mt-2 inline-flex min-h-10 items-center text-sm font-medium text-[#1d5b48] underline"
          href={result.official_source_url || officialSearchUrl}
          rel="noreferrer"
          target="_blank"
        >
          Check the official MahaRERA register
        </a>
      </DataSection>

      {result.checks.length > 0 && (
        <DataSection title="Verification findings">
          <ul className="space-y-3">
            {result.checks.map((check) => (
              <li className="rounded-xl bg-white/80 p-4" key={check.check_name}>
                <p className="text-sm font-semibold text-[#29463d]">
                  {labelFor(check.check_name)} · {check.passed ? "Passed" : "Not confirmed"}
                </p>
                <p className="mt-1 text-xs leading-5 text-[#718078]">{check.details}</p>
              </li>
            ))}
          </ul>
        </DataSection>
      )}

      {history.length > 0 && (
        <DataSection title="Verification history">
          <ul className="space-y-2">
            {history.map((run, index) => (
              <li
                className="rounded-xl bg-white/80 p-4"
                key={String(run.id ?? `${run.verified_at}-${index}`)}
              >
                <p className="text-sm font-semibold text-[#29463d]">
                  {String(run.status ?? "Unknown status")} · {String(run.provider_name ?? "Unknown provider")}
                </p>
                <p className="mt-1 text-xs text-[#718078]">
                  Retrieved: {String(run.retrieved_at ?? run.verified_at ?? "Not available")}
                </p>
                {run.provider_error && (
                  <p className="mt-1 text-xs text-[#923f31]">
                    {String(run.provider_error)}
                  </p>
                )}
              </li>
            ))}
          </ul>
        </DataSection>
      )}

      {result.raw_provider_response && (
        <details className="mt-5 rounded-2xl border border-[#dce4df] bg-white/75 p-4">
          <summary className="min-h-10 cursor-pointer text-sm font-semibold text-[#29463d]">
            Technical data · original provider response
          </summary>
          <pre className="mt-3 max-h-96 overflow-auto rounded-lg bg-[#f7f8f4] p-4 text-xs leading-5 text-[#52655c]">
            {JSON.stringify(result.raw_provider_response, null, 2)}
          </pre>
        </details>
      )}

      <p className="mt-4 break-all font-mono text-[10px] text-[#718078]">
        Verification run: {result.verification_run_id} · Persistence:{" "}
        {result.persistence_status ?? (result.saved ? "saved" : "not saved")}
      </p>
    </div>
  );
}
