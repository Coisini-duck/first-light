"""把本项目的 Skill 装进 Agent 宿主的 skills 目录。

    python scripts/install_skill.py --list          # 看有哪些可用目标
    python scripts/install_skill.py                 # 默认装到用户级 Claude Code
    python scripts/install_skill.py --project       # 装到本仓库的 .claude/skills
    python scripts/install_skill.py --dest D:/x     # 装到指定目录

为什么要有这一步
----------------
Skill 的价值在于"Agent 自己会去找它"，而不是让用户每次贴一段提示词。
所以它必须落到宿主认识的路径上。不同宿主的路径不一样，写个脚本比让人记文档可靠。
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "skills" / "first-light"

# 宿主 → skills 目录（用户级）
HOSTS = {
    "claude": Path.home() / ".claude" / "skills",
    "codex": Path.home() / ".codex" / "skills",
}


def install(dest: Path, force: bool = False) -> Path:
    if not SRC.exists():
        raise SystemExit(f"找不到 Skill 源目录：{SRC}")
    target = dest / "first-light"
    if target.exists() and not force:
        raise SystemExit(f"目标已存在：{target}\n加 --force 覆盖")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(SRC, target)
    return target


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default="", help="装到指定目录（其下会建 first-light/）")
    ap.add_argument("--host", default="claude", choices=sorted(HOSTS),
                    help="目标宿主（默认 claude）")
    ap.add_argument("--project", action="store_true", help="装到本仓库 .claude/skills")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--list", action="store_true", help="列出可用目标")
    args = ap.parse_args(argv)

    if args.list:
        print("可用目标：")
        for name, p in HOSTS.items():
            print(f"  {name:8s} {p}  {'（目录存在）' if p.exists() else '（不存在，将创建）'}")
        print(f"  project  {ROOT / '.claude' / 'skills'}")
        return 0

    if args.dest:
        dest = Path(args.dest)
    elif args.project:
        dest = ROOT / ".claude" / "skills"
    else:
        dest = HOSTS[args.host]

    target = install(dest, force=args.force)
    print(f"已安装：{target}")
    print(f"内容：{', '.join(sorted(p.name for p in target.rglob('*') if p.is_file()))}")
    print("\n验证：在 Agent 里说「帮我把 samples/f103_diag 点亮」，"
          "它应当自动找到这个 Skill 并按流程走。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
