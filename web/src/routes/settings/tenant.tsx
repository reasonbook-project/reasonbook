// Copyright 2026 Data Visuals LLC
// SPDX-License-Identifier: Apache-2.0

import { createRoute, redirect } from "@tanstack/react-router";

import { rootRoute } from "../__root";

/**
 * /settings/tenant → /settings/profile
 *
 * Reasonbook is single-agency: exactly one federal agency runs the app,
 * so there is no per-institution config page. The route survives only
 * as a redirect so any deep links land somewhere coherent.
 */
export const settingsTenantRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/settings/tenant",
  beforeLoad: () => {
    throw redirect({ to: "/settings/profile", replace: true });
  },
  component: () => null,
});
