"""改板回归（revdiff）的回归测试。

铁律：**改板后旧固件不会自己知道脚换了。**
钉住：同一份 → 无漂移；改 6 个网络 → 6 个 moved；只有新增 → PASS；
删网络 → DRIFT；`old_pins` 列出「旧固件还写着的脚」；CLI 退出码 / JSON / --roles 重生成。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.parser import load_pins_json            # noqa: E402
from first_light.parser.esch2 import Pin, Project        # noqa: E402
from first_light.revdiff import diff_pins, summarise     # noqa: E402

A = ROOT / "samples" / "f103_diag" / "pins.json"
B = ROOT / "samples" / "f103_diag_revb" / "pins.json"
ROLES_B = ROOT / "samples" / "f103_diag_revb" / "roles.json"
CLI = ROOT / "scripts" / "diff_revisions.py"


def _p(pairs):
    """[(name, number, net), ...] → Project（U1 上的这些脚）"""
    return Project(pins=[Pin("U1", num, name, net) for name, num, net in pairs])


def test_same_pins_no_drift():
    d = diff_pins(load_pins_json(str(A)), load_pins_json(str(A)))
    assert d.drift is False
    assert not d.moved and not d.added and not d.removed
    assert d.unchanged > 0
    assert "PASS" in d.verdict


def test_revb_six_moved():
    d = diff_pins(load_pins_json(str(A)), load_pins_json(str(B)))
    assert d.drift is True
    assert len(d.moved) == 6
    assert {c.net for c in d.moved} == {
        "LED_PC13", "PWM_OUT", "UART1_TX", "UART1_RX", "I2C1_SCL", "I2C1_SDA"}
    led = [c for c in d.moved if c.net == "LED_PC13"][0]
    assert str(led.old[0]) == "PC13(pin 2)"
    assert str(led.new[0]) == "PB13(pin 26)"


def test_old_pins_lists_old_names():
    d = diff_pins(load_pins_json(str(A)), load_pins_json(str(B)))
    old = d.old_pins()
    for name in ("PC13", "PA0", "PA9", "PA10", "PB6", "PB7"):
        assert name in old


def test_added_only_is_pass():
    a = _p([("PA0", "10", "PWM_OUT")])
    b = _p([("PA0", "10", "PWM_OUT"), ("PB5", "41", "BEEP")])
    d = diff_pins(a, b)
    assert len(d.added) == 1 and d.drift is False
    assert "新增" in d.verdict


def test_removed_net_is_drift():
    a = _p([("PA0", "10", "PWM_OUT"), ("PB5", "41", "BEEP")])
    b = _p([("PA0", "10", "PWM_OUT")])
    d = diff_pins(a, b)
    assert d.drift is True and len(d.removed) == 1
    assert d.removed[0].net == "BEEP"


def test_multi_pin_net_moved():
    # 一条网络上多个脚时只挪一个，也要报 moved
    a = _p([("PB6", "42", "I2C1_SCL"), ("PB7", "43", "I2C1_SDA")])
    b = _p([("PB10", "21", "I2C1_SCL"), ("PB7", "43", "I2C1_SDA")])
    d = diff_pins(a, b)
    assert [c.net for c in d.moved] == ["I2C1_SCL"]


def test_nc_pins_ignored():
    # 没有网络名的脚（N.C.）不比
    a = _p([("PA0", "10", "PWM_OUT"), ("PA1", "11", None)])
    b = _p([("PA0", "10", "PWM_OUT"), ("PA2", "12", None)])
    d = diff_pins(a, b)
    assert d.drift is False and not d.moved and not d.added and not d.removed


def test_as_dict_shape():
    d = diff_pins(load_pins_json(str(A)), load_pins_json(str(B)))
    j = d.as_dict()
    assert j["verdict"] == "DRIFT" and j["drift"] is True
    assert len(j["moved"]) == 6 and "old_pins" in j
    json.dumps(j)


def test_summarise_mentions_old_pins():
    d = diff_pins(load_pins_json(str(A)), load_pins_json(str(B)))
    s = summarise(d)
    assert "DRIFT" in s and "旧固件还写着这些脚" in s and "PC13" in s


def _cli(*args):
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    return subprocess.run([sys.executable, str(CLI)] + list(args),
                          capture_output=True, text=True, env=env, cwd=str(ROOT))


def test_cli_exit_codes_and_json():
    r1 = _cli("--a", str(A), "--b", str(B))
    assert r1.returncode == 1 and "DRIFT" in r1.stdout
    r2 = _cli("--a", str(A), "--b", str(A))
    assert r2.returncode == 0 and "PASS" in r2.stdout
    r3 = _cli("--a", str(A), "--b", str(B), "--json")
    assert r3.returncode == 1 and json.loads(r3.stdout)["drift"] is True


def test_cli_regen_roles(tmp_path):
    out = tmp_path / "revb_init.c"
    r = _cli("--a", str(A), "--b", str(B), "--roles", str(ROLES_B), "--out", str(out))
    assert r.returncode == 1
    t = out.read_text(encoding="utf-8")
    assert "MX_USART2_UART_Init" in t and "MX_I2C2_Init" in t
    assert "MX_TIM1_Init" in t and "PA8" in t
