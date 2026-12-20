"""一键验收：把上板能验的全验一遍，出一份计分卡。

为什么要有这个
--------------
前面每件事都有单独脚本（e2e / sweep / stress_uart），但它们各自为战：
改一次生成器，要挨个跑才知道有没有回归。

这个脚本把链路串成一条命令，**失败就退出码非 0**，可以直接挂在提交前检查里。

跑的内容
--------
[1] 生成工程        —— 用真实网表，PA1 角色强制为 ADC
[2] 编译            —— 0 告警是硬要求
[3] 烧录            —— Verification OK
[4] 上电横幅        —— 固件真的在跑
[5] PWM/ADC 自测    —— 实测频率/占空比与设计值比对
[6] USART 回环      —— 收方向
[7] 波形导出        —— D 命令拿到采样点
[8] I2C 总线扫描    —— S 命令扫完 112 个地址
[9] 4096 字节压测   —— 中断+环形缓冲零丢失

用法::

    python scripts/verify_all.py --port COM9
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from first_light.project import emit_project        # noqa: E402
import e2e                                          # noqa: E402
import stress_uart                                  # noqa: E402
import sweep                                        # noqa: E402

PINS = str(ROOT / "samples" / "f103_diag" / "pins.json")
SDK = r"E:/MCU/projects/F103_Diag"
SDK_WSL = "/mnt/e/MCU/projects/F103_Diag"
OUT = ROOT / "build" / "verify_all"

# 家族 → SDK 目录（本地 Windows 路径 + WSL 路径）与型号
# F4 的 SDK 是 ST 官方 STM32CubeF4（补过 Core/Startup 等骨架，见 docs/esp_idf_build_20261220.md 无关；
# 说明在 CHANGELOG 2026-12-20「F4 代码生成适配」）。
PROFILES = {
    "f1": {"sdk": SDK, "sdk_wsl": SDK_WSL, "mcu": None},
    "f4": {"sdk": r"E:/MCU/sdk/STM32CubeF4", "sdk_wsl": "/mnt/e/MCU/sdk/STM32CubeF4",
           "mcu": "STM32F401CC"},
}

DESIGN_HZ, DESIGN_DUTY = 1000, 50


class Card:
    def __init__(self) -> None:
        self.rows = []

    def add(self, name: str, ok: bool, detail: str = "") -> None:
        self.rows.append((name, ok, detail))
        mark = "✅" if ok else "❌"
        print(f"  {mark} {name}" + (f" — {detail}" if detail else ""))

    @property
    def failed(self) -> int:
        return sum(1 for _, ok, _ in self.rows if not ok)


def _board_present(port: str) -> bool:
    """串口打得开才算板子在。CH340 拔掉时返回 False。"""
    try:
        import serial
        s = serial.Serial(port, 115200, timeout=0.5)
        s.close()
        return True
    except Exception:
        return False


def _report_skip(card, port: str) -> int:
    """没板子时的收尾：打印跳过、只报已完成的项、退出码 0。

    抽成函数是为了能被测试直接调用——「跳过 ≠ 通过」这个口径必须锁住，
    否则以后有人把 return 0 改成 return 1（或干脆假装通过），没人会发现。
    """
    print(f"\n⚠️ 跳过：{port} 打不开，未检测到板子")
    print("   已完成：生成工程、编译。上板类检查需要硬件。")
    print("\n=== 计分卡（上板项跳过）===")
    for name, ok, _ in card.rows:
        print(f"  {'✅' if ok else '❌'} {name}")
    print("  ⏭  烧录 / 上电横幅 / PWM·ADC 自测 / 回环 / 波形 / I2C / 压测：跳过（无板）")
    print("\n跳过 ≠ 通过：退出码 0，但不可据此认为验收通过")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM9")
    ap.add_argument("--bytes", type=int, default=4096)
    ap.add_argument("--rx", default="irq", choices=["irq", "dma"],
                    help="接收方案：irq 逐字节中断 / dma DMA+空闲中断")
    ap.add_argument("--mcu", default=None,
                    help="目标型号：不给=F1（STM32F103C8）；给 STM32F401CC 走 F4 分支（SDK 换 STM32CubeF4）")
    args = ap.parse_args()
    prof = PROFILES["f4" if (args.mcu or "").lower().startswith("stm32f4") else "f1"]
    card = Card()

    print("[1] 生成工程")
    import shutil
    shutil.rmtree(OUT, ignore_errors=True)
    info = emit_project(PINS, prof["sdk"], str(OUT), roles={"PA1": "ADC1_IN1"}, selftest=True,
                        rx_mode=args.rx, mcu_name=prof["mcu"],
                        pwm_freq=DESIGN_HZ, pwm_duty=DESIGN_DUTY,
                        sdk_for_makefile=prof["sdk_wsl"])
    card.add("生成工程", Path(OUT, "Core", "Src", "main.c").exists(),
             info["peripherals"])

    print("[2] 编译")
    ok = sweep.build(OUT)
    hexf = OUT / "build" / "app.hex"
    card.add("编译（0 告警）", ok and hexf.exists(),
             f"{hexf.stat().st_size:,} 字节" if hexf.exists() else "无产物")

    print("[3] 烧录")
    # 上板类检查（烧录/自测/回环/波形/总线/压测）需要真板子。
    # 没插板时优雅跳过：既不抛 traceback 吓人，也不假装通过。
    if not _board_present(args.port):
        return _report_skip(card, args.port)

    card.add("烧录校验", e2e.do_flash(hexf))

    print("[4] 上电自检")
    text = e2e.do_verify(args.port)
    card.add("上电横幅", "[first-light] OK" in (text or ""))
    m = re.search(r"design=(\d+)Hz/(\d+)% measured=(\d+)Hz/(\d+)% amp=(\d+) fs=(\d+)Hz "
                  r"sysclk=(\d+)MHz", text or "")
    if m:
        hz_err = abs(int(m.group(3)) - DESIGN_HZ) / DESIGN_HZ * 100
        duty_err = abs(int(m.group(4)) - DESIGN_DUTY)
        card.add("PWM/ADC 自测", hz_err <= 1 and duty_err <= 2,
                 f"{m.group(3)}Hz/{m.group(4)}%（误差 {hz_err:.2f}% / {duty_err} 点，"
                 f"sysclk={m.group(7)}MHz）")
    else:
        card.add("PWM/ADC 自测", False, "没读到 SELFTEST 行")

    print("[5] USART 回环")
    card.add("回环（收方向）", e2e.do_echo(args.port))

    print("[6] 波形导出")
    wave = sweep.parse_wave(sweep.probe(args.port, b"D", b"WAVE:", 12))
    card.add("波形导出", len(wave) >= 256 and max(wave) - min(wave) > 2000,
             f"{len(wave)} 点，{min(wave) if wave else '-'}–{max(wave) if wave else '-'}")

    print("[7] I2C 总线扫描")
    scan = sweep.probe(args.port, b"S", b"I2C:END", 25)
    line = next((l for l in scan.splitlines() if l.startswith("I2C:END")), "")
    card.add("I2C 扫描", bool(line), line or "没收到 I2C:END")

    print(f"[8] {args.bytes} 字节压测")
    st = stress_uart.run(args.port, args.bytes, drain=True)
    card.add("UART 零丢失", bool(st.get("ok")),
             f"计数 {st.get('dev_count')} / 和 {st.get('dev_sum')} / 溢出 {st.get('dev_ovf')}")

    total = len(card.rows)
    passed = total - card.failed
    print(f"\n=== 计分卡 {passed}/{total} ===")
    for name, ok, detail in card.rows:
        print(f"  {'✅' if ok else '❌'} {name}")
    print(f"\n退出码 {0 if card.failed == 0 else 1}")
    return 0 if card.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
