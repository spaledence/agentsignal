from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

MODEL = "claude-opus-5-5"
# $ per 1M tokens (Claude Opus 5.5). Web search is billed per search on top of tokens;
# verify the current rate on the Anthropic pricing page.
PRICE_IN, PRICE_OUT = 4.00, 20.00
WEB_SEARCH_PER_1K = 10.00


DEFAULT_TARGET = "mintive"


def list_targets() -> list[str]:
    return sorted(p.stem for p in (ROOT / "config").glob("*.yaml"))


def load_config(name: str = DEFAULT_TARGET) -> dict:
    with open(ROOT / "config" / f"{name}.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def save_config(name: str, cfg: dict, header: str = "") -> str:
    """Write a target config. Comments in an existing file are not preserved (git keeps history)."""
    path = ROOT / "config" / f"{name}.yaml"
    body = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=100)
    path.write_text((header + "\n" if header else "") + body, encoding="utf-8")
    return str(path)


def save_signals(name: str, cfg: dict) -> str:
    """Replace only the signals / negative_signals sections of config/<name>.yaml, keeping every
    other line (and its comments) as written."""
    import re
    path = ROOT / "config" / f"{name}.yaml"
    lines = path.read_text(encoding="utf-8").splitlines()
    top = re.compile(r"^([A-Za-z_][\w-]*):")

    def dump(key):
        return yaml.safe_dump({key: cfg.get(key) or {}}, sort_keys=False, allow_unicode=True, width=100).splitlines()

    def span(key):
        start = next((i for i, l in enumerate(lines) if (m := top.match(l)) and m.group(1) == key), None)
        if start is None:
            return None
        end = next((i for i in range(start + 1, len(lines)) if top.match(lines[i])), len(lines))
        while end > start + 1 and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
            end -= 1                      # leave comments that introduce the next section alone
        return start, end

    for key in ("signals", "negative_signals"):
        sp = span(key)
        if sp:
            lines[sp[0]:sp[1]] = dump(key)
        else:
            at = span("signals")[1] if key == "negative_signals" and span("signals") else len(lines)
            lines[at:at] = [""] + dump(key)
    text = "\n".join(lines) + "\n"
    saved = yaml.safe_load(text)
    assert saved["signals"] == cfg["signals"] and (saved.get("negative_signals") or {}) == (cfg.get("negative_signals") or {})
    path.write_text(text, encoding="utf-8")
    return str(path)
