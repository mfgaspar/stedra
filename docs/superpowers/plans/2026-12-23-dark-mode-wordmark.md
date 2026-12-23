# Dark-mode wordmark Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the Stedra wordmark legible in dark mode without changing its light-mode appearance, layout, or accessible name.

**Architecture:** Add a paired inverse-color SVG to the brand source and served public assets. The shared `Wordmark` component selects the existing or inverse SVG from the current `useTheme()` value; focused shell tests cover the switch and SVG contrast.

**Tech Stack:** React, TypeScript, SVG, Vitest, Testing Library.

**Spec:** [2026-12-23-dark-mode-wordmark-design.md](../specs/2026-12-23-dark-mode-wordmark-design.md)

## Global Constraints

- Preserve the original wordmark in light mode.
- In the dark-mode SVG, use light ink and retain the existing red accent.
- Preserve the link's accessible name, dimensions, and decorative Automate tag.
- Keep source and served geometry/fills aligned while preserving their existing root dimensions (`100%` in the design source and `3927×665` in the public asset).
- The shared `Wordmark` appears in the main top bar and connection header, across web and Electron.

## Review Focus

- **Explicit dark mode:** selecting Dark must use the inverse SVG; test the shared top-bar wordmark after the account-menu selection.
- **Return to light mode:** selecting Light must restore the original SVG; cover in the same toggle test.
- **Dark-surface legibility:** all non-accent artwork fills must have at least 3:1 contrast against `#101820`; parse the inverse SVG fills in a regression test.
- **Brand accent:** the inverse SVG must retain the existing red fill; assert it in the SVG regression test.
- **Connection header:** the shared component must select the inverse SVG on `/connect`; cover in the connection-screen test while preserving its existing accessible-name assertions.

---

### Task 1: Add a theme-aware wordmark

**Files:**
- Create: `design/brand/name-logo-dark.svg`
- Create: `app/public/name-logo-dark.svg`
- Modify: `app/src/shell/Wordmark.tsx`
- Test: `app/src/shell/__tests__/shell.test.tsx`
- Test: `app/src/features/connect/__tests__/ConnectScreen.test.tsx`
- Modify: `design/DESIGN.md`
- Modify: `design/brand/BRAND.md`

**Interfaces:**
- Consumes: `useTheme()` from `app/src/app/ThemeProvider.tsx`, returning `theme: 'light' | 'dark'`.
- Produces: `Wordmark` renders `/name-logo.svg` for light mode and `/name-logo-dark.svg` for dark mode. Its link remains named `Stedra`.

- [ ] **Step 1: Add a failing theme-switch regression test**

  Extend the existing shell appearance test to assert the original SVG in light mode, choose Dark from the account menu and assert `data-theme="dark"` plus `/name-logo-dark.svg`, then choose Light and assert `/name-logo.svg` is restored. Keep the existing `Stedra` accessible-name and Automate-tag assertions.

- [ ] **Step 2: Run the focused shell test and verify it fails**

  Run: `cd app && npm test -- src/shell/__tests__/shell.test.tsx`
  
  Expected: FAIL because the shared wordmark continues to reference `/name-logo.svg` after choosing Dark.

- [ ] **Step 3: Add the inverse SVG asset pair**

  Copy the existing horizontal lockup to both listed paths, preserving the source's `100%` root dimensions and the public asset's explicit `3927×665` dimensions. Change only the near-black ink fill to a light ink fill that achieves at least 3:1 contrast against `#101820`; leave the existing red accent unchanged.

- [ ] **Step 4: Make the shared wordmark select its SVG from the current theme**

  In `Wordmark`, read `theme` from `useTheme()` and set the image source to `/name-logo-dark.svg` only for `dark`; retain `/name-logo.svg` for `light`. Do not change the image dimensions, link label, or decorative tag.

- [ ] **Step 5: Cover dark SVG contrast and the connection header**

  Add a focused SVG regression assertion that parses the inverse asset's RGB fills, verifies the non-accent fill contrast is at least 3:1 against `#101820`, and verifies the red accent matches the original. Update the connection-screen test to render with the saved Dark preference and expect `/name-logo-dark.svg`; preserve its link-name assertions.

- [ ] **Step 6: Update the brand guidance**

  Update `design/DESIGN.md` and `design/brand/BRAND.md` to document the light and dark wordmark variants, their theme selection, the unchanged red accent, and the rule to use the appropriate variant rather than a CSS filter or background tile.

- [ ] **Step 7: Run focused validation**

  Run: `cd app && npm test -- src/shell/__tests__/shell.test.tsx src/features/connect/__tests__/ConnectScreen.test.tsx`
  
  Expected: PASS, including the theme switch, dark SVG contrast, unchanged accent, and connection-header assertions.

  Run: `cd app && npm run typecheck`
  
  Expected: PASS with no TypeScript errors.

  Run: `cd app && npx eslint src/shell/Wordmark.tsx src/shell/__tests__/shell.test.tsx src/features/connect/__tests__/ConnectScreen.test.tsx`
  
  Expected: PASS with no lint errors.
