# -*- coding: utf-8 -*-
"""列出一家厂商账号下真实可用的模型。

**不要凭印象写模型名。** 模型会下架：`glm-4-flash`、`qwen-plus` 都已经不在
各自账号的列表里，照旧名字调用会直接 404，而 404 读起来像"这家不支持"。

用法::

    PYTHONPATH=src python scripts/list_models.py --provider qianfan
    PYTHONPATH=src python scripts/list_models.py --all
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light import agent  # noqa: E402


def list_one(name: str) -> None:
    cfg = agent.PROVIDERS[name]
    key = agent._api_key(cfg["key_env"])
    if not key:
        print(f"{name:12s} ⏸ 缺 {cfg['key_env']}")
        return

    url = cfg["base_url"].rstrip("/") + "/models"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {key}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:160]
        print(f"{name:12s} ❌ HTTP {e.code} — {body}")
        # 401 = 密钥问题；404 = 这家可能没实现 /models，要手工查文档
        return
    except Exception as e:
        print(f"{name:12s} ❌ {type(e).__name__} — {str(e)[:100]}")
        return

    items = d.get("data") or d.get("models") or []
    ids = [m.get("id") or m.get("name") or str(m) for m in items if isinstance(m, dict)]
    cur = cfg["model"]
    print(f"{name:12s} ✅ {len(ids)} 个模型（当前配置：{cur} "
          f"{'← 在列表里' if cur in ids else '← ⚠ 不在列表里'}）")
    for i in ids[:50]:
        mark = "  ←" if i == cur else ""
        print(f"    {i}{mark}")
    if len(ids) > 50:
        print(f"    …另有 {len(ids) - 50} 个")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()

    if args.all:
        for name in agent.PROVIDERS:
            list_one(name)
    elif args.provider:
        list_one(args.provider)
    else:
        print("支持的厂商：", ", ".join(agent.PROVIDERS))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
