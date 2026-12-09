from __future__ import annotations

import re
from collections import Counter

from . import focus, util

COMPANY_RE = re.compile(
    r"([\u4e00-\u9fa5A-Za-z0-9（）()·&]{2,40}?"
    r"(?:股份有限公司|有限责任公司|集团有限公司|有限公司))"
)
PHONE_RE = re.compile(r"(?:0\d{2,3}[-—]?\d{7,8}(?:[-—]\d{1,6})?|1[3-9]\d{9})")


def _first(text: str, patterns: list[str]) -> str:
    for pattern in patterns:
        match = re.search(pattern, text or "", flags=re.S)
        if not match:
            continue
        value = match.group(1).strip()
        value = re.split(r"[，,。；;\n]", value)[0].strip()
        value = re.split(
            r"(?:地\s*址|联系人|联系方式|联系电话|电\s*话|邮\s*编|邮\s*箱|传\s*真)[：:]",
            value,
        )[0].strip()
        value = re.sub(r"\s+", " ", value)
        if value:
            return value
    return ""


def _extract_buyer(text: str, hint: str) -> str:
    if hint:
        return hint
    return _first(text, [
        r"采购人信息[\s\S]{0,80}?名\s*称[：:]\s*([^\n]{2,60})",
        r"(?:采购人|采购单位|招标人|建设单位)(?:名称)?[：:]\s*([^\n]{2,60})",
        r"(?:采购人|招标人)[\s\S]{0,20}?名\s*称[：:]\s*([^\n]{2,60})",
    ])


def _extract_agency(text: str) -> str:
    return _first(text, [
        r"(?:采购代理机构|招标代理机构|代理机构)(?:信息)?[\s\S]{0,60}?名\s*称[：:]\s*([^\n]{2,80})",
        r"(?:采购代理机构|招标代理机构|代理机构)[：:]\s*([^\n]{2,80})",
    ])


def _extract_phone(text: str) -> str:
    value = _first(text, [
        r"(?:项目联系方式|联系方式|联系电话|电话)[：:]\s*([^\n]{7,60})",
    ])
    match = PHONE_RE.search(value or text)
    return match.group(0) if match else ""


def _extract_budget(text: str) -> float | None:
    value = util.parse_money_wan(text, [
        r"(?:预算金额|采购预算|项目预算|预算价|最高限价)[：:]?\s*(?:人民币)?\s*([\d,，.]+)\s*(万元|元)",
        r"(?:中标金额|成交金额|中标价)[：:]?\s*(?:人民币)?\s*([\d,，.]+)\s*(万元|元)",
        r"(?:中标金额|成交金额|中标价)[\s\S]{0,200}?"
        r"([\d]{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+)\s*(万元|元)",
    ])
    if value is not None:
        return value
    match = re.search(
        r"(?:中标价|中标金额|成交金额)\s*[（(]?\s*(万元|元)\s*[）)]?\s*([\d,，.]+)",
        text or "",
    )
    if match:
        unit, number = match.group(1), match.group(2).replace(",", "").replace("，", "")
        try:
            amount = float(number)
        except ValueError:
            return None
        return round(amount, 2) if unit == "万元" else round(amount / 10000, 2)
    return None


def _extract_deadline(text: str) -> str:
    raw = _first(text, [
        r"(?:响应文件提交截止时间|投标文件提交截止时间|投标截止时间|递交投标文件截止时间|响应文件开启时间|开标时间)[：:]\s*([^\n]{6,50})",
    ])
    if raw:
        parsed = util.parse_datetime(raw)
        if parsed:
            return parsed
    for match in re.finditer(
        r"(20\d{2}年\d{1,2}月\d{1,2}日\s*\d{1,2}时\d{1,2}分)", text or ""
    ):
        parsed = util.parse_datetime(match.group(1))
        if parsed:
            return parsed
    return ""


