"""Shared by the demo modules: the demo repos' names, the spec markers and the fake engine's
step context (`Ctx`)."""

from __future__ import annotations

import hashlib
import random
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from stedra.engines.base import EngineTask, Usage
from stedra.engines.fake import Act

if TYPE_CHECKING:
    from demo.engine import Steps

BILLING = "billing-engine-v2"
PAYMENTS = "payments-api"
TEST_COMMAND = "python3 -m unittest discover -q"
CORS = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173"]
MARK = re.compile(r"\[demo:(gate|fail|unconverged|slow|skills|blocked)\]")
IDLE = False  # set by --idle: slow steps wait forever


def _rng(*parts: str) -> random.Random:
    seed = hashlib.sha256("|".join(parts).encode()).hexdigest()
    return random.Random(int(seed[:12], 16))


class Ctx:
    def __init__(
        self, task: EngineTask, cwd: Path, feature: str, run_id: str, *, retry: bool, steps: Steps
    ) -> None:
        self.task = task
        self.cwd = cwd
        self.feature = feature
        self.run_id = run_id
        self.retry = retry
        self.steps = steps
        self.dir = f"specs/{feature}"
        self.rng = _rng(feature, run_id, task.text, task.args or "")
        self.slug = feature.split("-", 1)[-1] if "-" in feature else feature
        self.module = self.slug.replace("-", "_")[:40] or "feature"
        self.mode = self._mode()
        self.pkg = "billing" if (cwd / "billing").is_dir() else "payments"
        self.env: dict[str, str] = {}

    def _mode(self) -> str:
        found = MARK.search(self.task.args or "")
        if found:
            return found.group(1)
        for name in ("spec.md", "assessment.md"):
            path = self.cwd / self.dir / name
            if path.exists():
                found = MARK.search(path.read_text())
                if found:
                    return found.group(1)
        return "ok"

    def read(self, rel: str) -> str:
        path = self.cwd / rel
        return path.read_text() if path.exists() else ""

    def pause(self, low: float = 0.3, high: float = 1.2) -> float:
        return round(self.rng.uniform(low, high), 2)

    def say(self, text: str, *, sleep: float | None = None) -> Act:
        return Act(say=text, sleep=self.pause() if sleep is None else sleep)

    def think(self, text: str) -> list[Act]:
        return [Act(say=text, sleep=self.pause(0.3, 0.8))]

    def tool(self, name: str, inputs: dict[str, Any], output: str, **kw: Any) -> Act:
        return Act(tool=name, tool_input=inputs, tool_output=output, sleep=self.pause(), **kw)

    def read_file(self, rel: str) -> Act:
        text = self.read(rel) or f"(file {rel})"
        lines = text.splitlines()
        shown = "\n".join(f"{i + 1:>4}\t{line}" for i, line in enumerate(lines[:40]))
        return self.tool("Read", {"file_path": rel}, shown or "(empty file)")

    def grep(self, pattern: str, path: str = "billing") -> Act:
        hits = []
        root = self.cwd / path
        if root.exists():
            for file in sorted(root.rglob("*.py"))[:12]:
                for n, line in enumerate(file.read_text().splitlines(), 1):
                    if re.search(pattern, line, re.I):
                        hits.append(f"{file.relative_to(self.cwd)}:{n}:{line.strip()}")
        out = "\n".join(hits[:12]) or "No matches found"
        return self.tool("Grep", {"pattern": pattern, "path": path, "output_mode": "content"}, out)

    def bash(self, command: str, output: str, *, error: bool = False) -> Act:
        return self.tool(
            "Bash", {"command": command, "description": command[:40]}, output, tool_error=error
        )

    def write(self, rel: str, content: str) -> Act:
        lines = content.count("\n") + 1
        return Act(
            tool="Write",
            tool_input={"file_path": rel, "content": content[:400]},
            tool_output=f"File created successfully at: {rel} ({lines} lines)",
            write={rel: content},
            sleep=self.pause(0.4, 1.0),
        )

    def edit(self, rel: str, old: str, new: str, content: str) -> Act:
        return Act(
            tool="Edit",
            tool_input={"file_path": rel, "old_string": old[:200], "new_string": new[:200]},
            tool_output=f"The file {rel} has been updated.",
            write={rel: content},
            sleep=self.pause(0.4, 1.0),
        )

    def cost(self, low: float = 0.02, high: float = 0.4) -> Act:
        usd = round(self.rng.uniform(low, high), 4)
        tokens_in = int(usd * 180_000) + self.rng.randint(200, 2000)
        return Act(
            usage=Usage(
                input_tokens=tokens_in,
                output_tokens=int(tokens_in * self.rng.uniform(0.08, 0.2)),
                cache_read_tokens=int(tokens_in * self.rng.uniform(1.5, 4)),
                cache_write_tokens=int(tokens_in * self.rng.uniform(0.1, 0.4)),
                cost_usd=usd,
                turns=self.rng.randint(3, 14),
            )
        )

    def title(self) -> str:
        return self.slug.replace("-", " ").capitalize()

    def spec_input(self) -> str:
        text = self.read(f"{self.dir}/spec.md") + self.read(f"{self.dir}/assessment.md")
        found = re.search(r"## Input\n+(.+?)(\n\n|$)", text, re.S)
        return found.group(1).strip() if found else self.title()
