"""Immutable engine capability status and native model-listing helpers."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from typing import Any

from stedra.core.child_env import child_env


@dataclass(frozen=True)
class EngineStatus:
    ready: bool
    problems: tuple[str, ...]
    models: frozenset[str] | None
    model_problem: str | None


_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")
_MODEL_KEYS = ("id", "slug", "model", "model_id", "modelId")
_MODEL_LIST_KEYS = ("models", "availableModels", "available_models")
_MODEL_TIMEOUT_SECONDS = 15
_DIAGNOSTIC_LIMIT = 400


def _models_from_json(value: Any) -> frozenset[str] | None:
    if isinstance(value, list):
        found: set[str] = set()
        for item in value:
            if isinstance(item, str) and _MODEL_ID.fullmatch(item):
                found.add(item)
            elif isinstance(item, dict):
                for key in _MODEL_KEYS:
                    model = item.get(key)
                    if isinstance(model, str) and _MODEL_ID.fullmatch(model):
                        found.add(model)
                        break
        return frozenset(found)
    if isinstance(value, dict):
        for key in _MODEL_LIST_KEYS:
            if key in value and isinstance(value[key], list):
                return _models_from_json(value[key])
    return None


def _models_from_text(output: str) -> frozenset[str]:
    models: set[str] = set()
    for line in output.splitlines():
        candidate = line.strip().lstrip("*-• ").strip()
        if not candidate:
            continue
        if ":" in candidate and candidate.split(":", 1)[0].lower() in {
            "model",
            "models",
            "available models",
        }:
            candidate = candidate.split(":", 1)[1].strip()
        token = candidate.split()[0].strip("|,")
        if token.lower() in {"model", "models", "available", "available-models", "name"}:
            continue
        if _MODEL_ID.fullmatch(token):
            models.add(token)
    return frozenset(models)


def query_native_models(
    cli: str | None,
    args: tuple[str, ...],
    *,
    engine: str,
    product: str,
    json_output: bool = False,
) -> tuple[frozenset[str] | None, str | None]:
    """Run a CLI's documented model metadata command without starting an agent prompt."""
    if cli is None:
        return None, f"{product} is not installed; model discovery is unavailable"
    command = [cli, *args]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=_MODEL_TIMEOUT_SECONDS,
            check=False,
            env=child_env(engine),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"cannot query {product} models with `{' '.join(command)}`: {exc}"
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        if len(detail) > _DIAGNOSTIC_LIMIT:
            detail = detail[:_DIAGNOSTIC_LIMIT] + "…"
        suffix = f": {detail}" if detail else ""
        return None, f"`{' '.join(command)}` failed with exit code {result.returncode}{suffix}"

    output = result.stdout.strip()
    if json_output:
        try:
            models = _models_from_json(json.loads(output))
        except json.JSONDecodeError as exc:
            return None, f"{product} model listing was not valid JSON: {exc}"
        if models is None:
            return None, f"{product} model listing did not contain a recognized model list"
        return models, None

    models = _models_from_text(output)
    if not models:
        return None, f"{product} model listing contained no parseable model IDs"
    return models, None
