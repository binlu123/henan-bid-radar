from __future__ import annotations

import json
import re
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

from . import util
from .settings import REQUEST_DELAY

CHANNEL_TYPES = {
    "H600101": ("采购公告", "tender"),
    "H600102": ("结果公告", "award"),
    "H600103": ("更正公告", "other"),
}

COMPANY_CELL_RE = re.compile(
    r"[\u4e00-\u9fa5A-Za-z0-9（）()·&]{2,40}"
    r"(?:股份有限公司|有限责任公司|有限公司)"
)
SUPPLIER_HEADERS = {"供应商名称", "中标人", "成交供应商", "中标供应商", "成交人", "中标单位"}
AMOUNT_HEADERS = {"中标金额", "中标价", "成交金额"}


class HenanProcurementAdapter:
    """河南省政府采购网首页公告（省级，覆盖全省采购单位）。"""

    def __init__(self, cfg: dict, lookback_days: int, known_content: dict[str, str] | None = None):
        self.cfg = cfg
        self.lookback_days = lookback_days
        self.known_content = known_content or {}
        self.session = util.make_session()
        self.base = cfg["base"].rstrip("/")
        self.home = cfg.get("home", self.base)

    def fetch(self) -> list[dict]:
        if self.cfg.get("keywords"):
            return self._search_by_keywords()
        home = util.request(self.session, "GET", self.home, timeout=25, retries=3)
        if home is None:
            raise RuntimeError("河南省政府采购网首页访问失败")
        soup = BeautifulSoup(home.text, "lxml")
        earliest = date.today() - timedelta(days=self.lookback_days)

        items: dict[str, dict] = {}
        for li in soup.find_all("li"):
            link = li.find("a", href=re.compile(r"/henan/content\?infoId="))
            if not link:
                continue
            href = link.get("href", "")
            query = parse_qs(urlparse(href).query)
            info_id = (query.get("infoId") or [""])[0]
            channel = (query.get("channelCode") or [""])[0]
            if not info_id or channel not in CHANNEL_TYPES:
                continue
            publish_date = util.parse_publish_date(li.get_text(" ", strip=True))
            if publish_date and publish_date < earliest.isoformat():
                continue

            buyer_tag = li.find("span", class_="danwei")
            buyer_hint = ""
            if buyer_tag:
                buyer_hint = (buyer_tag.get("title") or buyer_tag.get_text(" ", strip=True) or "").strip()
            title = (link.get("title") or link.get_text(" ", strip=True) or "").strip()
            if not title:
                continue

            category, notice_type = CHANNEL_TYPES[channel]
            items[info_id] = {
                "source": "henan_procurement",
                "source_name": self.cfg["name"],
                "city": "",
                "category": category,
                "notice_type": notice_type,
                "title": title,
                "url": util.absolute(self.base, href),
                "publish_date": publish_date,
                "buyer_hint": buyer_hint,
                "raw_content": "",
                "source_key": info_id,
            }

        ordered = sorted(items.values(), key=lambda x: x["publish_date"], reverse=True)
        limited = ordered[: int(self.cfg.get("max_items", 60))]

        result = []
        for index, item in enumerate(limited):
            cached = self.known_content.get(item["url"], "")
            if cached and len(cached) > 200:
                item["raw_content"] = cached
                item["from_cache"] = True
            else:
                try:
                    text, companies, amount = self._fetch_content(item["url"])
                    item["raw_content"] = text
                    item["table_companies"] = companies
                    item["table_amount_wan"] = amount
                except Exception:
                    item["raw_content"] = ""
                util.polite_sleep(max(REQUEST_DELAY, 1.5))
            result.append(item)
        return result

    def _search_by_keywords(self) -> list[dict]:
        search_url = self.base + self.cfg.get("search_path", "/henan/search")
        earliest = (date.today() - timedelta(days=self.lookback_days)).isoformat()

        items: dict[str, dict] = {}
        successful_searches = 0
        for keyword in self.cfg.get("keywords", []):
            # ctk 为一次性校验令牌，每个关键词重新获取首页令牌。
            home = util.request(self.session, "GET", self.home, timeout=25, retries=1)
            if home is None:
                break
            ctk_match = re.search(r'name="ctk"\s+value="([^"]+)"', home.text)
            ctk = ctk_match.group(1) if ctk_match else ""
            response = util.request(
                self.session, "GET", search_url,
                params={"q": keyword, "ctk": ctk},
                headers={"Referer": self.home},
                timeout=25,
            )
            if response is None:
                break
            soup = BeautifulSoup(response.text, "lxml")
            links = soup.find_all("a", href=re.compile(r"/henan/content\?infoId="))
            if not links:
                # 令牌失效时刷新首页后重试一次。
                home = util.request(self.session, "GET", self.home, timeout=25, retries=1)
                if home is None:
                    break
                retry_ctk = re.search(r'name="ctk"\s+value="([^"]+)"', home.text)
                response = util.request(
                    self.session, "GET", search_url,
                    params={"q": keyword, "ctk": retry_ctk.group(1) if retry_ctk else ""},
                    headers={"Referer": self.home},
                    timeout=25,
                )
                if response is None:
                    break
                soup = BeautifulSoup(response.text, "lxml")
                links = soup.find_all("a", href=re.compile(r"/henan/content\?infoId="))
            if links:
                successful_searches += 1
            for li in soup.find_all("li"):
                link = li.find("a", href=re.compile(r"/henan/content\?infoId="))
                if not link:
                    continue
                href = link.get("href", "")
                query = parse_qs(urlparse(href).query)
                info_id = (query.get("infoId") or [""])[0]
                if not info_id or info_id in items:
                    continue
                title = (link.get_text(" ", strip=True) or "").strip()
                if not title:
                    continue
                publish_date = util.parse_publish_date(li.get_text(" ", strip=True))
                if publish_date and publish_date < earliest:
                    continue
                category, notice_type = self._notice_info(title)
                items[info_id] = {
                    "source": "henan_procurement",
                    "source_name": self.cfg["name"],
                    "city": "",
                    "category": category,
                    "notice_type": notice_type,
                    "title": title,
                    "url": util.absolute(self.base, href),
                    "publish_date": publish_date,
                    "buyer_hint": "",
                    "raw_content": "",
                    "source_key": info_id,
                }
            util.polite_sleep(max(REQUEST_DELAY, 2.5))

        if successful_searches == 0:
            raise RuntimeError("河南省政府采购网搜索页访问受限或未返回结果")

        ordered = sorted(items.values(), key=lambda x: x["publish_date"], reverse=True)
        limited = ordered[: int(self.cfg.get("max_items", 80))]

        result = []
        for item in limited:
            cached = self.known_content.get(item["url"], "")
            if cached and len(cached) > 200:
                item["raw_content"] = cached
                item["from_cache"] = True
            else:
                try:
                    text, companies, amount = self._fetch_content(item["url"])
                    item["raw_content"] = text
                    item["table_companies"] = companies
                    item["table_amount_wan"] = amount
                except Exception:
                    item["raw_content"] = ""
                util.polite_sleep(max(REQUEST_DELAY, 1.2))
            result.append(item)
        return result

    @staticmethod
    def _notice_info(title: str) -> tuple[str, str]:
        if any(word in title for word in ("中标公告", "成交公告", "结果公告", "中标结果", "成交结果")):
            return "结果公告", "award"
        if any(word in title for word in ("更正", "变更", "澄清")):
            return "更正公告", "other"
        if any(word in title for word in ("废标", "流标", "终止")):
            return "其他公告", "other"
        return "采购公告", "tender"

    def _fetch_content(self, detail_url: str) -> tuple[str, list[str], float | None]:
        detail = util.request(
            self.session,
            "GET",
            detail_url,
            timeout=25,
            headers={"Referer": self.home},
        )
        if detail is None:
            return "", [], None
        match = re.search(r"\$\.get\(\s*[\"']([^\"']+)[\"']", detail.text)
        if match:
            content_url = util.absolute(self.base, match.group(1))
            content = util.request(
                self.session,
                "GET",
                content_url,
                timeout=25,
                headers={"Referer": detail_url},
            )
            if content is not None:
                return self._parse_content(content.text)
        return util.strip_html(detail.text), [], None

    def _parse_content(self, html_text: str) -> tuple[str, list[str], float | None]:
        text = util.strip_html(html_text)
        soup = BeautifulSoup(html_text, "lxml")
        companies: list[str] = []
        amount_wan: float | None = None

        for table in soup.find_all("table"):
            rows = [
                [cell.get_text(" ", strip=True) for cell in tr.find_all(["td", "th"])]
                for tr in table.find_all("tr")
            ]
            header_index = -1
            name_col = -1
            amount_col = -1
            for row_index, row in enumerate(rows):
                for col_index, cell in enumerate(row):
                    normalized = re.sub(r"\s+", "", cell)
                    if normalized in SUPPLIER_HEADERS:
                        header_index = row_index
                        name_col = col_index
                    if normalized in AMOUNT_HEADERS:
                        amount_col = col_index
                if header_index >= 0:
                    break
            if header_index < 0:
                continue

            for row in rows[header_index + 1:]:
                if 0 <= name_col < len(row):
                    candidate = re.sub(r"\s+", "", row[name_col])
                    if COMPANY_CELL_RE.fullmatch(candidate) and candidate not in companies:
                        companies.append(candidate)
                if amount_wan is None and 0 <= amount_col < len(row):
                    raw_amount = row[amount_col].replace(",", "").replace("，", "")
                    try:
                        amount_wan = round(float(raw_amount) / 10000, 2)
                    except ValueError:
                        pass
            if companies:
                break
        return text, companies[:5], amount_wan


