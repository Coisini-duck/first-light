"""系列抽象：同一套生成器，不同 STM32 家族的差异集中在这里。

为什么要单独一层
----------------
F1 / F4 / G0 之间的差异不是"改几个数字"：
  · 时钟树公式完全不同（F1 用 PLLMUL 倍频；F4 用 PLLM/N/P/Q；G0 是 PLLN/P/Q + R）
  · CPU 核不同（M3 / M4F / M0+），编译选项 -mcpu 不同
  · 启动文件与 system_*.c 文件名不同
  · 容量与 Flash 扇区划分不同

如果这些散落在 project.py / clock.py / Makefile 里，加第三个家族时必然漏一处，
而且漏了不会报错——**只会生成一个"编得过、跑不对"的固件**，这正是本项目最忌讳的失败模式。

所以规则是：**任何和家族有关的常量，只许出现在这个文件里。**
"""
from __future__ import annotations

from typing import Dict, Optional

# ── 型号前缀 → 家族 ───────────────────────────────────────────
# 只按前缀匹配，因为具体型号后缀（C8T6 / CCU6 / F6P6）不影响家族归属。
_FAMILY_BY_PREFIX = {
    "stm32f1": "F1",
    "stm32f4": "F4",
    "stm32g0": "G0",
}

# ── 家族的编译与文件约定 ──────────────────────────────────────
# startup / system 文件名按家族各自一套，从对应 SDK 的 Drivers 下取
FAMILY_SPEC: Dict[str, Dict[str, object]] = {
    "F1": {
        "cpu": "-mcpu=cortex-m3 -mthumb",
        "cmsis": "STM32F1xx",
        "hal_conf_prefix": "stm32f1xx",
        "startup": "Core/Startup/startup_{stem}.s",
        "system": "Drivers/CMSIS/Device/ST/STM32F1xx/Source/Templates/system_stm32f1xx.c",
        "dev_define": "STM32F103xB",
    },
    "F4": {
        "cpu": "-mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard",
        "cmsis": "STM32F4xx",
        "hal_conf_prefix": "stm32f4xx",
        "startup": "Drivers/CMSIS/Device/ST/STM32F4xx/Source/Templates/gcc/startup_{stem}.s",
        "system": "Drivers/CMSIS/Device/ST/STM32F4xx/Source/Templates/system_stm32f4xx.c",
        "dev_define": None,          # 由型号决定，见 device_define()
    },
    "G0": {
        "cpu": "-mcpu=cortex-m0plus -mthumb",
        "cmsis": "STM32G0xx",
        "hal_conf_prefix": "stm32g0xx",
        "startup": "Drivers/CMSIS/Device/ST/STM32G0xx/Source/Templates/gcc/startup_{stem}.s",
        "system": "Drivers/CMSIS/Device/ST/STM32G0xx/Source/Templates/system_stm32g0xx.c",
        "dev_define": None,
    },
}


def family_of(model: str) -> Optional[str]:
    """STM32F103C8 → F1；STM32F401CC → F4；STM32G030F6 → G0。认不出返回 None。"""
    if not model:
        return None
    k = model.strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    for prefix, fam in _FAMILY_BY_PREFIX.items():
        if k.startswith(prefix):
            return fam
    return None


def spec_of(model: str) -> Dict[str, object]:
    fam = family_of(model)
    if not fam:
        raise ValueError(f"认不出系列：{model!r}（已知前缀：stm32f1 / stm32f4 / stm32g0）")
    return dict(FAMILY_SPEC[fam])


def cpu_flags(model: str) -> str:
    return str(spec_of(model)["cpu"])


def cmsis_dir(model: str) -> str:
    return str(spec_of(model)["cmsis"])


def startup_stem(model: str) -> str:
    """STM32F401CCU6 → startup_stm32f401xc；G030F6P6 → startup_stm32g030xx。

    规则：取型号前 11 字符（stm32f401cc）+ 小写；找不到就让调用方报错，
    **不要猜一个文件名**——猜错会变成"文件不存在"而不是"型号不支持"。
    """
    k = (model or "").strip().lower()
    if len(k) < 11:
        return k
    return k[:11]


def device_define(model: str) -> Optional[str]:
    """HAL 的容量宏：F1 是 STM32F103xB，F4 是 STM32F401xC 这类。

    G0 用 STM32G030xx，规则不同，单独处理；认不出返回 None，让 Makefile 不加 -D。
    """
    fam = family_of(model)
    if fam == "F1":
        return "STM32F103xB"
    if fam == "F4":
        # 型号形如 stm32 f401 C C U 6：下标 9 是引脚数，下标 10 才是容量字母
        #   C=256K / E=512K / G=1M。数错一位就会把 512K 的片子按 256K 编。
        k = model.strip().lower().replace("-", "")
        size = k[10].upper() if len(k) > 10 and k[10] in "ceg" else "C"
        return f"STM32F401x{size}"
    if fam == "G0":
        # STM32G030xx / STM32G071xx：取到型号第 9 位再补 xx
        k = model.strip().lower().replace("-", "")
        core = k[:9]
        return "STM32" + core[5:].upper() + "xx" if len(core) >= 9 else None
    return None
