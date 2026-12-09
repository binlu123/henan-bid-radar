from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    source TEXT,
    source_name TEXT,
    city TEXT,
    category TEXT,
    notice_type TEXT,
    title TEXT,
    url TEXT,
    publish_date TEXT,
    buyer TEXT,
    agency TEXT,
    budget_wan REAL,
    project_no TEXT,
    method TEXT,
    contact TEXT,
    phone TEXT,
    deadline TEXT,
    summary TEXT,
    requirements TEXT,
    content_len INTEGER,
    score INTEGER,
    grade TEXT,
    reasons TEXT,
    tags TEXT,
    focus_category TEXT,
    focus_tags TEXT,
    focus_score INTEGER,
    office_relevant INTEGER DEFAULT 0,
    brand_hits TEXT,
    brand_context TEXT,
    opportunity_note TEXT,
    industries TEXT,
    ai_summary TEXT,
    ai_angle TEXT,
    raw_content TEXT,
    first_seen TEXT,
    last_seen TEXT
);
CREATE INDEX IF NOT EXISTS idx_projects_date ON projects(publish_date);
CREATE INDEX IF NOT EXISTS idx_projects_city ON projects(city);
CREATE INDEX IF NOT EXISTS idx_projects_grade ON projects(grade);

CREATE TABLE IF NOT EXISTS awards (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    company TEXT,
    amount_wan REAL,
    buyer TEXT,
    city TEXT,
    category TEXT,
    publish_date TEXT,
    title TEXT,
    url TEXT,
    first_seen TEXT
);
CREATE INDEX IF NOT EXISTS idx_awards_company ON awards(company);
CREATE INDEX IF NOT EXISTS idx_awards_date ON awards(publish_date);
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(projects)")}
        migrations = {
            "raw_content": "TEXT",
            "focus_category": "TEXT",
            "focus_tags": "TEXT",
            "focus_score": "INTEGER",
            "office_relevant": "INTEGER DEFAULT 0",
            "brand_hits": "TEXT",
            "brand_context": "TEXT",
            "opportunity_note": "TEXT",
            "industries": "TEXT",
        }
        for name, definition in migrations.items():
            if name not in columns:
                self.conn.execute(f"ALTER TABLE projects ADD COLUMN {name} {definition}")
        self.conn.commit()

    def upsert_project(self, item: dict) -> None:
        fields = [
            "id", "source", "source_name", "city", "category", "notice_type",
            "title", "url", "publish_date", "buyer", "agency", "budget_wan",
            "project_no", "method", "contact", "phone", "deadline", "summary",
            "requirements", "content_len", "score", "grade", "reasons", "tags",
            "focus_category", "focus_tags", "focus_score", "office_relevant",
            "brand_hits", "brand_context", "opportunity_note", "industries",
            "raw_content", "first_seen", "last_seen",
        ]
        values = [
            item.get("id"), item.get("source"), item.get("source_name"),
            item.get("city"), item.get("category"), item.get("notice_type"),
            item.get("title"), item.get("url"), item.get("publish_date"),
            item.get("buyer"), item.get("agency"), item.get("budget_wan"),
            item.get("project_no"), item.get("method"), item.get("contact"),
            item.get("phone"), item.get("deadline"), item.get("summary"),
            item.get("requirements"), item.get("content_len"), item.get("score"),
            item.get("grade"), json.dumps(item.get("reasons", []), ensure_ascii=False),
            json.dumps(item.get("tags", []), ensure_ascii=False),
            item.get("focus_category"), json.dumps(item.get("focus_tags", []), ensure_ascii=False),
            item.get("focus_score"), 1 if item.get("office_relevant") else 0,
            json.dumps(item.get("brand_hits", []), ensure_ascii=False),
            json.dumps(item.get("brand_context", []), ensure_ascii=False),
            item.get("opportunity_note"),
            json.dumps(item.get("industries", []), ensure_ascii=False),
            item.get("raw_content"), item.get("first_seen"), item.get("last_seen"),
        ]
        self.conn.execute(
            f"""
            INSERT INTO projects ({', '.join(fields)})
            VALUES ({', '.join('?' for _ in fields)})
            ON CONFLICT(id) DO UPDATE SET
                source=excluded.source,
                source_name=excluded.source_name,
                city=excluded.city,
                category=excluded.category,
                notice_type=excluded.notice_type,
                title=excluded.title,
                url=excluded.url,
                publish_date=excluded.publish_date,
                buyer=excluded.buyer,
                agency=excluded.agency,
                budget_wan=excluded.budget_wan,
                project_no=excluded.project_no,
                method=excluded.method,
                contact=excluded.contact,
                phone=excluded.phone,
                deadline=excluded.deadline,
                summary=excluded.summary,
                requirements=excluded.requirements,
                content_len=excluded.content_len,
                score=excluded.score,
                grade=excluded.grade,
                reasons=excluded.reasons,
                tags=excluded.tags,
                focus_category=excluded.focus_category,
                focus_tags=excluded.focus_tags,
                focus_score=excluded.focus_score,
                office_relevant=excluded.office_relevant,
                brand_hits=excluded.brand_hits,
                brand_context=excluded.brand_context,
                opportunity_note=excluded.opportunity_note,
                industries=excluded.industries,
                raw_content=excluded.raw_content,
                last_seen=excluded.last_seen
            """,
            values,
        )

    def update_focus(
        self, project_id: str, info: dict, score: int, grade: str, reasons: list[str]
    ) -> None:
        self.conn.execute(
            """
            UPDATE projects SET
                focus_category = ?, focus_tags = ?, focus_score = ?,
                office_relevant = ?, brand_hits = ?, brand_context = ?,
                opportunity_note = ?, industries = ?, tags = ?, score = ?, grade = ?, reasons = ?
            WHERE id = ?
            """,
            (
                info.get("focus_category"),
                json.dumps(info.get("focus_tags", []), ensure_ascii=False),
                info.get("focus_score"),
                1 if info.get("office_relevant") else 0,
                json.dumps(info.get("brand_hits", []), ensure_ascii=False),
                json.dumps(info.get("brand_context", []), ensure_ascii=False),
                info.get("opportunity_note"),
                json.dumps(info.get("industries", []), ensure_ascii=False),
                json.dumps(info.get("focus_tags", []), ensure_ascii=False),
                score,
                grade,
                json.dumps(reasons, ensure_ascii=False),
                project_id,
            ),
        )

    def replace_awards(self, project_id: str, awards: list[dict]) -> None:
        self.conn.execute("DELETE FROM awards WHERE project_id = ?", (project_id,))
        for award in awards:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO awards
                (id, project_id, company, amount_wan, buyer, city, category,
                 publish_date, title, url, first_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    award["id"], project_id, award.get("company"),
                    award.get("amount_wan"), award.get("buyer"), award.get("city"),
                    award.get("category"), award.get("publish_date"),
                    award.get("title"), award.get("url"), award.get("first_seen"),
                ),
            )

    def commit(self) -> None:
        self.conn.commit()

    def projects(self, days: int = 120) -> list[dict]:
        since = (date.today() - timedelta(days=days)).isoformat()
        rows = self.conn.execute(
            """
            SELECT * FROM projects
            WHERE publish_date >= ? OR publish_date IS NULL OR publish_date = ''
            ORDER BY publish_date DESC, score DESC
            """,
            (since,),
        ).fetchall()
        return [dict(row) for row in rows]

    def awards(self, days: int = 365) -> list[dict]:
        since = (date.today() - timedelta(days=days)).isoformat()
        rows = self.conn.execute(
            "SELECT * FROM awards WHERE publish_date >= ? ORDER BY publish_date DESC",
            (since,),
        ).fetchall()
        return [dict(row) for row in rows]

    def touch(self, project_id: str, last_seen: str, publish_date: str | None = None) -> None:
        if publish_date:
            self.conn.execute(
                "UPDATE projects SET last_seen = ?, publish_date = ? WHERE id = ?",
                (last_seen, publish_date, project_id),
            )
        else:
            self.conn.execute(
                "UPDATE projects SET last_seen = ? WHERE id = ?",
                (last_seen, project_id),
            )

    def content_by_url(self) -> dict[str, str]:
        rows = self.conn.execute(
            "SELECT url, raw_content FROM projects WHERE raw_content IS NOT NULL AND length(raw_content) > 200"
        ).fetchall()
        return {row["url"]: row["raw_content"] for row in rows}

    def update_ai(self, project_id: str, summary: str, angle: str) -> None:
        self.conn.execute(
            "UPDATE projects SET ai_summary = ?, ai_angle = ? WHERE id = ?",
            (summary, angle, project_id),
        )

    def counts(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        awards = self.conn.execute("SELECT COUNT(*) FROM awards").fetchone()[0]
        return {"projects": total, "awards": awards}

    def checkpoint(self) -> None:
        self.conn.commit()
        self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.conn.close()
