from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import settings, util  # noqa: E402
from src import focus  # noqa: E402
from src.adapters import EpointAdapter, HenanProcurementAdapter  # noqa: E402
from src.enrich import enrich_high_priority  # noqa: E402
from src.extract import enrich  # noqa: E402
from src.notify import send_feishu  # noqa: E402
from src.scoring import score_item  # noqa: E402
from src.site_builder import build  # noqa: E402
from src.store import Store  # noqa: E402


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def collect(
    config: dict, lookback_days: int, known_content: dict[str, str] | None = None
) -> tuple[list[dict], list[dict]]:
    items: list[dict] = []
    statuses: list[dict] = []

    provincial = config.get("provincial", {})
    if provincial.get("enabled"):
        try:
            fetched = HenanProcurementAdapter(provincial, lookback_days, known_content).fetch()
            items.extend(fetched)
            statuses.append({"source": provincial.get("name"), "ok": True, "count": len(fetched)})
            print(f"[抓取] {provincial.get('name')}：{len(fetched)} 条")
        except Exception as exc:
            statuses.append({"source": provincial.get("name"), "ok": False, "error": str(exc)})
            print(f"[抓取失败] {provincial.get('name')}：{exc}", file=sys.stderr)

    for site in config.get("epoint_sites", []):
        if not site.get("enabled"):
            continue
        try:
            fetched = EpointAdapter(site, lookback_days, known_content).fetch()
            items.extend(fetched)
            statuses.append({"source": site.get("name"), "ok": True, "count": len(fetched)})
            print(f"[抓取] {site.get('name')}：{len(fetched)} 条")
        except Exception as exc:
            statuses.append({"source": site.get("name"), "ok": False, "error": str(exc)})
            print(f"[抓取失败] {site.get('name')}：{exc}", file=sys.stderr)

    return items, statuses


def run(args: argparse.Namespace) -> int:
    config = load_json(settings.CONFIG_DIR / "sources.json")
    profile = load_json(settings.CONFIG_DIR / "profile.json")
    if args.keywords:
        keywords = [word.strip() for word in args.keywords.split(",") if word.strip()]
        config.get("provincial", {})["keywords"] = keywords
        for site in config.get("epoint_sites", []):
            site["keywords"] = keywords
    lookback = args.days or int(config.get("lookback_days", 45))

    store = Store(settings.DATA_DIR / "bids.db")
    existing_by_url = {row["url"]: row for row in store.projects(days=365)}
    raw_items, statuses = collect(config, lookback, store.content_by_url())
    if not raw_items:
        print("本轮未抓取到公告，保留既有数据并继续生成站点。")

    now = util.now_cn().isoformat(timespec="seconds")
    counters = {"tender": 0, "award": 0, "other": 0, "awards": 0, "errors": 0}

    for raw in raw_items:
        try:
            cached = raw.get("from_cache") and raw.get("url") in existing_by_url
            if cached:
                previous = existing_by_url[raw["url"]]
                store.touch(previous["id"], now, raw.get("publish_date"))
                counters[previous.get("notice_type", "other")] = (
                    counters.get(previous.get("notice_type", "other"), 0) + 1
                )
                continue

            item = enrich(raw, profile)
            project_id = util.hash_id(item.get("source_name", ""), item.get("source_key") or item.get("url", ""))
            item["id"] = project_id
            item["publish_date"] = item.get("publish_date") or date.today().isoformat()
            item["first_seen"] = now
            item["last_seen"] = now

            score, grade, reasons = score_item(item, profile)
            item["score"] = score
            item["grade"] = grade
            item["reasons"] = reasons
            store.upsert_project(item)

            notice_type = item.get("notice_type", "other")
            counters[notice_type] = counters.get(notice_type, 0) + 1

            if notice_type == "award":
                awards = []
                for index, company in enumerate(item.get("companies", [])[:5]):
                    awards.append({
                        "id": util.hash_id(project_id, company),
                        "company": company,
                        "amount_wan": item.get("budget_wan") if index == 0 else None,
                        "buyer": item.get("buyer"),
                        "city": item.get("city"),
                        "category": item.get("category"),
                        "publish_date": item.get("publish_date"),
                        "title": item.get("title"),
                        "url": item.get("url"),
                        "first_seen": now,
                    })
                store.replace_awards(project_id, awards)
                counters["awards"] += len(awards)
        except Exception as exc:
            counters["errors"] += 1
            print(f"[解析失败] {raw.get('title', '')[:40]}：{exc}", file=sys.stderr)

    store.commit()

    # 每轮对全库重新做办公品类与品牌标注，确保历史缓存数据同步更新。
    for row in store.projects(days=365):
        info = focus.classify(
            row.get("title") or "",
            row.get("raw_content") or row.get("summary") or "",
            profile,
        )
        score, grade, reasons = score_item({**row, **info}, profile)
        store.update_focus(row["id"], info, score, grade, reasons)
    store.commit()

    ai_count = 0
    if not args.no_llm:
        try:
            ai_count = enrich_high_priority(store)
            if ai_count:
                print(f"[AI] 已生成 {ai_count} 条商机解读")
        except Exception:
            print("[AI] 商机解读失败，不影响主流程", file=sys.stderr)
            traceback.print_exc()

    result = build(store, config)
    notified = False
    if not args.no_notify:
        notified = send_feishu(result, result["high_projects"])

    run_log = {
        "finished_at": result["generated_at"],
        "lookback_days": lookback,
        "fetched": len(raw_items),
        "counters": counters,
        "ai_enriched": ai_count,
        "notified": notified,
        "sources": statuses,
        "stats": result["stats"],
    }
    (settings.DATA_DIR / "last_run.json").write_text(
        json.dumps(run_log, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        f"[完成] 抓取 {len(raw_items)} 条，招标 {counters['tender']} 条，"
        f"结果 {counters['award']} 条，识别中标企业 {counters['awards']} 条，"
        f"高优先级 {result['stats']['high']} 条，站点输出 {result['site_dir']}"
    )

    store.checkpoint()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="河南招投标情报抓取与站点生成")
    parser.add_argument("--days", type=int, default=0, help="回溯天数，默认读取 sources.json")
    parser.add_argument("--no-llm", action="store_true", help="跳过可选的大模型解读")
    parser.add_argument("--no-notify", action="store_true", help="跳过飞书通知")
    parser.add_argument("--keywords", help="仅抓取指定关键词，多个用逗号分隔")
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
