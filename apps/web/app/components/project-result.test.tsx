import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import {
  ProjectResult,
  type VerificationResponse,
} from "./project-result";

const partialResult: VerificationResponse = {
  verification_run_id: "run-test",
  status: "completed",
  project: {
    rera_number: "P52100012345",
    state: "Maharashtra",
    project_name: "Documented example project",
    promoter_name: null,
    registration_date: null,
    completion_date: null,
    registration_status: "unknown",
    unit_inventory: null,
    other: null,
  },
  provider: {
    name: "india-property-register",
    is_mock: false,
    source_description: "Independent provider; not official.",
  },
  checks: [],
  evidence: [],
  verified_at: "2026-12-07T00:00:00Z",
  saved: true,
  raw_provider_response: {
    other: null,
    future_field: { preserved: true },
  },
  official_source_url: "https://www.maharera.maharashtra.gov.in/projects-search-result",
};

describe("ProjectResult optional IPR fields", () => {
  it("labels unavailable fields and omits empty land and filing sections", () => {
    const markup = renderToStaticMarkup(
      createElement(ProjectResult, {
        result: partialResult,
        officialSearchUrl:
          "https://www.maharera.maharashtra.gov.in/projects-search-result",
      }),
    );

    expect(markup).toContain("Not available in source");
    expect(markup).toContain("Unit inventory");
    expect(markup).not.toContain("Land information");
    expect(markup).not.toContain("Additional filing");
  });

  it("shows unknown fields from additional filing in the readable section", () => {
    const markup = renderToStaticMarkup(
      createElement(ProjectResult, {
        result: {
          ...partialResult,
          project: {
            ...partialResult.project,
            other: { filing: { future_field: "kept" } },
          },
        },
        officialSearchUrl:
          "https://www.maharera.maharashtra.gov.in/projects-search-result",
      }),
    );

    expect(markup).toContain("Additional filing");
    expect(markup).toContain("Future Field");
    expect(markup).toContain("kept");
    expect(markup).toContain("Technical data");
    expect(markup).toContain("future_field");
  });
});
