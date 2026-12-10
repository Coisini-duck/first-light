"""D 向：网表 / 引脚表 → CubeMX `.ioc`（反向输出）。

正向（.ioc → 固件）让 CubeMX 用户能用这个工具；
反向（网表 → .ioc）让嘉立创画的板子能在 CubeMX 里接着配。
两头都通，这工具就从"某个生态的插件"变成"转换层"。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.export import stats, to_ioc, write_ioc     # noqa: E402
from first_light.parser import load_pins_json               # noqa: E402
from first_light.parser.ioc import parse                    # noqa: E402

PINS = ROOT / "samples" / "f103_diag" / "pins.json"


def test_emits_mcu_and_pin_lines():
    prj = load_pins_json(str(PINS))
    text = to_ioc(prj, "STM32F103C8", source="pins.json")
    assert "Mcu.Name=STM32F103C8" in text
    assert "Mcu.Pin0=" in text
    assert "PA9.Signal=USART1_TX" in text


def test_semantic_net_infers_timer():
    """PWM_OUT 这种语义网名要推到 TIM2_CH1，而不是当成普通输出。"""
    prj = load_pins_json(str(PINS))
    text = to_ioc(prj, "STM32F103C8")
    assert "PA0.Signal=TIM2_CH1" in text


def test_semantic_net_infers_adc():
    prj = load_pins_json(str(PINS))
    assert "PA1.Signal=ADC1_IN1" in to_ioc(prj, "STM32F103C8")


def test_led_net_becomes_gpio_output():
    prj = load_pins_json(str(PINS))
    assert "PC13.Signal=GPIO_Output" in to_ioc(prj, "STM32F103C8")


def test_unknown_net_never_guessed_as_peripheral():
    """认不出的一律 GPIO_Input——把 TX 猜成 RX 比留成 GPIO 难查得多。"""
    class FakePin:
        semantic_name = "PB0"
        net = "NET_42"
    class FakePrj:
        pins = [FakePin()]
    text = to_ioc(FakePrj(), "STM32F103C8")
    assert "PB0.Signal=GPIO_Input" in text


def test_round_trip_preserves_pins(tmp_path):
    prj = load_pins_json(str(PINS))
    out = tmp_path / "rt.ioc"
    write_ioc(prj, "STM32F103C8", str(out))

    info = parse(str(out))
    assert info.mcu == "STM32F103C8"
    # 只比端口引脚：VDD/VSS 是电源，CubeMX 的 .ioc 本来就不记它们
    original = {(p.semantic_name or "").upper() for p in prj.pins
                if (p.semantic_name or "").upper().startswith("P")}
    assert set(info.pins) == original
    assert info.pins["PA9"] == "USART1_TX"
    assert info.pins["PB6"] == "I2C1_SCL"


def test_stats_counts_peripheral_vs_gpio():
    prj = load_pins_json(str(PINS))
    st = stats(prj, "STM32F103C8")
    assert st["peripheral"] == 6      # USART1 TX/RX, I2C1 SCL/SDA, TIM2 CH1, ADC1 IN1
    assert st["gpio"] == 1            # PC13 LED
