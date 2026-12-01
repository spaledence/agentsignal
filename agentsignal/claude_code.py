"""Run headless Claude Code on the user's logged-in Claude subscription and get structured output."""
import json
import os
import shutil
import subprocess
import tempfile
from typing import Callable, Optional, Type, TypeVar

from pydantic import BaseModel

from .research import URL_RE, _norm

T = TypeVar("T", bound=BaseModel)


def available() -> bool:
    return shutil.which("claude") is not None


def run_structured(
    prompt: str,
    model_cls: Type[T],
    tools: list[str] | None = None,
    progress: Optional[Callable[[str], None]] = None,
    timeout: int = 900,
    seen_urls: set[str] | None = None,
) -> tuple[T, dict, list[dict]]:
    """Returns (parsed model, final result event, tool_use inputs seen).

    If `seen_urls` is given, it is filled with every URL the tools actually returned or fetched
    (normalized), so callers can verify cited sources.

    Uses only the subscription login: API-key env vars are stripped so Claude Code
    can't fall back to per-token billing.
    """
    env = {k: v for k, v in os.environ.items()
           if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")}
    tools = tools or []
    cmd = [shutil.which("claude"), "-p", prompt,
           "--output-format", "stream-json", "--verbose", "--no-session-persistence",
           "--model", "opus", "--tools", ",".join(tools),
           "--json-schema", json.dumps(model_cls.model_json_schema())]
    if tools:
        cmd += ["--allowedTools", *tools]
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace", env=env,
                            cwd=tempfile.gettempdir())
    result, uses = None, []
    for line in proc.stdout:
        try:
            m = json.loads(line)
        except json.JSONDecodeError:
            continue
        if m.get("type") in ("assistant", "user"):
            content = m.get("message", {}).get("content")
            for b in content if isinstance(content, list) else []:
                if b.get("type") == "tool_result" and seen_urls is not None:
                    seen_urls |= {_norm(u) for u in URL_RE.findall(json.dumps(b.get("content")))}
                if b.get("type") == "tool_use":
                    uses.append({"name": b.get("name"), **(b.get("input") or {})})
                    if seen_urls is not None and b.get("name") == "WebFetch":
                        seen_urls.add(_norm((b.get("input") or {}).get("url", "")))
                    if progress:
                        inp = b.get("input") or {}
                        label = inp.get("query") or inp.get("url") or ""
                        progress(f"{b.get('name')}: {label}" if label else f"{b.get('name')}...")
        elif m.get("type") == "result":
            result = m
    proc.wait(timeout=timeout)
    if not result or result.get("is_error") or not result.get("structured_output"):
        err = (result or {}).get("result") or proc.stderr.read()[-500:]
        raise RuntimeError(f"Claude Code run failed: {err}")
    return model_cls.model_validate(result["structured_output"]), result, uses
