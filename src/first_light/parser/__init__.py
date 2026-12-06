"""工程文件解析。

输入：嘉立创 EDA 专业版工程（.eprj3 包内 .esch2 原理图源文件）
输出：器件表、引脚表、网络表

两条输入路线：

| 输入 | 解析器 | 状态 |
|---|---|---|
| 工程目录里官方导出的 `.net`（Protel NETLIST 2.0） | `netlist.py` | **已实现，真实工程验证过** |
| `.esch2` 原理图源文件 | `esch2.py` | 待实现（几何推连通性，寒假做） |

**优先用 `.net`**：`.esch2` 里没有显式 NET 记录，连通性得靠 LINE/WIRE/PIN
坐标几何推导，一个像素的偏差就断网；而工程目录本来就有 `*_netlist.net`，
网络关系是明写的，便宜一百倍且能逐条核对。

`.esch2` 里唯一不可替代的是符号库 Pin Number/Pin Name 对照，
但 `.net` 引脚行 `<PARTTYPE>-<引脚名>` 已经带了引脚名，单靠 `.net` 就够用。

已知坑（2026-12 实测）：
- 引脚行第二段含连字符，前缀恒等于该位号的 PARTTYPE，必须按 PARTTYPE 剥前缀
- 位号用 rsplit('-', 1)，符号名带连字符时不会切错
- 有引脚没有唯一网络（NC），保留 None，不猜
"""

from pathlib import Path

from .esch2 import Pin, Project  # noqa: F401
from .netlist import (  # noqa: F401
    Component,
    load_netlist,
    pin_net_map,
    signal_pins,
)
from .cli_pins import (  # noqa: F401
    load_netlist_json,
    load_pins_json,
    merge,
)

__all__ = ["Pin", "Project", "Component", "load_project",
           "load_netlist", "signal_pins", "pin_net_map",
           "load_pins_json", "load_netlist_json", "merge"]


def load_project(path: str) -> Project:
    """按扩展名分派。

    - `*.net`   → Protel 网表
    - `*.esch2` → 原理图（尚未实现，明确抛错而不是静默返回空工程）
    - 目录      → 找目录下唯一的 `.net`
    """
    p = Path(path)
    if p.is_dir():
        nets = sorted(p.glob("*.net"))
        if not nets:
            raise FileNotFoundError(f"{p} 下没有 .net；请从嘉立创 EDA 导出网表")
        return load_netlist(str(nets[0]))

    ext = p.suffix.lower()
    if ext == ".net":
        return load_netlist(str(p))
    if ext == ".json":
        # 官方 CLI 的两种输出：列表 → pins.js；含 parts 的字典 → eda.js netlist
        head = p.read_text(encoding="utf-8").lstrip()[:1]
        return load_pins_json(str(p)) if head == "[" else load_netlist_json(str(p))
    if ext == ".esch2":
        raise NotImplementedError(
            ".esch2 几何解析尚未实现；请改用同目录下的 .net 网表"
        )
    raise ValueError(f"不认识的扩展名：{ext}")
