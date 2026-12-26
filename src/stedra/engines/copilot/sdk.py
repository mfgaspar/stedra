"""GitHub Copilot's Python SDK as a resumable Stedra engine transport."""

from __future__ import annotations

import asyncio
import tempfile
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

from copilot import CopilotClient, RuntimeConnection
from copilot._generated.rpc import (
    PermissionDecisionApproveReadOnlyForSession,
    PermissionDecisionUserNotAvailable,
)
from copilot.session import (
    CopilotSession,
    PermissionHandler,
    PermissionInvocation,
    PermissionRequestResult,
)
from copilot.session_events import (
    AssistantIntentData,
    AssistantMessageData,
    AssistantMessageDeltaData,
    AssistantReasoningData,
    AssistantReasoningDeltaData,
    AssistantTurnEndData,
    PermissionCompletedData,
    PermissionRequest,
    PermissionRequestRead,
    PermissionRequestWrite,
    SessionAutopilotStoppedData,
    SessionErrorData,
    SessionEvent,
    SessionIdleData,
    SessionMcpServersLoadedData,
    SessionMcpServerStatusChangedData,
    SessionMode,
    SessionModelChangeData,
    SessionSkillsLoadedData,
    SessionUsageCheckpointData,
    SessionWarningData,
    SkillInvokedData,
    SubagentCompletedData,
    SubagentFailedData,
    SubagentStartedData,
    ToolExecutionCompleteData,
    ToolExecutionStartData,
)

from stedra.core.child_env import child_env
from stedra.engines.base import EngineEvent, EngineResult, Transcript
from stedra.engines.copilot.cli import CopilotOptions, result_entry
from stedra.engines.copilot.mapping import CopilotMapper
from stedra.engines.draft_permissions import is_attachment_path_allowed


def _worktree_only(
    cwd: Path,
) -> Callable[[PermissionRequest, PermissionInvocation], PermissionRequestResult]:
    """Approve every request but a file read or write outside ``cwd`` and the temporary
    directory. A shell command is approved like any other tool: this limits Copilot's file
    tools and is not a sandbox."""
    roots = (cwd.resolve(), Path(tempfile.gettempdir()).resolve())

    def inside(path: str) -> bool:
        target = (cwd / path).resolve()
        return any(target.is_relative_to(root) for root in roots)

    def handle(
        request: PermissionRequest, invocation: PermissionInvocation
    ) -> PermissionRequestResult:
        paths: list[str | None] = []
        if isinstance(request, PermissionRequestRead):
            paths = [request.path, request.resolved_path]
        elif isinstance(request, PermissionRequestWrite):
            paths = [request.file_name, request.resolved_path]
        if not all(inside(path) for path in paths if path is not None):
            return PermissionDecisionUserNotAvailable()
        return PermissionHandler.approve_all(request, invocation)

    return handle


def draft_permission_handler(
    options: CopilotOptions,
) -> Callable[[PermissionRequest, PermissionInvocation], PermissionRequestResult]:
    """Grant a drafting session read-only access to its temporary attachments only, and any
    other session its worktree (every path with ``permission_mode: allow-all``)."""
    if not options.draft_read_only:
        if options.permission_mode == "allow-all":
            return PermissionHandler.approve_all
        return _worktree_only(options.cwd)

    def handle(
        request: PermissionRequest, _invocation: PermissionInvocation
    ) -> PermissionRequestResult:
        if (
            isinstance(request, PermissionRequestRead)
            and not request.managed_approval_required
            and is_attachment_path_allowed(request.path, options.cwd)
            and (
                request.resolved_path is None
                or is_attachment_path_allowed(request.resolved_path, options.cwd)
            )
        ):
            root = (options.cwd / "attachments").resolve(strict=True)
            return PermissionDecisionApproveReadOnlyForSession(directories=[str(root)])
        return PermissionDecisionUserNotAvailable()

    return handle


