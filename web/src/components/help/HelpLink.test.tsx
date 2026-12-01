// Copyright 2026 Data Visuals LLC
// SPDX-License-Identifier: Apache-2.0

import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useHelpStore } from "@/stores/help";

import { HelpLink } from "./HelpLink";

describe("HelpLink", () => {
  beforeEach(() => {
    useHelpStore.setState({ open: false, articleId: null });
  });

  afterEach(() => {
    useHelpStore.setState({ open: false, articleId: null });
  });

  it("opens the help drawer to the requested article when clicked (link variant)", () => {
    render(<HelpLink topic="decisions/finalize" />);
    expect(useHelpStore.getState().open).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: /Need help/i }));
    expect(useHelpStore.getState().open).toBe(true);
    expect(useHelpStore.getState().articleId).toBe("decisions/finalize");
  });

  it("honours a custom label on the link variant", () => {
    render(
      <HelpLink topic="inbox/scope-density-toggles" label="Which toggle is which?" />,
    );
    expect(
      screen.getByRole("button", { name: /Which toggle is which/i }),
    ).toBeInTheDocument();
  });

  it("honours a custom ariaLabel on the icon variant", () => {
    render(
      <HelpLink
        topic="oversight/link-evidence"
        variant="icon"
        ariaLabel="About evidence linkage"
      />,
    );
    expect(
      screen.getByRole("button", { name: /About evidence linkage/i }),
    ).toBeInTheDocument();
  });

  describe("popover variant", () => {
    it("'View full article' calls onLaunchFullArticle AND dispatches the drawer", () => {
      const onLaunch = vi.fn();
      render(
        <HelpLink
          topic="inbox/create-decision-manually"
          variant="popover"
          onLaunchFullArticle={onLaunch}
        />,
      );
      fireEvent.click(screen.getByRole("button"));
      fireEvent.click(screen.getByRole("button", { name: /View full article/i }));
      expect(onLaunch).toHaveBeenCalledTimes(1);
      expect(useHelpStore.getState().open).toBe(true);
      expect(useHelpStore.getState().articleId).toBe(
        "inbox/create-decision-manually",
      );
    });
  });
});
