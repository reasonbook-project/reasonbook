// Copyright 2026 Data Visuals LLC
// SPDX-License-Identifier: Apache-2.0

import { apiFetch } from "./client";

export type WorkflowSummary = {
  id: string;
  name: string;
  description: string;
  icon: string | null;
  color: string | null;
  version: string;
};

export type WorkflowAction = {
  id: string;
  name: string;
  description?: string | null;
  authority_required: string;
  deadline?: string | null;
  impact: "critical" | "high" | "medium" | "low";
};

export type WorkflowDecisionType = {
  id: string;
  name: string;
  description?: string | null;
  category?: string | null;
  priority?: string;
  sla_hours?: number | null;
  default_owner_role?: string | null;
  available_actions: WorkflowAction[];
  outcome_metrics: string[];
  payload_schema?: Record<string, unknown> | null;
  oversight_evidence_eligible: boolean;
  // Phase 7.5 Gate 6 — opt-in to human-originated creation. Default false.
  // authoring_authority_level names a role declared on the workflow's
  // authority_levels (not an ordinal).
  manually_creatable: boolean;
  authoring_authority_level: string | null;
};

export type WorkflowAuthorityLevel = {
  id: string;
  name: string;
  level: number;
  can_approve: string[];
  limits?: Record<string, unknown> | null;
};

export type WorkflowConfig = {
  workflow: WorkflowSummary;
  metrics: { id: string; name: string; description?: string | null }[];
  decision_types: WorkflowDecisionType[];
  authority_levels: WorkflowAuthorityLevel[];
  // Other YAML sections — we type the ones the frontend reads.
  [key: string]: unknown;
};

export function listWorkflows(): Promise<{ workflows: WorkflowSummary[] }> {
  return apiFetch<{ workflows: WorkflowSummary[] }>("/api/workflows");
}

export function getWorkflowConfig(workflowId: string): Promise<WorkflowConfig> {
  return apiFetch<WorkflowConfig>(`/api/workflows/${workflowId}/config`);
}

export function schemaExportUrl(
  workflowId: string,
  format: "yaml" | "json",
): string {
  return `/api/workflows/${workflowId}/schema/export?format=${format}`;
}

/**
 * Aggregated multi-workflow catalog export URL. Pass an empty
 * `workflowIds` to export all the user's entitled workflows; pass a
 * subset to filter. The backend silently drops unentitled or unknown
 * ids per the catalog spec — partial views are expected.
 */
export function catalogExportUrl(
  workflowIds: readonly string[],
  format: "yaml" | "json",
): string {
  const base = `/api/catalog/export?format=${format}`;
  if (workflowIds.length === 0) return base;
  return `${base}&workflow_ids=${workflowIds.join(",")}`;
}
