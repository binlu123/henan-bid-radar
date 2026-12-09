from __future__ import annotations

import csv
import json
import shutil
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import settings, util
from .extract import aggregate_companies
from .industries import load_industries

GRADE_CLASS = {
    "高": "badge-high",
    "中": "badge-mid",
    "低": "badge-low",
    "结果": "badge-result",
}

INTENT_CLASS = {
    "高": "badge-high",
    "中": "badge-mid",
    "低": "badge-low",
}


def _load_source_cfg() -> dict:
    return json.loads((settings.CONFIG_DIR / "sources.json").read_text(encoding="utf-8"))


def _public_project(project: dict, company_slugs: dict[str, str]) -> dict:
    reasons = project.get("reasons") or "[]"
    tags = project.get("tags") or "[]"
    focus_tags = project.get("focus_tags") or "[]"
    brand_hits = project.get("brand_hits") or "[]"
    brand_context = project.get("brand_context") or "[]"
    industries = project.get("industries") or "[]"
    for key, raw in (
        ("reasons", reasons), ("tags", tags), ("focus_tags", focus_tags),
        ("brand_hits", brand_hits), ("brand_context", brand_context),
        ("industries", industries),
    ):
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else (raw or [])
        except (TypeError, ValueError):
            parsed = []
        project[key] = parsed

    phone = project.get("phone") or ""
    if settings.MASK_CONTACT and phone:
        phone = util.mask_phone(phone)

    companies = []
    if project.get("notice_type") == "award":
        try:
            names = json.loads(project.get("company_names") or "[]")
        except (TypeError, ValueError):
            names = []
        for name in names:
            companies.append({
                "name": name,
                "slug": company_slugs.get(name, ""),
            })

    return {
        **project,
        "reasons": project["reasons"],
        "tags": project["tags"],
        "focus_tags": project["focus_tags"],
        "brand_hits": project["brand_hits"],
        "brand_context": project["brand_context"],
        "industries": project["industries"],
        "grade_class": GRADE_CLASS.get(project.get("grade", ""), "badge-result"),
        "detail_url": f"project/{project['id']}.html",
        "phone": phone,
        "companies": companies,
    }


