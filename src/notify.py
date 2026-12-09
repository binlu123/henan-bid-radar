from __future__ import annotations

import requests

from . import settings


def send_feishu(summary: dict, high_projects: list[dict]) -> bool:
    if not settings.FEISHU_WEBHOOK:
        return False
    lines = [
        "【豫采雷达】招投标情报已更新",
        f"更新时间：{summary['generated_at']}",
        f"公告总量：{summary['stats']['total']} 条｜正在招标：{summary['stats']['open']} 条"
        f"｜高优先级：{summary['stats']['high']} 条",
    ]
    for project in high_projects[:5]:
        budget = f"{project['budget_wan']:.0f}万" if project.get("budget_wan") else "预算待确认"
        lines.append(f"· {project['title'][:42]}（{project['city']}，{budget}，评分{project['score']}）")
    if settings.PUBLIC_BASE_URL:
        lines.append(f"查看详情：{settings.PUBLIC_BASE_URL}")
    else:
        lines.append("查看详情：请打开部署后的站点首页")

    try:
        response = requests.post(
            settings.FEISHU_WEBHOOK,
            json={"msg_type": "text", "content": {"text": "\n".join(lines)}},
            timeout=15,
        )
        return response.status_code == 200
    except requests.RequestException:
        return False
