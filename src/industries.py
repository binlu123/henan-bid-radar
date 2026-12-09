from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def load_industries(config_dir: Path) -> list[dict]:
    path = config_dir / "industries.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def classify_industries(
    title: str, buyer: str, text: str, industries: list[dict]
) -> list[str]:
    haystack = f"{title}\n{buyer}\n{(text or '')[:4000]}"
    scored: list[tuple[int, int, str]] = []
    for order, industry in enumerate(industries):
        name = industry.get("name") or ""
        hits = sum(haystack.count(word) for word in industry.get("keywords", []))
        if hits:
            scored.append((hits, -order, name))
    scored.sort(reverse=True)
    return [name for _, _, name in scored]
