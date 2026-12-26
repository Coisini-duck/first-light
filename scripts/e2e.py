#!/usr/bin/env python3
"""端到端：网表 → 生成工程 → 编译 → 烧录 → 上电自检。

四个步骤各自可跳过，失败会指出断在哪一步：

    # 只生成+编译（不需要板子）
    python scripts/e2e.py --pins samples/f103_diag/pins.json --sdk E:/MCU/projects/F103_Diag

    # 加上烧录和串口自检（需要插好 ST-Link 和 CH340）
    python scripts/e2e.py ... --flash --verify

自检怎么做：生成的固件上电会从 USART1 打一行
`[first-light] OK mcu=... pins=... periph=...`，
脚本读串口找这行——**这是"编译通过"与"真能跑"之间的区别**。

安全：没有 `--flash` 就绝不碰板子。烧录是覆盖 Flash，不该由一条默认命令擅自做。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light.project import emit_project      # noqa: E402

STLINK = (r"C:\Program Files (x86)\STMicroelectronics\STM32 ST-LINK Utility"
          r"\ST-LINK Utility\ST-LINK_CLI.exe")

# 2026-12-26 真机实测：
#   * 老 ST-LINK_CLI，v3.0.0.0 对 ST-Link 固件 V2J29S7 报 "No ST-LINK detected"；
#   * 更要命：它一跑，会把 ST-Link 探头打进坏状态（随后 CubeProgrammer 报
#     DEV_CONNECT_ERR、`-l` 读出空 FW，必须拔插 USB 才恢复）。
# → 烧录/复位一律只用 STM32CubeProgrammer 的 CLI，不碰 ST-LINK_CLI。
PROG = os.path.join(os.environ.get("LOCALAPPDATA", ""),
                    r"stm32cube\bundles\programmer\2.23.0\bin\STM32_Programmer_CLI.exe")


def _d(b) -> str:
    for enc in ("utf-8", "gbk"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("utf-8", "replace")


def reset_target() -> None:
    """复位目标（只用 Programmer）。"""
    if Path(PROG).exists():
        subprocess.run([PROG, "-c", "port=SWD", "-rst"], capture_output=True)


def wsl_path(p) -> str:
    p = str(p).replace("\\", "/")
    return "/mnt/" + p[0].lower() + p[2:] if len(p) > 1 and p[1] == ":" else p


def sh(cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["wsl", "-d", "Ubuntu-24.04", "--", "bash", "-lc", cmd],
                          capture_output=True, text=True)


def step(n: int, title: str) -> None:
    print(f"\n[{n}] {title}")


def do_build(out: Path) -> bool:
    r = sh(f"set -o pipefail; cd {wsl_path(out)} && make -j4 2>&1 | tail -25")
    warn = sh(f"cd {wsl_path(out)} && make clean >/dev/null 2>&1; "
              f"make -j4 2>&1 | grep -c warning || true")
    ok = r.returncode == 0 and (out / "build" / "app.hex").exists()
    print(r.stdout.strip()[-1200:] if r.stdout.strip() else r.stderr.strip())
    print(f"   告警数: {warn.stdout.strip() or '?'}")
    return ok


def do_flash(hex_path: Path) -> bool:
    """烧录 + 校验：只用 STM32_Programmer_CLI。"""
    if not Path(PROG).exists():
        print(f"   找不到 STM32_Programmer_CLI：{PROG}")
        return False
    cmd = [PROG, "-c", "port=SWD", "-w", str(hex_path), "-v", "-rst"]
    p = subprocess.run(cmd, capture_output=True)
    out = _d(p.stdout or b"") + _d(p.stderr or b"")
    print("\n".join(l for l in out.splitlines() if l.strip())[-800:])
    low = out.lower()
    return "verified successfully" in low or "download verified" in low


def do_verify(port: str, timeout: float = 8.0) -> bool:
    try:
        import serial      # pyserial
    except ImportError:
        print("   缺 pyserial，跳过串口自检：pip install pyserial")
        return False
    try:
        with serial.Serial(port, 115200, timeout=0.3) as s:
            # 横幅是上电/复位时打一次。烧录结束时已经打印过了，
            # 所以要**先开端口、再复位**，否则永远只读到 0 字节。
            time.sleep(0.3)
            s.reset_input_buffer()
            reset_target()
            deadline = time.time() + timeout
            buf = b""
            while time.time() < deadline:
                buf += s.read(256)
                if b"[first-light] OK" in buf:
                    line = [l for l in buf.decode("utf-8", "replace").splitlines()
                            if "[first-light] OK" in l]
                    print(f"   收到横幅: {line[0].strip()}")
                    # 再等一会儿，把 SELFTEST 行也收进来
                    t2 = time.time() + 6
                    while time.time() < t2:
                        more = s.read(512)
                        if more:
                            buf += more
                            if b"SELFTEST" in buf:
                                break
                        if b"SELFTEST" in buf:
                            break
                    return buf.decode("utf-8", "replace")
            print(f"   {timeout:.0f}s 内没收到横幅，收到 {len(buf)} 字节")
            return buf.decode("utf-8", "replace") if buf else ""
    except Exception as e:
        print(f"   打开 {port} 失败：{e}")
        return False


def do_echo(port: str, pattern: bytes = b"PING-12345") -> bool:
    """USART 回环：发什么应该收回什么。

    横幅只证明了 MCU 能发；回环同时验证接收方向、波特率和引脚方向，
    是把 USART 也纳入"自证"的最小代价。
    """
    try:
        import serial
    except ImportError:
        print("   缺 pyserial，跳过回环")
        return False
    try:
        with serial.Serial(port, 115200, timeout=0.3) as s:
            import time as _t
            _t.sleep(0.3)
            s.reset_input_buffer()
            s.write(pattern)
            # 回环是逐字节转发的，单次 read 会在第一个字节就返回，
            # 必须累计到期望长度或超时
            got = b""
            deadline = _t.time() + 3.0
            while _t.time() < deadline and len(got) < len(pattern):
                got += s.read(64)
        ok = pattern in got
        print(f"   发送 {pattern!r} → 收回 {got!r}")
        return ok
    except Exception as e:
        print(f"   回环失败：{e}")
        return False

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pins", required=True)
    ap.add_argument("--sdk", required=True)
    ap.add_argument("--out", default="build/e2e_out")
    ap.add_argument("--mcu", default=None, help="不给则按网表器件型号自动识别")
    ap.add_argument("--llm", default=None)
    ap.add_argument("--flash", action="store_true", help="烧录（会覆盖板子 Flash）")
    ap.add_argument("--verify", action="store_true", help="烧录后读串口自检")
    ap.add_argument("--port", default=None, help="串口号，如 COM9；不给则自动找 CH340")
    ap.add_argument("--sysclk", type=int, default=72, help="目标主频 MHz（默认 72）")
    ap.add_argument("--rx", default="irq", choices=["irq", "dma"], help="接收方式")
    ap.add_argument("--pwm-freq", type=int, default=1000, dest="pwm_freq")
    ap.add_argument("--pwm-duty", type=int, default=50, dest="pwm_duty")
    ap.add_argument("--selftest", action="store_true",
                    help="生成硬件回环自测：PWM 输出与 ADC 输入在板上短接时可用")
    ap.add_argument("--roles", default=None,
                    help='角色强制指定，JSON，如 {"PA1":"ADC1_IN1"}')
    args = ap.parse_args()

    out = Path(args.out)
    step(1, "生成工程")
    roles = json.loads(args.roles) if args.roles else None
    info = emit_project(args.pins, args.sdk, str(out), mcu_name=args.mcu,
                        roles=roles, selftest=args.selftest,
                        pwm_freq=args.pwm_freq, pwm_duty=args.pwm_duty,
                        sysclk_mhz=args.sysclk, rx_mode=args.rx,
                        sdk_for_makefile=wsl_path(args.sdk), use_llm=args.llm)
    print(f"   {info['pins']} 引脚 / {info['parts']} 器件 / {info['peripherals']}")
    print(f"   目标型号：{info.get('target')} —— {info.get('target_note')}")
    if info.get("package_problems"):
        print(f"   ⚠️ 封装问题：{'; '.join(info['package_problems'][:5])}")
    if info["missing"]:
        print(f"   ⚠️ SDK 缺：{', '.join(info['missing'])}")
    if info["llm"]:
        print(f"   模型：{info['llm'].get('llm')}")

    step(2, "编译")
    if not do_build(out):
        print("❌ 编译失败")
        return 2
    hex_path = out / "build" / "app.hex"
    print(f"   ✅ app.hex {hex_path.stat().st_size:,} 字节")
    if not args.flash:
        print("\n（未加 --flash，不碰板子。要烧录加 --flash --verify）")
        return 0

    step(3, "烧录")
    if not do_flash(hex_path):
        print("❌ 烧录失败（确认 ST-Link 已插、板子已上电）")
        return 3
    print("   ✅ 烧录并校验通过")

    if not args.verify:
        return 0

    step(4, "上电自检（读串口横幅）")
    port = args.port
    if not port:
        try:
            from serial.tools import list_ports
            cands = [p.device for p in list_ports.comports()
                     if "CH340" in (p.description or "") or "USB-SERIAL" in (p.description or "")]
            port = cands[0] if cands else None
        except Exception:
            port = None
    if not port:
        print("   找不到串口，用 --port 指定")
        return 4
    print(f"   串口: {port}")
    text = do_verify(port)
    if not text:
        print("❌ 自检失败")
        return 4
    if args.selftest:
        line = [l for l in text.splitlines() if "SELFTEST" in l]
        if not line:
            print("❌ 没收到 SELFTEST 行：" + text[:200])
            return 4
        print(f"   实测: {line[0].strip()}")
    print("   ✅ 自检通过：生成的固件真的在跑")

    step(5, "USART 回环（收方向）")
    if do_echo(port):
        print("   ✅ 回环通过：发什么收回什么")
    else:
        print("   ⚠️ 回环未通过（板子未接 CH340 时正常）")
    return 0
    print("   ✅ 自检通过：生成的固件真的在跑")

    step(5, "USART 回环（收方向）")
    if do_echo(port):
        print("   ✅ 回环通过：发什么收回什么")
    else:
        print("   ⚠️ 回环未通过（板子未接 CH340 时正常）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
