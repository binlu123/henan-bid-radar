from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def _run(script: str, *args: str) -> tuple[int, str]:
    proc = subprocess.run(
        [PY, str(ROOT / "scripts" / script), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=1800,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    print(f"\n===== {script} (exit {proc.returncode}) =====")
    print(output[-2000:])
    return proc.returncode, output


def main() -> int:
    started = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    heartbeat: dict = {"started_at": started, "ok": False}

    platform_code, _ = _run("run_platforms.py")
    heartbeat["platforms"] = platform_code

    run_code, _ = _run("run.py", "--no-llm", "--no-notify")
    heartbeat["build"] = run_code
    if run_code != 0:
        heartbeat["error"] = "run.py 失败，未发布"
        _write(heartbeat)
        return run_code

    files = [p for p in (ROOT / "site").rglob("*") if p.is_file()]
    heartbeat["files"] = len(files)
    if len(files) > 99:
        heartbeat["error"] = f"静态文件 {len(files)} 个，超过 99 上限"
        _write(heartbeat)
        return 1

    publish_code, publish_output = _run("publish.py")
    heartbeat["publish"] = publish_code
    for line in publish_output.splitlines():
        if line.startswith("deployment_id="):
            heartbeat["deployment_id"] = line.split("=", 1)[1].strip()
    heartbeat["ok"] = publish_code == 0
    heartbeat["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _write(heartbeat)
    return publish_code


def _write(heartbeat: dict) -> None:
    path = ROOT / "data" / "schedule_heartbeat.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(heartbeat, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
