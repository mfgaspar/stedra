"""The shipped documentation stays in step with the code."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from stedra import __version__
from stedra.api.app import create_app

ROOT = Path(__file__).parents[2]


def test_openapi_copy_is_current() -> None:
    """Regenerate with: python -c "import json; from stedra.api.app import create_app;
    print(json.dumps(create_app().openapi(), indent=2, sort_keys=True))" > docs/openapi.json"""
    committed = json.loads((ROOT / "docs" / "openapi.json").read_text())
    assert committed == json.loads(json.dumps(create_app().openapi(), sort_keys=True))
    assert committed["info"]["version"] == __version__


def test_import_openapi_documents_incomplete_connection_response() -> None:
    operation = create_app().openapi()["paths"]["/repos/{repo}/work-items/import"]["post"]

    assert operation["responses"]["409"]["description"] == "Backlog integration is incomplete."


def test_relative_links_resolve() -> None:
    broken = []
    for page in _repo_files():
        if page.suffix.lower() != ".md":
            continue
        if page.is_relative_to(ROOT / "src" / "stedra" / "assets" / "templates"):
            continue
        for target in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", page.read_text()):
            if "://" in target:
                continue
            if not (page.parent / target).exists():
                broken.append(f"{page.relative_to(ROOT)}: {target}")
    assert broken == []


def test_intention_foundation_guide_explains_grill_presets_and_working_documents() -> None:
    text = " ".join((ROOT / "docs" / "intention.md").read_text().split()).lower()
    assert "lean" in text and "minimum" in text and "shipped defaults" in text and "all" in text
    assert "not a completion checklist or an allowlist" in text
    assert "document panel beside the conversation" in text
    assert "read-only source material" in text
    assert "optional** is the default" in text
    assert "mandatory** requires the documents currently included" in text
    assert "rather than all 21 shipped templates" in text
    assert "fixed for the session" in text
    assert "not shown as a checklist" in text


def test_cli_reference_covers_every_command() -> None:
    import typer

    from stedra.cli.app import app

    text = (ROOT / "docs" / "cli.md").read_text()
    root = typer.main.get_command(app)
    missing = [
        name
        for name, command in root.commands.items()  # type: ignore[attr-defined]
        if not command.hidden and f"sted {name}" not in text
    ]
    assert missing == []


def test_repository_setup_guidance_prepares_before_registration() -> None:
    readme = (ROOT / "README.md").read_text()
    cli = (ROOT / "docs" / "cli.md").read_text()
    app = (ROOT / "docs" / "app.md").read_text()
    api = (ROOT / "docs" / "api.md").read_text()

    assert "git init" in readme
    assert readme.index("sted --help") < readme.index("sted init")
    cli_setup = cli.split("## Setup", 1)[1].split("\n## Repos", 1)[0]
    assert "Git repository" in cli_setup
    assert "git init" in cli_setup
    assert cli_setup.index("sted --help") < cli_setup.index("sted init")
    assert "does not create a GitHub repository" in cli_setup
    assert "server does not need to be running" in cli_setup
    assert "commits nothing" in cli_setup

    app_setup = app.split("### Set up a project", 1)[1].split("### The project dashboard", 1)[0]
    assert "git init" in app_setup
    assert "sted init" in app_setup
    assert "Git URL" in app_setup
    assert "commit and push" in app_setup
    assert "server" in app_setup.lower()

    assert "git init" in api
    assert "sted init" in api
    assert "commit and push" in " ".join(api.split()).lower()


def test_documentation_uses_stedra_paths_and_cli_name() -> None:
    old_cli = re.compile(
        r"\bcompose\s+(?:init|check|build|run|serve|status|resume|abort|trace|changes|cost|repo|feature|workflow)\b",
        re.I,
    )
    stale_paths = ("docs/ai-software-factory.md", "assets/ai-software-factory/")
    offenders = []
    for path in _repo_files():
        if path.suffix.lower() not in {".md", ".mmd", ".mermaid", ".json"}:
            continue
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue
        if old_cli.search(text) or any(stale in text for stale in stale_paths):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_backlog_integration_guidance_is_current() -> None:
    pages = [
        ROOT / "docs" / "api.md",
        ROOT / "docs" / "cli.md",
        ROOT / "docs" / "app.md",
        ROOT / "app" / "src" / "features" / "documentation" / "content.tsx",
    ]
    for page in pages:
        text = " ".join(page.read_text().split()).lower()
        assert "project-owned" in text, page
        assert "secret_env" in text, page
        assert "stedra_integration_" in text, page
        assert "only complete" in text, page
        assert "read-only" in text, page
        assert "500" in text, page
        assert "server.backlog_hooks" in text, page
        assert "jql" in text and "wiql" in text and "closed" in text, page


# The old project's name, assembled so this file doesn't contain it.
_S, _K, _I = "spec", "kit", "ify"
OLD_NAME = re.compile(rf"{_S}[-_ ]?{_K}|\\.{_S}{_I}/", re.I)


def _repo_files() -> list[Path]:
    """Tracked and untracked (not ignored) files of this checkout."""
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [ROOT / name for name in listed.split("\0") if name and (ROOT / name).is_file()]


def test_no_references_to_the_old_project_anywhere() -> None:
    """Stedra neither depends on nor mentions the project it was modeled on."""
    offenders = []
    for path in _repo_files():
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue
        if OLD_NAME.search(text) or OLD_NAME.search(path.name):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_install_scripts() -> None:
    sh = ROOT / "install.sh"
    ps1 = ROOT / "install.ps1"
    assert sh.stat().st_mode & 0o111, "install.sh must be executable"
    subprocess.run(["sh", "-n", str(sh)], check=True)
    help_text = subprocess.run(
        ["sh", str(sh), "--help"], capture_output=True, text=True, check=True
    ).stdout
    assert "--source" in help_text and "set -eu" not in help_text
    for script in (sh, ps1):
        text = script.read_text()
        assert "uv tool install --force --reinstall --python" in text and "sted check" in text
        assert "stedra check" not in text
    readme = (ROOT / "README.md").read_text()
    assert "./install.sh" in readme and "install.ps1" in readme
