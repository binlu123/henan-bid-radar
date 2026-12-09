from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import focus, settings  # noqa: E402
from src.scoring import score_item  # noqa: E402
from src.store import Store  # noqa: E402


def main() -> int:
    profile = json.loads((settings.CONFIG_DIR / "profile.json").read_text(encoding="utf-8"))
    store = Store(settings.DATA_DIR / "bids.db")
    rows = store.projects(days=365)

    categories: Counter[str] = Counter()
    brands: Counter[str] = Counter()
    relevant = 0
    for row in rows:
        text = row.get("raw_content") or row.get("summary") or ""
        info = focus.classify(row.get("title") or "", text, profile)
        score, grade, reasons = score_item({**row, **info}, profile)
        store.update_focus(row["id"], info, score, grade, reasons)
        if info["office_relevant"]:
            relevant += 1
            categories[info["focus_category"]] += 1
        for brand in info["brand_hits"]:
            brands[brand] += 1

    store.commit()
    store.checkpoint()
    print(f"已重新分类 {len(rows)} 条公告，办公相关 {relevant} 条")
    print("品类分布：" + "，".join(f"{name} {count}" for name, count in categories.most_common()))
    print("品牌提及：" + "，".join(f"{name} {count}" for name, count in brands.most_common()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
