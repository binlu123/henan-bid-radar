from __future__ import annotations

from .util import days_left


def score_item(item: dict, profile: dict) -> tuple[int, str, list[str]]:
    if not item.get("office_relevant"):
        return 0, "低", ["非办公用品 / 打印耗材 / 复印纸类项目，已从业务视图中过滤"]

    if item.get("notice_type") != "tender":
        return 0, "结果", ["结果/更正类公告，用于竞争情报与中标复盘"]

    score = 0
    reasons: list[str] = []

    focus_score = int(item.get("focus_score") or 0)
    focus_points = min(40, round(focus_score * 0.4))
    score += focus_points
    reasons.append(
        f"品类匹配：{item.get('focus_category') or '办公相关'}，相关度 {focus_score}"
    )

    brands = item.get("brand_hits") or []
    if "格之格" in brands:
        score += 12
        reasons.append("公告提及格之格，属于自有品牌直接机会")
    if "奔图" in brands:
        score += 8
        reasons.append("公告提及奔图，重点关注耗材配套与替换机会")

    budget = item.get("budget_wan")
    if budget is None:
        score += 6
        reasons.append("预算金额未在公告中明确")
    elif budget >= 200:
        score += 18
        reasons.append(f"预算 {budget:,.1f} 万元，办公集采规模较大")
    elif budget >= 50:
        score += 15
        reasons.append(f"预算 {budget:,.1f} 万元，达到重点关注线")
    elif budget >= 10:
        score += 10
        reasons.append(f"预算 {budget:,.1f} 万元，中等规模")
    else:
        score += 5
        reasons.append(f"预算 {budget:,.1f} 万元，适合小批量切入")

    left = days_left(item.get("deadline", ""))
    if left is None:
        score += 6
        reasons.append("公告未提取到明确截止时间")
    elif left >= 7:
        score += 15
        reasons.append(f"距投标截止还有 {left} 天，准备时间充足")
    elif left >= 3:
        score += 12
        reasons.append(f"距投标截止还有 {left} 天")
    elif left >= 1:
        score += 8
        reasons.append(f"距投标截止仅 {left} 天，需快速响应")
    elif left == 0:
        score += 3
        reasons.append("今日截止")
    else:
        reasons.append("投标截止时间已过")

    has_contact = bool(item.get("contact"))
    has_phone = bool(item.get("phone"))
    if has_contact and has_phone:
        score += 12
        reasons.append("已提取联系人与联系电话")
    elif has_contact or has_phone:
        score += 6
        reasons.append("已提取部分联系信息")
    else:
        reasons.append("公告未提供直接联系方式")

    if item.get("content_len", 0) > 600 and item.get("requirements"):
        score += 8
        reasons.append("采购需求描述完整，可据此核对型号与用量")
    elif item.get("content_len", 0) > 300:
        score += 5
        reasons.append("公告内容较完整")

    preferred = profile.get("preferred_cities") or []
    city = item.get("city", "")
    if preferred and city in preferred:
        score += 8
        reasons.append(f"位于重点区域：{city}")
    elif city:
        score += 4
        reasons.append(f"项目所在地：{city}")

    if item.get("excluded"):
        score -= 30
        reasons.append("标题包含废标/终止等排除词")

    score = max(0, min(100, score))
    if score >= 70 and (left is None or left >= 1):
        grade = "高"
    elif score >= 45:
        grade = "中"
    else:
        grade = "低"
    return score, grade, reasons
