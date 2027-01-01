"""Helpers shared by the framework adapters."""
from __future__ import annotations

import asyncio
import json
from typing import Any

from ..runtime.context import AgentRun, ApprovalDenied, LimitExceeded
from ..runtime.tools import PortableTool, ToolCallError, result_text


async def invoke(tool: PortableTool, args: Any, run: AgentRun) -> str:
    """Call a portable tool from a framework tool wrapper and return what the model sees.

    Tool errors and denied approvals become error text the model can react to,
    as every framework does with its own tools. Exceeding a limit stops the run.
    """
    if isinstance(args, str):
        args = json.loads(args) if args.strip() else {}
    try:
        return result_text(await tool.call(args or {}, run))
    except LimitExceeded:
        raise
    except ApprovalDenied as e:
        return f"error: APPROVAL_DENIED: {e}"
    except ToolCallError as e:
        return f"error: {e}"


def invoke_sync(tool: PortableTool, args: Any, run: AgentRun, loop: asyncio.AbstractEventLoop) -> str:
    """The same from a framework that calls tools synchronously in a worker thread."""
    fut = asyncio.run_coroutine_threadsafe(invoke(tool, args, run), loop)
    return fut.result()


def final_text(output: Any) -> str:
    return output if isinstance(output, str) else json.dumps(output, sort_keys=True, default=str)


def model_settings(cfg: Any) -> dict[str, Any]:
    p = dict(cfg.parameters or {})
    return {k: p[k] for k in ("temperature", "top_p", "max_output_tokens", "seed") if k in p}