def _extract_requirements(text: str) -> tuple[str, str]:
    """返回 (采购需求, 摘要)。"""
    requirements = ""
    match = re.search(
        r"(?:采购需求|采购内容|项目概况)[（(]?[^）)\n]{0,30}[）)]?[：:]?\s*([\s\S]{30,900}?)"
        r"(?=\n(?:二、|三、|2、|3、|申请人资格|供应商资格|合同履行期限|获取招标文件|获取采购文件))",
        text,
    )
    if match:
        requirements = util.compact(match.group(1), 600)
    if not requirements:
        match = re.search(r"(?:采购需求|采购内容|项目概况)[：:]\s*([^\n]{20,300})", text)
        if match:
            requirements = util.compact(match.group(1), 300)
    summary = util.compact(text, 240)
    if requirements:
        summary = util.compact(requirements, 220)
    return requirements, summary


REGION_START_RE = re.compile(
    r"((?:河南|郑州|开封|洛阳|平顶山|安阳|鹤壁|新乡|焦作|濮阳|许昌|漯河|"
    r"三门峡|南阳|商丘|信阳|周口|驻马店|济源|中国|中建|中铁|中交|中冶|"
    r"中电|中通|通号|国网|华能|大唐|国家|浙江|江苏|山东|广东|北京|上海|"
    r"湖南|湖北|河北|安徽|福建|四川|陕西|山西)"
    r"[\u4e00-\u9fa5A-Za-z0-9（）()·&]{1,30}"
    r"(?:股份有限公司|有限责任公司|有限公司))"
)

PREFIX_NOISE = (
    "项目", "采购", "服务", "平台", "设备", "家具", "档案", "会议",
    "目前", "保洁", "检测", "维修", "改造", "）", ")",
)


def _clean_company_name(name: str) -> str:
    name = re.sub(r"\s+", "", name or "")
    name = re.sub(r"^\d+", "", name)
    name = re.sub(
        r"^(?:详见附件|详见采购需求|详见|附件|比较优势情况|通过|受|经|由|确定|"
        r"目前|现|本项目|中标人|成交人|供应商)[0-9：:]*",
        "",
        name,
    )
    for separator in ("等", "的", "及", "与"):
        if separator in name:
            tail = name.rsplit(separator, 1)[-1]
            if len(tail) >= 4 and tail.endswith("公司"):
                name = tail
    if "采购" in name:
        tail = re.sub(r"^\d+[台套个批件]?", "", name.rsplit("采购", 1)[-1])
        if len(tail) >= 4 and tail.endswith("公司"):
            name = tail
    if any(token in name for token in PREFIX_NOISE):
        match = REGION_START_RE.search(name)
        if match:
            name = match.group(1)
    return name.strip("：:，,。；;、）) ")


def _company_is_valid(name: str, buyer: str, agency: str) -> bool:
    if not 4 <= len(name) <= 30:
        return False
    if buyer and (name == buyer or buyer in name or name in buyer):
        return False
    if agency and (name == agency or agency in name or name in agency):
        return False
    if ("）" in name or ")" in name) and not ("（" in name or "(" in name):
        return False
    if ("（" in name or "(" in name) and not ("）" in name or ")" in name):
        return False
    noise = (
        "符合", "按照", "根据", "受", "关于", "本项目", "采购人", "招标人",
        "投标人", "中标人", "成交人", "名称", "地址", "联系人", "电话",
        "招标", "代理", "采购中心", "评审", "公告", "详见", "附件",
        "比较", "通过", "情况", "的", "等", "及", "与",
    )
    return not any(word in name for word in noise)


def _extract_companies(text: str, buyer: str, agency: str, title: str) -> list[str]:
    if any(word in title for word in ("废标", "流标", "终止")):
        return []
    squeezed = re.sub(r"\s+", "", text or "")
    direct_markers = [
        "中标（成交）供应商", "中标(成交)供应商", "中标供应商", "成交供应商",
        "中标人", "成交人", "中标单位", "成交单位",
    ]
    names: list[str] = []

    # 先匹配“中标人 + 公司名”紧邻结构，避免把表格抬头或说明文字带进企业名
    for marker in direct_markers:
        pattern = re.escape(marker) + r"[：:]?(" + COMPANY_RE.pattern + r")"
        for match in re.finditer(pattern, squeezed):
            name = _clean_company_name(match.group(1))
            if _company_is_valid(name, buyer, agency) and name not in names:
                names.append(name)
            if len(names) >= 3:
                return names
    if names:
        return names

    # 回退：从“供应商名称”表格区域向后找公司名
    for marker_match in re.finditer("供应商名称", squeezed):
        window = squeezed[marker_match.end(): marker_match.end() + 300]
        for match in COMPANY_RE.finditer(window):
            name = _clean_company_name(match.group(1))
            if _company_is_valid(name, buyer, agency) and name not in names:
                names.append(name)
            if len(names) >= 3:
                return names
        if names:
            break
    return names


