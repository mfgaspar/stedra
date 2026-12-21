"""Read-only, temporary feature and bug drafting chat."""

import json
from typing import Literal

from fastapi import APIRouter, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError, model_validator

from compose.access.principal import Action, require
from compose.api.deps import P, S
from compose.grill.attachments import (
    MAX_ATTACHMENT_FILES,
    MAX_ATTACHMENT_SIZE,
    MAX_REQUEST_SIZE,
    AttachmentInput,
    GrillAttachmentError,
    GrillAttachmentTooLarge,
)
from compose.repos import registry
from compose.workitems.draft import DraftError, draft_turn

router = APIRouter(prefix="/repos/{repo}/work-item-draft", tags=["work items"])


class DraftMessage(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=8_000)


class DraftProposal(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    spec: str = Field(min_length=1, max_length=8_000)


class DraftSourceContext(BaseModel):
    provider: str = Field(min_length=1)
    source_key: str = Field(min_length=1)
    title: str = Field(min_length=1)
    type: Literal["feature", "bug"]
    spec: str = Field(min_length=1)


class DraftTurn(BaseModel):
    type: Literal["feature", "bug"]
    history: list[DraftMessage] = Field(default_factory=list, max_length=40)
    message: str = Field(min_length=1, max_length=4_000)
    previous_proposal: DraftProposal | None = None
    source_context: DraftSourceContext | None = None

    @model_validator(mode="after")
    def nonblank(self) -> "DraftTurn":
        if not self.message.strip() or any(not item.text.strip() for item in self.history):
            raise ValueError("Messages must not be blank")
        return self


@router.post("/turn")
async def turn(repo: str, body: DraftTurn, server: S, p: P) -> dict[str, object]:
    return await _run_turn(repo, body, server, p)


@router.post("/turn-with-files")
async def turn_with_files(
    repo: str,
    server: S,
    p: P,
    item_type: Literal["feature", "bug"] = Form(alias="type"),
    history: str = Form(default="[]"),
    message: str = Form(),
    previous_proposal: str | None = Form(default=None),
    source_context: str | None = Form(default=None),
    files: list[UploadFile] | None = None,
) -> dict[str, object]:
    try:
        body = DraftTurn.model_validate(
            {
                "type": item_type,
                "history": json.loads(history),
                "message": message,
                "previous_proposal": json.loads(previous_proposal) if previous_proposal else None,
                "source_context": json.loads(source_context) if source_context else None,
            }
        )
    except (json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(422, "Invalid draft turn fields") from exc

    uploaded_files = files or []
    if len(uploaded_files) > MAX_ATTACHMENT_FILES:
        raise HTTPException(422, f"Attach at most {MAX_ATTACHMENT_FILES} files at once")
    uploads: list[AttachmentInput] = []
    total = 0
    for file in uploaded_files:
        data = await file.read(MAX_ATTACHMENT_SIZE + 1)
        if len(data) > MAX_ATTACHMENT_SIZE:
            raise HTTPException(413, "An attachment exceeds the 10 MiB per-file limit")
        total += len(data)
        if total > MAX_REQUEST_SIZE:
            raise HTTPException(413, "The attachment batch exceeds the 25 MiB total limit")
        uploads.append(AttachmentInput(file.filename or "", data, file.content_type))
    return await _run_turn(repo, body, server, p, uploads)


async def _run_turn(
    repo: str,
    body: DraftTurn,
    server: S,
    p: P,
    attachments: list[AttachmentInput] | None = None,
) -> dict[str, object]:
    found = registry.get_repo(server.db, repo)
    require(server.db, p, Action.WORK, found)
    try:
        return await draft_turn(
            server,
            found,
            body.type,
            [item.model_dump() for item in body.history],
            body.message.strip(),
            body.previous_proposal.model_dump() if body.previous_proposal else None,
            attachments=attachments,
            source_context=body.source_context.model_dump() if body.source_context else None,
        )
    except GrillAttachmentTooLarge as exc:
        raise HTTPException(413, str(exc)) from exc
    except GrillAttachmentError as exc:
        raise HTTPException(422, str(exc)) from exc
    except DraftError as exc:
        raise HTTPException(502, str(exc)) from exc
