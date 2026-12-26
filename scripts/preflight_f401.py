#!/usr/bin/env python3
"""F401 上板前的环境自检（一条命令，2026-12-26 写）。

为什么要有它：1-3 那天 你 只想 知道 "能不能 开始 烧"，不想 翻 手册。

用法::

    python scripts/preflight_f401.py
    python scripts/preflight_f401.py --port COM7        # 直接 顺带 检查 串口 是否 在

退出码：0 = 关键项 都 在（可以 上板）；1 = 有 关键项 缺。
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

STLINK = Path(r"C:\Program Files (x86)\STMicroelectronics\STM32 ST-LINK Utility\ST-LINK Utility\ST-LINK_CLI.exe")
PROG = Path(os.environ.get("LOCALAPPDATA", "")) / "stm32cube/bundles/programmer/2.23.0/bin/STM32_Programmer_CLI.exe"
F4_SDK = Path(r"E:\MCU\sdk\STM32CubeF4")
F1_SDK = Path(r"E:\MCU\projects\F103_Diag")
CLI = Path(r"E:\lceda-pro\lceda-pro.exe")


def run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="ignore")
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as exc:                                  # noqa: BLE001
        return -1, f"{type(exc).__name__}: {exc}"


def com_ports():
    """用 PowerShell 列串口（不依赖 pyserial）。"""
    ps = r"[System.IO.Ports.SerialPort]::GetPortNames()"
    rc, out = run(["powershell", "-NoProfile", "-Command", ps])
    if rc != 0:
        return []
    return sorted(set(re.findall(r"COM\d+", out)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default=None, help="要检查的串口，如 COM7（CH340）")
    args = ap.parse_args()

    checks = []   # (关键?, 名字, ok, 说明)

    checks.append((True, "ST-LINK_CLI.exe", STLINK.exists(), str(STLINK)))
    checks.append((False, "STM32_Programmer_CLI.exe", PROG.exists(), str(PROG)))
    checks.append((True, "F4 SDK (STM32CubeF4)", F4_SDK.exists(), str(F4_SDK)))
    checks.append((False, "F1 SDK (F103_Diag)", F1_SDK.exists(), str(F1_SDK)))
    checks.append((False, "lceda-pro.exe", CLI.exists(), str(CLI)))
    checks.append((True, "scripts/verify_all.py", (ROOT / "scripts" / "verify_all.py").exists(), ""))

    rc, out = run(["wsl", "-d", "Ubuntu-24.04", "--", "bash", "-lc", "which arm-none-eabi-gcc"], 90)
    checks.append((True, "WSL Ubuntu-24.04 + arm-none-eabi-gcc", rc == 0 and "arm-none-eabi-gcc" in out,
                   (out.strip().splitlines() or [""])[-1][:80]))

    ports = com_ports()
    checks.append((False, "本机串口", bool(ports), ", ".join(ports) if ports else "（没读到）"))

    critical_ok = True
    print("== F401 上板 preflight ==")
    for critical, name, ok, note in checks:
        mark = "✅" if ok else ("❌" if critical else "⚠️ ")
        print(f"  {mark} {name}   {note}")
        if critical and not ok:
            critical_ok = False

    if args.port:
        hit = args.port.upper() in [p.upper() for p in ports]
        print(("  ✅ " if hit else "  ❌ ") + f"指定串口 {args.port} " + ("在" if hit else "不在 上面 列表里"))

    print()
    if critical_ok:
        print("关键项齐 → 可以上板。下一步（先在手册里对一遍线，PA9/PA10 交叉）：")
        print(f'  cd "{ROOT}" && export PYTHONPATH=src')
        print(f"  python scripts/verify_all.py --port {args.port or 'COMx'} --mcu STM32F401CC")
        print("（提示：HSE=25 MHz 自动填；--port 打不开 = 跳过并退出 0，跳过 ≠ 通过）")
    else:
        print("有关键项缺 → 先补（见上面 ❌）。手册：workspace\\嵌入式\\F401_上板验证手册_20261224.md")
    return 0 if critical_ok else 1


if __name__ == "__main__":
    sys.exit(main())
