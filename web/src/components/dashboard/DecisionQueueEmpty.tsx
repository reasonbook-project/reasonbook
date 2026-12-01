// Copyright 2026 Data Visuals LLC
// SPDX-License-Identifier: Apache-2.0

/**
 * "All clear" empty state for the queue drawer.
 *
 * Shown when status=at_risk and total_count=0. Three stats from the queue
 * endpoint's posture_context payload anchor it. "Show all open decisions"
 * widens to status=open (handled by the parent).
 */

import { cn } from "@/lib/cn";

import type { PostureContext } from "@/api/decisionQueue";

export type DecisionQueueEmptyProps = {
  posture: PostureContext;
  onShowAllOpen: () => void;
};

export function DecisionQueueEmpty({
  posture,
  onShowAllOpen,
}: DecisionQueueEmptyProps) {
  const headline = "All clear";
  const subhead = "Nothing at risk right now. Here's where the agency sits at this moment.";
  return (
    <div className="flex flex-1 flex-col items-center justify-center px-6 py-12 text-center">
      {/* Teal check icon — 56px circle. Decorative; aria-hidden so screen
          readers go straight to the headline. */}
      <div
        aria-hidden="true"
        className="grid h-14 w-14 place-items-center rounded-full bg-teal-50 text-teal-700"
      >
        <svg
          width="28"
          height="28"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <polyline points="20 6 9 17 4 12" />
        </svg>
      </div>

      <h3 className="mt-4 text-[18px] font-medium text-ink">{headline}</h3>
      <p className="mt-2 max-w-[320px] text-[13px] text-ink-soft">{subhead}</p>

      <dl className="mt-6 grid grid-cols-3 gap-4 text-left">
        <Stat
          value={String(posture.open_count)}
          label="Open"
          intent="neutral"
        />
        <Stat
          value={
            posture.avg_cycle_days !== null
              ? `${posture.avg_cycle_days.toFixed(1)}d`
              : "—"
          }
          label="Avg cycle"
          intent="neutral"
        />
        <Stat
          value={String(posture.upcoming_count_48h)}
          label="SLA <48h"
          intent={posture.upcoming_count_48h > 0 ? "warning" : "neutral"}
        />
      </dl>

      <button
        type="button"
        onClick={onShowAllOpen}
        className={cn(
          "mt-7 inline-flex items-center gap-1.5 rounded-md border border-rule px-3 py-1.5",
          "text-[13px] font-medium text-ink transition-colors",
          "hover:bg-rule-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-navy",
        )}
      >
        Show all open decisions
        <span aria-hidden="true">→</span>
      </button>
    </div>
  );
}

function Stat({
  value,
  label,
  intent,
}: {
  value: string;
  label: string;
  intent: "neutral" | "warning";
}) {
  return (
    <div className="flex flex-col items-center">
      <dd
        className={cn(
          "text-[22px] font-medium tabular-nums",
          intent === "warning" ? "text-amber-700" : "text-ink",
        )}
      >
        {value}
      </dd>
      <dt className="mt-1 text-[10px] uppercase tracking-[0.08em] text-ink-faint">
        {label}
      </dt>
    </div>
  );
}
