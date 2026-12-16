"""修复前后语义 Diff（verify_fix）：**告警归零 ≠ 修好了**。

为什么有这个文件
----------------
AI（或人）「修」一个 lint 告警时，最省力的三条路都不是真修：

  · 把出问题的函数整个删掉（ISR 不见了，告警当然也没了）
  · 把文件删掉 / 把代码删到只剩骨架
  · 塞一行抑制注释（`// csrc-ignore`、`#if 0`）让检查闭嘴

`csrc.lint_files` 只能看见「现在的代码有没有问题」，看不见「上一版有、这一版没有」
到底是修好的还是被删掉的。所以这里把**修之前 / 修之后**两份工程各跑一遍，
按 (规则码, 目标) 对齐，给出 resolved / remaining / new 三张表，
再单独报「疑似假修复」的信号。

设计参考了同赛道 `eprj3-doctor` 的 verify_fix（只学设计，代码没抄，MIT）。

判定（verdict）
---------------
  NEW        修完反而**多出**新问题（new > 0）→ 不接受
  SUSPECT    告警少了，但出现假修复信号 → 不接受
  REMAINING  部分修好，还有剩余，无 new、无假修复
  PASS       无 new、无 remaining、无假修复信号
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .csrc import _functions, lint_files

# 抑制类写法：出现任何一个，并且修之前没有、修之后新增 → 记为疑似假修复
SUPPRESS_PATTERNS: Tuple[str, ...] = (
    r"csrc-ignore",
    r"csrc:\s*ignore",
    r"lint:\s*ignore",
    r"#\s*if\s+0\b",
)
_SUPPRESS_RE = re.compile("|".join(SUPPRESS_PATTERNS), re.IGNORECASE)

# 代码行（非空、非纯注释行）掉落超过这个比例，且 resolved > 0 → 疑似假修复
LINES_DROPPED_RATIO = 0.10

_VERDICT_TEXT = {
    "PASS": "通过：问题都真改掉了（无 new、无假修复信号）",
    "REMAINING": "未修完：还有剩余问题",
    "NEW": "不通过：修完反而多出新问题",
    "SUSPECT": "不通过：疑似假修复（告警减少来自删代码/加抑制）",
}


def _read_tree(root) -> Tuple[Path, Dict[str, str]]:
    """读入一棵 C 源码树 → {相对路径: 文本}；单个文件路径也接受。"""
    root = Path(root)
    if root.is_file():
        return root.parent, {root.name: root.read_text(encoding="utf-8", errors="replace")}
    texts: Dict[str, str] = {}
    for p in sorted(root.rglob("*.c")):
        try:
            texts[str(p.relative_to(root)).replace("\\", "/")] = p.read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError:
            continue
    return root, texts


def _code_lines(text: str) -> int:
    """非空、非纯注释行（`//…` 或 `*…` 或 `/*…` 开头）的行数。"""
    n = 0
    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith(("//", "/*", "*")):
            continue
        n += 1
    return n


def _func_names(texts: Dict[str, str]) -> Dict[Tuple[str, str], int]:
    """{(相对路径, 函数名): 行数}。"""
    out: Dict[Tuple[str, str], int] = {}
    for rel, t in texts.items():
        for f in _functions(t):
            out[(rel, f["name"])] = f.get("line", 0)
    return out


def _suppressions(texts: Dict[str, str]) -> List[str]:
    hits: List[str] = []
    for rel, t in texts.items():
        for i, ln in enumerate(t.splitlines(), 1):
            if _SUPPRESS_RE.search(ln):
                hits.append(f"{rel}:{i}: {ln.strip()[:80]}")
    return hits


def _findings_of(files: Sequence[Path], family: str):
    return lint_files(list(files), family=family)


def _key(f) -> Tuple[str, str]:
    return (f.code, f.target)


def _fmt(f) -> str:
    return f"[{f.code}] {f.target}: {f.message}"


def verify_fix(before, after, family: str = "f1") -> dict:
    """对比修前/修后两棵源码树的 csrc 检查结果，返回 verdict 与明细。"""
    b_root, b_texts = _read_tree(before)
    a_root, a_texts = _read_tree(after)

    b_files = [b_root / rel for rel in b_texts]
    a_files = [a_root / rel for rel in a_texts]
    b_find = _findings_of(b_files, family)
    a_find = _findings_of(a_files, family)

    b_map = {_key(f): f for f in b_find}
    a_map = {_key(f): f for f in a_find}
    resolved = sorted(set(b_map) - set(a_map))
    remaining = sorted(set(b_map) & set(a_map))
    new = sorted(set(a_map) - set(b_map))

    # ── 疑似假修复信号 ────────────────────────────────────────
    suspects: List[str] = []

    b_funcs, a_funcs = _func_names(b_texts), _func_names(a_texts)
    gone = sorted(set(b_funcs) - set(a_funcs))
    if gone:
        names = ", ".join(f"{rel}:{name}" for rel, name in gone[:6])
        suspects.append(f"deleted_functions: 删掉了 {len(gone)} 个函数（{names}）")

    b_names, a_names = set(b_texts), set(a_texts)
    removed = sorted(b_names - a_names)
    if removed:
        suspects.append(f"files_removed: 少文件 {removed[:5]}")

    b_lines = sum(_code_lines(t) for t in b_texts.values())
    a_lines = sum(_code_lines(t) for t in a_texts.values())
    if b_lines and resolved and a_lines < b_lines * (1 - LINES_DROPPED_RATIO):
        drop = 100.0 * (b_lines - a_lines) / b_lines
        suspects.append(
            f"code_lines_dropped: 代码行 {b_lines} → {a_lines}（−{drop:.1f}%），"
            f"而告警少了 {len(resolved)} 条"
        )

    b_sup, a_sup = set(_suppressions(b_texts)), set(_suppressions(a_texts))
    added_sup = sorted(a_sup - b_sup)
    if added_sup:
        suspects.append(f"suppression_added: 新增抑制 {len(added_sup)} 处（{added_sup[0]}）")

    if new:
        verdict = "NEW"
    elif suspects:
        verdict = "SUSPECT"
    elif remaining:
        verdict = "REMAINING"
    else:
        verdict = "PASS"

    return {
        "verdict": verdict,
        "verdict_text": _VERDICT_TEXT[verdict],
        "counts": {
            "before": len(b_find),
            "after": len(a_find),
            "resolved": len(resolved),
            "remaining": len(remaining),
            "new": len(new),
        },
        "resolved": [_fmt(b_map[k]) for k in resolved],
        "remaining": [_fmt(b_map[k]) for k in remaining],
        "new": [_fmt(a_map[k]) for k in new],
        "suspects": suspects,
        "code_lines": {"before": b_lines, "after": a_lines},
    }


def summarise_fix(result: dict) -> str:
    """CLI / 报告用的人读文本。"""
    c = result["counts"]
    head = (
        f"verify_fix：{result['verdict']} — {result['verdict_text']}\n"
        f"  修前 {c['before']} 条 → 修后 {c['after']} 条"
        f"（解决 {c['resolved']} / 剩余 {c['remaining']} / 新增 {c['new']}）"
    )
    lines = [head]
    for tag in ("resolved", "remaining", "new"):
        for row in result[tag]:
            lines.append(f"  {tag:9s} {row}")
    for s in result["suspects"]:
        lines.append(f"  ⚠ 疑似假修复  {s}")
    return "\n".join(lines)
