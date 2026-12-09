from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = ROOT / "site"
SITE_ID = os.environ.get("TRAE_SITE_ID", "37ommwpmhy551pq7tpc")
DOMAIN = os.environ.get("TRAE_SITE_DOMAIN", f"{SITE_ID}.traesite.cn")
CLI = os.environ.get(
    "TRAE_DEPLOY_CLI",
    "/data/user/plugins/trae-remote-official/deployment/0.0.43/skills/deployment/scripts/trae-deploy",
)
APP_TAGS = os.environ.get("TRAE_APP_TAGS", "123,134")


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=600)


def main() -> int:
    if not (SITE_DIR / "index.html").exists():
        print("site/index.html 不存在，请先执行 scripts/run.py", file=sys.stderr)
        return 1
    if not Path(CLI).exists():
        print(f"部署 CLI 不存在：{CLI}", file=sys.stderr)
        return 1

    stamp_file = SITE_DIR / "data" / "last_update.json"
    if "--force" not in sys.argv and stamp_file.exists():
        age_minutes = (time.time() - stamp_file.stat().st_mtime) / 60
        max_age = int(os.environ.get("PUBLISH_MAX_AGE_MINUTES", "90"))
        if age_minutes > max_age:
            print(
                f"站点数据已 {age_minutes:.0f} 分钟未更新（上限 {max_age} 分钟），"
                "为避免发布旧数据已中止；确认无误可加 --force。",
                file=sys.stderr,
            )
            return 2

    temp_dir = Path(tempfile.mkdtemp(prefix="trae-deploy."))
    public = temp_dir / "public"
    shutil.copytree(SITE_DIR, public)
    config_file = temp_dir / "execution-config.json"
    config_file.write_text("{}", encoding="utf-8")

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    create = _run([
        "sh", CLI, "deployments", "create",
        "--site-id", SITE_ID,
        "--title", f"自动更新 {stamp}",
        "--description", "定时任务自动重建并发布；含近一年政采数据与可监控平台价格。",
        "--type", "static-web",
        "--source-dir", str(temp_dir),
        "--execution-config", str(config_file),
        "--app-tags", APP_TAGS,
    ])
    if create.returncode != 0:
        print(create.stdout[-800:], file=sys.stderr)
        print(create.stderr[-800:], file=sys.stderr)
        return create.returncode

    deployment_id = ""
    for line in reversed(create.stdout.strip().splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        deployment_id = (payload.get("data") or {}).get("deployment_id", "")
        if deployment_id:
            break
    if not deployment_id:
        print("未能解析 deployment_id", file=sys.stderr)
        print(create.stdout[-800:], file=sys.stderr)
        return 1

    wait = _run(["sh", CLI, "deployments", "wait", "--deployment-id", deployment_id])
    if wait.returncode != 0:
        print(wait.stdout[-800:], file=sys.stderr)
        print(wait.stderr[-800:], file=sys.stderr)
        return wait.returncode

    print(f"已发布：https://{DOMAIN}")
    print(f"deployment_id={deployment_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