def enrich(item: dict, profile: dict) -> dict:
    text = item.get("raw_content") or ""
    title = item.get("title") or ""
    notice_type = item.get("notice_type") or "tender"

    buyer = _extract_buyer(text, item.get("buyer_hint", ""))
    agency = _extract_agency(text)
    contact = _first(text, [
        r"项目联系人[：:]\s*([^\n]{2,40})",
        r"联系人[：:]\s*([^\n]{2,40})",
    ])
    phone = _extract_phone(text)
    budget = item.get("table_amount_wan")
    if budget is None:
        budget = _extract_budget(text)
    deadline = _extract_deadline(text)
    project_no = _first(text, [
        r"(?:采购项目编号|项目编号|招标编号|招标项目编号|采购编号)[：:]\s*([^\n，。；\s]{4,60})",
    ])
    method = _first(text, [
        r"(?:采购方式|招标方式)[：:]\s*([^\n，。；]{2,12})",
    ])

    requirements, summary = _extract_requirements(text)
    if not summary:
        summary = util.compact(text or title, 220)

    capabilities = profile.get("capabilities", [])
    haystack = (title + " " + text[:1200]).lower()
    capability_tags = [word for word in capabilities if word.lower() in haystack]
    focus_info = focus.classify(title, text, profile)
    tags = list(dict.fromkeys(focus_info["focus_tags"] + capability_tags))

    excluded_words = profile.get("excluded_keywords", [])
    excluded = any(word in title for word in excluded_words)

    city = item.get("city") or util.detect_city(buyer, title, text[:800])
    if city == "省本级" and item.get("city"):
        city = item["city"]

    companies = []
    if notice_type == "award":
        companies = item.get("table_companies") or _extract_companies(text, buyer, agency, title)

    return {
        **item,
        "buyer": buyer,
        "agency": agency,
        "budget_wan": budget,
        "project_no": project_no,
        "method": method,
        "contact": contact,
        "phone": phone,
        "deadline": deadline,
        "summary": summary,
        "requirements": requirements,
        "content_len": len(text),
        "tags": tags,
        "focus_category": focus_info["focus_category"],
        "focus_tags": focus_info["focus_tags"],
        "focus_score": focus_info["focus_score"],
        "office_relevant": focus_info["office_relevant"],
        "brand_hits": focus_info["brand_hits"],
        "brand_context": focus_info["brand_context"],
        "opportunity_note": focus_info["opportunity_note"],
        "industries": focus_info["industries"],
        "city": city,
        "excluded": excluded,
        "companies": companies,
    }


def company_intent(count: int, total_amount: float) -> str:
    """根据中标活跃度给出合作/竞争关注等级。"""
    if count >= 3 or total_amount >= 500:
        return "高"
    if count >= 2 or total_amount >= 100:
        return "中"
    return "低"


def aggregate_companies(awards: list[dict]) -> list[dict]:
    bucket: dict[str, dict] = {}
    for award in awards:
        name = award.get("company")
        if not name:
            continue
        record = bucket.setdefault(name, {
            "name": name,
            "count": 0,
            "total_amount": 0.0,
            "cities": Counter(),
            "categories": Counter(),
            "records": [],
        })
        record["count"] += 1
        amount = award.get("amount_wan") or 0
        record["total_amount"] += float(amount or 0)
        if award.get("city"):
            record["cities"][award["city"]] += 1
        if award.get("category"):
            record["categories"][award["category"]] += 1
        record["records"].append(award)

    result = []
    for name, record in bucket.items():
        record["total_amount"] = round(record["total_amount"], 2)
        record["intent"] = company_intent(record["count"], record["total_amount"])
        record["records"].sort(key=lambda r: r.get("publish_date", ""), reverse=True)
        record["latest"] = record["records"][0].get("publish_date", "") if record["records"] else ""
        result.append(record)
    result.sort(key=lambda r: (r["count"], r["total_amount"]), reverse=True)
    return result
