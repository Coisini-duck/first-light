#!/usr/bin/env python3
"""从 STM32duino 的 PeripheralPins.c 生成 STM32F401CC 的 AF 号表（不手抄）。

为什么要有这个
--------------
F4 的 GPIO 复用必须写 `GPIO_InitStruct.Alternate = GPIO_AF7_USART1` —— 而 CubeMX 的
`STM32F401C(B-C)Ux.xml` 里只有信号名、**没有 AF 号**（2026-12-20 查过）。
STM32duino（Arduino_Core_STM32）的 `PeripheralPins.c` 文件头写明它是
"Automatically generated from STM32F401C(B-C)Ux.xml ... CubeMX DB release 6.0.180"，
带完整 AF 号，拿它做数据源。

用法::

    python scripts/gen_af_f401_from_stm32duino.py <PeripheralPins.c> \
        src/first_light/mcu/f401cc_af.py

源文件（GitHub）：
  stm32duino/Arduino_Core_STM32
  variants/STM32F4xx/F401CC(F-U-Y)_F401C(B-D-E)(U-Y)/PeripheralPins.c
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def blocks(s: str, name: str) -> str:
    m = re.search(r"PinMap\s+" + name + r"\[\]\s*=\s*\{(.*?)\n\};", s, re.S)
    return m.group(1) if m else ""


def parse(s: str):
    af = {}

    def add(port, num, func, afn):
        af.setdefault((port[1:], int(num)), {})[func] = int(afn)

    for nm, suf in (("PinMap_I2C_SDA", "SDA"), ("PinMap_I2C_SCL", "SCL")):
        for line in blocks(s, nm).splitlines():
            m = re.search(r"\{(P[A-K])_(\d+)(?:_ALT\d+)?\s*,\s*(I2C\d+)\s*,.*GPIO_AF(\d+)_I2C\d+", line)
            if m:
                add(m.group(1), m.group(2), f"{m.group(3)}_{suf}", m.group(4))
    for nm, suf in (("PinMap_UART_TX", "TX"), ("PinMap_UART_RX", "RX")):
        for line in blocks(s, nm).splitlines():
            m = re.search(r"\{(P[A-K])_(\d+)(?:_ALT\d+)?\s*,\s*(US?ART\d+)\s*,.*GPIO_AF(\d+)_US?ART\d+", line)
            if m:
                add(m.group(1), m.group(2), f"{m.group(3)}_{suf}", m.group(4))
    for line in blocks(s, "PinMap_TIM").splitlines():
        m = re.search(r"\{(P[A-K])_(\d+)(?:_ALT\d+)?\s*,\s*(TIM\d+)\s*,.*GPIO_AF(\d+)_TIM\d+.*//\s*(TIM\d+_\w+)", line)
        if m and not m.group(5).endswith("N"):     # 互补通道（_CHxN）不收录，和 f401cc 表一致
            add(m.group(1), m.group(2), m.group(5), m.group(4))
    return af


def render(af) -> str:
    L = ['"""STM32F401CC 复用功能号（AF）表 —— **自动生成，别手改**。', "",
         "数据源：STM32duino Arduino_Core_STM32 的 PeripheralPins.c",
         "  variants/STM32F4xx/F401CC(F-U-Y)_F401C(B-D-E)(U-Y)/PeripheralPins.c",
         "  （其文件头注明：Automatically generated from STM32F401C(B-C)Ux.xml … CubeMX DB release 6.0.180）",
         "  生成脚本：scripts/gen_af_f401_from_stm32duino.py",
         "口径与 mcu/f401cc.py 的 PIN_FUNCS 对齐：只有 USART/I2C/TIM；ADC 是模拟模式不需要 AF 号。",
         "",
         "用法：AF[(port, num)][func] → AF 号（GPIO_AFn_xxx 里的 n）",
         '"""',
         "from __future__ import annotations", "",
         "AF = {"]
    for key in sorted(af, key=lambda k: (k[0], k[1])):
        d = af[key]
        inner = ", ".join(f'"{f}": {d[f]}' for f in sorted(d))
        L.append(f'    ("{key[0]}", {key[1]}): {{{inner}}},')
    L.append("}")
    L.append("")
    return "\n".join(L)


def main() -> int:
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2])
    af = parse(src.read_text(encoding="utf-8", errors="replace"))

    # 与 f401cc.PIN_FUNCS 交叉验证：缺一个/多一个都算数据源有问题
    from first_light.mcu import f401cc
    missing = []
    for (port, num), funcs in f401cc.PIN_FUNCS.items():
        for f in funcs:
            if f.startswith("ADC1"):
                continue
            if (port, num) not in af or f not in af[(port, num)]:
                missing.append((port, num, f))
    extra = [(k, f) for k, d in af.items() for f in d if f not in f401cc.PIN_FUNCS.get(k, [])]
    if missing or extra:
        print(f"✗ 与 f401cc.PIN_FUNCS 不一致：缺 {len(missing)} 多 {len(extra)}")
        for x in (missing + extra)[:10]:
            print("  ", x)
        return 1
    dst.write_text(render(af), encoding="utf-8")
    print(f"✅ {dst}：{len(af)} 个脚，{sum(len(v) for v in af.values())} 条 AF，覆盖 f401cc.PIN_FUNCS 全部（0 缺 0 多）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
