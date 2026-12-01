// Copyright 2026 Data Visuals LLC
// SPDX-License-Identifier: Apache-2.0

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { WorkflowConfig } from "@/api/workflows";

import { MetricsTab, DecisionTypesTab, AlertsTab } from "./tabs";

function makeCfg(overrides: Partial<WorkflowConfig>): WorkflowConfig {
  return {
    workflow: {
      id: "00-signal-vocabulary",
      name: "Signal vocabulary",
      description: "Grant-integrity workflow",
      icon: null,
      color: null,
      version: "1.0",
    },
    metrics: [],
    decision_types: [],
    authority_levels: [],
    upload: null,
    ...overrides,
  };
}

describe("schema tabs · workflow tag visibility", () => {
  it("MetricsTab omits the workflow tag when only one workflow is in view", () => {
    const cfg = makeCfg({
      metrics: [{ id: "dnp_match_count", name: "Do Not Pay matches" }],
    });
    render(<MetricsTab workflows={[cfg]} />);
    expect(screen.getByText("dnp_match_count")).toBeInTheDocument();
    // Workflow display name should not surface as a tag in single-cfg view.
    expect(screen.queryByText("Signal vocabulary")).toBeNull();
  });

  it("MetricsTab renders a workflow tag per item when multiple workflows are in view", () => {
    const sv = makeCfg({
      metrics: [{ id: "dnp_match_count", name: "Do Not Pay matches" }],
    });
    const ov = makeCfg({
      workflow: {
        ...sv.workflow,
        id: "10-oversight",
        name: "Oversight",
      },
      metrics: [{ id: "oig_findings_open", name: "Open OIG findings" }],
    });
    render(<MetricsTab workflows={[sv, ov]} />);
    expect(screen.getByText("Signal vocabulary")).toBeInTheDocument();
    expect(screen.getByText("Oversight")).toBeInTheDocument();
  });
});

describe("schema tabs · aggregation", () => {
  it("AlertsTab combines alert categories from every workflow in view", () => {
    const sv = makeCfg({
      alert_categories: [
        { id: "duplicate_payment", name: "Duplicate payment", description: null, color: null },
      ],
    });
    const ov = makeCfg({
      workflow: { ...sv.workflow, id: "10-oversight", name: "Oversight" },
      alert_categories: [
        { id: "gao_finding", name: "GAO finding", description: null, color: null },
      ],
    });
    render(<AlertsTab workflows={[sv, ov]} />);
    expect(screen.getByText("duplicate_payment")).toBeInTheDocument();
    expect(screen.getByText("gao_finding")).toBeInTheDocument();
  });

  it("DecisionTypesTab is empty-state when no decision types exist across workflows", () => {
    render(<DecisionTypesTab workflows={[makeCfg({})]} />);
    expect(
      screen.getByText("No decision types defined."),
    ).toBeInTheDocument();
  });
});

describe("schema tabs · search filter", () => {
  it("MetricsTab filters by substring across name/id/description/category", () => {
    const cfg = makeCfg({
      metrics: [
        { id: "dnp_match_count", name: "Do Not Pay matches" },
        { id: "oig_referral_count", name: "OIG referrals" },
        { id: "alert_disposition_rate", name: "Alert disposition rate" },
      ],
    });
    render(<MetricsTab workflows={[cfg]} query="dnp" />);
    expect(screen.getByText("dnp_match_count")).toBeInTheDocument();
    expect(screen.queryByText("oig_referral_count")).toBeNull();
    expect(screen.queryByText("alert_disposition_rate")).toBeNull();
  });

  it("MetricsTab shows the no-matches state with a clear-search action", () => {
    const cfg = makeCfg({
      metrics: [{ id: "dnp_match_count", name: "Do Not Pay matches" }],
    });
    const onClearSearch = vi.fn();
    render(
      <MetricsTab
        workflows={[cfg]}
        query="zzz_nonexistent"
        onClearSearch={onClearSearch}
      />,
    );
    expect(
      screen.getByText(/No items match/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Clear search/ }));
    expect(onClearSearch).toHaveBeenCalled();
  });

  it("MetricsTab dimension chips populate from items + filter on toggle", () => {
    const cfg = makeCfg({
      metrics: [
        { id: "a", name: "A", category: "oig_referral" } as never,
        { id: "b", name: "B", category: "due_diligence" } as never,
        { id: "c", name: "C", category: "oig_referral" } as never,
      ],
    });
    const onDimsChange = vi.fn();
    render(
      <MetricsTab
        workflows={[cfg]}
        activeDims={["oig_referral"]}
        onDimsChange={onDimsChange}
      />,
    );
    // Active chip rendered with aria-pressed
    const oigChip = screen.getByRole("button", { name: /OIG_REFERRAL/ });
    expect(oigChip).toHaveAttribute("aria-pressed", "true");
    // Items B (due_diligence) is filtered out, A and C survive
    expect(screen.getByText("a")).toBeInTheDocument();
    expect(screen.getByText("c")).toBeInTheDocument();
    expect(screen.queryByText("b")).toBeNull();
    // Toggling fires the callback with the filtered set
    fireEvent.click(oigChip);
    expect(onDimsChange).toHaveBeenCalledWith([]);
  });

  it("AlertsTab filters by query and has no dimension chips (alerts have no sub-category)", () => {
    const cfg = makeCfg({
      alert_categories: [
        {
          id: "duplicate_payment",
          name: "Duplicate payment",
          description: null,
          color: null,
        },
        {
          id: "gao_finding",
          name: "GAO finding",
          description: null,
          color: null,
        },
      ],
    });
    render(<AlertsTab workflows={[cfg]} query="dupl" />);
    expect(screen.getByText("duplicate_payment")).toBeInTheDocument();
    expect(screen.queryByText("gao_finding")).toBeNull();
    // No dimension chips render — the chip row component returns null
    // when `available` is empty.
    expect(screen.queryByRole("button", { name: /Clear all/ })).toBeNull();
  });

  it("Showing-X-of-Y count appears only when the filter is narrowing", () => {
    const cfg = makeCfg({
      metrics: [
        { id: "a", name: "A" },
        { id: "b", name: "B" },
        { id: "c", name: "C" },
      ],
    });
    // Unfiltered — count line should be suppressed
    const { rerender } = render(<MetricsTab workflows={[cfg]} />);
    expect(screen.queryByText(/Showing/)).toBeNull();
    // Filtered — count line surfaces
    rerender(<MetricsTab workflows={[cfg]} query="a" />);
    expect(screen.getByText(/Showing 1 of 3/)).toBeInTheDocument();
  });
});
