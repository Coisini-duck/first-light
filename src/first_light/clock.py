"""时钟树参数推导。

为什么要这块
------------
原来 `SystemClock_Config()` 是硬编码的：HSE 8 MHz ×PLL9 = 72 MHz，APB1 /2。
对 F103C8 这颗芯片恰好是上限，所以一直没暴露问题。但换个目标频率就得手改，
而且改错不会有任何提示——**时钟配错的典型表现是"外设都在动，就是不对"**：
串口波特率整体偏、PWM 频率差一个倍数、ADC 采样率不是设的那个值。

所以这里把「要多少 MHz」变成「PLLMUL / AHB / APB1 / APB2 / Flash 等待周期」，
并**按数据手册的上限检查**：SYSCLK ≤ 72 MHz、APB1 ≤ 36 MHz、APB2 ≤ 72 MHz。

生成出来的 `SystemClock_Config()` 还会在自测里回报实测主频
（`HAL_RCC_GetHCLKFreq()`），让"配对了"这件事可被硬件验证，而不是只看代码。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

# STM32F103 低/中密度器件的数据手册限制
HSE_HZ = 8_000_000          # 蓝板/最小系统的晶振
HSI_HZ = 8_000_000
SYSCLK_MAX = 72             # MHz
APB1_MAX = 36               # MHz
APB2_MAX = 72               # MHz
PLL_MUL_MAX = 16
PLL_MUL_MIN = 2


@dataclass
class ClockPlan:
    """一份可直接写成 RCC 初始化的时钟方案。"""
    target_mhz: int
    source: str            # "HSE" / "HSI/2"
    pll_mul: int
    ahb_div: int
    apb1_div: int
    apb2_div: int
    latency: int           # FLASH_LATENCY_n

    @property
    def sysclk_mhz(self) -> float:
        base = HSE_HZ if self.source == "HSE" else HSI_HZ // 2
        return base * self.pll_mul / self.ahb_div / 1_000_000

    @property
    def pclk1_mhz(self) -> float:
        return self.sysclk_mhz / self.apb1_div

    @property
    def pclk2_mhz(self) -> float:
        return self.sysclk_mhz / self.apb2_div

    def check(self) -> list:
        """返回问题列表（空 = 合规）。"""
        bad = []
        if self.sysclk_mhz > SYSCLK_MAX + 0.01:
            bad.append(f"SYSCLK {self.sysclk_mhz:.1f} MHz 超过 {SYSCLK_MAX} MHz")
        if self.pclk1_mhz > APB1_MAX + 0.01:
            bad.append(f"APB1 {self.pclk1_mhz:.1f} MHz 超过 {APB1_MAX} MHz")
        if self.pclk2_mhz > APB2_MAX + 0.01:
            bad.append(f"APB2 {self.pclk2_mhz:.1f} MHz 超过 {APB2_MAX} MHz")
        if not (PLL_MUL_MIN <= self.pll_mul <= PLL_MUL_MAX):
            bad.append(f"PLLMUL {self.pll_mul} 超出 {PLL_MUL_MIN}–{PLL_MUL_MAX}")
        return bad

    def summary(self) -> str:
        return (f"{self.source}×{self.pll_mul} → SYSCLK {self.sysclk_mhz:.0f} MHz，"
                f"APB1 {self.pclk1_mhz:.1f} MHz，APB2 {self.pclk2_mhz:.0f} MHz")


def _latency(mhz: float) -> int:
    """Flash 等待周期：0-24 MHz→0，24-48→1，48-72→2。"""
    if mhz <= 24:
        return 0
    if mhz <= 48:
        return 1
    return 2


def _div_for(limit_mhz: int, sysclk_mhz: float) -> int:
    """在 ≤limit 的前提下取最小分频（即尽量高频）。"""
    for d in (1, 2, 4, 8, 16):
        if sysclk_mhz / d <= limit_mhz:
            return d
    return 16


def plan(target_mhz: int, source: str = "HSE") -> ClockPlan:
    """给目标主频，算出合规的时钟方案。做不到就抛 `ValueError`，不静默降级。"""
    if source not in ("HSE", "HSI/2"):
        raise ValueError(f"不支持的时钟源 {source!r}")
    base = HSE_HZ if source == "HSE" else HSI_HZ // 2
    mul = round(target_mhz * 1_000_000 / base)
    if not (PLL_MUL_MIN <= mul <= PLL_MUL_MAX):
        raise ValueError(f"{target_mhz} MHz（源 {base/1e6:.1f} MHz）算出的 PLLMUL={mul} 超出范围")

    p = ClockPlan(target_mhz=target_mhz, source=source, pll_mul=mul,
                  ahb_div=1, apb1_div=1, apb2_div=1, latency=0)
    p.apb1_div = _div_for(APB1_MAX, p.sysclk_mhz)
    p.apb2_div = _div_for(APB2_MAX, p.sysclk_mhz)
    p.latency = _latency(p.sysclk_mhz)

    problems = p.check()
    if problems:
        raise ValueError("；".join(problems))
    return p


def plan_from_mhz(mhz_value: int) -> ClockPlan:
    return plan(mhz_value)
