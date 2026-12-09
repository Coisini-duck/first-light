"""引脚角色判定：**禁区 → 规则 → （留给 LLM 的不确定项）**。

为什么要这个模块
----------------
原来 GPIO 方向就是一个正则：命中 `LED|EN|CTRL|OUT|SIG|…` 算输出，其余输入。
在真实的四层徽章板上，18 个有网络的 MCU 引脚里它只判对 0 个，而且后果不是"不好看"：

| 引脚 | 网络 | 旧规则 | 真实后果 |
|---|---|---|---|
| PA13 / PA14 | SWDIO / SWCLK | 配成输入 | **SWD 下载口失效，板子锁死** |
| PA11 / PA12 | USB_DM / USB_DP | 配成输入 | USB 无法枚举 |
| OSC_IN / OSC_OUT | — | "输入 / 输出" | 晶振不起振 |
| PB12–PB15 | IMU_CS/SCK/MISO/MOSI | 全配成输入 | SPI 从机不响应 |

所以判定顺序必须是**安全优先**：

1. **禁区**（确定性，不问模型）：SWD / USB / 振荡器 / BOOT / 电源 / 复位。
   这些脚一律**不生成** GPIO 代码，只在注释里说明为什么跳过。
2. **规则**（确定性、免费、可测）：明确关键字 → 输出 / 输入 / 上拉 / 下拉。
3. **LLM**（见 `agent`）：规则认不出的名字交给模型判断，
   **但模型不能推翻禁区**——它只处理第 1 步剩下的引脚。

第 3 步是可选增强，不配置 API key 时整条链路行为不变。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

from . import parse_port_pin, split_alias

# ── 第 1 步：禁区 ──────────────────────────────────────────────────────
# (编号, 正则, 原因)。正则同时匹配**网络名**和**引脚语义名的别名**：
# 有的板子网络名写成 `LED` 而引脚本身叫 `PA13/SWDIO`，两边都要看。
_RESERVED: List[Tuple[str, "re.Pattern[str]", str]] = [
    ("SWD",    re.compile(r"^(SWD(I|O|IO|CLK)|SW(CLK|DIO)|JT(MS|CK|DI|DO|RST)|SWO)$", re.I),
     "调试口：配成 GPIO 会锁死 SWD 下载，越烧越坏"),
    ("USB",    re.compile(r"^USB.*(D[PM]|DP|DM)$|^USB(D[PM]|1?D[PM])$", re.I),
     "USB 差分线：必须 AF 模式，配成 GPIO 会被当成普通电平"),
    ("OSC",    re.compile(r"^(OSC_?(IN|OUT)|OSC32_?(IN|OUT)|XIN|XOUT|HSE|LSE)", re.I),
     "振荡器引脚：配成 GPIO 会导致不起振"),
    ("BOOT",   re.compile(r"^BOOT[01]$", re.I),
     "启动模式脚：配成 GPIO 可能改掉启动源"),
    ("POWER",  re.compile(r"^(V(DD|SS|BAT|DDA|SSA)|VREF[+-]?|3V3|GND|AVDD|AGND)$", re.I),
     "电源/地：不需要也无法配置"),
    ("RESET",  re.compile(r"^(N?RST|RESET|RST)$", re.I),
     "复位脚：配成普通 GPIO 会破坏复位功能"),
]

# ── 第 2 步：规则 ──────────────────────────────────────────────────────
_OUT = re.compile(r"(LED|LIGHT|EN$|_EN|CTRL|_OUT|OUT$|SIG|DRIVE|GATE|BUZZ|RELAY|"
                  r"^CS$|_CS$|NSS|MOSI|SCK|SCL|CLK)", re.I)
_IN = re.compile(r"(KEY|BTN|BUTTON|SW\d*$|_SW|INT\d*|IRQ|WAKE|DETECT|SENSE|"
                 r"^MISO$|_MISO|DOUT)", re.I)
_PULLUPISH = re.compile(r"(KEY|BTN|BUTTON|SW\d*$|_SW|INT\d*|IRQ|WAKE)", re.I)
_ADCISH = re.compile(r"(ADC|POT|ANALOG|VBAT_SENSE|SENSE_?V|VOLT)", re.I)


@dataclass
class Role:
    """一个引脚的判定结果。"""
    designator: str
    number: str
    semantic: str
    net: str
    role: str            # GPIO_OUT / GPIO_IN / SWD / USB / OSC / BOOT / POWER / RESET / UNKNOWN
    mode: str            # HAL 的 GPIO_MODE_*；禁区为空串
    pull: str            # HAL 的 GPIO_PULL*；
    reason: str
    source: str          # rule / reserved / llm

    @property
    def banned(self) -> bool:
        return self.source == "reserved"

    def __str__(self) -> str:
        return f"{self.semantic}←{self.net}:{self.role}({self.source})"


def _match(texts: Iterable[str]) -> Optional[Tuple[str, str]]:
    for t in texts:
        if not t:
            continue
        for code, pat, why in _RESERVED:
            if pat.search(t.strip()):
                return code, why
    return None


def classify(pin) -> Role:
    """判定单个引脚。禁区优先，其次关键字规则，都不中则 UNKNOWN（留给 LLM）。"""
    aliases = split_alias(pin.semantic_name)
    net = (pin.net or "").strip()
    base = dict(designator=pin.designator, number=str(pin.number),
                semantic=pin.semantic_name or "", net=net)

    hit = _match([net] + aliases)
    if hit:
        code, why = hit
        return Role(**base, role=code, mode="", pull="", reason=why, source="reserved")

    text = f"{net} {pin.semantic_name or ''}"
    if _ADCISH.search(net):
        return Role(**base, role="ADC", mode="GPIO_MODE_ANALOG", pull="GPIO_NOPULL",
                    reason="网络名含模拟量特征，按模拟输入处理", source="rule")
    if _OUT.search(net):
        return Role(**base, role="GPIO_OUT", mode="GPIO_MODE_OUTPUT_PP", pull="GPIO_NOPULL",
                    reason="网络名含输出特征（LED/EN/CS/MOSI…）", source="rule")
    if _IN.search(net):
        pull = "GPIO_PULLUP" if _PULLUPISH.search(net) else "GPIO_NOPULL"
        return Role(**base, role="GPIO_IN", mode="GPIO_MODE_INPUT", pull=pull,
                    reason="网络名含输入特征（KEY/BTN/INT…）", source="rule")

    return Role(**base, role="UNKNOWN", mode="GPIO_MODE_INPUT", pull="GPIO_PULLDOWN",
                reason="规则认不出（可能是中文名或非标准命名），需语义判断", source="rule")


def assign(pins, allow_banned: bool = False) -> Tuple[List[Role], List[Role], List[Role]]:
    """把引脚表判成 (可配置, 禁区, 未定)。

    只处理**能映射到端口**的引脚；没有网络名的引脚不参与（方向未知，不猜）。
    """
    usable: List[Role] = []
    banned: List[Role] = []
    unknown: List[Role] = []
    for p in pins:
        if not parse_port_pin(p.semantic_name):
            continue
        if not (p.net or "").strip():
            continue
        r = classify(p)
        if r.banned and not allow_banned:
            banned.append(r)
        elif r.role == "UNKNOWN":
            unknown.append(r)
            usable.append(r)
        else:
            usable.append(r)
    return usable, banned, unknown


def summarize(roles: Iterable[Role]) -> str:
    """一行摘要，给日志和报告用。"""
    from collections import Counter
    c = Counter(r.role for r in roles)
    parts = [f"{k}×{v}" for k, v in sorted(c.items())]
    return " ".join(parts) if parts else "（无）"
