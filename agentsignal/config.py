from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

MODEL = "claude-opus-5-5"
# $ per 1M tokens (Claude Opus 5.5). Web search is billed per search on top of tokens;
# verify the current rate on the Anthropic pricing page.
PRICE_IN, PRICE_OUT = 4.00, 20.00
WEB_SEARCH_PER_1K = 10.00


CONFIG_DIR = ROOT / "config"       # profiles you create (gitignored: they're yours)
EXAMPLES_DIR = ROOT / "examples"   # worked examples shipped with the repo
DEMO_PROFILE = "mintive"           # what the read-only hosted demo shows
_ACTIVE = ROOT / "data" / "active_profile.txt"


def config_path(name: str) -> Path:
    mine = CONFIG_DIR / f"{name}.yaml"
    example = EXAMPLES_DIR / f"{name}.yaml"
    return example if not mine.exists() and example.exists() else mine


def load_config(name: str) -> dict:
    with open(config_path(name), encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_active() -> str | None:
    """The profile the dashboard is working on, or None before the user has set one up."""
    try:
        name = _ACTIVE.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    return name if name and config_path(name).exists() else None


def set_active(name: str | None) -> None:
    _ACTIVE.parent.mkdir(exist_ok=True)
    if name:
        _ACTIVE.write_text(name, encoding="utf-8")
    else:
        _ACTIVE.unlink(missing_ok=True)


def unique_slug(name: str, taken: set[str] = frozenset()) -> str:
    """A profile name not used by any config, example, or stored research (so old data never attaches)."""
    import re
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "profile"
    slug, n = base, 2
    while config_path(slug).exists() or slug in taken:
        slug, n = f"{base}_{n}", n + 1
    return slug


def save_config(name: str, cfg: dict, header: str = "") -> str:
    """Write a whole profile to config/<name>.yaml."""
    CONFIG_DIR.mkdir(exist_ok=True)
    path = CONFIG_DIR / f"{name}.yaml"
    body = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=100)
    path.write_text((header + "\n" if header else "") + body, encoding="utf-8")
    return str(path)


def save_signals(name: str, cfg: dict) -> str:
    return save_sections(name, cfg, ("signals", "negative_signals"))


def save_sections(name: str, cfg: dict, keys: tuple[str, ...]) -> str:
    """Replace only the given top-level sections of the profile file, keeping every other line
    (and its comments) as written."""
    import re
    path = config_path(name)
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

    for key in keys:
        sp = span(key)
        if sp:
            lines[sp[0]:sp[1]] = dump(key)
        else:
            at = span("signals")[1] if key == "negative_signals" and span("signals") else len(lines)
            lines[at:at] = [""] + dump(key)
    text = "\n".join(lines) + "\n"
    saved = yaml.safe_load(text)
    assert all((saved.get(k) or {}) == (cfg.get(k) or {}) for k in keys)
    path.write_text(text, encoding="utf-8")
    return str(path)
