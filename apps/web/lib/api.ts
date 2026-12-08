export type UserRecord = {
  id: string;
  user_code: string;
  full_name: string;
  email: string;
  phone: string;
  user_category: string;
  address: string | null;
  overall_kyc_status: string;
  created_at: string;
};

export type KycDocument = {
  id: string;
  document_type: "aadhaar" | "pan" | "photo";
  original_filename: string;
  mime_type: string;
  file_size: number;
  document_status: string;
  ocr_status: "not_queued" | "queued" | "processing" | "completed" | "failed";
  ocr_error?: string | null;
  uploaded_at: string;
  expires_at: string;
  masked_identifier?: string | null;
};

export type DocumentOcrResult = {
  id: string;
  document_id: string;
  ocr_engine: string;
  detected_language: string;
  detected_document_type: string;
  extracted_text_redacted: string;
  text_regions: {
    page: number;
    text: string;
    confidence: number;
    x: number;
    y: number;
    width: number;
    height: number;
  }[];
  extracted_fields: Record<string, string>;
  reviewed_fields: Record<string, string>;
  confidence_score: number;
  field_confidence: Record<string, number>;
  processing_duration: number;
  processed_at: string;
  review_status: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
};

export type KycCase = {
  id: string;
  overall_status: string;
  aadhaar_status: string;
  pan_status: string;
  photo_status: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
};

export type KycAttempt = {
  id: string;
  document_type: string;
  provider_name: string;
  verification_status: string;
  failure_reason: string | null;
  sanitized_response: Record<string, unknown>;
  created_at: string;
};

export type KycOverview = {
  user: UserRecord;
  case: KycCase;
  documents: KycDocument[];
  attempts: KycAttempt[];
  consents: {
    id: string;
    verification_type: string;
    consent_given: boolean;
    consent_version: string;
    consent_timestamp: string;
    consent_withdrawn_at: string | null;
  }[];
};

export const apiBaseUrl = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"
).replace(/\/+$/, "");

export function getErrorMessage(payload: unknown, fallback: string): string {
  if (typeof payload === "object" && payload !== null && "detail" in payload) {
    let message: string;
    const detail = payload.detail;
    if (typeof detail === "string") {
      message = detail;
    } else if (Array.isArray(detail)) {
      message = detail
        .map((item) =>
          typeof item === "object" &&
          item !== null &&
          "msg" in item &&
          typeof item.msg === "string"
            ? item.msg
            : "Invalid request.",
        )
        .join(" ");
    } else {
      message = fallback;
    }
    const diagnostics = [
      "error_kind" in payload && typeof payload.error_kind === "string"
        ? payload.error_kind
        : null,
      "error_code" in payload && typeof payload.error_code === "string"
        ? payload.error_code
        : null,
    ].filter((value): value is string => value !== null);
    return diagnostics.length ? `${message} (${diagnostics.join(", ")})` : message;
  }
  return fallback;
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${apiBaseUrl}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });
  if (response.status === 204) return undefined as T;
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(
      getErrorMessage(payload, `Request failed (${response.status}).`),
    );
  }
  return payload as T;
}
