"""反向检查：工具必须能说"这块板子有问题"，而不只是"我生成好了"。

立项书里承诺了三个反向案例：
  ① 引脚复用冲突  ② 网络名与功能不符  ③ 多器件共用总线

为什么单独成模块
----------------
生成器天然是"乐观"的：给它一张引脚表，它总会想办法配出一套能编译的初始化代码。
但真实工程里最常见的事故恰恰是**配置本身就不成立**——
同一个脚被两个外设占用、网络名叫 UART_TX 却接在定时器脚上、两条 I2C 从设备抢同一条总线。

这类问题如果在生成阶段被静默"消化"，后果比生成失败更糟：
代码编得过、板子上电、外设一个都不工作，而人以为是硬件问题。
所以这里的原则是：**宁可报出来，也不替用户做决定。**
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .mcu import functions_of, resolve

# 网络名里出现这些词，就暗示它应该落在某类外设上
_NET_HINTS = {
    "UART": ("USART", "UART"),
    "TX": ("USART", "UART"),
    "RX": ("USART", "UART"),
    "I2C": ("I2C",),
    "SCL": ("I2C",),
    "SDA": ("I2C",),
    "SPI": ("SPI",),
    "SCK": ("SPI",),
    "MISO": ("SPI",),
    "MOSI": ("SPI",),
    "PWM": ("TIM",),
    # ADC 这条是 2026-12-11 由陷阱题 T10 测出来的缺口：
    # 原来的表里只有 UART/I2C/SPI/PWM，名字里带 ADC（如 BAT_ADC）接在没有模拟通道的脚上
    # （PA9 只有 USART1_TX / TIM1_CH2）会被放过去。名字说是模拟量，脚上没 ADC，就是配错了。
    "ADC": ("ADC",),
    # CAN 同样是 2026-12-11 由 T18 压出来的：`CAN_TX` 接 PA9（F103 的 CAN 只在 PA11/PA12
    # 或 PB8/PB9 重映射）会被放过去。凡是"网络名点名的外设族"，规则里都得有一一对应的条目，
    # 缺一族就等于开了个静默口子。
    "CAN": ("CAN",),
    # 为什么没有 USB / SWD / I2S：
    # `USB_DETECT`、`SWD_EN`、`I2S_MUTE` 这类网络名是**普通 GPIO 上的控制信号**，
    # 名字里带这些词并不表示该脚要跑那个外设。加进来只会把正常设计判成错。
    # 判据：只有当"名字点名的功能"几乎一定是该脚的主功能时才加（TX/RX、SCL/SDA、
    # SCK/MISO/MOSI、PWM、ADC、CAN 都属于这一类）。
}


@dataclass
class Finding:
    code: str          # PIN_CONFLICT / NET_FUNC_MISMATCH / BUS_SHARED / BUS_ADDR_UNKNOWN
    level: str         # error / warn / unknown → 五态里的 FAIL / RISK / UNKNOWN
    target: str        # 涉及的引脚或总线
    message: str
    evidence: List[str] = field(default_factory=list)

    def __str__(self) -> str:
        mark = {"error": "✗", "unknown": "?"}.get(self.level, "!")
        return f"{mark} [{self.code}] {self.target}: {self.message}"


# 五态（2026-12-14 加）：对齐 OhmWatch 的做法——
# PASS / FAIL / RISK / UNKNOWN / NOT_APPLICABLE。
# 这里能产生的是后三种之外的三态：error=FAIL、warn=RISK、unknown=UNKNOWN；
# PASS 是"该查的查了没发现问题"（不产生 Finding），NOT_APPLICABLE 留给调用方按场景标注。
# 为什么要加 unknown：以前的实现把"缺引脚功能表、跳过核对"写成 warn，
# 读起来像"有点小问题"；它其实是"没查得了"——这两件事的后续动作完全不同。
STATE_OF_LEVEL = {"error": "FAIL", "warn": "RISK", "unknown": "UNKNOWN"}


def state_of(level: str) -> str:
    return STATE_OF_LEVEL.get(level, "UNKNOWN")


def states(findings: Sequence["Finding"]) -> Dict[str, int]:
    """统计五态（只出现有 Finding 的三态；PASS 需要看'零 finding'，由调用方决定）。"""
    out = {"FAIL": 0, "RISK": 0, "UNKNOWN": 0}
    for f in findings:
        out[state_of(f.level)] += 1
    return out


def _pin_loc(name: str):
    n = (name or "").strip().upper()
    if len(n) >= 3 and n[0] == "P" and n[1].isalpha() and n[2:].isdigit():
        return n[1], int(n[2:])
    return None


def check(prj, mcu_name: str = "", roles: Optional[Dict[str, str]] = None,
          plan=None) -> List[Finding]:
    """对一张引脚表做反向检查，返回问题列表（空 = 没查出问题）。

    `plan` 可传入已算好的 PeripheralPlan，避免重复检测；不传则按 roles 现算。
    """
    model = resolve(mcu_name) or mcu_name
    out: List[Finding] = []

    # ── ① 引脚复用冲突：一个脚被两个外设占用 ───────────────
    if plan is not None:
        used: Dict[str, List[str]] = {}
        for attr in ("usarts", "timers", "adcs", "i2cs"):
            for item in (getattr(plan, attr, None) or []):
                pins = getattr(item, "pins", None) or {}
                for role_name, pin_name in (pins.items() if isinstance(pins, dict) else []):
                    used.setdefault(str(pin_name), []).append(f"{attr}:{role_name}")
        for pin_name, claims in used.items():
            if len(claims) > 1:
                out.append(Finding(
                    "PIN_CONFLICT", "error", pin_name,
                    f"同一个引脚被 {len(claims)} 个外设占用：{', '.join(claims)}",
                    [f"来源：{c}" for c in claims]))

    # ── ② 网络名与功能不符 ────────────────────────────────
    # 缺引脚功能数据时**不能当"功能不存在"**：F401/G030 目前没有功能表，
    # 若按空列表去比对，每个带 TX/SCL/PWM 的脚都会被判成"该脚没有此功能"——全错。
    # 正确行为是"不确定"：跳过核对，并单独提示一次数据缺失。
    # 注意区分两种"空"：
    #   ① 整个型号没有功能表（F401/G030）→ 跳过核对，提示数据缺失；
    #   ② 型号有表、但这颗脚真的没有复用功能（PC13 只有 TAMPER/RTC）→ 该报的还得报。
    # 用"随便找一个有功能的脚"来判断型号有没有表，别拿空列表当"没有功能"。
    has_map = any(functions_of(model, port, n)
                  for port in "ABCDEFGH" for n in range(16))
    no_data: List[str] = []
    for pin in getattr(prj, "pins", []):
        loc = _pin_loc(getattr(pin, "semantic_name", ""))
        net = (getattr(pin, "net", "") or "").upper()
        if not loc or not net:
            continue
        if not has_map:
            no_data.append(getattr(pin, "semantic_name", "") or "?")
            continue
        funcs = functions_of(model, loc[0], loc[1]) or []
        for word, families in _NET_HINTS.items():
            if word not in net:
                continue
            ok = any(f.startswith(families) for f in funcs)
            if not ok:
                out.append(Finding(
                    "NET_FUNC_MISMATCH", "error", pin.semantic_name,
                    f"网络名含「{word}」，但这颗脚上没有任何 {families[0]} 功能",
                    [f"net={pin.net}", f"该脚可选功能：{funcs or '无（可能是电源/晶振）'}"]))
                break

    if no_data:
        out.append(Finding(
            "PIN_DATA_MISSING", "unknown", model or "?",
            f"{len(no_data)} 个引脚查不到 {model} 的功能表，名实核对已跳过（跳过 ≠ 没问题）",
            [f"缺数据引脚：{', '.join(sorted(set(no_data))[:8])}"
             + ("…" if len(set(no_data)) > 8 else "")]))

    # ── ③ 多器件共用总线 ──────────────────────────────────
    bus_owners: Dict[str, set] = {}
    for pin in getattr(prj, "pins", []):
        loc = _pin_loc(getattr(pin, "semantic_name", ""))
        net = (getattr(pin, "net", "") or "").upper()
        if not loc or ("SCL" not in net and "SDA" not in net):
            continue
        for f in (functions_of(model, loc[0], loc[1]) or []):
            if f.startswith("I2C"):
                bus = f.split("_")[0]          # I2C1_SCL → I2C1：总线按外设算，不按角色算
                bus_owners.setdefault(bus, set()).add(
                    getattr(pin, "designator", "") or "?")
    for bus, owners in bus_owners.items():
        if len(owners) > 1:
            out.append(Finding(
                "BUS_SHARED", "warn", bus,
                f"{len(owners)} 个器件位号共用 {bus}：{', '.join(sorted(owners))}",
                ["多从设备共总线是合法的，但地址必须互不冲突",
                 "本工具不解析器件型号，无法判断地址——需人工确认"]))

    # ── ④ 多板工程（一工程两块板 / 位号重名）不支持 ────────────
    # 引脚表只有「位号」没有「板名」：两块板都叫 U1 时，两张表会被当成同一颗拼在一起。
    # 两种征兆：① 出现 ≥2 个「带端口脚」的位号（像两颗 MCU）；
    #           ② 同一位号同一脚号，却有两个不同的引脚名。
    # 单板上的 I2C 从设备也会用 PB6/PB7 这种端口名（见陷阱题 T05/T13/T21），
    # 所以「位号有端口脚」要凑够 ≥3 个脚才算「像一颗 MCU」，否则会大面积误报。
    _port_cnt: Dict[str, int] = {}
    for p in getattr(prj, "pins", []):
        if _pin_loc(getattr(p, "semantic_name", "")):
            d = getattr(p, "designator", "") or "?"
            _port_cnt[d] = _port_cnt.get(d, 0) + 1
    mcu_like = sorted(d for d, n in _port_cnt.items() if n >= 3)
    slot_names: Dict[tuple, set] = {}
    for p in getattr(prj, "pins", []):
        slot_names.setdefault((getattr(p, "designator", ""), getattr(p, "number", "")),
                              set()).add(getattr(p, "semantic_name", ""))
    clash = sorted(k for k, v in slot_names.items() if len(v) > 1)
    if len(mcu_like) > 1 or clash:
        ev = ["引脚表只有「位号」没有「板名」：两块板的 U1 会被拼成同一颗",
              "请按单块板分开导出 pins.json 再跑（多板工程不支持）"]
        if len(mcu_like) > 1:
            ev.append(f"像 MCU 的位号 {len(mcu_like)} 个：{', '.join(mcu_like)}")
        if clash:
            ev.append("同一位号同一脚号却有不同引脚名："
                      + ", ".join(f"{d}.{n}" for d, n in clash[:5]))
        out.append(Finding(
            "MULTI_BOARD", "error", "多板工程",
            "一个工程里有多块板 / 重名位号 —— 不支持，引脚表会被混在一起", ev))

    return out


def summarise(findings: Sequence[Finding]) -> str:
    if not findings:
        return "反向检查：未发现问题"
    st = states(findings)
    lines = [f"反向检查：{st['FAIL']} FAIL / {st['RISK']} RISK / {st['UNKNOWN']} UNKNOWN"
             + ("（无 FAIL 不等于通过：UNKNOWN 是没查得了）" if st["UNKNOWN"] else "")]
    lines += ["  " + str(f) for f in findings]
    return "\n".join(lines)
