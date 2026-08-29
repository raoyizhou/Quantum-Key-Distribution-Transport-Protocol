"""
Cold Pool Module
================

§3.2 OPES 冷池模型 + §5.4 定理 5 零中断保证。
实现单向物理擦除存储（读后即焚），以及热-冷级联中断判定。
"""

from __future__ import annotations

import logging
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════════
#  ColdPool — OPES 冷池
# ════════════════════════════════════════════════════════════════════

class ColdPool:
    """
    OPES（One-way Physical Erasure Storage）冷池（§3.2 + §5.4 定理 5）。

    物理模型：定制只读机械硬盘，写电路物理切断，扇区读取后自动清零。
    - 初始容量 Q_cold(0) = 1000 × B_hot（覆盖系统生命周期）
    - transfer_to_hot：读取密钥转移到热池，读取量即销毁量（OPES 公理）
    - zeroized：累计已销毁量

    安全性质：
    - 历史密钥熵恒为 0（读后即焚）
    - 被盗硬盘仅剩零扇区，未读密钥从未离开磁盘
    """

    def __init__(self, B_hot: int = 1_000_000):
        """
        Args:
            B_hot: 热池下界容量，冷池初始容量 = 1000 × B_hot
        """
        self.B_hot = B_hot
        self.Q_cold: float = 1000.0 * B_hot       # 初始容量 Q_cold(0)
        self.initial_capacity: float = self.Q_cold  # 记录初始容量
        self.zeroized: float = 0.0                  # 累计销毁量
        self.transfer_log: list[tuple[float, float, float]] = []  # [(t, amount, remaining)]

        logger.debug(
            "ColdPool: Q_cold(0)=%.0f, B_hot=%d, ratio=1000:1",
            self.Q_cold, B_hot,
        )

    def transfer_to_hot(self, amount: float, t: float = 0.0) -> float:
        """
        从冷池转移密钥到热池（OPES 读取即销毁）。

        §5.4 定理 5：读取过程不向攻击者暴露任何历史状态，
        获取的历史密钥熵恒为 0。读取后扇区自动清零。

        Args:
            amount: 请求转移的密钥量
            t: 当前仿真时间

        Returns:
            实际转移量 = min(amount, Q_cold)
        """
        actual = min(amount, self.Q_cold)
        self.Q_cold -= actual
        self.zeroized += actual    # OPES 公理：读取即销毁
        self.transfer_log.append((t, actual, self.Q_cold))

        if actual < amount:
            logger.warning(
                "ColdPool exhausted at t=%.1f: requested=%.0f, got=%.0f, remaining=%.0f",
                t, amount, actual, self.Q_cold,
            )

        logger.debug(
            "transfer_to_hot(t=%.1f): requested=%.0f, actual=%.0f, "
            "Q_cold=%.0f, zeroized=%.0f",
            t, amount, actual, self.Q_cold, self.zeroized,
        )
        return actual

    def is_exhausted(self) -> bool:
        """
        冷池是否已耗尽。

        Returns:
            True if Q_cold <= 0
        """
        return self.Q_cold <= 0.0

    def utilization(self) -> float:
        """
        冷池利用率 = 1 - Q_cold / initial_capacity。

        Returns:
            利用比例 [0.0, 1.0]
        """
        if self.initial_capacity <= 0:
            return 1.0
        return 1.0 - self.Q_cold / self.initial_capacity

    def check_interruption(self, hot_pool_mgr: "HotPoolManager") -> bool:
        """
        判定系统是否发生业务中断（§5.4 定理 5）。

        中断条件（充要）：
            热池全枯（任一跳所有路径热池耗尽） AND 冷池也枯

        当定理 5 条件满足时（Q_cold(0) ≥ S_max(T_life)），
        此条件在理论上恒为 False——P(interrupt) = 0。
        本方法用于仿真验证：当冷池容量不足以覆盖累积饥饿量时检测中断。

        Args:
            hot_pool_mgr: HotPoolManager 实例

        Returns:
            True if hot pools all depleted AND cold pool exhausted
        """
        hot_all_depleted = hot_pool_mgr.check_all_depleted()
        cold_exhausted = self.is_exhausted()

        if hot_all_depleted and cold_exhausted:
            logger.critical(
                "INTERRUPTION DETECTED: hot pools all depleted AND cold pool exhausted "
                "(zeroized=%.0f/%.0f, utilization=%.4f)",
                self.zeroized, self.initial_capacity, self.utilization(),
            )
            return True

        if hot_all_depleted and not cold_exhausted:
            logger.info(
                "Hot pools depleted but cold pool available "
                "(Q_cold=%.0f) — triggering cold-pool refill",
                self.Q_cold,
            )

        return False

    def remaining_ratio(self) -> float:
        """剩余容量比例 Q_cold / initial_capacity。"""
        if self.initial_capacity <= 0:
            return 0.0
        return self.Q_cold / self.initial_capacity

    def total_transferred(self) -> float:
        """累计转移量 = zeroized。"""
        return self.zeroized

    def __repr__(self) -> str:
        return (
            f"ColdPool(Q_cold={self.Q_cold:.0f}/{self.initial_capacity:.0f}, "
            f"zeroized={self.zeroized:.0f}, "
            f"utilization={self.utilization():.4f}, "
            f"exhausted={self.is_exhausted()})"
        )


# ── 模块自测 ───────────────────────────────────────────────────────

if __name__ == "__main__":
    # 延迟导入以测试
    from hot_pool import HotPoolManager

    print("=" * 60)
    print("ColdPool Test")
    print("=" * 60)

    cold = ColdPool(B_hot=1_000_000)
    print(f"Initial: {cold}")
    assert cold.Q_cold == 1_000_000_000
    assert not cold.is_exhausted()
    assert cold.utilization() == 0.0

    # 转移测试
    amt1 = cold.transfer_to_hot(500_000, t=1.0)
    print(f"Transfer 500K at t=1: got={amt1:.0f}, {cold}")
    assert amt1 == 500_000
    assert cold.zeroized == 500_000

    amt2 = cold.transfer_to_hot(200_000, t=2.0)
    print(f"Transfer 200K at t=2: got={amt2:.0f}, {cold}")
    assert cold.utilization() == 0.0007

    # 耗尽测试
    big_amount = 2_000_000_000  # 远超剩余
    amt3 = cold.transfer_to_hot(big_amount, t=3.0)
    print(f"Transfer 2B at t=3: got={amt3:.0f}, {cold}")
    assert cold.is_exhausted()
    print("✓ ColdPool basic OK\n")

    print("=" * 60)
    print("Interruption Check Test")
    print("=" * 60)

    # 正常场景：热池有水
    mgr = HotPoolManager(K=2, hops=2, B_hot=1_000_000, G_i=10_000, seed=200)
    cold2 = ColdPool(B_hot=1_000_000)
    assert not cold2.check_interruption(mgr)
    print(f"Normal: interruption={cold2.check_interruption(mgr)} ✓")

    # 热池枯竭但冷池有水 → 不中断
    for pool in mgr.pools.values():
        pool.F_hot = 0.0
    assert mgr.check_all_depleted()
    assert not cold2.check_interruption(mgr)
    print(f"Hot depleted, cold OK: interruption={cold2.check_interruption(mgr)} ✓")

    # 热池枯竭 + 冷池也枯 → 中断
    cold2.Q_cold = 0.0
    assert cold2.is_exhausted()
    assert cold2.check_interruption(mgr)
    print(f"Hot + cold depleted: interruption={cold2.check_interruption(mgr)} ✓")

    print("\n✅ All tests passed!")
