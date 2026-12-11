"""F4 时钟树（PLLM/PLLN/PLLP/PLLQ）—— 和 F1 的 PLLMUL 完全不是一套。

为什么必须分开写
----------------
F1：`SYSCLK = HSE × PLLMUL / AHB`，一个倍频数就够。
F4：中间多了一级 VCO ——
    `VCO_in = HSE / PLLM`（必须落在 1–2 MHz）
    `VCO_out = VCO_in × PLLN`（必须落在 100–432 MHz）
    `SYSCLK = VCO_out / PLLP`（P ∈ 2/4/6/8，且 ≤ 84 MHz）
    `USB48  = VCO_out / PLLQ`

拿 F1 那套公式往 F4 上套，编译器一句话都不会说，跑起来就是**外设波特率、PWM 频率全偏**，
而且偏的倍数取决于 PLLP——这是最难查的一类错。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from .clock import plan

# ── STM32F401 数据手册限制 ───────────────────────────────────
F4_SYSCLK_MAX = 84          # MHz
F4_APB1_MAX = 42
F4_APB2_MAX = 84
F4_VCO_IN_MIN = 1.0         # MHz
F4_VCO_IN_MAX = 2.0
F4_VCO_OUT_MIN = 100.0      # MHz
F4_VCO_OUT_MAX = 432.0
F4_PLLP_ALLOWED = (2, 4, 6, 8)
F4_PLLN_MIN, F4_PLLN_MAX = 50, 432
F4_PLLM_MIN, F4_PLLM_MAX = 2, 63
F4_PLLQ_MIN, F4_PLLQ_MAX = 2, 15


@dataclass
class F4ClockPlan:
    target_mhz: int
    hse_mhz: float
    pll_m: int
    pll_n: int
    pll_p: int
    pll_q: int
    ahb_div: int
    apb1_div: int
    apb2_div: int
    latency: int
    usb48_mhz: float

    @property
    def sysclk_mhz(self) -> float:
        return self.hse_mhz / self.pll_m * self.pll_n / self.pll_p

    @property
    def pclk1_mhz(self) -> float:
        return self.sysclk_mhz / self.apb1_div

    @property
    def pclk2_mhz(self) -> float:
        return self.sysclk_mhz / self.apb2_div

    def check(self) -> List[str]:
        bad: List[str] = []
        vco_in = self.hse_mhz / self.pll_m
        vco_out = vco_in * self.pll_n
        if not (F4_VCO_IN_MIN - 1e-6 <= vco_in <= F4_VCO_IN_MAX + 1e-6):
            bad.append(f"VCO 输入 {vco_in:.2f} MHz 超出 {F4_VCO_IN_MIN}–{F4_VCO_IN_MAX}")
        if not (F4_VCO_OUT_MIN - 1e-6 <= vco_out <= F4_VCO_OUT_MAX + 1e-6):
            bad.append(f"VCO 输出 {vco_out:.0f} MHz 超出 {F4_VCO_OUT_MIN}–{F4_VCO_OUT_MAX}")
        if self.sysclk_mhz > F4_SYSCLK_MAX + 0.01:
            bad.append(f"SYSCLK {self.sysclk_mhz:.1f} MHz 超过 {F4_SYSCLK_MAX}")
        if self.pclk1_mhz > F4_APB1_MAX + 0.01:
            bad.append(f"APB1 {self.pclk1_mhz:.1f} MHz 超过 {F4_APB1_MAX}")
        if self.pclk2_mhz > F4_APB2_MAX + 0.01:
            bad.append(f"APB2 {self.pclk2_mhz:.1f} MHz 超过 {F4_APB2_MAX}")
        if self.pll_p not in F4_PLLP_ALLOWED:
            bad.append(f"PLLP={self.pll_p} 不在 {F4_PLLP_ALLOWED}")
        return bad

    def summary(self) -> str:
        return (f"HSE {self.hse_mhz:g} MHz ÷M{self.pll_m} ×N{self.pll_n} ÷P{self.pll_p} "
                f"→ SYSCLK {self.sysclk_mhz:.0f} MHz，APB1 {self.pclk1_mhz:.0f} MHz，"
                f"USB {self.usb48_mhz:.0f} MHz")


def _f4_latency(mhz: float) -> int:
    """F4 @2.7–3.6V：≤30→0，≤60→1，≤90→2。"""
    if mhz <= 30:
        return 0
    if mhz <= 60:
        return 1
    return 2


def _f4_div(limit: int, mhz: float) -> int:
    for d in (1, 2, 4, 8, 16):
        if mhz / d <= limit:
            return d
    return 16


def plan_f4(target_mhz: int, hse_mhz: float = 8.0) -> F4ClockPlan:
    """给目标主频与晶振频率，搜出合规的 PLLM/N/P/Q。做不到就抛错，不静默降级。

    搜索策略：先定 PLLP（让 VCO 落在合法区间），再调 PLLM 把 VCO 输入压到 1–2 MHz，
    最后用 PLLN 反推——比"先猜 PLLN"稳，因为 VCO 输入范围最窄。
    """
    best: Optional[F4ClockPlan] = None
    best_score: Tuple[int, int, float] = (9, 9, 1e9)
    for p in F4_PLLP_ALLOWED:
        vco_out_want = target_mhz * p
        if not (F4_VCO_OUT_MIN <= vco_out_want <= F4_VCO_OUT_MAX):
            continue
        for m in range(F4_PLLM_MIN, F4_PLLM_MAX + 1):
            vco_in = hse_mhz / m
            if not (F4_VCO_IN_MIN - 1e-9 <= vco_in <= F4_VCO_IN_MAX + 1e-9):
                continue
            n = round(vco_out_want / vco_in)
            if not (F4_PLLN_MIN <= n <= F4_PLLN_MAX):
                continue
            vco_out = vco_in * n
            if not (F4_VCO_OUT_MIN - 1e-6 <= vco_out <= F4_VCO_OUT_MAX + 1e-6):
                continue
            sysclk = vco_out / p
            if abs(sysclk - target_mhz) > 0.05:
                continue
            # USB 48 MHz：VCO_out/Q 尽量落在 48
            q = round(vco_out / 48.0)
            if not (F4_PLLQ_MIN <= q <= F4_PLLQ_MAX):
                q = 7
            cand = F4ClockPlan(
                target_mhz=target_mhz, hse_mhz=hse_mhz,
                pll_m=m, pll_n=n, pll_p=p, pll_q=q,
                ahb_div=1, apb1_div=1, apb2_div=1, latency=0,
                usb48_mhz=vco_out / q)
            cand.apb1_div = _f4_div(F4_APB1_MAX, cand.sysclk_mhz)
            cand.apb2_div = _f4_div(F4_APB2_MAX, cand.sysclk_mhz)
            cand.latency = _f4_latency(cand.sysclk_mhz)
            if cand.check():
                continue
            # 评分优先级：① USB 正好 48 MHz ② VCO 输入取 1/2 MHz（手册推荐点）③ VCO 输出贴近目标
            # 先前的写法把 ① 漏了，84 MHz 会选出 USB=42 的方案——USB 直接不可用。
            usb = vco_out / q
            score = (0 if abs(usb - 48.0) < 0.1 else 1,
                     0 if abs(vco_in - 1.0) < 1e-9 or abs(vco_in - 2.0) < 1e-9 else 1,
                     abs(vco_out - vco_out_want))
            if score < best_score:
                best, best_score = cand, score
    if best is None:
        raise ValueError(
            f"F4 无法用 HSE {hse_mhz:g} MHz 得到 {target_mhz} MHz（VCO 需落在 "
            f"{F4_VCO_OUT_MIN:.0f}–{F4_VCO_OUT_MAX:.0f} MHz，PLLP ∈ {F4_PLLP_ALLOWED}）")
    return best


def plan_for(model: str, target_mhz: int, hse_mhz: float = 8.0):
    """按型号分发：F1 走 PLLMUL，F4 走 PLLM/N/P/Q，其余抛错。"""
    from .mcu.family import family_of
    fam = family_of(model)
    if fam == "F1":
        return plan(target_mhz)
    if fam == "F4":
        return plan_f4(target_mhz, hse_mhz)
    raise ValueError(f"{model} 所属系列 {fam} 的时钟树还没实现")
