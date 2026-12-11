"""失败归因：固件跑不对时，判断「是谁的错」，而不是让模型去调数字。

为什么需要这一层
----------------
原来的 Agent 闭环是这样：实测不达标 → 把差异回给大模型 → 模型改 pwm_hz / pwm_duty → 再跑。

这是错的。本项目实测踩过的三个坑，**改数字一个都修不好**：

| 真实现象 | 真实原因 | 让模型调数字会怎样 |
|---|---|---|
| `amp=14`（几乎没有摆幅） | `HAL_TIM_PWM_Start` 被注释掉了 | 模型会把占空比从 50% 调到 60%、70%…越调越离谱 |
| 设计 2000 Hz，实测 1333 Hz | 定时器时钟写死 72 MHz，实际 48 MHz | 模型会把 pwm_hz 从 2000 改成 3000——把生成器的错算进参数里 |
| 设计 75%，实测 80% | 采样率与 PWM 频率成整数比，只扫到一段相位 | 模型把 duty 改成 70%，实测 75%——碰巧对了，但下个频率又错 |

**同一种"不达标"，原因分三类，处置完全不同**：

- `GEN`  生成器错了（时钟、PWM 启动、GPIO 复用、采样率）→ **不调数字，去修代码**；
- `PARAM` 生成器没问题，是需求本身要的值超范围 → 调数字；
- `HW`   板子/接线的问题（虚焊、串口）→ 不调任何东西，报给人。

所以本模块的产出不是"新参数"，而是**一句归因 + 证据 + 该动谁**。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

# 实测精度基线：频率 <0.1%，占空比 ≤2 个点。超出这档才叫"不对"。
TOL_FREQ = 0.02
TOL_DUTY = 3

# 摆幅阈值：ADC 12 位、PWM 满量程 0–4095。正常占空比下摆幅应 >1000。
AMP_DEAD = 100

# 常见 APB 分频导致的定时器时钟比（F103: SYSCLK 72→APB1 36→TIMxCLK 72；48→24→48）
_APB_RATIOS = (72 / 72, 48 / 72, 72 / 48, 36 / 72, 24 / 72, 24 / 48)


@dataclass
class Diagnosis:
    kind: str                 # GEN / PARAM / HW / OK
    cause: str                # 一句话根因
    evidence: List[str] = field(default_factory=list)
    fix: str = ""             # 该动什么
    fix_params: Dict[str, int] = field(default_factory=dict)
    confidence: str = "high"  # high / low

    def __str__(self) -> str:
        return f"[{self.kind}] {self.cause}"


def _ratio_near(a: float, b: float, tol: float = 0.03) -> bool:
    return b != 0 and abs(a - b) / abs(b) <= tol


def diagnose(res: dict, cfg: Optional[dict] = None,
             tim_clk_mhz: float = 72.0, fs_hz: float = 0.0) -> Diagnosis:
    """按实测结果归因。

    `res` 来自 `agent_loop.run_once()`：
      design_hz / design_duty / measured_hz / measured_duty / amp，或 {"error": ...}
    """
    cfg = cfg or {}

    # ── 0. 根本没读到自测行 ────────────────────────────────
    if "error" in res:
        err = str(res["error"])
        if "编译" in err:
            return Diagnosis("GEN", "生成的工程编不过", [err],
                             "看 make 输出：缺源文件 / HAL 文件名前缀 / 引用了不存在的句柄",
                             confidence="high")
        if "烧录" in err:
            return Diagnosis("HW", "烧不进去", [err],
                             "查 ST-Link 连接、SWD 接线、芯片是否被读保护", confidence="high")
        if "没读到自测行" in err:
            raw = str(res.get("raw", ""))
            return Diagnosis(
                "GEN" if "SELFTEST" in raw else "HW",
                "串口没有自测输出" if "SELFTEST" not in raw else "自测行字段对不上",
                [f"原始回读：{raw[:80]}"],
                "查串口号/波特率/杜邦线；若连横幅都没有，多半是固件没跑起来",
                confidence="low")
        return Diagnosis("HW", err, [err], "看不出来，报给人", confidence="low")

    dh = float(res.get("design_hz", 0) or 0)
    dd = float(res.get("design_duty", 0) or 0)
    mh = float(res.get("measured_hz", 0) or 0)
    md = float(res.get("measured_duty", 0) or 0)
    amp = float(res.get("amp", 0) or 0)

    # ── 1. 摆幅几乎为零：PWM 根本没输出 ─────────────────────
    if amp < AMP_DEAD:
        return Diagnosis(
            "GEN", "PWM 没有真正启动，ADC 采到的几乎是直流",
            [f"amp={amp:.0f}（正常应 >1000）",
             f"实测 {mh:.0f} Hz / {md:.0f}% 都不可信"],
            "查生成代码里有没有 HAL_TIM_PWM_Start(&htimX, TIM_CHANNEL_x)；"
            "再看该通道的 GPIO 有没有配成 AF_PP，以及定时器 MX_TIMx_Init 有没有被调用",
            confidence="high")

    # ── 2. 频率为 0 或远小于设计值 ──────────────────────────
    if mh <= 0:
        return Diagnosis(
            "GEN", "没测到边沿，采样窗口里没有完整周期",
            [f"design={dh:.0f} Hz, measured=0, fs={fs_hz:.0f} Hz"],
            "检查 ADC 触发定时器是否 Start（只 Init 不 Start 不会触发）；"
            "或采样率相对信号太低，一个窗口装不满一个周期",
            confidence="high")

    ferr = abs(mh - dh) / dh if dh else 1.0
    derr = abs(md - dd)

    # ── 2.5 恰为 1/2 或 2 倍：时钟和 PSC/ARR 都可能，不许武断 ─────
    # 0.5 这个比值同时能由「TIMxCLK 推错」和「PSC 写大一倍」造成，
    # 只报"时钟算错"会把人引向错误的位置 —— 两种都要查。
    if dh and ferr > TOL_FREQ:
        r0 = mh / dh
        if abs(r0 - 0.5) < 0.02 or abs(r0 - 2.0) < 0.04:
            return Diagnosis(
                "GEN", "频率恰为设计值的 1/2（或 2 倍）：定时器时钟或 PSC/ARR 算错",
                [f"measured/design = {r0:.4f}",
                 f"设计 {dh:.0f} Hz → 实测 {mh:.0f} Hz"],
                "两处都要查：①TIMxCLK 是否按 APB 分频真实推出（APB1 分频≠1 时 ×2）"
                " ②PSC/ARR 是否算错或溢出 16 位",
                confidence="high")

    # ── 3. 频率成固定比例偏移：定时器时钟算错 ───────────────
    if dh and ferr > TOL_FREQ:
        r = mh / dh
        for cand in _APB_RATIOS:
            if _ratio_near(r, cand):
                return Diagnosis(
                    "GEN", "定时器时钟算错（PWM 频率按错误的 TIMxCLK 计算）",
                    [f"measured/design = {r:.4f}，与 TIMxCLK 比 {cand:.4f} 吻合",
                     f"设计 {dh:.0f} Hz → 实测 {mh:.0f} Hz"],
                    "生成器要把定时器时钟从 APB 分频真实推出（APB1 分频≠1 时 TIMxCLK=PCLK1×2），"
                    "不能写死 72 MHz",
                    confidence="high")

    # ── 4. 频率恰为整数分之一：分频/PSC 溢出 ────────────────
    if dh and ferr > TOL_FREQ and abs(mh - dh / 2) / dh < 0.05:
        return Diagnosis(
            "GEN", "实测约为设计值的 1/2，PSC 或 ARR 溢出 16 位",
            [f"设计 {dh:.0f} Hz → 实测 {mh:.0f} Hz"],
            "检查 PSC/ARR 是否超过 65535，超了就加大 PSC 或降低目标频率",
            confidence="low")

    # ── 5. 占空比恒定偏移：采样相位没扫开 ───────────────────
    if derr > TOL_DUTY and ferr <= TOL_FREQ:
        is_int = bool(fs_hz and dh and abs(fs_hz / dh - round(fs_hz / dh)) < 0.01)
        if is_int:
            return Diagnosis(
                "GEN", "占空比偏差来自采样率与 PWM 频率成整数比（相位没扫开）",
                [f"design {dd:.0f}% → measured {md:.0f}%（偏 {md - dd:+.0f} 点）",
                 f"fs/design = {fs_hz / dh:.3f}，是整数比"],
                "采样率改为 fs = k·f + f/3 再微调至与 f 互质，让 512 点扫遍整个周期",
                confidence="high")
        return Diagnosis(
            "GEN", "占空比偏差超出量化误差，但不是整数比相位问题",
            [f"design {dd:.0f}% → measured {md:.0f}%",
             f"fs={fs_hz:.0f} Hz, f={dh:.0f} Hz, fs/f={fs_hz / dh:.3f}"],
            "查比较寄存器写的是 CCR 还是 ARR-CCR（极性反了会得到 100%-duty）",
            confidence="low")

    # ── 6. 都在容差内 ──────────────────────────────────────
    if ferr <= TOL_FREQ and derr <= TOL_DUTY:
        return Diagnosis(
            "OK", "达标",
            [f"频率误差 {ferr * 100:.2f}%（容差 {TOL_FREQ * 100:.0f}%）",
             f"占空比误差 {derr:.0f} 个点（容差 {TOL_DUTY}）"],
            "不用动")

    # ── 7. 频率和占空比都偏，但没有可识别的比例 ────────────
    return Diagnosis(
        "PARAM", "偏差无固定比例，属于常规参数/量化误差",
        [f"频率误差 {ferr * 100:.2f}%", f"占空比误差 {derr:.0f} 个点"],
        "可以让模型在容差内微调参数；但先确认误差不是上面几类根因",
        {"pwm_hz": int(dh), "pwm_duty": int(dd)},
        confidence="low")
