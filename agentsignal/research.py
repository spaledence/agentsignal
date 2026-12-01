"""Two-step account research.

Step 1 (research): Claude uses web search/fetch to gather evidence and writes notes.
Step 2 (extract):  Claude converts the notes into a validated AccountResearch object.
Then every cited URL is checked against the URLs the tools actually returned, so a
hallucinated source can't earn points.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from functools import lru_cache
from urllib.parse import urlsplit

import anthropic

from .config import MODEL, PRICE_IN, PRICE_OUT, WEB_SEARCH_PER_1K
from .models import AccountResearch, RunStats, ScoredEvidence

URL_RE = re.compile(r"https?://[^\s\"'\\<>)\]]+")


@lru_cache
def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic()

BETAS = ["server-side-fallback-2026-07-01"]   # re-run on a fallback model if a request is declined

DEPTHS = {
    "standard": {"searches": 6, "fetches": 3, "extra": ""},
    "deep": {
        "searches": 14,
        "fetches": 6,
        "extra": (
            "This is a DEEP pass: the company may have little public content, so go wider. Also check: "
            "their job board (Ashby/Greenhouse/Lever/YC Work at a Startup) for every open engineering, "
            "security and IT role; LinkedIn company page and employee count; Crunchbase/YC profile; "
            "founders' and engineers' posts on X and LinkedIn; podcast or conference appearances; "
            "their GitHub org; their docs/security/trust page (SOC 2, AI policy); and their customers' or "
            "partners' case studies. Try different phrasings, not one query per signal."
        ),
    },
}


def _tools(depth: str) -> list[dict]:
    d = DEPTHS[depth]
    return [
        {"type": "web_search_20260209", "name": "web_search", "max_uses": d["searches"]},
        # Fetched pages are the main token cost; cap how much of each page is read.
        {"type": "web_fetch_20260209", "name": "web_fetch", "max_uses": d["fetches"],
         "max_content_tokens": 8000},
    ]


def _norm(url: str) -> str:
    p = urlsplit(url.strip())
    host = p.netloc.lower().removeprefix("www.")
    return f"{host}{p.path.rstrip('/')}".lower()


def _signal_block(cfg: dict) -> str:
    lines = []
    for key, s in cfg["signals"].items():
        if key == "recency":
            continue
        ex = "; ".join(s.get("examples", []))
        no = "; ".join(s.get("does_not_count", []))
        lines.append(f"- {key}: {s['why']} Examples: {ex}" + (f". Does NOT count: {no}" if no else ""))
    for key, s in cfg.get("negative_signals", {}).items():
        ex = "; ".join(s.get("examples", []))
        no = "; ".join(s.get("does_not_count", []))
        lines.append(f"- {key} (NEGATIVE - counts against fit; be strict): {s['why']} "
                     f"Examples: {ex}. Does NOT count: {no}")
    return "\n".join(lines)


def _research_prompt(company: str, cfg: dict, hint: str | None, depth: str = "standard") -> str:
    c = cfg["company"]
    extra = DEPTHS[depth]["extra"]
    return f"""You are researching whether {company}{f' ({hint})' if hint else ''} is a good prospect for {c['name']}.

About {c['name']}: {c['one_liner']}

Look for concrete, public evidence of these buying signals:
{_signal_block(cfg)}

Where to look: {cfg.get('research', {}).get('where_to_look') or 'their careers/job posts, engineering blog, GitHub org, conference talks, and news from the last 12 months'}. Use web_fetch to read the most promising pages so you can quote them exactly.
{extra}
Check every signal, including the negative one, and keep track of what you searched for each, so you can report "searched, nothing found" as clearly as a hit.

Also determine: their primary domain, industry, approximate employee count, whether they are a known {c['name']} customer (known customers: {', '.join(c['existing_customers'])}), and whether they are a competitor ({c.get('competitor_description') or 'they sell a product that competes with ' + c['name']}).
Check these hard disqualifiers and report any that apply (with a short reason) in disqualifier_flags: {'; '.join(cfg.get('icp', {}).get('hard_disqualifiers', [])) or 'none'}.

