# Agent instructions

For any Stedra UI implementation, refactor, or review, follow
[the design skill](design/SKILL.md) and [the design system](design/DESIGN.md). Check
[the application guide](docs/app.md) for current shipped capabilities and differences between
Electron desktop, web, and the responsive mobile companion.

Treat native-mobile guidance as future-facing only; no native mobile client is currently
implemented. Keep shared tokens and components grounded in `app/src/styles/` and `app/src/ui/`,
and update the relevant guide when shipped UI conventions change.

## Releases

Every prebuilt Server ZIP or tar.gz must include [the Server README](packaging/server/README.md)
as `sted/README.md` next to the `sted` executable. Keep its installation and configuration
instructions current, and verify the extracted archives contain it before publishing.
Use the [release packaging script](packaging/release.py) so this requirement applies to
every supported platform; the Desktop installer does not include the Server or CLI.

Keep the standalone downloads and publish one `stedra-bundle-<tag>-<target>.zip` per
supported target. Use the same packaging script to bundle the unchanged Desktop installer,
Server archive, and [bundle README](packaging/bundle/README.md), verify the contents, and
include all three packages per target in `SHA256SUMS`.
