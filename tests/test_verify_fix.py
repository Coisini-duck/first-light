"""verify_fix（修复前后语义 Diff）的回归测试。

铁律：**告警归零 ≠ 修好了**。
这组用例钉住四种结论：真修（PASS）/ 没修完（REMAINING）/ 越修越多（NEW）/ 假修（SUSPECT）。
最后一条走真实 CLI，确认退出码能让 CI 用。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from first_light.verify_fix import summarise_fix, verify_fix   # noqa: E402

# 修之前：中断里访问没加 volatile 的全局 → ISR_VAR_NOT_VOLATILE
BEFORE_BAD = """
#include "stm32f1xx_hal.h"
volatile uint32_t g_tick = 0;
uint8_t g_flag = 0;

void EXTI15_10_IRQHandler(void)
{
    g_flag = 1;
}
"""

# 真修：给 g_flag 加上 volatile
AFTER_GOOD = """
#include "stm32f1xx_hal.h"
volatile uint32_t g_tick = 0;
volatile uint8_t g_flag = 0;

void EXTI15_10_IRQHandler(void)
{
    g_flag = 1;
}
"""

# 越修越多：修好了 volatile，但新加了一个没有重定向的 printf
AFTER_NEW_ISSUE = AFTER_GOOD + """
#include <stdio.h>
void report(void)
{
    printf("hi");
}
"""


def _w(d: Path, name: str, text: str) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(text, encoding="utf-8")
    return p


def test_real_fix_is_pass(tmp_path):
    _w(tmp_path / "b", "main.c", BEFORE_BAD)
    _w(tmp_path / "a", "main.c", AFTER_GOOD)
    r = verify_fix(tmp_path / "b", tmp_path / "a")
    assert r["verdict"] == "PASS"
    assert r["counts"]["resolved"] == 1
    assert r["counts"]["new"] == 0
    assert r["suspects"] == []


def test_new_problem_after_fix_is_new(tmp_path):
    _w(tmp_path / "b", "main.c", BEFORE_BAD)
    _w(tmp_path / "a", "main.c", AFTER_NEW_ISSUE)
    r = verify_fix(tmp_path / "b", tmp_path / "a")
    assert r["verdict"] == "NEW"
    assert r["counts"]["new"] >= 1
    assert any("PRINTF_NO_REDIRECT" in row for row in r["new"])


def test_partial_fix_is_remaining(tmp_path):
    # 两份文件都有问题，只修好第一份
    _w(tmp_path / "b", "main.c", BEFORE_BAD)
    _w(tmp_path / "b", "other.c", BEFORE_BAD)
    _w(tmp_path / "a", "main.c", AFTER_GOOD)
    _w(tmp_path / "a", "other.c", BEFORE_BAD)
    r = verify_fix(tmp_path / "b", tmp_path / "a")
    assert r["verdict"] == "REMAINING"
    assert r["counts"]["remaining"] >= 1


def test_deleting_the_isr_is_suspect_not_pass(tmp_path):
    # 「假修复」：把中断函数整个删了，告警当然没了
    _w(tmp_path / "b", "main.c", BEFORE_BAD)
    _w(tmp_path / "a", "main.c", "volatile uint32_t g_tick = 0;\nuint8_t g_flag = 0;\n")
    r = verify_fix(tmp_path / "b", tmp_path / "a")
    assert r["verdict"] == "SUSPECT"
    assert r["counts"]["resolved"] == 1
    assert any("deleted_functions" in s for s in r["suspects"])


def test_suppression_comment_is_suspect(tmp_path):
    _w(tmp_path / "b", "main.c", BEFORE_BAD)
    _w(tmp_path / "a", "main.c", AFTER_GOOD + "\n// csrc-ignore\n")
    r = verify_fix(tmp_path / "b", tmp_path / "a")
    assert r["verdict"] == "SUSPECT"
    assert any("suppression_added" in s for s in r["suspects"])


def test_shrinking_code_without_deleting_functions_is_suspect(tmp_path):
    pads = "".join(f"volatile uint32_t pad{i} = 0;\n" for i in range(30))
    _w(tmp_path / "b", "main.c", pads + BEFORE_BAD)
    _w(tmp_path / "a", "main.c", AFTER_GOOD)
    r = verify_fix(tmp_path / "b", tmp_path / "a")
    assert r["verdict"] == "SUSPECT"
    assert any("code_lines_dropped" in s for s in r["suspects"])


def test_cli_exit_code_and_json(tmp_path):
    b = _w(tmp_path / "b", "main.c", BEFORE_BAD)
    a = _w(tmp_path / "a", "main.c", AFTER_GOOD)
    ok = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "verify_fix.py"),
         "--before", str(b), "--after", str(a), "--json"],
        capture_output=True, text=True,
    )
    assert ok.returncode == 0, ok.stderr
    assert json.loads(ok.stdout)["verdict"] == "PASS"

    bad = _w(tmp_path / "bad", "main.c", BEFORE_BAD)
    fail = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "verify_fix.py"),
         "--before", str(b), "--after", str(bad)],
        capture_output=True, text=True,
    )
    assert fail.returncode == 1
    assert "verify_fix" in fail.stdout
