from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import requests

from . import settings

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

TAG_RE = re.compile(r"<[^>]+>")
UNIT_RE = re.compile(r"[（(]计价单位[:：]?\s*([^）)]+)[）)]|[（(]单位[:：]\s*([^）)]+)[）)]")
SPACE_RE = re.compile(r"\s+")


def _clean(text: str) -> str:
    text = TAG_RE.sub("", text or "")
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return SPACE_RE.sub(" ", text).strip()


def _to_price(raw: str) -> float | None:
    raw = (raw or "").replace(",", "").strip()
    try:
        return round(float(raw), 2)
    except ValueError:
        return None


def _unit(title: str) -> str:
    match = UNIT_RE.search(title or "")
    if not match:
        return ""
    return (match.group(1) or match.group(2) or "").strip()


def _brand(title: str) -> str:
    first = (title or "").strip().split(" ")[0]
    return first[:12]


class BaseAdapter:
    platform_id = ""

    def __init__(self, platform: dict, timeout: int = 25, delay: float = 1.5):
        self.platform = platform
        self.base = platform["base"].rstrip("/")
        self.timeout = timeout
        self.delay = delay
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})

    def fetch(self, url: str) -> str:
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()
                return response.text
            except Exception as exc:  # noqa: BLE001 - 单个平台失败不应中断整轮
                last_error = exc
                time.sleep(self.delay * (attempt + 1))
        raise RuntimeError(f"{self.platform['name']} 请求失败: {last_error}")

    def search(self, keyword: str, page: int = 1) -> list[dict]:
        raise NotImplementedError


class LingxianAdapter(BaseAdapter):
    platform_id = "lingxian"

    def search(self, keyword: str, page: int = 1) -> list[dict]:
        url = f"{self.base}/Goods/GoodsSearch?keyword={quote(keyword)}&pageindex={page}"
        html = self.fetch(url)
        products: list[dict] = []
        for block in html.split('<div class="goods clearfloat fl">')[1:]:
            id_match = re.search(r"GoodsDetail\?id=(\d+)", block)
            title_match = re.search(r"<p>([^<]+)</p>", block)
            if not id_match or not title_match:
                continue
            title = _clean(title_match.group(1))
            price_match = re.search(
                r"goods-price[\s\S]{0,200}?<span>\s*([0-9][0-9.,]*)\s*</span>", block
            )
            price = _to_price(price_match.group(1)) if price_match else None
            item_id = id_match.group(1)
            products.append({
                "platform_id": self.platform_id,
                "platform_name": self.platform["name"],
                "sku": item_id,
                "title": title,
                "price": price,
                "price_text": f"¥{price:.2f}" if price is not None else "",
                "unit": _unit(title),
                "brand": _brand(title),
                "url": f"{self.base}/Goods/GoodsDetail?id={item_id}",
                "keyword": keyword,
                "category": "",
            })
        return products


class StaplesAdapter(BaseAdapter):
    platform_id = "staples"

    def search(self, keyword: str, page: int = 1) -> list[dict]:
        url = f"{self.base}/search?keyword={quote(keyword)}&pageNo={page}&pageSize=40"
        html = self.fetch(url)
        parts = re.split(r'<a href="/item\?itemId=(\d+)"', html)
        products: list[dict] = []
        for index in range(1, len(parts), 2):
            item_id = parts[index]
            block = parts[index + 1][:4000]
            name_match = re.search(r"<h5[^>]*>([\s\S]*?)</h5>", block)
            if not name_match:
                continue
            title = _clean(name_match.group(1))
            price_match = re.search(r"￥\s*([0-9][0-9,]*(?:\.[0-9]+)?)", block)
            price = _to_price(price_match.group(1)) if price_match else None
            code_match = re.search(r"商品编码：\s*(?:<!--\s*-->)?\s*([A-Za-z0-9]+)", block)
            sku = code_match.group(1) if code_match else item_id
            products.append({
                "platform_id": self.platform_id,
                "platform_name": self.platform["name"],
                "sku": sku,
                "title": title,
                "price": price,
                "price_text": f"¥{price:.2f}" if price is not None else "",
                "unit": _unit(title),
                "brand": _brand(title),
                "url": f"{self.base}/item?itemId={item_id}",
                "keyword": keyword,
                "category": "",
            })
        return products