class CopilotSdkRun:
    """One SDK request. A later request resumes the persisted SDK session ID."""

    def __init__(
        self, prompt: str, options: CopilotOptions, transcript: Transcript | None = None
    ) -> None:
        self.prompt = prompt
        self.options = options
        self.transcript = transcript or Transcript(None)
        self.mapper = CopilotMapper()
        self._session: CopilotSession | None = None
        self._result: EngineResult | None = None
        self._stopped = False

    @property
    def result(self) -> EngineResult:
        if self._result is not None:
            return self._result
        return self.mapper.unfinished(
            "stopped" if self._stopped else "failed",
            None if self._stopped else "no SDK result reported",
        )

    async def events(self) -> AsyncIterator[EngineEvent]:
        runtime = RuntimeConnection.for_spawned_stdio(
            path=self.options.cli_path,
            env={**child_env("copilot"), **self.options.env},
            working_directory=str(self.options.cwd),
        )
        started = time.monotonic()
        async with CopilotClient(mode="coding-agent", runtime=runtime) as client:
            settings: dict[str, Any] = {
                "model": self.options.model,
                "working_directory": str(self.options.cwd),
                "permissions": {"on_request": draft_permission_handler(self.options)},
            }
            if self.options.stream_text:
                settings["events"] = {"streaming": True}
            if self.options.reasoning_effort:
                settings["inference"] = {"reasoning_effort": self.options.reasoning_effort}
            if self.options.resume_session:
                session = await client.resume_session(self.options.resume_session, **settings)
            else:
                session = await client.create_session(**settings)
            self._session = session
            self.mapper.session_id = session.session_id
            events: asyncio.Queue[SessionEvent] = asyncio.Queue()
            loop = asyncio.get_running_loop()

            def on_event(event: SessionEvent) -> None:
                loop.call_soon_threadsafe(events.put_nowait, event)

            unsubscribe = session.on(on_event)
            self.transcript.write(
                {
                    "type": "stedra_task",
                    "transport": "copilot-sdk",
                    "prompt": self.prompt,
                    "session_id": session.session_id,
                    "cwd": str(self.options.cwd),
                }
            )
            try:
                request_id = await session.send(self.prompt, max_tool_turns=self.options.max_turns)
                while True:
                    event = await events.get()
                    if event.agent_id is not None:
                        continue
                    self.transcript.write(
                        {"type": str(event.type), "data": vars(event.data), "at": event.timestamp}
                    )
                    for mapped in self._map(event.data):
                        yield mapped
                    if (
                        isinstance(event.data, SessionIdleData)
                        and event.data.mode != SessionMode.AUTOPILOT
                    ):
                        break
                    if (
                        isinstance(event.data, SessionAutopilotStoppedData)
                        and event.data.request_id == request_id
                    ):
                        break
                if self._stopped:
                    self._result = self.mapper.unfinished("stopped", None)
                else:
                    code = 1 if self.mapper.errors else 0
                    for mapped in self.mapper.map_json(
                        {
                            "type": "result",
                            "sessionId": session.session_id,
                            "exitCode": code,
                            "usage": {
                                "sessionDurationMs": int((time.monotonic() - started) * 1000)
                            },
                        }
                    ):
                        yield mapped
                    self._result = self.mapper.result
            finally:
                unsubscribe()
                await session.disconnect()
                self._session = None
                self.transcript.write(result_entry(self.result))

    def _map(self, data: object) -> list[EngineEvent]:
        line: dict[str, Any]
        if isinstance(data, AssistantIntentData):
            line = {"type": "assistant.intent", "data": {"intent": data.intent}}
        elif isinstance(data, SkillInvokedData):
            line = {"type": "skill.invoked", "data": {"name": data.name}}
        elif isinstance(data, AssistantMessageData):
            line = {
                "type": "assistant.message",
                "data": {
                    "content": data.content,
                    "reasoningText": data.reasoning_text,
                    "model": data.model,
                },
            }
        elif isinstance(data, AssistantMessageDeltaData):
            line = {
                "type": "assistant.message_delta",
                "data": {"messageId": data.message_id, "deltaContent": data.delta_content},
            }
        elif isinstance(data, AssistantReasoningDeltaData):
            line = {"type": "assistant.reasoning_delta", "data": {}}  # only "it is reasoning"
        elif isinstance(data, AssistantReasoningData):
            line = {"type": "assistant.reasoning", "data": {"content": data.content}}
        elif isinstance(data, ToolExecutionStartData):
            line = {
                "type": "tool.execution_start",
                "data": {
                    "toolCallId": data.tool_call_id,
                    "toolName": data.tool_name,
                    "arguments": data.arguments,
                },
            }
        elif isinstance(data, ToolExecutionCompleteData):
            line = {
                "type": "tool.execution_complete",
                "data": {
                    "toolCallId": data.tool_call_id,
                    "success": data.success,
                    "result": {"content": data.result.content} if data.result else None,
                    "error": {"message": data.error.message} if data.error else None,
                },
            }
        elif isinstance(data, SessionModelChangeData):
            line = {
                "type": "session.model_change",
                "data": {"newModel": data.new_model, "cause": data.cause},
            }
        elif isinstance(data, SessionWarningData):
            line = {"type": "session.warning", "data": {"message": data.message}}
        elif isinstance(data, SessionMcpServersLoadedData):
            line = {
                "type": "session.mcp_servers_loaded",
                "data": {"servers": [{"name": s.name, "status": s.status} for s in data.servers]},
            }
        elif isinstance(data, SessionMcpServerStatusChangedData):
            line = {
                "type": "session.mcp_server_status_changed",
                "data": {
                    "serverName": data.server_name,
                    "status": data.status,
                    "error": data.error,
                },
            }
        elif isinstance(data, SessionSkillsLoadedData):
            line = {
                "type": "session.skills_loaded",
                "data": {"errors": data.errors or [], "warnings": data.warnings or []},
            }
        elif isinstance(data, PermissionCompletedData):
            line = {
                "type": "permission.completed",
                "data": {"result": getattr(data.result, "kind", None)},
            }
        elif isinstance(data, SubagentStartedData):
            line = {
                "type": "subagent.started",
                "data": {
                    "toolCallId": data.tool_call_id,
                    "agentName": data.agent_name,
                    "agentDisplayName": data.agent_display_name,
                    "agentDescription": data.agent_description,
                },
            }
        elif isinstance(data, SubagentCompletedData | SubagentFailedData):
            failed = isinstance(data, SubagentFailedData)
            line = {
                "type": "subagent.failed" if failed else "subagent.completed",
                "data": {
                    "toolCallId": data.tool_call_id,
                    "agentName": data.agent_name,
                    "agentDisplayName": data.agent_display_name,
                    "error": data.error if isinstance(data, SubagentFailedData) else None,
                    "cancelled": getattr(data, "cancelled", None),
                    "totalToolCalls": data.total_tool_calls,
                    "durationMs": data.duration.total_seconds() * 1000 if data.duration else None,
                },
            }
        elif isinstance(data, AssistantTurnEndData):
            line = {"type": "assistant.turn_end", "data": {}}
        elif isinstance(data, SessionErrorData):
            line = {"type": "session.error", "data": {"message": data.message}}
        elif isinstance(data, SessionUsageCheckpointData):
            snapshot = data._accounting_snapshot
            details = snapshot.token_details if snapshot else None
            line = {
                "type": "session.usage_checkpoint",
                "data": {
                    "totalNanoAiu": data.total_nano_aiu,
                    "accountingSnapshot": {
                        "tokenDetails": {
                            key: {"tokenCount": value.token_count}
                            for key, value in (details or {}).items()
                        }
                    },
                },
            }
        else:
            return []
        return self.mapper.map_json(line)

    async def stop(self) -> None:
        self._stopped = True
        if self._session is not None:
            await self._session.abort()
