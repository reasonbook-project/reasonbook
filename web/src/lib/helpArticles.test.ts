// Copyright 2026 Data Visuals LLC
// SPDX-License-Identifier: Apache-2.0

// Tests for the help-corpus loader + search infrastructure. The boot-
// time validation paths (bad surface, missing title, id/path mismatch,
// dangling related ref) can't be unit-tested without mocking the glob
// — they're exercised every time the module loads, which means every
// pnpm dev / pnpm build / pnpm test catches a regression.

import { describe, expect, it } from "vitest";

import {
  HELP_ARTICLES,
  HELP_SURFACE_ORDER,
  groupArticles,
  searchArticles,
} from "@/lib/helpArticles";

describe("help corpus loader", () => {
  it("parses frontmatter — every article has id, title, surface, body", () => {
    for (const a of HELP_ARTICLES) {
      expect(a.id).toMatch(/^[a-z0-9-]+\/[a-z0-9-]+$/);
      expect(a.title.length).toBeGreaterThan(0);
      expect(HELP_SURFACE_ORDER).toContain(a.surface);
      expect(a.body.length).toBeGreaterThan(0);
    }
  });

  it("groupArticles preserves HELP_SURFACE_ORDER", () => {
    const groups = groupArticles(HELP_ARTICLES);
    const surfaceSeq = groups.map((g) => g.surface);
    // surfaceSeq is HELP_SURFACE_ORDER filtered to surfaces that have
    // at least one article. Each surface in surfaceSeq must appear in
    // the same relative order as in HELP_SURFACE_ORDER.
    const indices = surfaceSeq.map((s) => HELP_SURFACE_ORDER.indexOf(s));
    const sorted = [...indices].sort((a, b) => a - b);
    expect(indices).toEqual(sorted);
  });
});

describe("searchArticles (MiniSearch-backed)", () => {
  it("returns the full corpus when the query is empty", () => {
    expect(searchArticles("").length).toBe(HELP_ARTICLES.length);
    expect(searchArticles("   ").length).toBe(HELP_ARTICLES.length);
  });

  it("returns empty for a query that matches nothing", () => {
    expect(searchArticles("zzzzzzzzzzzzz")).toEqual([]);
  });
});
