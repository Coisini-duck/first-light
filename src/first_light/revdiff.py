"""改板回归（revdiff）：两版引脚表逐网络对比，把「改板后旧固件会踩空的脚」当场报出来。

场景
----
板子改版把 LED 从 PC13 挪到 PB0 —— 原理图改了，固件里那个 `LED_PC13` 还在用 PC13。
代码能编译、能烧录、能进 main，灯就是不亮。没有工具会告诉你「哪个脚换了」，
除非把两版引脚表放一起逐网络 diff。

怎么比
------
- **按网络比**：net → 该网络上的引脚集合。引脚号没变、网络换了也算（这才是改板的常态）。
- 只看有网络名的引脚；N.C.（net = None）不比。
- 电源网络（GND / 3V3 / VCC / VDD…）也参与比较 —— 电源脚挪了同样是改板。
- 每处变化给出 old → new 的引脚名 + LQFP48 脚号，旧固件还写着哪些脚也一并列出。

四类结论
--------
| 类 | 判定 | 退出码 |
|---|---|---|
| 无变化 | moved/removed 都是空 | 0 |
| 只有新增网络（加了新器件） | 只要接线没动，旧固件照跑 | 0 |
| 有网络换脚（moved）或删网络（removed） | **DRIFT**：旧固件要按新引脚重生成 | 1 |

这和 `verify_fix`（修复前后语义 Diff）是一对：一个看「修得对不对」，一个看「改板改坏了没」。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .parser.esch2 import Project


@dataclass(frozen=True)
class PinRef:
    """一个引脚：语义名 + 物理脚号。"""

    name: str
    number: str

    def __str__(self) -> str:
        return f"{self.name}(pin {self.number})"


@dataclass
class NetChange:
    """一个网络在改板前后有哪些脚。"""

    net: str
    old: List[PinRef] = field(default_factory=list)
    new: List[PinRef] = field(default_factory=list)

    def _fmt(self, refs: List[PinRef]) -> str:
        return ", ".join(str(r) for r in refs) if refs else "—"


@dataclass
class RevDiff:
    """两版引脚表的差异。"""

    moved: List[NetChange] = field(default_factory=list)      # 网络还在，脚换了
    added: List[NetChange] = field(default_factory=list)      # 新版才有的网络
    removed: List[NetChange] = field(default_factory=list)    # 旧版有、新版没了
    unchanged: int = 0                                         # 两边一模一样的网络数

    @property
    def drift(self) -> bool:
        """有漂移 = moved 或 removed。只有 add 不算（新加的器件够不上旧固件）。"""
        return bool(self.moved or self.removed)

    @property
    def verdict(self) -> str:
        if self.drift:
            n = len(self.moved) + len(self.removed)
            return f"DRIFT — {n} 个网络换了脚（改板后旧固件要重生成）"
        if self.added:
            return f"PASS — 无漂移（仅新增 {len(self.added)} 个网络）"
        return "PASS — 无漂移（两版引脚表一致）"

    def old_pins(self) -> List[str]:
        """**旧固件还写着**的脚：moved 的旧脚 + removed 的旧脚（去重、保序）。"""
        seen: List[str] = []
        for ch in self.moved:
            for r in ch.old:
                if r.name not in seen:
                    seen.append(r.name)
        for ch in self.removed:
            for r in ch.old:
                if r.name not in seen:
                    seen.append(r.name)
        return seen

    def as_dict(self) -> Dict:
        def ref(r: PinRef) -> Dict:
            return {"name": r.name, "pin": r.number}

        return {
            "verdict": "DRIFT" if self.drift else "PASS",
            "drift": self.drift,
            "unchanged": self.unchanged,
            "moved": [{"net": c.net, "old": [ref(r) for r in c.old], "new": [ref(r) for r in c.new]}
                      for c in self.moved],
            "added": [{"net": c.net, "new": [ref(r) for r in c.new]} for c in self.added],
            "removed": [{"net": c.net, "old": [ref(r) for r in c.old]} for c in self.removed],
            "old_pins": self.old_pins(),
        }


def _net_pins(prj: Project) -> Dict[str, List[PinRef]]:
    """net → 该网络上的引脚（语义名 + 脚号），去重排序。"""
    out: Dict[str, List[PinRef]] = {}
    for p in prj.pins:
        if not p.net:
            continue
        out.setdefault(p.net, []).append(PinRef(p.semantic_name or "?", str(p.number)))
    for k in out:
        out[k] = sorted(set(out[k]), key=lambda r: (r.name, r.number))
    return out


def diff_pins(pa: Project, pb: Project) -> RevDiff:
    """比两版引脚表（旧 pa → 新 pb），返回 RevDiff。"""
    ma, mb = _net_pins(pa), _net_pins(pb)
    d = RevDiff()
    for net in sorted(set(ma) | set(mb)):
        a = ma.get(net, [])
        b = mb.get(net, [])
        if a == b:
            d.unchanged += 1
        elif not a:
            d.added.append(NetChange(net, [], b))
        elif not b:
            d.removed.append(NetChange(net, a, []))
        else:
            d.moved.append(NetChange(net, a, b))
    return d


def summarise(d: RevDiff) -> str:
    """人话报告（CLI 用）。"""
    lines: List[str] = [f"revdiff：{d.verdict}"]
    for c in d.moved:
        lines.append(f"  MOVED    {c.net:<14} {_fmt_refs(c.old)} → {_fmt_refs(c.new)}")
    for c in d.removed:
        lines.append(f"  REMOVED  {c.net:<14} {_fmt_refs(c.old)}")
    for c in d.added:
        lines.append(f"  ADDED    {c.net:<14} {_fmt_refs(c.new)}")
    if d.drift:
        lines.append(f"\n  旧固件还写着这些脚：{', '.join(d.old_pins())}")
        lines.append("  —— 不改就会「编译通过、引脚按错」；按 rev B 的引脚表重新生成初始化。")
    lines.append(f"\n  （未变 {d.unchanged} 个网络 ｜ 新增 {len(d.added)} ｜ 删除 {len(d.removed)}）")
    return "\n".join(lines)


def _fmt_refs(refs: List[PinRef]) -> str:
    return ", ".join(str(r) for r in refs) if refs else "—"
