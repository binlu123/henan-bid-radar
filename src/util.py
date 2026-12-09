from __future__ import annotations

import hashlib
import html
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Iterable

import requests
from bs4 import BeautifulSoup

from .settings import REQUEST_DELAY

CST = timezone(timedelta(hours=8))

CITY_NAMES = [
    "郑州市", "开封市", "洛阳市", "平顶山市", "安阳市", "鹤壁市", "新乡市",
    "焦作市", "濮阳市", "许昌市", "漯河市", "三门峡市", "南阳市", "商丘市",
    "信阳市", "周口市", "驻马店市", "济源市",
]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)


def now_cn() -> datetime:
    return datetime.now(CST)


def make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,"
                  "image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
        "Connection": "keep-alive",
    })
    return session


def request(
    session: requests.Session,
    method: str,
    url: str,
    *,
    timeout: int = 25,
    retries: int = 2,
    **kwargs,
) -> requests.Response | None:
    for attempt in range(retries + 1):
        try:
            response = session.request(method, url, timeout=timeout, **kwargs)
            if response.status_code == 200:
                response.encoding = response.apparent_encoding or "utf-8"
                return response
            if response.status_code in (403, 429) and attempt < retries:
                time.sleep(2 + attempt * 3)
                continue
            return None
        except requests.RequestException:
            if attempt < retries:
                time.sleep(2 + attempt * 2)
    return None


def polite_sleep(seconds: float | None = None) -> None:
    time.sleep(REQUEST_DELAY if seconds is None else seconds)


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    value = html.unescape(value)
    value = value.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    value = re.sub(r"</(p|div|li|tr|h\d)>", "\n", value, flags=re.I)
    soup = BeautifulSoup(value, "lxml")
    text = soup.get_text("\n")
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def compact(text: str, limit: int = 180) -> str:
    text = re.sub(r"\s+", " ", (text or "")).strip()
    return text[:limit]


def parse_publish_date(text: str) -> str:
    match = re.search(r"(20\d{2})[-/年.](\d{1,2})[-/月.](\d{1,2})", text or "")
    if not match:
        return ""
    year, month, day = map(int, match.groups())
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return ""


def parse_datetime(text: str) -> str:
    match = re.search(
        r"(20\d{2})[年/-](\d{1,2})[月/-](\d{1,2})日?\s*(\d{1,2})?[时:：]?(\d{1,2})?",
        text or "",
    )
    if not match:
        return ""
    year, month, day, hour, minute = match.groups()
    try:
        return datetime(
            int(year), int(month), int(day),
            int(hour or 0), int(minute or 0),
        ).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return ""


def parse_money_wan(text: str, patterns: Iterable[str]) -> float | None:
    for pattern in patterns:
        match = re.search(pattern, text or "", flags=re.S)
        if not match:
            continue
        number = match.group(1).replace(",", "").replace("，", "")
        try:
            value = float(number)
        except ValueError:
            continue
        unit = match.group(2) if match.lastindex and match.lastindex >= 2 else ""
        if "万" in (unit or ""):
            return round(value, 2)
        return round(value / 10000, 2)
    return None


def mask_phone(phone: str) -> str:
    if not phone:
        return ""
    digits = re.sub(r"\s+", "", phone)
    return re.sub(r"(\d{3})\d{4}(\d{4})", r"\1****\2", digits)


def hash_id(*parts: str) -> str:
    raw = "|".join(p for p in parts if p)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def detect_city(*texts: str) -> str:
    blob = " ".join(t for t in texts if t)
    for city in CITY_NAMES:
        short = city[:-1]
        if city in blob or (short in blob and len(short) >= 2):
            return city
    return "省本级"


def days_left(deadline: str) -> int | None:
    if not deadline:
        return None
    try:
        target = datetime.strptime(deadline[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    return (target - date.today()).days


def absolute(base: str, link: str) -> str:
    if not link:
        return ""
    if link.startswith("http"):
        return link
    if link.startswith("//"):
        return "https:" + link
    return base.rstrip("/") + "/" + link.lstrip("/")
