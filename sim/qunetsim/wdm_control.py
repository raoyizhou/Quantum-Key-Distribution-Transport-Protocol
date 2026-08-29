"""
WDM Controller Module
======================

§4.2 三模式 WDM 控制（Power / Normal / Throttling）。
根据热池总水位动态调整波长信道数量，实现密钥生成速率匹配。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


class WDMController:
    """
    WDM 三模式控制器（§4.2）。

    模式切换规则：
        - ratio < 0.3 → Throttling（减配 ΔN 通道，释放波长资源）
        - ratio ≥ 0.8 → Power（增开 ΔN 备份通道，加速密钥生成）
        - 0.3 ≤ ratio < 0.8 → Normal（维持标准 N_qkd 通道）

    其中 ratio = F_total / B_hot_total（热池总水位 / 总缓冲下界）。
    """

    def __init__(
        self,
        N_qkd: int = 8,
        N_reduce: int = 3,
        lambda_add: Optional[list[int]] = None,
        theta_high_ratio: float = 0.8,
        theta_low_ratio: float = 0.3,
    ):
        """
        Args:
            N_qkd: 标准量子信道波长数
            N_reduce: Throttling 模式减配的波长数
            lambda_add: Power 模式增开的波长列表（按顺序激活）
                        默认 [2, 4, 6]，即最多增开 3 个备份通道
            theta_high_ratio: 高水位阈值比例（默认 0.8）
            theta_low_ratio: 低水位阈值比例（默认 0.3）
        """
        self.N_qkd = N_qkd
        self.N_reduce = N_reduce
        self.lambda_add = lambda_add if lambda_add is not None else [2, 4, 6]
        if not self.lambda_add:
            raise ValueError("lambda_add must not be empty")

        # 水位阈值比例
        self.theta_high_ratio = theta_high_ratio
        self.theta_low_ratio = theta_low_ratio

        self.current_mode: str = "normal"
        self.mode_log: list[tuple[float, str, str, float]] = []  # [(t, old, new, F_total)]

        logger.debug(
            "WDMController: N_qkd=%d, N_reduce=%d, lambda_add=%s",
            N_qkd, N_reduce, self.lambda_add,
        )

    def evaluate_mode(self, F_total: float, B_hot_total: float) -> str:
        """
        根据热池总水位判定应进入的模式。

        Args:
            F_total: 当前跳所有路径热池水位之和
            B_hot_total: 当前跳所有路径热缓冲下界之和

        Returns:
            "throttling" | "normal" | "power"
        """
        if B_hot_total <= 0:
            return "normal"

        ratio = F_total / B_hot_total

        if ratio < self.theta_low_ratio:
            return "throttling"
        elif ratio >= self.theta_high_ratio:
            return "power"
        else:
            return "normal"

    def apply_mode(
        self,
        mode: str,
        t: float,
        F_total: float,
    ) -> float:
        """
        应用模式切换，返回密钥生成速率倍率。

        rate_multiplier:
            - power:       (N_qkd + lambda_add[0]) / N_qkd = (8+2)/8 = 1.25
            - normal:      1.0
            - throttling:  (N_qkd - N_reduce) / N_qkd = (8-3)/8 = 0.625

        Args:
            mode: 目标模式 ("power" | "normal" | "throttling")
            t: 当前时间
            F_total: 当前热池总水位（用于日志）

        Returns:
            速率倍率 rate_multiplier
        """
        old_mode = self.current_mode

        if mode == "power":
            rate_multiplier = (self.N_qkd + self.lambda_add[0]) / self.N_qkd
        elif mode == "throttling":
            rate_multiplier = (self.N_qkd - self.N_reduce) / self.N_qkd
        elif mode == "normal":
            rate_multiplier = 1.0
        else:
            raise ValueError(f"Unknown mode '{mode}', expected power/normal/throttling")

        self.current_mode = mode
        self.mode_log.append((t, old_mode, mode, F_total))

        if old_mode != mode:
            logger.info(
                "WDM mode switch at t=%.1f: %s → %s (F_total=%.0f, rate_mult=%.3f)",
                t, old_mode, mode, F_total, rate_multiplier,
            )

        return rate_multiplier

    def get_active_channels(self) -> int:
        """
        返回当前模式的活跃波长信道数。

        Returns:
            power → N_qkd + lambda_add[0]
            normal → N_qkd
            throttling → N_qkd - N_reduce
        """
        if self.current_mode == "power":
            return self.N_qkd + self.lambda_add[0]
        elif self.current_mode == "throttling":
            return self.N_qkd - self.N_reduce
        else:
            return self.N_qkd

    def get_mode_timeline(self) -> list[tuple[float, str, str, float]]:
        """
        返回模式切换历史。

        Returns:
            list of (t, old_mode, new_mode, F_total)
        """
        return list(self.mode_log)

    def get_current_mode(self) -> str:
        """返回当前模式。"""
        return self.current_mode

    def __repr__(self) -> str:
        return (
            f"WDMController(N_qkd={self.N_qkd}, N_reduce={self.N_reduce}, "
            f"mode={self.current_mode}, "
            f"active_channels={self.get_active_channels()})"
        )


# ── 模块自测 ───────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("WDMController Test")
    print("=" * 60)

    ctrl = WDMController(N_qkd=8, N_reduce=3)
    print(f"Initial: {ctrl}")
    assert ctrl.current_mode == "normal"
    assert ctrl.get_active_channels() == 8

    # 正常水位
    rate = ctrl.apply_mode("normal", t=0, F_total=1_000_000)
    print(f"Normal (F=1M): rate={rate}, channels={ctrl.get_active_channels()}")
    assert rate == 1.0
    assert ctrl.get_active_channels() == 8

    # 高水位 → Power
    rate = ctrl.apply_mode("power", t=1, F_total=900_000)
    print(f"Power (F=900K): rate={rate}, channels={ctrl.get_active_channels()}")
    assert rate == 1.25
    assert ctrl.get_active_channels() == 10

    # 低水位 → Throttling
    rate = ctrl.apply_mode("throttling", t=2, F_total=200_000)
    print(f"Throttling (F=200K): rate={rate}, channels={ctrl.get_active_channels()}")
    assert rate == 0.625
    assert ctrl.get_active_channels() == 5

    # evaluate_mode 测试
    assert ctrl.evaluate_mode(900_000, 1_000_000) == "power"    # ratio=0.9
    assert ctrl.evaluate_mode(500_000, 1_000_000) == "normal"   # ratio=0.5
    assert ctrl.evaluate_mode(200_000, 1_000_000) == "throttling"  # ratio=0.2

    # 时间线
    timeline = ctrl.get_mode_timeline()
    print(f"\nMode timeline ({len(timeline)} entries):")
    for t, old, new, F in timeline:
        print(f"  t={t}: {old} → {new} (F={F:.0f})")

    print("\n✅ All tests passed!")
