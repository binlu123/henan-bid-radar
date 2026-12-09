from __future__ import annotations

import re

from . import industries as industry_mod
from . import settings

# 按“越具体越靠前”的顺序匹配，标题命中权重高于正文。
CATEGORY_RULES = [
    ("打印机耗材", 38, [
        r"打印机耗材", r"打印耗材", r"硒鼓", r"墨盒", r"墨粉", r"碳粉",
        r"粉盒", r"鼓组件", r"成像鼓", r"感光鼓", r"色带", r"墨水",
    ]),
    ("复印机耗材", 36, [
        r"复印机耗材", r"复印机硒鼓", r"复印机碳粉", r"复印机粉盒",
        r"复印机墨粉", r"复合机耗材", r"复合机硒鼓", r"复合机碳粉",
    ]),
    ("复印纸", 34, [
        r"复印纸", r"打印纸", r"静电复印纸", r"A4\s*纸", r"A3\s*纸",
        r"办公用纸",
    ]),
    ("激光打印机", 34, [
        r"激光打印机", r"激光打印", r"黑白激光", r"彩色激光", r"激光一体机",
    ]),
    ("多功能打印机", 34, [
        r"多功能打印机", r"多功能一体机", r"打印复印一体机",
        r"复印打印一体机", r"多功能复合机",
    ]),
    ("打印机", 30, [
        r"打印机", r"打印一体机",
    ]),
    ("办公用品", 24, [
        r"办公用品", r"办公耗材", r"办公文具", r"文具", r"书写工具",
        r"文件管理", r"桌面用品", r"办公设备", r"办公日杂",
    ]),
]

BRAND_RULES = {
    "格之格": [r"格之格", r"G\s*&\s*G", r"(?<![A-Za-z])GG(?![A-Za-z])"],
    "奔图": [r"奔图", r"Pantum"],
}


def _hits(text: str, patterns: list[str]) -> int:
    return sum(len(re.findall(pattern, text, flags=re.I)) for pattern in patterns)


def _snippets(text: str, patterns: list[str], brand: str) -> list[dict]:
    found: list[dict] = []
    seen: set[str] = set()
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.I):
            start = max(0, match.start() - 38)
            end = min(len(text), match.end() + 38)
            snippet = re.sub(r"\s+", " ", text[start:end]).strip()
            if snippet and snippet not in seen:
                seen.add(snippet)
                found.append({"brand": brand, "snippet": snippet})
            if len(found) >= 3:
                return found
    return found


def classify(title: str, text: str, profile: dict) -> dict:
    title = title or ""
    text = text or ""
    body = text[:6000]
    haystack = f"{title}\n{body}"

    scored: list[tuple[int, int, str]] = []
    for order, (name, weight, patterns) in enumerate(CATEGORY_RULES):
        title_hits = _hits(title, patterns)
        body_hits = _hits(body, patterns)
        if title_hits or body_hits:
            value = weight + min(24, title_hits * 6 + body_hits * 2)
            scored.append((value, -order, name))

    scored.sort(reverse=True)
    categories = [name for _, _, name in scored]
    primary = categories[0] if categories else ""

    # 复印机/复合机专用耗材优先于通用“硒鼓/粉盒”归类。
    if any(word in title for word in ("复印机", "复合机")) and "复印机耗材" in categories:
        categories.remove("复印机耗材")
        categories.insert(0, "复印机耗材")
        primary = "复印机耗材"

    # 标题明确是家具、电脑、工程等非目标品类，且没有更具体的打印/耗材/纸张信号时，直接排除。
    negatives = profile.get("negative_keywords", [])
    specific = {"激光打印机", "多功能打印机", "打印机耗材", "复印机耗材", "复印纸"}
    if any(word in title for word in negatives) and not (set(categories) & specific):
        categories = []
        primary = ""

    relevant = bool(categories)

    brand_hits: list[str] = []
    brand_context: list[dict] = []
    for brand, patterns in BRAND_RULES.items():
        if re.search("|".join(patterns), haystack, flags=re.I):
            brand_hits.append(brand)
            brand_context.extend(_snippets(haystack, patterns, brand))

    focus_score = scored[0][0] if scored else 0
    if "格之格" in brand_hits:
        focus_score += 14
    if "奔图" in brand_hits:
        focus_score += 10
    focus_score = min(100, focus_score)

    note = ""
    if relevant:
        if "格之格" in brand_hits:
            note = "公告明确提及格之格：优先核对指定型号与耗材清单，判断能否直供、替换或争取增量份额。"
        elif "奔图" in brand_hits:
            note = "公告提及奔图设备：重点跟踪其硒鼓、粉盒等耗材配套及后续替换需求，评估兼容耗材切入机会。"
        elif primary in ("打印机耗材", "复印机耗材"):
            note = "耗材类项目：核对硒鼓/粉盒型号、适配机型与年用量，核算替换成本与供货周期。"
        elif primary in ("激光打印机", "多功能打印机", "打印机"):
            note = "整机项目：关注随机耗材配置、后续耗材供应与维保绑定条件，提前布局耗材替换。"
        elif primary == "复印纸":
            note = "复印纸项目：关注克重、规格、配送频次与分包价格，评估配送与账期能力。"
        else:
            note = "办公用品集采：关注品类包、配送范围与中标供应商结构，寻找耗材子包切入机会。"

    industry_tags = industry_mod.classify_industries(
        title, "", body, industry_mod.load_industries(settings.CONFIG_DIR)
    )

    return {
        "focus_category": primary,
        "focus_tags": categories[:4],
        "focus_score": focus_score,
        "office_relevant": relevant,
        "brand_hits": brand_hits,
        "brand_context": brand_context[:6],
        "opportunity_note": note,
        "industries": industry_tags,
    }