def build(store, sources_cfg: dict) -> dict:
    today = date.today()
    all_projects = store.projects(days=365)
    projects = [p for p in all_projects if p.get("office_relevant")]
    office_ids = {p["id"] for p in projects}
    awards = [a for a in store.awards(days=365) if a.get("project_id") in office_ids]
    companies = aggregate_companies(awards)

    # 结果公告中的企业名称写入项目，便于详情页展示
    award_names: dict[str, list[str]] = {}
    for award in awards:
        if award.get("project_id") and award.get("company"):
            award_names.setdefault(award["project_id"], []).append(award["company"])

    company_slugs: dict[str, str] = {}
    for company in companies:
        company["slug"] = util.hash_id(company["name"])
        company_slugs[company["name"]] = company["slug"]
        company["cities"] = [name for name, _ in company["cities"].most_common(8)]
        company["categories"] = [name for name, _ in company["categories"].most_common(6)]
        company["intent_class"] = INTENT_CLASS.get(company["intent"], "badge-low")
        company["detail_url"] = f"company/{company['slug']}.html"
        for record in company["records"]:
            record["project_id"] = record.get("project_id") or ""

    public_projects = []
    for project in projects:
        project["company_names"] = json.dumps(
            award_names.get(project["id"], []), ensure_ascii=False
        )
        public_projects.append(_public_project(project, company_slugs))

    tenders = [p for p in public_projects if p["notice_type"] == "tender"]
    open_tenders = []
    for project in tenders:
        if not project["deadline"]:
            if project["publish_date"] >= (today - timedelta(days=21)).isoformat():
                open_tenders.append(project)
        elif project["deadline"][:10] >= today.isoformat():
            open_tenders.append(project)

    # 静态站文件数有限，仅为高优先级与最新项目生成详情页，其余跳转原文。
    detail_limit = 30
    ranked = sorted(
        public_projects, key=lambda p: (p["publish_date"], p["score"]), reverse=True
    )
    ranked = sorted(
        ranked,
        key=lambda p: (
            0 if p["grade"] == "高" else 1,
            0 if p["notice_type"] == "tender" else 1,
        ),
    )
    detail_ids = {p["id"] for p in ranked[:detail_limit]}
    for project in public_projects:
        project["detail_url"] = (
            f"project/{project['id']}.html" if project["id"] in detail_ids else project["url"]
        )
    detail_by_id = {p["id"]: p["detail_url"] for p in public_projects}
    for company in companies:
        for record in company["records"]:
            record["detail_url"] = detail_by_id.get(
                record.get("project_id") or "", record.get("url") or ""
            )

    high_projects = [p for p in open_tenders if p["grade"] == "高"]
    high_projects.sort(key=lambda p: (p["score"], p["budget_wan"] or 0), reverse=True)

    latest = sorted(public_projects, key=lambda p: p["publish_date"], reverse=True)[:10]
    ticker_items = sorted(
        public_projects, key=lambda p: (p["publish_date"], p["score"]), reverse=True
    )[:12]

    industries_cfg = load_industries(settings.CONFIG_DIR)
    industry_windows = []
    for industry in industries_cfg:
        name = industry.get("name", "")
        matched = [
            p for p in public_projects if name in (p.get("industries") or [])
        ]
        matched.sort(key=lambda p: (p["publish_date"], p["score"]), reverse=True)
        industry_windows.append({
            "name": name,
            "count": len(matched),
            "latest": matched[0]["publish_date"] if matched else "",
            "projects": matched[:2],
        })

    # 图表数据
    trend_days = [(today - timedelta(days=i)).isoformat() for i in range(13, -1, -1)]
    date_counter = Counter(p["publish_date"] for p in public_projects)
    grade_counter = Counter(p["grade"] for p in tenders)
    city_counter = Counter(p["city"] for p in tenders)
    category_counter = Counter(p["focus_category"] for p in public_projects if p.get("focus_category"))
    city_top = city_counter.most_common(10)
    category_top = category_counter.most_common(8)
    brand_gg = sum(1 for p in public_projects if "格之格" in (p.get("brand_hits") or []))
    brand_pantum = sum(1 for p in public_projects if "奔图" in (p.get("brand_hits") or []))

    chart_data = {
        "trend": {
            "labels": [d[5:] for d in trend_days],
            "values": [date_counter.get(d, 0) for d in trend_days],
        },
        "grade": [
            {"name": "高", "value": grade_counter.get("高", 0)},
            {"name": "中", "value": grade_counter.get("中", 0)},
            {"name": "低", "value": grade_counter.get("低", 0)},
        ],
        "city": {
            "labels": [name for name, _ in city_top],
            "values": [value for _, value in city_top],
        },
        "category": {
            "labels": [name for name, _ in category_top],
            "values": [value for _, value in category_top],
        },
    }

    # 数据源统计
    source_counts = Counter(p["source_name"] for p in public_projects)
    sources = []
    provincial = sources_cfg.get("provincial", {})
    if provincial.get("enabled"):
        sources.append({
            "name": provincial.get("name", "河南省政府采购网"),
            "category": "政府采购",
            "count": source_counts.get(provincial.get("name"), 0),
        })
    for site in sources_cfg.get("epoint_sites", []):
        if site.get("enabled"):
            sources.append({
                "name": site.get("name", ""),
                "category": "公共资源交易",
                "count": source_counts.get(site.get("name"), 0),
            })

    stats = {
        "total": len(public_projects),
        "open": len(open_tenders),
        "high": len(high_projects),
        "cities": len({p["city"] for p in public_projects if p["city"]}),
        "companies": len(companies),
        "window_days": 365,
        "tenders": len(tenders),
        "awards": len([p for p in public_projects if p["notice_type"] == "award"]),
        "brand_gg": brand_gg,
        "brand_pantum": brand_pantum,
        "focus_categories": len(category_counter),
    }

    # 平台价格监控数据
    platform_cfg = json.loads((settings.CONFIG_DIR / "platforms.json").read_text(encoding="utf-8"))
    platform_snapshot: dict = {}
    snapshot_path = settings.DATA_DIR / "platform_products.json"
    if snapshot_path.exists():
        try:
            platform_snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        except ValueError:
            platform_snapshot = {}
    platform_products = platform_snapshot.get("products", [])
    platform_runs = {run["platform_id"]: run for run in platform_snapshot.get("runs", [])}
    status_labels = {
        "active": ("公开可抓", "status-active"),
        "login": ("需登录", "status-limited"),
        "browser": ("需浏览器", "status-limited"),
        "waf": ("WAF 防护", "status-limited"),
        "blocked": ("暂不可达", "status-blocked"),
    }
    all_platforms = []
    for item in platform_cfg.get("platforms", []):
        label, css = status_labels.get(item.get("status", ""), ("待确认", "status-blocked"))
        run = platform_runs.get(item["id"])
        all_platforms.append({
            **item,
            "status_label": label,
            "status_class": css,
            "latest": run["finished_at"] if run else "",
            "run_count": run["count"] if run else 0,
        })
    platforms = [p for p in all_platforms if p.get("status") == "active"]
    platform_stats = {
        "total": len(platforms),
        "active": len(platforms),
        "hidden": len(all_platforms) - len(platforms),
        "products": len(platform_products),
        "priced": sum(1 for p in platform_products if p.get("price") is not None),
        "brands": len({p.get("brand") for p in platform_products if p.get("brand")}),
        "updated": platform_snapshot.get("generated_at", ""),
    }

    generated_at = util.now_cn().strftime("%Y-%m-%d %H:%M")
    env = Environment(
        loader=FileSystemLoader(settings.TEMPLATE_DIR),
        autoescape=select_autoescape(["html", "xml"]),
    )

    site = settings.SITE_DIR
    shutil.rmtree(site / "project", ignore_errors=True)
    shutil.rmtree(site / "company", ignore_errors=True)
    (site / "project").mkdir(parents=True, exist_ok=True)
    (site / "company").mkdir(parents=True, exist_ok=True)
    (site / "data").mkdir(parents=True, exist_ok=True)

    common = {
        "generated_at": generated_at,
        "stats": stats,
        "sources": sources,
        "ticker_items": ticker_items,
    }

    (site / "index.html").write_text(
        env.get_template("index.html").render(
            **common,
            root="",
            active="home",
            high_projects=high_projects[:8],
            latest_projects=latest,
            top_companies=companies[:8],
            chart_data=chart_data,
            industry_windows=industry_windows,
        ),
        encoding="utf-8",
    )

    projects_data = sorted(
        public_projects, key=lambda p: (p["publish_date"], p["score"]), reverse=True
    )
    table_fields = (
        "id", "title", "city", "category", "grade", "grade_class", "score",
        "budget_wan", "deadline", "buyer", "contact", "phone", "tags",
        "focus_category", "focus_tags", "focus_score", "brand_hits",
        "opportunity_note", "industries", "notice_type", "publish_date",
        "source_name", "detail_url",
    )
    projects_table = [{key: project.get(key) for key in table_fields} for project in projects_data]
    (site / "projects.html").write_text(
        env.get_template("projects.html").render(
            **common,
            root="",
            active="projects",
            projects_data=projects_table,
        ),
        encoding="utf-8",
    )

    companies_data = companies[:25]
    company_table = [
        {
            "name": company["name"],
            "slug": company["slug"],
            "count": company["count"],
            "total_amount": company["total_amount"],
            "cities": company["cities"],
            "categories": company["categories"],
            "intent": company["intent"],
            "intent_class": company["intent_class"],
            "latest": company["latest"],
            "detail_url": company["detail_url"],
        }
        for company in companies_data
    ]
    (site / "companies.html").write_text(
        env.get_template("companies.html").render(
            **common,
            root="",
            active="companies",
            companies_data=company_table,
        ),
        encoding="utf-8",
    )

    (site / "about.html").write_text(
        env.get_template("about.html").render(**common, root="", active="about"),
        encoding="utf-8",
    )

    (site / "platforms.html").write_text(
        env.get_template("platforms.html").render(
            **common,
            root="",
            active="platforms",
            platforms=platforms,
            platform_products=platform_products[:400],
            platform_stats=platform_stats,
        ),
        encoding="utf-8",
    )

    project_template = env.get_template("project.html")
    for project in public_projects:
        if project["id"] not in detail_ids:
            continue
        output = site / "project" / f"{project['id']}.html"
        output.write_text(
            project_template.render(**common, root="../", active="projects", p=project),
            encoding="utf-8",
        )

    company_template = env.get_template("company.html")
    for company in companies_data:
        output = site / "company" / f"{company['slug']}.html"
        output.write_text(
            company_template.render(**common, root="../", active="companies", company=company),
            encoding="utf-8",
        )

    shutil.copytree(
        settings.TEMPLATE_DIR / "assets",
        site / "assets",
        dirs_exist_ok=True,
    )

    (site / "data" / "projects.json").write_text(
        json.dumps(projects_data, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    (site / "data" / "companies.json").write_text(
        json.dumps(companies_data, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    (site / "data" / "last_update.json").write_text(
        json.dumps(
            {
                "updated_at": generated_at,
                "projects": len(public_projects),
                "open_tenders": len(open_tenders),
                "high_priority": len(high_projects),
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )

    (site / "data" / "platform_products.json").write_text(
        json.dumps(platform_snapshot, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    platform_csv = settings.DATA_DIR / "platform_products.csv"
    if platform_csv.exists():
        shutil.copyfile(platform_csv, site / "data" / "platform_products.csv")

    with (site / "data" / "projects.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "发布时间", "地区", "公告类型", "标题", "采购单位", "预算(万元)",
            "截止时间", "优先级", "评分", "主品类", "业务标签", "品牌提及",
            "行业窗口", "机会提示", "联系人", "电话", "原文链接",
        ])
        for project in projects_data:
            writer.writerow([
                project["publish_date"], project["city"], project["category"],
                project["title"], project["buyer"], project["budget_wan"],
                project["deadline"], project["grade"], project["score"],
                project.get("focus_category") or "",
                "、".join(project.get("focus_tags") or []),
                "、".join(project.get("brand_hits") or []),
                "、".join(project.get("industries") or []),
                project.get("opportunity_note") or "",
                project["contact"], project["phone"], project["url"],
            ])

    return {
        "generated_at": generated_at,
        "stats": stats,
        "high_projects": high_projects,
        "top_companies": companies[:8],
        "site_dir": str(site),
    }