Rules:
- Only report evidence you actually saw in a search result or fetched page. For each item give the exact URL, the publish date if shown, and a short verbatim quote.
- Only report evidence that matches a signal's definition above. Generic statements ("we use AI", "fast-growing") are not evidence; skip them.
- If you find little or nothing, say so plainly. A clear "no evidence" is a useful result.

Finish with research notes organized by signal, listing every source URL you relied on."""


def _extract_prompt(company: str, cfg: dict, notes: str) -> str:
    personas = "\n".join(f"- {k}: {p['pain']}" for k, p in cfg["personas"].items())
    signals = ", ".join(
        [k for k in cfg["signals"] if k != "recency"] + list(cfg.get("negative_signals", {}))
    )
    return f"""Convert these research notes about {company} into the structured record.

Signal keys (use exactly): {signals}
Persona keys (pick the best primary buyer, or null if no evidence):
{personas}

Be strict with negative signals and with every signal's 'does not count' rules; when in doubt, leave it out and add an open question.
Only include evidence items that have a specific source URL and a verbatim quote in the notes. Do not invent URLs, dates or quotes. Put anything uncertain in open_questions.

signal_checks: exactly one entry for EACH signal key above. status "found" only if an evidence item backs it; "unconfirmed" if there was a lead you could not verify; otherwise "not_found". The note says what was checked.
research_notes: readable markdown notes, organized by signal: where you looked, what you found or didn't, with URLs.

