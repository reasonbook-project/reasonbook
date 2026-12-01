// Copyright 2026 Data Visuals LLC
// SPDX-License-Identifier: Apache-2.0

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type OversightEvidenceLink,
  type CommitteeAction,
  type CreateEvidenceBody,
  type RecordCommitteeActionBody,
  type SupersedeEvidenceBody,
  createOversightEvidence,
  listOversightEvidence,
  listOversightCycles,
  listCycleFindings,
  recordCommitteeAction,
  supersedeOversightEvidence,
} from "@/api/oversight";
import { ApiError } from "@/api/client";

const OVERSIGHT_KEY = "oversight" as const;

export function useOversightCycles(
  status?: "planned" | "active" | "concluded",
  options?: { enabled?: boolean },
) {
  return useQuery({
    queryKey: [OVERSIGHT_KEY, "cycles", status ?? "all"],
    queryFn: () => listOversightCycles(status),
    // Cycle status flips on calendar boundaries (a daily auto-transition
    // job moves planned→active and active→concluded). 60s stale window is
    // fine for inspection; cycles don't churn the way decisions do.
    staleTime: 60_000,
    enabled: options?.enabled ?? true,
  });
}

export function useOversightCycleFindings(cycleId: string | undefined) {
  return useQuery({
    queryKey: [OVERSIGHT_KEY, "cycle-findings", cycleId],
    queryFn: () => listCycleFindings(cycleId as string),
    enabled: Boolean(cycleId),
    staleTime: 30_000,
  });
}

export function useOversightEvidence(oversightDecisionId: string | undefined) {
  return useQuery({
    queryKey: [OVERSIGHT_KEY, "evidence", oversightDecisionId],
    queryFn: () => listOversightEvidence(oversightDecisionId as string),
    enabled: Boolean(oversightDecisionId),
    staleTime: 5_000,
  });
}

export function useCreateOversightEvidence() {
  const qc = useQueryClient();
  return useMutation<
    OversightEvidenceLink,
    ApiError,
    { oversightDecisionId: string; body: CreateEvidenceBody }
  >({
    mutationFn: ({ oversightDecisionId, body }) =>
      createOversightEvidence(oversightDecisionId, body),
    onSuccess: (_d, { oversightDecisionId }) => {
      void qc.invalidateQueries({ queryKey: [OVERSIGHT_KEY, "evidence", oversightDecisionId] });
    },
  });
}

export function useSupersedeOversightEvidence(oversightDecisionId: string) {
  const qc = useQueryClient();
  return useMutation<
    { superseded: OversightEvidenceLink; replacement: OversightEvidenceLink | null },
    ApiError,
    { linkId: string; body?: SupersedeEvidenceBody }
  >({
    mutationFn: ({ linkId, body }) => supersedeOversightEvidence(linkId, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: [OVERSIGHT_KEY, "evidence", oversightDecisionId] });
    },
  });
}

/** Record a committee action against an oversight decision. Writes a `decision_events`
 *  row server-side; the action label drives the CommitteeStage rendering. The
 *  hook invalidates the events query so the new row surfaces immediately. */
export function useRecordCommitteeAction(oversightDecisionId: string) {
  const qc = useQueryClient();
  return useMutation<
    { ok: boolean; action: CommitteeAction },
    ApiError,
    RecordCommitteeActionBody
  >({
    mutationFn: (body) => recordCommitteeAction(oversightDecisionId, body),
    onSuccess: () => {
      void qc.invalidateQueries({
        queryKey: ["decisions", "events", oversightDecisionId],
      });
      void qc.invalidateQueries({
        queryKey: ["decisions", "detail", oversightDecisionId],
      });
    },
  });
}
