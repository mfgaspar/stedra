# Dark-mode wordmark visibility

## Intent

Make the shared Stedra wordmark legible in dark mode without changing its light-mode
appearance, header layout, or accessible name. The current SVG's near-black ink has only
1.06:1 contrast against the dark page surface.

## Goals and constraints

- Keep the existing wordmark artwork and red accent in light mode.
- Provide a dark-mode SVG with light ink and the same red accent, selected by the shared
  `Wordmark` component from the app's current theme.
- Preserve the current link name, dimensions, and decorative Automate tag.
- Keep the design source and served public asset aligned in geometry and fills while
  preserving their existing root dimensions: the source uses `100%` and the public asset
  uses explicit `3927×665`. The shared component is used in both the main top bar and
  connection header, across web and Electron.

## Non-goals

- Redesigning the logo or changing any other dark-mode colors or header behavior.
- Changing the responsive layout or navigation.

## Approaches

- **Selected: theme-specific SVG.** Add a dark-mode version with light wordmark ink, retain
  the red accent, and have `Wordmark` choose it for dark mode. This preserves the artwork and
  brand colors on both surfaces.
- **CSS filter:** rejected because it also changes the red accent in the external SVG.
- **Light backing tile:** rejected because brand guidance does not allow putting this
  wordmark in a container.

## Verification

Add a regression test for the shared wordmark in dark mode and verify the dark SVG's ink has
at least 3:1 contrast against the dark page surface. Run the focused shell test and the
smallest relevant app checks.