class EpointAdapter:
    """Epoint 全文检索接口适配器，适用于郑州、南阳等公共资源交易中心。"""

    API_PATH = "/inteligentsearch/rest/esinteligentsearch/getFullTextDataNew"

    def __init__(self, site: dict, lookback_days: int, known_content: dict[str, str] | None = None):
        self.site = site
        self.lookback_days = lookback_days
        self.known_content = known_content or {}
        self.session = util.make_session()
        self.base = site["base"].rstrip("/")
        self.api = self.base + self.API_PATH

    def fetch(self) -> list[dict]:
        earliest = (date.today() - timedelta(days=self.lookback_days)).isoformat()
        collected: list[dict] = []
        seen: set[str] = set()
        keywords = self.site.get("keywords") or []
        batches = []
        if keywords:
            for keyword in keywords:
                batches.append((keyword, self._fetch_keyword(keyword)))
        else:
            for category in self.site.get("categories", []):
                batches.append((category.get("name", ""), self._fetch_category(category)))

        for label, records in batches:
            is_keyword = bool(keywords)
            for record in records:
                publish_date = (record.get("webdate") or record.get("infodate") or "")[:10]
                if publish_date and publish_date < earliest:
                    continue
                title = re.sub(r"<[^>]+>", "", record.get("title") or "").strip()
                link = record.get("linkurl") or ""
                if not title:
                    continue
                link_url = util.absolute(self.base, link)
                if link_url in seen:
                    continue
                seen.add(link_url)
                content = util.strip_html(record.get("content") or "")
                if len(content) < 200:
                    content = self.known_content.get(link_url, content)
                category, notice_type = self._notice_info(label, title, is_keyword)
                collected.append({
                    "source": "epoint",
                    "source_name": self.site["name"],
                    "city": self.site.get("city", ""),
                    "category": category,
                    "notice_type": notice_type,
                    "title": title,
                    "url": link_url,
                    "publish_date": publish_date,
                    "buyer_hint": "",
                    "raw_content": content,
                    "source_key": record.get("infoid") or link or title,
                    "search_keyword": label if is_keyword else "",
                })
            util.polite_sleep(REQUEST_DELAY)
        return collected

    @staticmethod
    def _notice_info(label: str, title: str, is_keyword: bool) -> tuple[str, str]:
        if is_keyword:
            if any(word in title for word in ("中标公告", "成交公告", "结果公告", "中标结果", "成交结果")):
                return "结果公告", "award"
            if any(word in title for word in ("更正", "变更", "澄清")):
                return "更正公告", "other"
            if any(word in title for word in ("废标", "流标", "终止")):
                return "其他公告", "other"
            return "采购公告", "tender"
        return label, "tender" if "招标" in label or "采购公告" in label else "award"

    def _fetch_keyword(self, keyword: str) -> list[dict]:
        page_size = int(self.site.get("page_size", 30))
        max_pages = int(self.site.get("pages", 3))
        records: list[dict] = []
        for pn in range(max_pages):
            payload = {
                "esdsid": "1", "token": "", "pn": pn,
                "rn": page_size,
                "sdt": "", "edt": "", "wd": keyword, "inc_wd": "", "exc_wd": "",
                "fields": "title;content", "cnum": self.site.get("cnum", "001"),
                "sort": json.dumps({"webdate": "0"}), "ssort": "title", "cl": 20000,
                "cutIngore": "title;linkurl", "terminal": "", "condition": [],
                "time": [], "highlights": "title;searchtitle", "statistics": None,
                "unionCondition": None, "accuracy": "", "noParticiple": "0",
                "searchRange": [], "isBusiness": "1",
            }
            response = util.request(
                self.session, "POST", self.api, timeout=25,
                headers={
                    "Content-Type": "application/json;charset=UTF-8",
                    "Referer": self.base + "/",
                    "Origin": self.base,
                },
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            )
            if response is None:
                break
            try:
                batch = response.json().get("result", {}).get("records", []) or []
            except ValueError:
                break
            if not batch:
                break
            records.extend(batch)
            if len(batch) < page_size:
                break
            util.polite_sleep(REQUEST_DELAY)
        return records

    def _fetch_category(self, category: dict) -> list[dict]:
        payload = {
            "esdsid": "1",
            "token": "",
            "pn": 0,
            "rn": int(self.site.get("page_size", 50)),
            "sdt": "",
            "edt": "",
            "wd": "%20",
            "inc_wd": "",
            "exc_wd": "",
            "fields": "title;categorynum",
            "cnum": self.site.get("cnum", "001"),
            "sort": json.dumps({"webdate": "0"}),
            "ssort": "title",
            "cl": 20000,
            "cutIngore": "title;linkurl",
            "terminal": "",
            "condition": [{
                "fieldName": "categorynum",
                "equal": category["code"],
                "notEqual": None,
                "equalList": None,
                "notEqualList": None,
                "isLike": True,
                "likeType": 2,
            }],
            "time": [],
            "highlights": "title;searchtitle",
            "statistics": None,
            "unionCondition": None,
            "accuracy": "",
            "noParticiple": "1",
            "searchRange": [],
            "isBusiness": "1",
        }
        response = util.request(
            self.session,
            "POST",
            self.api,
            timeout=25,
            headers={
                "Content-Type": "application/json;charset=UTF-8",
                "Referer": self.base + "/",
                "Origin": self.base,
            },
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        )
        if response is None:
            return []
        try:
            return response.json().get("result", {}).get("records", []) or []
        except ValueError:
            return []
