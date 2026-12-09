from __future__ import annotations

import json

import requests

from . import settings


def _call_llm(prompt: str) -> dict | None:
    try:
        response = requests.post(
            settings.LLM_BASE_URL + "/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.LLM_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.LLM_MODEL,
                "temperature": 0.2,
                "max_tokens": 400,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "你是招投标商机分析助手。只依据用户提供的公告信息作答，"
                            "不要编造资质、金额或联系方式。输出必须是 JSON 对象。"
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
            },
            timeout=60,
        )
        if response.status_code != 200:
            return None
        content = response.json()["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.strip("`")
            content = content.replace("json\n", "", 1).strip()
        return json.loads(content)
    except (requests.RequestException, KeyError, IndexError, ValueError):
        return None


def enrich_high_priority(store, limit: int | None = None) -> int:
    if not settings.LLM_API_KEY:
        return 0
    limit = limit or settings.LLM_TOP_N
    projects = store.projects(days=45)
    candidates = [
        p for p in projects
        if p.get("notice_type") == "tender"
        and p.get("grade") == "高"
        and not p.get("ai_summary")
    ][:limit]

    updated = 0
    for project in candidates:
        prompt = (
            f"公告标题：{project.get('title')}\n"
            f"采购单位：{project.get('buyer') or '未披露'}\n"
            f"地区：{project.get('city')}\n"
            f"预算（万元）：{project.get('budget_wan') or '未披露'}\n"
            f"截止时间：{project.get('deadline') or '未披露'}\n"
            f"采购需求：{(project.get('requirements') or project.get('summary') or '')[:1200]}\n\n"
            "请输出 JSON：{\"summary\":\"80字以内项目要点\","
            "\"angle\":\"50字以内承接方合作切入点，不要夸大\"}"
        )
        result = _call_llm(prompt)
        if not result:
            continue
        summary = str(result.get("summary", "")).strip()[:200]
        angle = str(result.get("angle", "")).strip()[:160]
        if summary:
            store.update_ai(project["id"], summary, angle)
            updated += 1
    store.commit()
    return updated
