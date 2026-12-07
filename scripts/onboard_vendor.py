# -*- coding: utf-8 -*-
"""一家厂商的完整接入流程，一条命令跑完。

顺序严格照 `llm-provider-integration` 技能：

    写密钥 → 列真实模型 → 跑 T1 标准任务 → 落验证记录

用法::

    # 已经知道模型名（最省事）
    PYTHONPATH=src python scripts/onboard_vendor.py --provider spark \
        --key sk-xxx --model spark-x

    # 不知道模型名：只列模型，不猜
    PYTHONPATH=src python scripts/onboard_vendor.py --provider ark --key sk-xxx --list-only

不做的事：不猜模型名、不改源码。模型名走 `--model` 传进来（T1 会把它写进记录），
要长期改默认值再手工改 `PROVIDERS`。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light import agent  # noqa: E402

ENV_PATH = Path.home() / "AppData" / "Local" / "hermes" / ".env"


def write_key(key_env: str, key: str) -> None:
    """写进 .env，去重，不回显。"""
    lines = [l for l in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
             if not l.startswith(key_env + "=")]
    lines.append(f"{key_env}={key}")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    hits = [l for l in ENV_PATH.read_text(encoding="utf-8").splitlines()
            if l.startswith(key_env + "=")]
    print(f"  .env: {key_env} 已写入（{len(key)} 字符，出现 {len(hits)} 次）")


def list_models(name: str) -> list[str]:
    cfg = agent.PROVIDERS[name]
    key = agent._api_key(cfg["key_env"])
    url = cfg["base_url"].rstrip("/") + "/models"
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {key}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        print(f"  /models → HTTP {e.code}: {e.read().decode('utf-8','replace')[:160]}")
        print("  这家可能没实现 /models，去控制台或文档里找模型名，用 --model 传进来。")
        return []
    except Exception as e:
        print(f"  /models → {type(e).__name__}: {str(e)[:120]}")
        return []

    items = d.get("data") or d.get("models") or []
    ids = [m.get("id") or m.get("name") for m in items if isinstance(m, dict)]
    ids = [i for i in ids if i]
    print(f"  /models → {len(ids)} 个模型")
    for i in ids[:40]:
        print(f"    {i}")
    if len(ids) > 40:
        print(f"    …另有 {len(ids) - 40} 个")
    return ids


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", required=True)
    ap.add_argument("--key", help="密钥；不给则用 .env 里已有的")
    ap.add_argument("--model", help="模型名（不确定就先 --list-only）")
    ap.add_argument("--list-only", action="store_true")
    args = ap.parse_args()

    name = args.provider
    if name not in agent.PROVIDERS:
        print(f"未知厂商 {name!r}；支持：{', '.join(agent.PROVIDERS)}")
        return 2

    cfg = agent.PROVIDERS[name]
    print(f"[1/4] 密钥 —— {name}（{cfg['key_env']}）")
    if args.key:
        write_key(cfg["key_env"], args.key)
    else:
        print(f"  用 .env 里已有的 {cfg['key_env']}"
              f"{'（有）' if agent._api_key(cfg['key_env']) else '（❌ 没有）'}")

    print(f"[2/4] 列模型 —— GET {cfg['base_url'].rstrip('/')}/models")
    models = list_models(name)
    if args.list_only:
        return 0

    model = args.model
    if not model:
        if cfg["model"] not in ("", "TBD"):
            model = cfg["model"]
            print(f"  未指定 --model，用注册表里的默认值：{model}")
        else:
            print("\n  注册表里的模型名是 TBD。用 --model 指定一个（上面的列表里挑），别猜。")
            return 1
    if models and model not in models:
        print(f"  ⚠ {model} 不在刚才列出的模型里，仍然照跑（可能列表不全）")

    print(f"[3/4] 跑 T1 标准任务 —— {model}")
    r = subprocess.run(
        [sys.executable, str(ROOT / "benchmarks" / "t1_gpio_mode.py"),
         "--provider", name, "--model", model],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")},
    )
    print(r.stdout[-1200:] if r.stdout else "")
    if r.stderr.strip():
        print("stderr:", r.stderr[-400:])

    print("[4/4] 汇总")
    subprocess.run([sys.executable, str(ROOT / "scripts" / "vendor_leaderboard.py")],
                   env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")})
    return 0 if r.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
