"""官方 CLI 输出解析（`.eprj3` 工程）。

赛制口径（2026-12-06 群内官方答复）：
> 「比赛是指定要用 CLI 和 eprj3，其他没什么限制」

所以输入层不再读 `.net`，改读官方 CLI 的 JSON。两条命令实测对比：

| 命令 | 给什么 | 缺什么 |
|---|---|---|
| `node scripts/eda.js netlist --dir <工程> --out netlist.json` | `parts[{ref,name,device,footprint,pins}]` + `nets{网络:[ref.pin]}`，其中 `pins` 是 **`{引脚号: 网络名}`** | **没有引脚名**（没有 PA0/BAT 这种语义名） |
| `node scripts/pins.js --dir <工程> --json` | 每个引脚一条：**`ref` / `pin` / `name` / `x` / `y` / `dir` / `net`** | 没有器件型号与封装 |

**做 GPIO 代码生成必须用 `pins.js`**——只有它同时给出「引脚号 + 引脚名 + 网络名」。
实测 555 Blinky：107 个引脚全部带 `name`，99 个带 `net`（8 个是 NC）。

前置条件：客户端 V4.1.94+，先跑 `node scripts/eda.js doctor` 确认 `connected: true`。
本机实测版本 4.1.123.e61f456f。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from .esch2 import Pin, Project


def _flatten_pins(raw: List[dict]) -> List[dict]:
    """把两种 pins JSON 统一成「每引脚一行」。

    形态 A —— **当前 `scripts/read-pins.js` 的输出**（按器件分组）::

        [{"ref":"U1","id":"...","pins":[{"number":"5","name":"BAT","x":390,"y":760}]}]

    形态 B —— 早期 `pins.js --json` 的输出（每引脚一行）::

        [{"sheet":"Schematic1/P1","ref":"U1","pin":"5","name":"BAT","x":390,"y":760,"net":"BAT_P"}]

    形态 A 里引脚名与位号齐全，**但没有网络名**——够生成「引脚→端口」映射，
    不够做连通性校验。两形态都必须能吃，否则 README 的快速开始会静默产出空工程。
    """
    flat: List[dict] = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        nested = row.get("pins")
        if isinstance(nested, list):
            ref = str(row.get("ref", "")).strip()
            for p in nested:
                if not isinstance(p, dict):
                    continue
                flat.append({
                    "sheet": row.get("sheet"),
                    "ref": ref,
                    "pin": p.get("number", p.get("pin")),
                    "name": p.get("name", p.get("pinName")),
                    "x": p.get("x"),
                    "y": p.get("y"),
                    "dir": p.get("dir"),
                    "net": p.get("net") or p.get("netName"),
                })
        else:
            flat.append(row)
    return flat


def load_pins_json(path: str) -> Project:
    """吃 `read-pins.js` / `pins.js --json` 的输出。

    两种形态都接受，见 :func:`_flatten_pins`。

    `net` 为空串表示该引脚未连（NC），保留 None 而不是猜一个网络名。
    """
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("pins JSON 的顶层应当是数组；请确认没有传多余的参数")

    pins: List[Pin] = []
    seen_parts: Dict[str, dict] = {}
    seen_rows: set = set()
    for row in _flatten_pins(raw):
        ref = str(row.get("ref", "")).strip()
        num = str(row.get("pin", "")).strip()
        if not ref or not num:
            continue
        net = (row.get("net") or "").strip() or None
        name = (row.get("name") or "").strip() or None
        # 多页原理图：同一个 (位号, 引脚, 引脚名, 网络) 在两张页里各出现一次（例如
        # 多部件符号/模板复制）→ 去重，否则下游 finds/引脚计数会翻倍。
        # 只去**完全相同**的行：同名脚不同网络（真冲突）保留两条，交给 checks 去报。
        key = (ref, num, name, net)
        if key in seen_rows:
            continue
        seen_rows.add(key)
        pins.append(Pin(
            designator=ref,
            number=num,
            semantic_name=(row.get("name") or "").strip() or None,
            net=net,
        ))
        if ref not in seen_parts:
            seen_parts[ref] = {"ref": ref}

    # pins.js 不给器件型号，这里只保留位号；需要型号时另行用 netlist 或库查询补
    class _P:
        def __init__(self, ref: str):
            self.designator = ref
            self.parttype = ""
            self.footprint = ""
            self.description = ""
            self.symbol = ""

        @property
        def is_mcu(self) -> bool:  # 没有型号信息，无法判断
            return False

    parts = [_P(r) for r in seen_parts]
    nets = sorted({p.net for p in pins if p.net})
    return Project(parts=parts, pins=pins, nets=nets)


def load_netlist_json(path: str) -> Project:
    """吃 `eda.js netlist --out netlist.json` 的输出。

    `parts[].pins` 是 `{引脚号: 网络名}` —— **有网络但没有引脚名**，
    所以这条只适合做连通性校验，不适合直接生成 GPIO 配置。
    """
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    parts_raw = d.get("parts", [])
    nets_map = d.get("nets", {})

    pins: List[Pin] = []
    parts = []
    for p in parts_raw:
        ref = p.get("ref", "")
        pmap = p.get("pins") or {}
        if isinstance(pmap, list):          # 兼容数组形态
            pmap = {str(i): str(v) for i, v in enumerate(pmap)}

        class _P:
            pass

        inst = _P()
        inst.designator = ref
        inst.parttype = p.get("device", "") or ""
        inst.footprint = p.get("footprint", "") or ""
        inst.description = ""
        inst.symbol = p.get("device", "") or ""
        inst.is_mcu = any(k in inst.parttype.upper() for k in
                          ("STM32", "GD32", "CH32", "APM32", "AT32"))
        parts.append(inst)

        for num, net in pmap.items():
            pins.append(Pin(designator=ref, number=str(num),
                            semantic_name=None,
                            net=(net or None)))

    return Project(parts=parts, pins=pins,
                   nets=sorted(set(nets_map.keys())))


def merge(project: Project, names_from: Optional[Project]) -> Project:
    """用 `pins.js` 的引脚名补全 `netlist.json` 的引脚（后者带器件型号）。

    两者按 `(位号, 引脚号)` 对齐；`names_from` 里查不到的引脚保持 None。
    """
    if names_from is None:
        return project
    idx = {(p.designator, p.number): p for p in names_from.pins}
    for p in project.pins:
        hit = idx.get((p.designator, p.number))
        if hit and hit.semantic_name:
            p.semantic_name = hit.semantic_name
        if p.net is None and hit and hit.net:
            p.net = hit.net
    return project
