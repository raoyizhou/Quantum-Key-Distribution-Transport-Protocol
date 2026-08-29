"""
Delay Detection Module
=======================

§4.1 延迟检查机制 + §4.5 物理延迟基线检测。
通过光子飞行时间偏差检测拦截-重发攻击和伪造信号源。
"""

from __future__ import annotations

import logging
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


class DelayMonitor:
    """
    物理延迟检测器（§4.1 Step 1 + §4.5 Tier 1）。

    原理：已知光纤长度 d，光速 v ≈ 2×10⁸ m/s（光纤中），
    理论单向延迟 d_baseline = d / v。若实测延迟偏离基线超过
    阈值 τ = 10% × d_baseline，判定为异常（拦截-重发或伪造信号）。

    不可信路径恢复：连续 N_recovery 轮无异常方可恢复信任。
    """

    # 光在光纤中的传播速度 (m/s)，折射率 ≈ 1.5
    C_FIBER = 2e8  # m/s

    def __init__(
        self,
        path_id: int,
        fiber_length_km: float = 30.0,
        tau_factor: float = 0.1,
        N_recovery: int = 5,
        rng: np.random.Generator | None = None,
    ):
        """
        Args:
            path_id: 路径编号
            fiber_length_km: 光纤长度（km）
            tau_factor: 延迟阈值因子（默认 0.1 = 10%）
            N_recovery: 恢复信任所需的连续正常轮数
            rng: 随机数生成器（None 则创建独立 RNG）
        """
        self.path_id = path_id
        self.fiber_length_km = fiber_length_km
        self.tau_factor = tau_factor
        self.N_recovery = N_recovery
        self.rng = rng if rng is not None else np.random.default_rng(path_id)

        # 基线计算
        fiber_length_m = fiber_length_km * 1000.0
        self.d_baseline: float = fiber_length_m / self.C_FIBER  # 秒
        self.tau_threshold: float = self.tau_factor * self.d_baseline

        # 状态
        self.untrusted: bool = False
        self.clean_rounds: int = 0
        self.anomaly_count: int = 0
        self.anomaly_log: list[tuple[float, float, float]] = []  # [(t, d_measured, deviation)]

        logger.debug(
            "DelayMonitor(path=%d): d=%.1fkm, baseline=%.6fs (%.3fms), "
            "tau=%.6fs (%.3fms)",
            path_id, fiber_length_km,
            self.d_baseline, self.d_baseline * 1000,
            self.tau_threshold, self.tau_threshold * 1000,
        )

    def check_delay(self, d_measured: float, t: float) -> bool:
        """
        检查实测延迟是否异常。

        判定逻辑：
            - |d_measured - d_baseline| > tau_threshold → 异常
              → 标记 untrusted=True，清零 clean_rounds
            - 正常 → clean_rounds += 1
              → 累计 N_recovery 轮 → 恢复信任（untrusted=False）

        Args:
            d_measured: 实测单向延迟（秒）
            t: 当前仿真时间

        Returns:
            True if anomaly detected, False if normal
        """
        deviation = abs(d_measured - self.d_baseline)

        if deviation > self.tau_threshold:
            # 异常：偏离基线超过阈值
            self.untrusted = True
            self.clean_rounds = 0
            self.anomaly_count += 1
            self.anomaly_log.append((t, d_measured, deviation))

            logger.warning(
                "Delay anomaly at t=%.3f on path %d: measured=%.6fs, "
                "baseline=%.6fs, deviation=%.6fs > tau=%.6fs → UNTRUSTED",
                t, self.path_id, d_measured,
                self.d_baseline, deviation, self.tau_threshold,
            )
            return True
        else:
            # 正常
            self.clean_rounds += 1

            # 检查是否可以恢复信任
            if self.untrusted and self.clean_rounds >= self.N_recovery:
                self.untrusted = False
                logger.info(
                    "Path %d restored to trusted after %d consecutive clean rounds at t=%.3f",
                    self.path_id, self.N_recovery, t,
                )

            return False

    def is_untrusted(self) -> bool:
        """路径是否处于不可信状态。"""
        return self.untrusted

    def get_anomaly_count(self) -> int:
        """返回累计异常次数。"""
        return self.anomaly_count

    def simulate_intercept_resend(self, t: float) -> float:
        """
        仿真拦截-重发攻击的延迟特征。

        攻击者拦截光子 → 测量 → 重发：
        引入额外的 d_baseline 延迟（拦截测量 + 重新发送的光程），
        总延迟 = d_baseline（正常）+ d_baseline（额外）= 2 × d_baseline。

        注意：本方法仅计算攻击延迟并记录日志，不直接修改信任状态。
        信任状态的更新应由 check_delay() 统一处理。

        Args:
            t: 当前仿真时间（用于日志记录）

        Returns:
            攻击下的实测延迟 = 2 × d_baseline
        """
        d_attacked = 2.0 * self.d_baseline

        logger.warning(
            "Intercept-resend attack simulated at t=%.3f on path %d: "
            "d_measured=%.6fs (2× baseline), deviation=%.6fs",
            t, self.path_id, d_attacked, d_attacked - self.d_baseline,
        )
        return d_attacked

    def simulate_normal_transmission(self, t: float, jitter_std: float = 1e-9) -> float:
        """
        仿真正常传输的延迟（含微小抖动）。

        正常情况下延迟 = d_baseline + 高斯噪声(σ=jitter_std)。
        抖动远小于阈值 tau_threshold，不触发异常。

        Args:
            t: 当前仿真时间（未使用，接口一致性）
            jitter_std: 抖动标准差（秒），默认 1ns

        Returns:
            正常延迟（秒）
        """
        jitter = float(self.rng.normal(0, jitter_std))
        return self.d_baseline + jitter

    def get_baseline_ms(self) -> float:
        """返回基线延迟（毫秒）。"""
        return self.d_baseline * 1000.0

    def get_tau_ms(self) -> float:
        """返回延迟阈值（毫秒）。"""
        return self.tau_threshold * 1000.0

    def __repr__(self) -> str:
        return (
            f"DelayMonitor(path={self.path_id}, "
            f"d={self.fiber_length_km:.1f}km, "
            f"baseline={self.get_baseline_ms():.3f}ms, "
            f"tau={self.get_tau_ms():.3f}ms, "
            f"untrusted={self.untrusted}, "
            f"anomalies={self.anomaly_count}, "
            f"clean={self.clean_rounds}/{self.N_recovery})"
        )


