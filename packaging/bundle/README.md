# Stedra Desktop + Server bundle

This ZIP contains the same Desktop installer and Server archive offered as separate
downloads. The Server archive includes the full `sted` CLI. You do not need to clone
Stedra, build it, or install Python or Node.js.

1. Extract this ZIP. To verify it first, compare its SHA-256 hash with `SHA256SUMS`
   from the same release. Use `Get-FileHash -Algorithm SHA256` on Windows,
   `shasum -a 256` on macOS, or `sha256sum` on Linux, followed by the bundle filename.
2. Install or open Desktop: run the `.exe` installer on Windows, open the `.dmg`
   and drag Stedra to Applications on macOS, or make the Linux `.AppImage`
   executable (`chmod +x` followed by its filename) and run it. Ubuntu may need
   the `libfuse2t64` package for AppImages.
3. Extract the Server archive separately and open a terminal in the resulting
   `sted` folder. Keep `_internal` together with the executable. See `sted/README.md`
   in the extracted Server archive for installation and configuration instructions.
4. Run `./sted serve` on macOS or Linux, or `.\sted.exe serve` in Windows PowerShell.
   Leave the terminal open and enter `http://127.0.0.1:8765` in Desktop's **Connect**
   screen. Desktop does not start or stop the server.

Desktop is not currently Windows-signed or Apple-notarized, so Windows or macOS may warn
or block launch. If your device policy permits running it, start Desktop from a terminal
to see diagnostics: in PowerShell, run `.\Stedra.exe` from its install folder; on macOS,
run `/Applications/Stedra.app/Contents/MacOS/Stedra`. This does not bypass operating-system
or managed-device protections. Verify the download and follow your device's software
installation policy. Running workflows still requires Git and a configured coding agent
on the Server machine.
