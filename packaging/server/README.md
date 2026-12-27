# Stedra Server and CLI

This archive includes the full `sted` command-line tool and its server. You do not need
to clone Stedra, build it, or install Python or Node.js. The Desktop app is a separate
[download](https://github.com/mfgaspar/stedra/releases); it is optional for CLI use.

## Install

1. Download the **Server** archive for your OS and CPU. If you want to verify it before
   extracting, compare its SHA-256 hash with `SHA256SUMS` from the same release. Use
   `Get-FileHash -Algorithm SHA256` on Windows, `shasum -a 256` on macOS, or `sha256sum`
   on Linux, followed by the archive filename.
2. Extract the whole archive. On Windows, use **Extract All** on the ZIP; on macOS or
   Linux, use your archive utility or `tar -xzf` followed by the archive filename.
   Move the extracted `sted` folder to a permanent location. Keep `_internal` next to
   `sted` (or `sted.exe`); the executable will not work by itself.
3. Open a terminal in the extracted `sted` folder and run the command for your system:

   | Platform | Verify installation | Start the server |
   | --- | --- | --- |
   | macOS or Linux | `./sted --version` | `./sted serve` |
   | Windows PowerShell | `.\sted.exe --version` | `.\sted.exe serve` |

Add the extracted folder to your user `PATH` to run `sted` from any directory. Run
`sted --help` to see the available commands. For example, run `sted init` from an
existing Git project to set it up for Stedra; the server does not need to be running
to use the CLI.

Preview binaries may trigger Windows or macOS trust warnings. Verify the download
and follow your device's software installation policy.

## Configure and run

Stedra keeps configuration and data outside the install folder, in `~/.stedra` on
macOS and Linux or `%USERPROFILE%\.stedra` on Windows. To use a different location,
set `STEDRA_HOME` before starting the server or running CLI commands. Use the same
location for both if they should share data. When upgrading, stop the server and
replace the entire application folder; keep your data directory.

For local use, the defaults are enough. Start the server, leave the terminal open,
and visit `http://127.0.0.1:8765/health` to check that it's running. Enter
`http://127.0.0.1:8765` in Desktop's **Connect** screen. Press Ctrl+C in the terminal
to stop the server.

To customize the server or select a coding agent, create or edit `config.yml` in
the data directory. For example:

```yaml
server:
  name: My Stedra
  host: 127.0.0.1
  port: 8765
defaults:
  engine: auto
```

Restart the server after changing its configuration. Keep the loopback address for
local use. Before making a server accessible from other machines, configure HTTPS
and authentication. For Desktop or web sign-in, use
[OpenID Connect](https://github.com/mfgaspar/stedra/blob/main/docs/deploy.md#sign-in-for-the-app).
For scripts that call the API, set `STEDRA_API_TOKEN` in the server's environment
and send it as a bearer token. Don't commit credentials to a repository.

Running workflows requires Git and a
[supported, signed-in coding agent](https://github.com/mfgaspar/stedra#1-sign-in-to-a-coding-agent)
on the machine that runs them. Windows shell steps need `sh` from
[Git for Windows](https://git-scm.com/download/win). Run `sted check` to verify your
setup. Some projects also need their own toolchains.

See the [CLI reference](https://github.com/mfgaspar/stedra/blob/main/docs/cli.md) and
[HTTP API guide](https://github.com/mfgaspar/stedra/blob/main/docs/api.md) for more.