<notes>
{notes}
</notes>"""


def _usage(resp, stats: RunStats) -> None:
    u = resp.usage
    stats.input_tokens += (u.input_tokens or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0) \
        + (getattr(u, "cache_creation_input_tokens", 0) or 0)
    stats.output_tokens += u.output_tokens or 0
    stu = getattr(u, "server_tool_use", None)
    if stu:
        stats.web_searches += getattr(stu, "web_search_requests", 0) or 0


def _collect_urls(content) -> set[str]:
    urls = set()
    for b in content:
        if b.type == "web_search_tool_result" and isinstance(b.content, list):
            urls.update(_norm(r.url) for r in b.content if getattr(r, "url", None))
        elif b.type == "web_fetch_tool_result":
            u = getattr(b.content, "url", None)
            if u:
                urls.add(_norm(u))
    return urls


def available_backends() -> list[str]:
    out = []
    if shutil.which("claude"):
        out.append("claude_code")
    out.append("api")
    return out


def default_backend() -> str:
    return os.environ.get("AGENTSIGNAL_BACKEND") or available_backends()[0]


def research_company(company: str, cfg: dict, hint: str | None = None,
                     backend: str | None = None, progress=None, depth: str = "standard"):
    """Returns (record, scored_evidence, notes, stats).

    backend: "claude_code" runs headless Claude Code on your logged-in Claude subscription;
             "api" uses the Anthropic API (billed per token).
    progress: optional callback(str) for live status lines.
    depth: "standard" or "deep" (more searches, wider sources; for companies with little public info).
    """
    backend = backend or default_backend()
    if backend == "claude_code":
        return _research_claude_code(company, cfg, hint, progress, depth)
    return _research_api(company, cfg, hint, progress, depth)


def _research_claude_code(company: str, cfg: dict, hint: str | None, progress, depth: str):
    """One headless Claude Code run: web research + structured output in a single pass."""
    stats = RunStats(backend="claude_code", depth=depth)
    t0 = time.time()
    prompt = (
        _research_prompt(company, cfg, hint, depth)
        + f"\n\nUse up to {DEPTHS[depth]['searches']} searches and {DEPTHS[depth]['fetches']} page fetches.\n\n"
        + _extract_prompt(company, cfg, "(your research above)").split("<notes>")[0]
    )
    schema = json.dumps(AccountResearch.model_json_schema())
    env = {k: v for k, v in os.environ.items()
           if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")}
    cmd = [
        shutil.which("claude"), "-p", prompt,
        "--output-format", "stream-json", "--verbose",
        "--no-session-persistence",
        "--model", "opus",
        "--tools", "WebSearch,WebFetch",
        "--allowedTools", "WebSearch", "WebFetch",
        "--json-schema", schema,
    ]
    proc = subprocess.Popen(
        cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", env=env, cwd=tempfile.gettempdir(),
    )
    seen_urls: set[str] = set()
    notes_parts: list[str] = []
    result = None
    for line in proc.stdout:
        try:
            m = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = m.get("type")
        if t in ("assistant", "user"):
            content = m.get("message", {}).get("content")
            for b in content if isinstance(content, list) else []:
                bt = b.get("type")
                if bt == "tool_use":
                    inp = b.get("input", {})
                    if b.get("name") == "WebSearch":
                        stats.web_searches += 1
                        progress and progress(f"Searching: {inp.get('query')}")
                    elif b.get("name") == "WebFetch":
                        url = inp.get("url", "")
                        seen_urls.add(_norm(url))
                        progress and progress(f"Reading: {url}")
                    elif b.get("name") == "StructuredOutput":
                        progress and progress("Writing structured record...")
                elif bt == "tool_result":
                    seen_urls |= {_norm(u) for u in URL_RE.findall(json.dumps(b.get("content")))}
                elif bt == "text" and t == "assistant":
                    notes_parts.append(b.get("text", ""))
        elif t == "result":
            result = m
    proc.wait(timeout=60)

    if not result or result.get("is_error") or not result.get("structured_output"):
        err = (result or {}).get("result") or proc.stderr.read()[-500:]
        raise RuntimeError(f"Claude Code research failed for {company}: {err}")

    record = AccountResearch.model_validate(result["structured_output"])
    u = result.get("usage", {})
    stats.input_tokens = sum(u.get(k, 0) or 0 for k in
                             ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    stats.output_tokens = u.get("output_tokens", 0) or 0
    stats.est_api_cost_usd = round(result.get("total_cost_usd", 0) or 0, 4)
    stats.cost_usd = 0.0   # covered by the Claude subscription
    stats.seconds = round(time.time() - t0, 1)

    scored = [
        ScoredEvidence(**e.model_dump(), verified=_norm(e.source_url) in seen_urls)
        for e in record.evidence
    ]
    notes = record.research_notes or "\n".join(p for p in notes_parts if p.strip())
    return record, scored, notes, stats


def _research_api(company: str, cfg: dict, hint: str | None, progress, depth: str):
    client = _client()
    stats = RunStats(backend="api", depth=depth)
    t0 = time.time()
    progress and progress("Researching via Anthropic API...")

    # Step 1: research with web tools
    messages = [{"role": "user", "content": _research_prompt(company, cfg, hint, depth)}]
    seen_urls: set[str] = set()
    for _ in range(6):  # resume paused server-tool turns
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=BETAS,
            fallbacks="default",
            output_config={"effort": "medium"},
            tools=_tools(depth),
            messages=messages,
        )
        _usage(resp, stats)
        seen_urls |= _collect_urls(resp.content)
        if resp.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": resp.content})
            continue
        break
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"Research declined for {company}: {resp.stop_details}")
    notes = "\n".join(b.text for b in resp.content if b.type == "text")

    # Step 2: structured extraction
    parsed = client.messages.parse(
        model=MODEL,
        max_tokens=16000,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": _extract_prompt(company, cfg, notes)}],
        output_format=AccountResearch,
    )
    _usage(parsed, stats)
    record: AccountResearch = parsed.parsed_output

    # Verify every cited URL against what the tools actually returned
    scored = [
        ScoredEvidence(**e.model_dump(), verified=_norm(e.source_url) in seen_urls)
        for e in record.evidence
    ]

    stats.seconds = round(time.time() - t0, 1)
    stats.cost_usd = stats.est_api_cost_usd = round(
        stats.input_tokens / 1e6 * PRICE_IN
        + stats.output_tokens / 1e6 * PRICE_OUT
        + stats.web_searches / 1000 * WEB_SEARCH_PER_1K,
        4,
    )
    return record, scored, notes, stats
