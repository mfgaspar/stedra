"""The scripted Intention Foundation Grill: a few rounds that each settle something, write a
Foundation document with its `summary:` / `read_when:` front matter, and ask the next question
as a card, so the whole flow (documents, index, question cards, Publish to main) can be shown
without an SDK. Stedra itself regenerates `.intention/index.md` after every turn."""

from __future__ import annotations

import json
import re

from compose.engines.fake import Act, Script
from demo.base import Ctx

ROUNDS = [
    "goal/problem.md",
    "goal/stakeholders.md",
    "goal/requirements.md",
]


def _card(question: dict[str, object]) -> str:
    return "```grill-question\n" + json.dumps(question, indent=2) + "\n```"


def _doc(summary: str, read_when: str, title: str, body: str) -> str:
    front = f"status: draft\nsummary: {summary}\nread_when: {read_when}"
    return f"---\n{front}\n---\n\n# {title}\n\n{body}\n"


def grill(ctx: Ctx, prompt: str) -> Script:
    intention = (re.search(r"Project intention: (.+)", prompt) or [None, "the project"])[1]
    done = sum(1 for path in ROUNDS if (ctx.cwd / ".intention" / path).exists())
    acts: list[Act] = [*ctx.think("Checking what the Foundation already settles."), ctx.cost()]
    if done == 0:
        acts.append(
            ctx.write(
                ".intention/goal/problem.md",
                _doc(
                    f"The problem: {intention}",
                    "any change that touches the product's purpose or scope",
                    "Problem",
                    f"## Problem\n\n{intention}\n\n## Scope\n\nTo be sharpened next.",
                ),
            )
        )
        text = "I wrote the problem down. Who is this mainly for?\n\n" + _card(
            {
                "type": "single_select",
                "question": "Who is the primary user?",
                "options": [
                    {
                        "label": "Finance operators",
                        "description": "Staff who run it daily.",
                        "recommended": True,
                    },
                    {"label": "Customers", "description": "People who use it self-service."},
                ],
            }
        )
    elif done == 1:
        acts.append(
            ctx.write(
                ".intention/goal/stakeholders.md",
                _doc(
                    "Who uses it and who is affected, with their goals",
                    "changes to roles, permissions or user-facing flows",
                    "Stakeholders",
                    "## Primary users\n\nFinance operators run it daily.\n",
                ),
            )
        )
        text = "Stakeholders are in. " + _card(
            {
                "type": "multi_select",
                "question": "Which qualities matter most?",
                "options": [
                    {
                        "label": "Auditability",
                        "recommended": True,
                        "description": "Every change is traceable.",
                    },
                    {"label": "Speed", "description": "Low latency for operators."},
                    {"label": "Cost", "description": "Keep running costs low."},
                ],
            }
        )
    elif done == 2:
        acts.append(
            ctx.write(
                ".intention/goal/requirements.md",
                _doc(
                    "Quality requirements and constraints every feature must meet",
                    "any feature; read before specifying",
                    "Requirements",
                    "## NFR\n\n- Auditability: every change is recorded.\n",
                ),
            )
        )
        text = "Requirements are recorded.\n\n" + _card(
            {"type": "text", "question": "Is there a deadline or constraint I should record?"}
        )
    else:
        text = (
            "That covers the main areas. The Foundation now has the problem, stakeholders and "
            "requirements. Publish the documents to main when you are happy with them."
        )
    return Script([*acts, ctx.say(text, sleep=0.3)], final_text=text)
