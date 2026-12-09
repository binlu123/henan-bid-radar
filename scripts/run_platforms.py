from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import settings  # noqa: E402
from src.platforms import PlatformStore, crawl, load_platform_config  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="采集办公集采平台公开商品价格")
    parser.add_argument("--keywords", default="", help="逗号分隔关键词，默认读取 config/platforms.json")
    parser.add_argument("--pages", type=int, default=0, help="每个关键词采集页数")
    parser.add_argument("--only", default="", help="只跑指定平台 id，逗号分隔")
    args = parser.parse_args()

    config = load_platform_config()
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()] or None
    only = [p.strip() for p in args.only.split(",") if p.strip()] or None

    products, runs = crawl(
        config=config,
        keywords=keywords,
        pages=args.pages or None,
        only=only,
    )

    store = PlatformStore(settings.DATA_DIR / "platforms.db")
    store.save(products, runs)
    snapshot = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "keywords": keywords or config.get("keywords", []),
        "products": store.latest_products(limit=2000),
        "runs": runs,
    }
    (settings.DATA_DIR / "platform_products.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    csv_path = settings.DATA_DIR / "platform_products.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "平台", "品牌", "商品名称", "价格", "计价单位", "商品编号", "命中关键词", "链接", "采集时间",
        ])
        for item in snapshot["products"]:
            writer.writerow([
                item["platform_name"], item.get("brand", ""), item["title"],
                item.get("price_text", ""), item.get("unit", ""), item["sku"],
                item.get("keyword", ""), item.get("url", ""), item.get("captured_at", ""),
            ])
    store.close()

    print(f"采集完成：{len(products)} 条商品，{len(runs)} 个平台")
    for run in runs:
        flag = "OK " if run["status"] == "ok" else "ERR"
        print(f"  [{flag}] {run['platform_name']}: {run['count']} 条 {run['error']}")
    print(f"数据文件：{settings.DATA_DIR / 'platform_products.json'}")
    print(f"CSV：{csv_path}")


if __name__ == "__main__":
    main()
