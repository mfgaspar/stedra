"""The environment given to shell steps, hooks and coding engines.

They run content the server does not control (repository workflows, prompts, installed
skills), so they get an allow-list rather than the server's own environment: what a build
tool needs to work, plus, for an engine, the credentials of that engine only. An operator
adds names with ``STEDRA_ENV_PASSTHROUGH`` (comma-separated); the server's own secrets are
never passed on, listed or not.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

PASSTHROUGH_ENV = "STEDRA_ENV_PASSTHROUGH"

_NEVER = frozenset({"STEDRA_API_TOKEN"})
_NEVER_PREFIXES = ("STEDRA_INTEGRATION_",)

def _names(text: str) -> frozenset[str]:
    return frozenset(text.split())


_COMMON = _names(
    """
    PATH HOME USER LOGNAME SHELL TMPDIR TMP TEMP TERM COLORTERM NO_COLOR FORCE_COLOR CI
    LANG LANGUAGE TZ PWD SHLVL __CF_USER_TEXT_ENCODING
    XDG_CONFIG_HOME XDG_CACHE_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_RUNTIME_DIR
    XDG_DATA_DIRS XDG_CONFIG_DIRS
    HTTP_PROXY HTTPS_PROXY ALL_PROXY NO_PROXY http_proxy https_proxy all_proxy no_proxy
    SSL_CERT_FILE SSL_CERT_DIR NODE_EXTRA_CA_CERTS REQUESTS_CA_BUNDLE CURL_CA_BUNDLE
    GIT_SSL_CAINFO NIX_SSL_CERT_FILE
    GIT_AUTHOR_NAME GIT_AUTHOR_EMAIL GIT_COMMITTER_NAME GIT_COMMITTER_EMAIL
    JAVA_HOME JDK_HOME MAVEN_HOME M2_HOME GRADLE_HOME GRADLE_USER_HOME SDKMAN_DIR
    ANDROID_HOME ANDROID_SDK_ROOT
    GOPATH GOROOT GOBIN GOCACHE GOMODCACHE GOFLAGS GOTOOLCHAIN
    CARGO_HOME RUSTUP_HOME RUSTUP_TOOLCHAIN
    NVM_DIR NVM_BIN VOLTA_HOME FNM_DIR FNM_MULTISHELL_PATH PNPM_HOME BUN_INSTALL
    COREPACK_HOME NODE_PATH NODE_OPTIONS NODE_ENV PLAYWRIGHT_BROWSERS_PATH
    PYENV_ROOT PYENV_VERSION VIRTUAL_ENV CONDA_PREFIX CONDA_DEFAULT_ENV PYTHONPATH
    PYTHONUNBUFFERED PYTHONUTF8 PYTHONIOENCODING PIP_CACHE_DIR UV_CACHE_DIR POETRY_HOME
    RBENV_ROOT GEM_HOME GEM_PATH BUNDLE_PATH
    DOTNET_ROOT DOTNET_CLI_HOME NUGET_PACKAGES
    ASDF_DIR ASDF_DATA_DIR MISE_DATA_DIR
    HOMEBREW_PREFIX HOMEBREW_CELLAR HOMEBREW_REPOSITORY NIX_PATH NIX_PROFILES
    LD_LIBRARY_PATH DYLD_LIBRARY_PATH DYLD_FALLBACK_LIBRARY_PATH
    SYSTEMROOT SYSTEMDRIVE WINDIR COMSPEC PATHEXT APPDATA LOCALAPPDATA PROGRAMDATA
    PROGRAMFILES PROGRAMFILES(X86) PROGRAMW6432 USERPROFILE USERNAME USERDOMAIN HOMEDRIVE
    HOMEPATH PSMODULEPATH NUMBER_OF_PROCESSORS PROCESSOR_ARCHITECTURE OS
    STEDRA_HOME STEDRA_DATABASE_URL STEDRA_FEATURE STEDRA_NOTIFY STEDRA_VERIFICATION
    """
)
_GIT = _names("SSH_AUTH_SOCK SSH_ASKPASS GNUPGHOME DISPLAY")
_COMMON_PREFIXES: tuple[str, ...] = ("LC_",)

# what each engine signs in and is configured with, by variable name prefix
_ENGINE_PREFIXES: dict[str, tuple[str, ...]] = {
    "claude": ("ANTHROPIC_", "CLAUDE_"),
    "copilot": ("COPILOT_", "GH_", "GITHUB_TOKEN"),
    "cursor": ("CURSOR_",),
    "codex": ("CODEX_", "OPENAI_"),
    "antigravity": ("AGY_", "ANTIGRAVITY_", "GEMINI_"),
}
_GOOGLE = ("GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_", "CLOUD_ML_REGION")
# Claude Code signs in with a cloud account only when the operator turned that on
_CLAUDE_CLOUDS: dict[str, tuple[str, ...]] = {
    "CLAUDE_CODE_USE_BEDROCK": ("AWS_",),
    "CLAUDE_CODE_USE_VERTEX": _GOOGLE,
    "CLAUDE_CODE_USE_FOUNDRY": ("AZURE_",),
}


def _forbidden(name: str) -> bool:
    return name in _NEVER or name.startswith(_NEVER_PREFIXES)


def child_env(engine: str | None = None, source: Mapping[str, str] | None = None) -> dict[str, str]:
    """The variables a child may inherit from the server: a shell command's, or with
    ``engine`` that engine's."""
    env = os.environ if source is None else source
    extra = {name.strip() for name in env.get(PASSTHROUGH_ENV, "").split(",") if name.strip()}
    prefixes = _COMMON_PREFIXES
    if engine is not None:
        prefixes += _ENGINE_PREFIXES.get(engine, ())
        if engine == "antigravity":
            prefixes += _GOOGLE
        elif engine == "claude":
            for switch, names in _CLAUDE_CLOUDS.items():
                if env.get(switch):
                    prefixes += names
    return {
        name: value
        for name, value in env.items()
        if not _forbidden(name)
        and (name in _COMMON or name in extra or name.startswith(prefixes))
    }


def git_env(source: Mapping[str, str] | None = None, *, network: bool) -> dict[str, str]:
    """What the server's own ``git`` and ``gh`` may inherit. They run code that a repository
    controls (its hooks, filters and ``.git/config``), which a run can change, so they get the
    GitHub credentials only to reach a remote (``network``) and no other secret."""
    env = os.environ if source is None else source
    names = [n for n in env if n.startswith(("GIT_", "GPG_")) or n in _GIT]
    if network:
        names += [n for n in env if n.startswith("GH_") or n == "GITHUB_TOKEN"]
    elif any(
        n.startswith("GIT_CONFIG_KEY_") and env[n].lower().endswith("extraheader") for n in names
    ):  # configuration given in the environment can hold an Authorization header
        names = [n for n in names if not n.startswith(("GIT_CONFIG_KEY", "GIT_CONFIG_VALUE"))]
        names = [n for n in names if n != "GIT_CONFIG_COUNT"]
    return child_env(None, env) | {n: env[n] for n in names}


def blanked_env(engine: str) -> dict[str, str]:
    """:func:`child_env` for a library that always merges its options over the server's
    environment (the Claude SDK): the variables that must not be inherited are emptied."""
    allowed = child_env(engine)
    return {name: allowed.get(name, "") for name in os.environ}
