#!/usr/bin/env python3
"""证据哈希清单：docs/evidence/SHA256SUMS

把 docs/ 下可复核的证据文件逐文件算 SHA256，写进 docs/evidence/SHA256SUMS。
评审拿到仓库后不用信我们的话，跑 --verify 就能确认「这些数字和这份清单是同一份文件」。

    python scripts/make_evidence_sums.py            # 重算并写清单
    python scripts/make_evidence_sums.py --verify   # 只核对（不改文件）；不一致 → 退出码 1

覆盖范围（只收数据/报告，不收 markdown 文档——那种本来就会改）：
    docs/*.json
    docs/verified/*.json
    docs/report.html
    docs/evidence.html
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "evidence" / "SHA256SUMS"


def evidence_files() -> List[Path]:
    docs = ROOT / "docs"
    files: List[Path] = []
    files += sorted(docs.glob("*.json"))
    files += sorted((docs / "verified").glob("*.json"))
    for name in ("report.html", "evidence.html"):
        p = docs / name
        if p.exists():
            files.append(p)
    return sorted(set(files), key=lambda p: p.relative_to(ROOT).as_posix())


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest_map() -> Dict[str, str]:
    return {p.relative_to(ROOT).as_posix(): sha256(p) for p in evidence_files()}


def build_manifest() -> str:
    return "\n".join(f"{h}  {rel}" for rel, h in manifest_map().items()) + "\n"


def parse_manifest(text: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) == 2:
            out[parts[1].lstrip("*")] = parts[0]
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="docs/evidence/SHA256SUMS 生成 / 校验")
    ap.add_argument("--verify", action="store_true", help="只核对，不写文件")
    args = ap.parse_args()

    now = manifest_map()
    if args.verify:
        if not OUT.exists():
            print(f"MISSING: {OUT.relative_to(ROOT)} —— 先跑 python scripts/make_evidence_sums.py")
            return 1
        old = parse_manifest(OUT.read_text(encoding="utf-8"))
        changed = sorted(k for k in now if k in old and old[k] != now[k])
        added = sorted(k for k in now if k not in old)
        removed = sorted(k for k in old if k not in now)
        if not (changed or added or removed):
            print(f"OK: {len(now)} files match docs/evidence/SHA256SUMS")
            return 0
        for k in changed:
            print(f"CHANGED: {k}")
        for k in added:
            print(f"NEW    : {k}")
        for k in removed:
            print(f"GONE   : {k}")
        print("证据文件与清单不一致 —— 改了证据就重跑 make_evidence_sums.py，否则说明有人动了数据")
        return 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    # 用 LF 写死：`sha256sum -c`（Git Bash / WSL）会因 \r 读不到文件
    OUT.write_bytes(build_manifest().encode("utf-8"))
    print(f"wrote {OUT.relative_to(ROOT).as_posix()} ({len(now)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
