"""给 `docs/verified/*.json` 补上「模型版本 / 验证时间 / 复现命令 / 预期结果」。

为什么必须补
------------
赛制原文：*每家通过验证的厂商均须注明**模型名称及版本**，并附**测试样例、预期结果及运行命令***。
原来这四份记录只有 `model` + 分数，缺版本、缺命令、缺预期结果——评委按字面核对会判不合格。

版本号从哪来
------------
**只信厂商自己返回的东西**：调一次 `/models`（OpenAI 兼容），把匹配到的 id 与 `created`
原样记下。查不到的（别名、或该厂商不开放 /models）就写
`别名在 /models 中不可见`，**不猜、不编版本号**——编一个版本比缺更糟。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light import agent  # noqa: E402

VERIFIED = ROOT / "docs" / "verified"

COMMAND = "export PYTHONPATH=src && python scripts/probe_providers.py {p}"
EXPECTED = ("任务 T1-gpio-mode：PC13=output / PA0=input_pullup / PA1=analog / PA9=af_pushpull，"
            "四脚全对记 4/4")


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().isoformat(timespec="seconds")


def list_models(provider: str, timeout: int = 30) -> dict:
    """查 /models，返回 {id: created}。失败返回空 dict，不抛。"""
    cfg = agent.PROVIDERS.get(provider)
    if not cfg:
        return {}
    key = agent._api_key(cfg["key_env"])
    if not key:
        return {}
    url = cfg["base_url"].rstrip("/") + "/models"
    try:
        req = urllib.request.Request(url)
        req.add_header("Authorization", "Bearer " + key)
        req.add_header("User-Agent", "first-light")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode())
        out = {}
        for m in data.get("data", []):
            mid = m.get("id")
            if mid:
                out[mid] = m.get("created")
        return out
    except Exception:
        return {}


def main() -> int:
    files = sorted(VERIFIED.glob("*.json"))
    if not files:
        print("没有找到 docs/verified/*.json")
        return 1

    cache: dict = {}
    for f in files:
        rec = json.loads(f.read_text(encoding="utf-8"))
        p = rec.get("provider") or f.stem
        model = rec.get("model", "")

        if p not in cache:
            cache[p] = list_models(p)
        models = cache[p]

        if model in models:
            version = model
            created = models[model]
            version_note = "厂商 /models 直接返回该 id"
            if created:
                version_note += f"，创建时间 {_iso(created)}"
        elif models:
            version = model
            version_note = f"别名在 /models 中不可见（该厂商返回 {len(models)} 个 id），按调用名记录"
        else:
            version = model
            version_note = "该厂商未开放 /models 或查询失败，按调用名记录"

        rec["model_version"] = version
        rec["version_source"] = version_note
        rec["verified_at"] = _iso(f.stat().st_mtime)
        rec["command"] = COMMAND.format(p=p)
        rec["expected"] = EXPECTED

        f.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{p:12s} {version:28s} {version_note[:50]}")

    print(f"\n已更新 {len(files)} 份记录")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
