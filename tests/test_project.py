"""工程生成器测试：不发真实编译（CI 没有工具链），只钉住生成物的**内容契约**。

真正的编译验证由 `scripts/emit_project.py --build` 手工跑
（WSL + arm-none-eabi-gcc 13.2.1，实测 text 48804 / data 12 / bss 1796，零告警）。

这里要保证的是几件容易回归的事：
1. 外设占用的脚必须配成 AF/ANALOG —— 不配，代码能编过但外设不工作；
2. 这些脚**不能**再被 MX_GPIO_Init 重复配置，否则 AF 被覆盖；
3. SDK 缺文件要**报告**，不能静默少文件；
4. 生成的 Makefile 必须能指到 SDK_DIR。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from first_light.project import (                 # noqa: E402
    COPY_FILES, emit_periph_gpio, emit_project, makefile,
)

FIXTURE_PINS = Path(__file__).resolve().parents[1] / "samples" / "f103_diag" / "pins.json"


@pytest.fixture()
def fake_sdk(tmp_path):
    """造一个只有必需文件的假 SDK，避免测试依赖 E 盘上的真工程。"""
    sdk = tmp_path / "sdk"
    for rel, _ in COPY_FILES:
        f = sdk / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("/* stub */\n", encoding="utf-8")
    return sdk


def test_emit_project_writes_core_files(fake_sdk, tmp_path):
    out = tmp_path / "out"
    info = emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    assert (out / "Core" / "Src" / "main.c").exists()
    assert (out / "Core" / "Src" / "stm32f1xx_it.c").exists()
    assert (out / "Core" / "Inc" / "main.h").exists()
    assert (out / "Makefile").exists()
    assert info["missing"] == []


def test_periph_pins_get_af_and_are_not_repeated_in_gpio(fake_sdk, tmp_path):
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")

    # 复用配置存在，且模式正确
    assert "MX_Periph_GPIO_Init" in src
    assert "GPIO_MODE_AF_OD" in src        # I2C 必须是开漏
    assert "GPIO_MODE_AF_PP" in src        # USART TX / TIM CH

    # MX_GPIO_Init 里不能再出现 PA9（否则 AF 配置被覆盖）
    # 用 rsplit：文件顶部还有一行函数原型，split 会截到原型后面
    gpio_body = src.rsplit("static void MX_GPIO_Init(void)", 1)[1]
    assert "GPIO_PIN_9;" not in gpio_body
    # 而 PC13（LED，非外设脚）应该在
    assert "PC13" in src


def test_missing_sdk_files_are_reported(tmp_path):
    sdk = tmp_path / "empty_sdk"
    sdk.mkdir()
    info = emit_project(str(FIXTURE_PINS), str(sdk), str(tmp_path / "out"))
    assert info["missing"], "SDK 不全时必须报告，不能静默"
    assert len(info["missing"]) == len(COPY_FILES)


def test_peripheral_summary_and_claimed(fake_sdk, tmp_path):
    info = emit_project(str(FIXTURE_PINS), str(fake_sdk), str(tmp_path / "out"))
    assert "USART1" in info["peripherals"]
    assert set(info["claimed"]) >= {"PA9", "PA10", "PB6", "PB7"}


def test_makefile_points_at_sdk():
    mk = makefile("/mnt/e/sdk")
    assert "SDK_DIR ?= /mnt/e/sdk" in mk
    assert "stm32f1xx_hal_rcc.c" in mk or "stm32f1xx_hal_" in mk
    assert "objcopy" in mk and "$(TARGET).hex" in mk


def test_emit_periph_gpio_handles_empty_plan():
    class FakePlan:
        usarts = {}
        i2cs = {}
        timers = {}
        adc = None
    code = emit_periph_gpio(FakePlan())
    assert "MX_Periph_GPIO_Init" in code
    assert "GPIO_MODE_AF" not in code


def test_it_c_does_not_reference_project_globals(fake_sdk, tmp_path):
    """SDK 的 stm32f1xx_it.c 引用 hadc1/huart1，复制过来会链接失败。"""
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    it = (out / "Core" / "Src" / "stm32f1xx_it.c").read_text(encoding="utf-8")
    assert "hadc1" not in it and "huart1" not in it
    assert "SysTick_Handler" in it and "HAL_IncTick" in it


def test_peripheral_clocks_are_enabled(fake_sdk, tmp_path):
    """真机踩过的坑：外设时钟没开 → HAL_xxx_Init 往没上电的寄存器写配置，
    不报错、不工作、串口一个字都不发（2026-12-09 实测，板子上只收到 1 个 0x00）。

    CubeMX 工程里这是 HAL_xxx_MspInit 干的活，我们不复制 msp 文件，就必须自己补。
    """
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
    assert "__HAL_RCC_USART1_CLK_ENABLE" in src
    assert "__HAL_RCC_I2C1_CLK_ENABLE" in src
    assert "__HAL_RCC_TIM2_CLK_ENABLE" in src
    assert "__HAL_RCC_AFIO_CLK_ENABLE" in src
    # 这个样本没有 ADC，不该凭空开 ADC 时钟
    assert "__HAL_RCC_ADC1_CLK_ENABLE" not in src


def test_banner_emitted_when_usart_present(fake_sdk, tmp_path):
    """有串口就要有自检横幅，否则端到端无法判定"真的在跑"。"""
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
    assert "[first-light] OK" in src
    assert "__io_putchar" in src
    # 句柄名必须是 huart1，不是 husart1
    assert "husart1" not in src


def test_selftest_template_renders():
    """自测 C 代码靠模板文件渲染，不能留占位符，也不能漏掉关键语句。"""
    from first_light import codegen
    from first_light.parser import load_pins_json
    from first_light.pinmap import mcu_pins
    from first_light.project import emit_selftest

    prj = load_pins_json(str(FIXTURE_PINS))
    plan = codegen.detect(mcu_pins(prj), roles={"PA1": "ADC1_IN1"})
    code = emit_selftest(plan, exp_hz=3000, exp_duty=25)
    assert "{{" not in code, "模板占位符没替换干净"
    assert "selftest_run" in code and "HAL_ADC_Start(&hadc1)" in code
    assert "design=3000Hz/25%" in code
    assert "last_e - first_e" in code      # 用首尾边沿算频率，不是数个数


def test_selftest_skipped_without_adc():
    from first_light.project import emit_selftest

    class NoAdc:
        adc = None
    assert "跳过自测" in emit_selftest(NoAdc())


def test_pwm_is_actually_started(fake_sdk, tmp_path):
    """生成的外设代码里 PWM 启动是注释掉的（给"复制片段"用），
    完整工程必须在 main 里真的启动，否则输出一直是低电平。
    2026-12-09 实测：没启动时 ADC 只看到 amp=14 的噪声。"""
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
    # 注释里也会出现这行（那是给"复制片段"场景的提示），
    # 所以要找**未被注释的执行语句**
    live = [l for l in src.splitlines()
            if "HAL_TIM_PWM_Start" in l and not l.strip().startswith("/*")]
    assert live, "找不到真正执行的 HAL_TIM_PWM_Start"
    assert any("TIM_CHANNEL_1" in l for l in live)


def test_uart_echo_loop_present(fake_sdk, tmp_path):
    """回环仍在，但现在从环形缓冲取字节（不是阻塞读），且受回显开关控制。"""
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
    assert "while (probe_rx_pop(&rx))" in src
    assert "HAL_UART_Transmit(&huart1, &rx, 1, 100)" in src
    assert "if (g_echo_on)" in src


def test_irq_rx_ring_buffer_generated(fake_sdk, tmp_path):
    """接收走中断 + 环形缓冲，而不是主循环里阻塞轮询。

    2026-12-09 实测：轮询在连续灌数据时会丢字节；改中断入队后
    4096 字节零丢失、字节和与主机完全一致。
    """
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
    assert "HAL_UART_Receive_IT" in src
    assert "HAL_UART_RxCpltCallback" in src
    assert "probe_rx_push" in src and "probe_rx_pop" in src
    assert "USART1_IRQHandler" in src
    assert "HAL_NVIC_EnableIRQ(USART1_IRQn)" in src
    # 主循环里不该再有阻塞式单字节接收
    assert "HAL_UART_Receive(&huart1, &rx, 1, 10)" not in src


def test_probe_commands_present(fake_sdk, tmp_path):
    """D 波形 / S 扫描 / C 统计 / R 复位 / E·F 回显开关 都要在。"""
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
    for token in ("WAVE:", "RXSTAT:", "RST:OK", "ECHO:1", "ECHO:0", "I2C:END"):
        assert token in src, f"缺命令 {token}"


def test_dump_wave_does_not_use_undeclared_buffer_without_selftest(fake_sdk, tmp_path):
    """selftest=False 时没有 g_st_buf（它只在 selftest.c.in 里定义）——
    波形导出必须退成桩，否则 main.c 引用未定义变量编译不过。
    2026-12-25 盲测一块别人的真板（35 器件 / 163 脚，ADC + USART）抓到的 bug。"""
    out = tmp_path / "out"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out))       # 默认 selftest=False
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
    assert "g_st_buf" not in src
    assert "WAVE:none" in src


def test_dump_wave_uses_buffer_when_selftest_on(fake_sdk, tmp_path):
    out = tmp_path / "out_st"
    emit_project(str(FIXTURE_PINS), str(fake_sdk), str(out), selftest=True,
                 roles={"PA1": "ADC1_IN1"})
    src = (out / "Core" / "Src" / "main.c").read_text(encoding="utf-8")
    assert "g_st_buf" in src


def test_package_problems_block_generation(fake_sdk, tmp_path):
    """封装对不上时不能默默生成（2026-12-26 第三块真板 STM32F407ZGT6 抓到的口子）：
    网表没有 PARTTYPE → 兜底按 F103C8 → 109 个端口脚里 77 个 LQFP48 没有，照样生成了。"""
    import json
    pins = [{"sheet": "P1", "ref": "U3", "pin": str(i), "name": n, "x": 0, "y": 0,
             "dir": "", "net": n}
            for i, n in enumerate(["PD7", "PD6", "PD5", "PC12", "PA9", "PA10"], start=1)]
    p = tmp_path / "pins.json"
    p.write_text(json.dumps(pins, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(SystemExit) as ei:
        emit_project(str(p), str(fake_sdk), str(tmp_path / "out"))
    assert "封装配不上" in str(ei.value)


def test_multi_board_requires_ref_and_ref_selects(fake_sdk, tmp_path):
    """多板工程（两个像 MCU 的位号）：不给 --ref 就拒绝；给 --ref U2 只生成 U2。

    以前只在 checks 里报 MULTI_BOARD，生成器会按「票数最多」自己挑一颗（猜）。
    现在：≥2 个像 MCU 的位号 → 必须 --ref 指定（mcu_pins 本来就支持 designator）。
    """
    import json
    pins = []
    for ref, names in (("U1", ["PA0", "PA1", "PA9", "PA10"]), ("U2", ["PB6", "PB7", "PB8", "PB9"])):
        for i, n in enumerate(names, 1):
            pins.append({"sheet": "P1", "ref": ref, "pin": str(i), "name": n,
                         "x": 0, "y": 0, "dir": "", "net": n})
    p = tmp_path / "pins.json"
    p.write_text(json.dumps(pins), encoding="utf-8")
    with pytest.raises(SystemExit) as ei:
        emit_project(str(p), str(fake_sdk), str(tmp_path / "out0"))
    assert "多板工程" in str(ei.value) and "--ref" in str(ei.value)
    info = emit_project(str(p), str(fake_sdk), str(tmp_path / "out1"), mcu_ref="U2")
    assert info["mcu_pins"] == 4
