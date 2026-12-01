// Copyright 2026 Data Visuals LLC
// SPDX-License-Identifier: Apache-2.0

import { type PayloadViewProps } from "..";

/**
 * Oversight-specific payload visualiser.
 *
 * Oversight payloads carry strategic-decision substance — the program or
 * recipient at stake, the finding or report being answered, amounts and
 * dates, and the governance path. Fields vary across the oversight
 * decision types (see the payload_schema blocks in
 * reasonbook/workflows/10-oversight/config.yaml); this view renders
 * whatever's present, falling back gracefully when fields are absent.
 */
export function OversightPayloadView({ decision }: PayloadViewProps) {
  const payload = (decision.decision_payload ??
    decision.trigger_data ??
    {}) as Record<string, unknown>;

  const rows: Array<{ label: string; value: React.ReactNode }> = [];
  for (const [key, label] of TEXT_FIELDS) {
    const value = stringish(payload[key]);
    if (value) rows.push({ label, value: value.replace(/_/g, " ") });
  }
  const scopePrograms = Array.isArray(payload.scope_programs)
    ? (payload.scope_programs as unknown[]).filter((v): v is string => typeof v === "string")
    : [];
  if (scopePrograms.length > 0) {
    rows.push({ label: "Programs in scope", value: scopePrograms.join(", ") });
  }
  if (typeof payload.amount_at_stake_usd === "number") {
    rows.push({
      label: "Amount at stake",
      value: <span className="font-mono">${formatNumber(payload.amount_at_stake_usd)}</span>,
    });
  }
  if (typeof payload.target_reduction_bps === "number") {
    rows.push({
      label: "Target reduction",
      value: <span className="font-mono">{payload.target_reduction_bps} bps</span>,
    });
  }
  if (typeof payload.recommendation_count === "number") {
    rows.push({
      label: "Recommendations",
      value: <span className="font-mono">{payload.recommendation_count}</span>,
    });
  }
  for (const [key, label] of DATE_FIELDS) {
    const value = stringish(payload[key]);
    if (value) rows.push({ label, value: <span className="font-mono">{formatDate(value)}</span> });
  }

  const rationale = stringish(payload.primary_rationale) ?? stringish(payload.rationale);

  const governancePath = Array.isArray(payload.governance_path)
    ? (payload.governance_path as Array<Record<string, unknown>>)
    : [];

  if (rows.length === 0 && !rationale && governancePath.length === 0) {
    return (
      <p className="text-body-sm text-ink-muted">
        No structured oversight payload captured for this decision yet.
      </p>
    );
  }

  return (
    <dl className="grid grid-cols-[180px_1fr] gap-x-4 gap-y-3 text-body-sm">
      {rows.map(({ label, value }) => (
        <Row key={label} label={label}>
          <span>{value}</span>
        </Row>
      ))}
      {rationale && (
        <Row label="Rationale">
          <p className="italic text-ink">{rationale}</p>
        </Row>
      )}
      {governancePath.length > 0 && (
        <Row label="Governance path">
          <ul className="space-y-1">
            {governancePath.map((step, idx) => {
              const action = stringish(step.action);
              const stepDate = stringish(step.date);
              return (
              <li key={idx} className="text-body-sm">
                <span className="font-mono text-[11px] text-ink-faint">
                  {stringish(step.body)?.replace(/_/g, " ")}
                </span>
                {action && (
                  <>
                    {" "}
                    <span>{action}</span>
                  </>
                )}
                {stepDate && (
                  <span className="text-ink-muted">
                    {" "}
                    · {formatDate(stepDate)}
                  </span>
                )}
              </li>
              );
            })}
          </ul>
        </Row>
      )}
    </dl>
  );
}

/** Free-text / enum payload fields, in display order. */
const TEXT_FIELDS: ReadonlyArray<readonly [string, string]> = [
  ["program_id", "Program"],
  ["recipient", "Recipient"],
  ["archetype", "Archetype"],
  ["finding_id", "Finding"],
  ["report_id", "Report"],
  ["fiscal_year", "Fiscal year"],
  ["action_type", "Action type"],
  ["response_type", "Response type"],
  ["inquiry_type", "Inquiry type"],
  ["change_type", "Change type"],
  ["adjustment_type", "Adjustment type"],
  ["limit_direction", "Limit direction"],
  ["regulatory_path", "Regulatory path"],
  ["committee", "Committee"],
  ["scope", "Scope"],
  ["trigger", "Trigger"],
  ["corrective_action", "Corrective action"],
];

const DATE_FIELDS: ReadonlyArray<readonly [string, string]> = [
  ["due_date", "Due date"],
  ["target_close_date", "Target close"],
];

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-tracked uppercase text-ink-soft">
        {label}
      </dt>
      <dd className="text-ink">{children}</dd>
    </>
  );
}

function stringish(value: unknown): string | null {
  if (typeof value === "string" && value.length > 0) return value;
  return null;
}

function formatNumber(value: number): string {
  return value.toLocaleString();
}

function formatDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString();
}