ADAPTERS = {
    "lingxian": LingxianAdapter,
    "staples": StaplesAdapter,
}


def load_platform_config() -> dict:
    return json.loads((settings.CONFIG_DIR / "platforms.json").read_text(encoding="utf-8"))


def crawl(
    config: dict | None = None,
    keywords: list[str] | None = None,
    pages: int | None = None,
    only: list[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    config = config or load_platform_config()
    req = config.get("request", {})
    keywords = keywords or config.get("keywords", [])
    pages = pages or int(req.get("pages_per_keyword", 1) or 1)
    timeout = int(req.get("timeout", 25) or 25)
    delay = float(req.get("delay_seconds", 1.5) or 1.5)

    products: dict[tuple[str, str], dict] = {}
    runs: list[dict] = []

    for platform in config.get("platforms", []):
        if not platform.get("enabled") or not platform.get("adapter"):
            continue
        if only and platform["id"] not in only:
            continue
        adapter_cls = ADAPTERS.get(platform["adapter"])
        if not adapter_cls:
            continue
        adapter = adapter_cls(platform, timeout=timeout, delay=delay)
        started = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        count = 0
        error = ""
        seen_before = len(products)
        try:
            for keyword in keywords:
                for page in range(1, pages + 1):
                    items = adapter.search(keyword, page)
                    if not items:
                        break
                    for item in items:
                        key = (item["platform_id"], item["sku"])
                        if key in products:
                            continue
                        products[key] = item
                        count += 1
                    time.sleep(delay)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)[:200]
        runs.append({
            "platform_id": platform["id"],
            "platform_name": platform["name"],
            "status": "ok" if not error else "error",
            "count": count,
            "error": error,
            "started_at": started,
            "finished_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        _ = seen_before

    return list(products.values()), runs


class PlatformStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                platform_id TEXT NOT NULL,
                platform_name TEXT NOT NULL,
                sku TEXT NOT NULL,
                title TEXT NOT NULL,
                price REAL,
                price_text TEXT,
                unit TEXT,
                brand TEXT,
                url TEXT,
                keyword TEXT,
                category TEXT,
                captured_at TEXT NOT NULL,
                PRIMARY KEY (platform_id, sku)
            );
            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform_id TEXT NOT NULL,
                sku TEXT NOT NULL,
                price REAL,
                captured_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform_id TEXT,
                platform_name TEXT,
                status TEXT,
                count INTEGER,
                error TEXT,
                started_at TEXT,
                finished_at TEXT
            );
            """
        )
        self.conn.commit()

    def save(self, products: list[dict], runs: list[dict]) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for item in products:
            self.conn.execute(
                """
                INSERT INTO products (
                    platform_id, platform_name, sku, title, price, price_text,
                    unit, brand, url, keyword, category, captured_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(platform_id, sku) DO UPDATE SET
                    platform_name=excluded.platform_name,
                    title=excluded.title,
                    price=excluded.price,
                    price_text=excluded.price_text,
                    unit=excluded.unit,
                    brand=excluded.brand,
                    url=excluded.url,
                    keyword=excluded.keyword,
                    category=excluded.category,
                    captured_at=excluded.captured_at
                """,
                (
                    item["platform_id"], item["platform_name"], item["sku"],
                    item["title"], item["price"], item.get("price_text", ""),
                    item.get("unit", ""), item.get("brand", ""), item.get("url", ""),
                    item.get("keyword", ""), item.get("category", ""), now,
                ),
            )
            self.conn.execute(
                "INSERT INTO price_history (platform_id, sku, price, captured_at) VALUES (?, ?, ?, ?)",
                (item["platform_id"], item["sku"], item["price"], now),
            )
        for run in runs:
            self.conn.execute(
                """
                INSERT INTO runs (platform_id, platform_name, status, count, error, started_at, finished_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run["platform_id"], run["platform_name"], run["status"],
                    run["count"], run.get("error", ""), run["started_at"], run["finished_at"],
                ),
            )
        self.conn.commit()

    def latest_products(self, limit: int = 500) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM products ORDER BY platform_id, price IS NULL, price ASC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        self.conn.close()
