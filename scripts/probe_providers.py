#!/usr/bin/env python3
"""厂商连通性探针 —— 唯一会发真实网络请求的入口。

用法::

    export PYTHONPATH=src
    python scripts/probe_providers.py              # 探所有有密钥的厂商
    python scripts/probe_providers.py deepseek     # 只探一家

结论就是 README「支持的模型厂商」那一节的依据：
**跑通才算已验证，没密钥的写成缺密钥，不写"开发中"。**

注意 `DEEPSEEK_API_KEY` 等从环境变量或 Hermes 的 `.env` 读取，本脚本不打印密钥。
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light import agent  # noqa: E402


def main(argv):
    targets = argv[1:] or None

    rows = []
    for name, cfg in agent.PROVIDERS.items():
        if targets and name not in targets:
            continue
        has_key = bool(agent._api_key(cfg["key_env"]))
        if not has_key:
            rows.append({"provider": name, "ok": False,
                         "error": f"缺密钥 {cfg['key_env']}"})
            continue
        print(f"探测 {name} ({cfg['model']}) …", file=sys.stderr)
        rows.append(agent.probe(name))

    ok = [r for r in rows if r.get("ok")]
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    print(f"\n实测通过 {len(ok)} / {len(rows)} 家", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
