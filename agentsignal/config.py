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
