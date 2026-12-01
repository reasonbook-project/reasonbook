// Copyright 2026 Data Visuals LLC
// SPDX-License-Identifier: Apache-2.0

import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { useHelpStore } from "@/stores/help";

import { HelpDrawer } from "./HelpDrawer";

describe("HelpDrawer", () => {
  beforeEach(() => {
    // Open the drawer to the index for each test. Individual tests
    // override via useHelpStore.setState when they need a different
    // entry point.
    useHelpStore.setState({ open: true, articleId: null });
  });

  afterEach(() => {
    // Drawer mounts a Provider/Portal — make sure each test starts clean.
    useHelpStore.setState({ open: false, articleId: null });
    document.body.innerHTML = "";
  });

  it("renders empty state when no articles match search", () => {
    render(<HelpDrawer />);
    fireEvent.change(screen.getByPlaceholderText(/Search help/i), {
      target: { value: "zzzzzzzzzzz" },
    });
    expect(screen.getByText(/No articles match/i)).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /send feedback/i }),
    ).not.toBeInTheDocument();
  });

  it("clears store state when the X button is clicked", () => {
    render(<HelpDrawer />);
    fireEvent.click(screen.getByRole("button", { name: /Close help/i }));
    expect(useHelpStore.getState().open).toBe(false);
    expect(useHelpStore.getState().articleId).toBeNull();
  });
});
