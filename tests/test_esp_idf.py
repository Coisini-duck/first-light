"""ESP-IDF 生成：重点不是"能不能生成"，而是**不许编造映射**。

ESP32 用 GPIO 矩阵，功能由软件定，引脚不挑功能——所以这里真正要防的是
把不认识的名字硬猜成一个 GPIO 编号（曾经 UART1_TX → GPIO1，把 STM32 的 PA9
变成 ESP32 的 GPIO1，属于凭空捏造）。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.parser import load_pins_json                  # noqa: E402
from first_light.targets import esp_idf                        # noqa: E402
from first_light.targets.esp_idf import (EspPin, gpio_of,      # noqa: E402
                                         plan_esp32, write)

SAMPLE = ROOT / "samples" / "esp32_demo" / "pins.json"


class P:
    """最小引脚替身。"""
    def __init__(self, name, net):
        self.semantic_name, self.net, self.designator = name, net, "U1"


def test_gpio_name_parsing():
    assert gpio_of(P("GPIO13", "X")) == 13
    assert gpio_of(P("IO25", "X")) == 25
    assert gpio_of(P("27", "X")) == 27


def test_stm32_pin_is_not_guessed():
    """PA9 不许被当成 ESP32 的某个 GPIO —— 这是编造映射。"""
    assert gpio_of(P("PA9", "UART1_TX")) is None
    p = plan_esp32([P("PA9", "UART1_TX")])
    assert p.pins == []
    assert any("STM32" in why for _, _, why in p.skipped)


def test_net_digits_never_become_gpio():
    """回归：曾经从网络名抓数字，UART1_TX 被当成 GPIO1。"""
    p = plan_esp32([P("PA10", "UART1_RX")])
    assert all(pin.gpio != 1 for pin in p.pins)


def test_flash_pin_is_skipped_and_blocks():
    p = plan_esp32([P("GPIO6", "FLASH_CS")])
    assert p.pins == []
    assert p.ok is False          # flash 脚被占 → 固件起不来
    assert p.skipped[0][0] == 6


def test_input_only_with_adc_role_is_allowed():
    """GPIO34–39 只能输入，但它们是合法的 ADC 脚，不能一刀切跳过。"""
    p = plan_esp32([P("GPIO34", "BAT_SENSE")])
    assert len(p.pins) == 1
    assert p.pins[0].role == "ADC"
    assert p.pins[0].pull == "NONE"


def test_input_only_with_output_net_is_skipped():
    p = plan_esp32([P("GPIO34", "LED_STATUS")])
    assert p.pins == []
    assert any("输出负载" in why for _, _, why in p.skipped)


def test_key_word_matching():
    """KEY1 → 输入+上拉；BUZZER → 输出；BAT_SENSE 不能被 EN 误判成输出。"""
    p = plan_esp32([P("GPIO14", "KEY1"), P("GPIO25", "BUZZER"), P("GPIO35", "BAT_SENSE")])
    by = {x.gpio: x for x in p.pins}
    assert by[14].role == "IN" and by[14].pull == "UP"
    assert by[25].role == "OUT"
    assert by[35].role == "ADC"


def test_no_sense_misread_as_enable():
    """'EN' 是输出词，但 SENSE 里含 EN —— 子串匹配会把 ADC 判成输出。"""
    toks = esp_idf._tokens("BAT_SENSE")
    assert esp_idf._hit(toks, esp_idf._OUT_WORDS) is False
    assert esp_idf._hit(toks, esp_idf._ADC_WORDS) is True


def test_write_produces_project_tree(tmp_path):
    prj = load_pins_json(str(SAMPLE))
    info = write(str(tmp_path), prj.pins)
    assert (tmp_path / "main" / "main.c").exists()
    assert (tmp_path / "main" / "CMakeLists.txt").exists()
    assert (tmp_path / "CMakeLists.txt").exists()
    assert (tmp_path / "sdkconfig.defaults").exists()

    c = (tmp_path / "main" / "main.c").read_text(encoding="utf-8")
    assert "void app_main(void)" in c
    assert "gpio_config(&io);" in c
    assert "GPIO_MODE_OUTPUT" in c
    assert "1ULL << 13" in c
    assert info["pins"] >= 1


def _gcc():
    """找一个能用的 gcc：本机没有就用 WSL 里的。"""
    import shutil, subprocess
    if shutil.which("gcc"):
        return ["gcc"]
    try:
        r = subprocess.run(["wsl", "-e", "bash", "-lc", "command -v gcc"],
                           capture_output=True, text=True, timeout=30)
        if r.returncode == 0 and r.stdout.strip():
            return ["wsl", "-e", "bash", "-lc"]
    except Exception:
        pass
    return None


def test_generated_c_compiles_against_stub_headers(tmp_path):
    """用桩头文件真编译一遍——证明吐出来的 C 不是"看着像"。

    桩头文件按 ESP-IDF 的真实签名写（gpio_config_t 的字段名与类型），
    所以这能抓住「字段名写错」「少传参数」「类型不匹配」这类问题；
    抓不住的是 IDF 版本差异与真实链接，那要装 IDF 才能验。
    """
    import subprocess
    gcc = _gcc()
    if not gcc:
        pytest.skip("没有可用的 gcc")

    prj = load_pins_json(str(SAMPLE))
    write(str(tmp_path), prj.pins)
    stubs = ROOT / "tests" / "stubs"

    if gcc[0] == "gcc":
        cmd = ["gcc", "-fsyntax-only", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
               "-I", str(stubs), str(tmp_path / "main" / "main.c")]
    else:
        inner = ("gcc -fsyntax-only -std=gnu11 -Wall -Wextra -Werror "
                 f"-I'{stubs.as_posix().replace('C:', '/mnt/c')}' "
                 f"'{tmp_path.as_posix().replace('C:', '/mnt/c')}/main/main.c'")
        cmd = gcc + [inner]

    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, ("生成的 C 编译失败：" + chr(10) + r.stdout + r.stderr)
def test_generated_c_mentions_skipped_reasons(tmp_path):
    """被跳过的脚必须在生成代码里写明原因，否则三个月后没人知道为什么。"""
    prj = load_pins_json(str(SAMPLE))
    write(str(tmp_path), prj.pins)
    c = (tmp_path / "main" / "main.c").read_text(encoding="utf-8")
    assert "被跳过" in c
    assert "SPI flash" in c or "flash" in c.lower()
