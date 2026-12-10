"""把 docs/video 下的数据卡渲染成 1200x675 PNG（视频 B-roll 可直接用）。

用 Edge 无头截图；不用 playwright（这机器没装）。
"""
import pathlib
import subprocess
import sys

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
CARDS = ["card1_verify", "card2_baud", "card3_diagnose"]


def main() -> int:
    root = pathlib.Path(__file__).resolve().parents[1]
    src = root / "docs" / "video"
    out = src / "png"
    out.mkdir(exist_ok=True)

    for name in CARDS:
        html = src / f"{name}.html"
        if not html.exists():
            print(f"缺文件 {html}")
            return 1
        png = out / f"{name}.png"
        # file:// URL 必须百分号编码，否则中文路径 Chróme/Edge 偶尔写不出文件
        from urllib.parse import quote
        url = "file:///" + quote(str(html).replace("\\", "/"))
        r = subprocess.run(
            [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--force-device-scale-factor=2",
             "--window-size=1200,675",
             "--virtual-time-budget=4000",
             f"--screenshot={png}", url],
            capture_output=True, text=True, timeout=120)
        size = png.stat().st_size if png.exists() else 0
        print(f"{name}: {size:,} 字节  exit={r.returncode}")
        if size < 20000:
            print("  ! 文件偏小，可能没渲染出来")
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