# ── 模块自测 ───────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("DelayMonitor Test")
    print("=" * 60)

    monitor = DelayMonitor(path_id=0, fiber_length_km=30.0)
    print(f"Initial: {monitor}")
    print(f"  baseline = {monitor.get_baseline_ms():.3f} ms")
    print(f"  tau      = {monitor.get_tau_ms():.3f} ms")

    # 正常传输（含微小抖动）
    d_normal = monitor.simulate_normal_transmission(t=0.0, jitter_std=1e-9)
    anomaly = monitor.check_delay(d_normal, t=0.0)
    print(f"\nNormal transmission: d={d_normal*1e6:.3f}μs, anomaly={anomaly}")
    assert not anomaly
    assert not monitor.is_untrusted()

    # 拦截-重发攻击
    d_attack = monitor.simulate_intercept_resend(t=1.0)
    anomaly = monitor.check_delay(d_attack, t=1.0)
    print(f"Intercept-resend: d={d_attack*1e6:.3f}μs, anomaly={anomaly}")
    assert anomaly
    assert monitor.is_untrusted()
    assert monitor.get_anomaly_count() == 1

    # 恢复过程：需要连续 5 轮正常
    print("\nRecovery process (need 5 clean rounds):")
    for i in range(5):
        d = monitor.simulate_normal_transmission(t=float(i + 2), jitter_std=1e-9)
        anomaly = monitor.check_delay(d, t=float(i + 2))
        print(f"  Round {i+1}: anomaly={anomaly}, untrusted={monitor.is_untrusted()}, "
              f"clean={monitor.clean_rounds}/{monitor.N_recovery}")

    assert not monitor.is_untrusted(), "Should be trusted after 5 clean rounds"
    print(f"\nAfter recovery: {monitor}")

    # 多路径监控
    print("\n✅ All tests passed!")
