// Copyright 2026 Data Visuals LLC
// SPDX-License-Identifier: Apache-2.0

/**
 * The list body of the queue drawer.
 *
 * Renders:
 *   - "{totalCount} at risk" count line
 *   - Row list (or a thin loading skeleton + error message)
 *
 * Composes <DecisionQueueRow> for each decision. The drawer header lives
 * in <DecisionQueueDrawer>; this component owns only the body.
 */

import { DecisionQueueRow } from "./DecisionQueueRow";

import type { QueueDecision } from "@/api/decisionQueue";

export type DecisionQueueListProps = {
  decisions: QueueDecision[];
  totalCount: number;
  onSelectDecision: (decision: QueueDecision) => void;
  isLoading: boolean;
  errorMessage: string | null;
};

export function DecisionQueueList({
  decisions,
  totalCount,
  onSelectDecision,
  isLoading,
  errorMessage,
}: DecisionQueueListProps) {
  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <div className="border-b border-rule-soft bg-bg-warm px-4 py-2 text-[11px] uppercase tracking-[0.08em] text-ink-faint">
        {`${totalCount} at risk`}
      </div>

      {errorMessage ? (
        <div className="px-4 py-6 text-[13px] text-amber-800">
          Couldn't load the queue: {errorMessage}
        </div>
      ) : isLoading ? (
        <LoadingSkeleton />
      ) : (
        <div className="flex-1 overflow-y-auto">
          {decisions.map((d) => (
            <DecisionQueueRow
              key={d.id}
              decision={d}
              onSelect={onSelectDecision}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function LoadingSkeleton() {
  return (
    <div className="flex-1 space-y-2 px-4 py-3" aria-busy="true" aria-live="polite">
      <span className="sr-only">Loading queue</span>
      {[0, 1, 2, 3].map((i) => (
        <div
          key={i}
          className="h-10 animate-pulse rounded bg-rule-soft/60"
          aria-hidden="true"
        />
      ))}
    </div>
  );
}
