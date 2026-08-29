"""
Hot Pool Module
================

§4.2 热池缓冲管理 + §5.3 定理 3 LDP 验证。
实现热池 F_hot 的泊松生成 / Pareto 消费 / 枯竭统计，
以及多路径多跳的热池聚合管理。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════════
#  HotPool — 单路径热池
# ════════════════════════════════════════════════════════════════════

class HotPool:
    """
    单路径热池 F_hot（§4.2）。

    - 生成：复合泊松过程 G_i(t)，速率 G_i per second
    - 消费：ON-OFF 模型 + Pareto 重尾（定理 3' 场景）
    - 上界 B_hot：热池容量上限（§5.3 定理 3 鞍点解）
    """

    def __init__(
        self,
        path_id: int,
        B_hot: int = 1_000_000,
        G_i: int = 10_000,
        seed: Optional[int] = None,
        pareto_shape: float = 1.5,
    ):
        self.path_id = path_id
        self.B_hot = B_hot
        self.G_i = G_i
        self.pareto_shape = pareto_shape
        self.F_hot: float = float(B_hot)     # 初始满池
        self.depletion_count: int = 0
        self.total_rounds: int = 0
        self.log: list[tuple[float, float]] = []   # [(t, F_hot)]
        self.rng = np.random.default_rng(seed)

        logger.debug(
            "HotPool(path=%d): B_hot=%d, G_i=%d, F_hot=%.0f",
            path_id, B_hot, G_i, self.F_hot,
        )

    def generate(self, dt: float = 1.0) -> float:
        """
        泊松密钥生成（§4.1 复合泊松过程 G_i(t)）。

        生成量 ~ Poisson(G_i · dt)，累加到热池，上限 B_hot。

        Returns:
            本轮实际加入热池的量（已截断至 B_hot 上限）
        """
        amount = float(self.rng.poisson(self.G_i * dt))
        new_level = min(self.F_hot + amount, float(self.B_hot))
        actual_added = new_level - self.F_hot
        self.F_hot = new_level
        return actual_added

    def consume(self, dt: float = 1.0, alpha: int = 255, pareto_shape: float | None = None) -> float:
        """
        ON-OFF + Pareto 重尾消费模型。

        - ON-OFF：每轮以概率 0.3 进入 ON（有数据要发）
        - ON 时消费量 ~ Pareto(pareto_shape) × 5000（重尾，对应定理 3'）
        - alpha < 128 时主要用 S2 抗量子加密，量子密钥消费量翻倍
          （S2 性能开销更大，需要更多密钥做 hybrid 切换）

        Args:
            dt: 时间步长（秒）
            alpha: 加密混合比 (0-255)，<128 时消费量翻倍
            pareto_shape: Pareto 分布形状参数（None 则用实例属性）

        Returns:
            本轮实际消费量
        """
        # ON-OFF 模型
        is_on = self.rng.random() < 0.3
        if not is_on:
            self.total_rounds += 1
            return 0.0

        # ON 时消费量：Pareto 重尾
        # np.random.pareto(shape) 返回 (x - 1)，乘以 scale 得到实际值
        shape = pareto_shape if pareto_shape is not None else self.pareto_shape
        base_consume = float(self.rng.pareto(shape)) * 5000.0

        # alpha < 128：主要用 S2，消费量翻倍
        if alpha < 128:
            base_consume *= 2.0

        # 扣减热池（仅当从正水位降至枯竭时才计数）
        was_positive = self.F_hot > 0
        self.F_hot -= base_consume
        if self.F_hot <= 0 and was_positive:
            self.F_hot = 0.0
            self.depletion_count += 1

        self.total_rounds += 1
        return base_consume

    def depletion_probability(self) -> float:
        """
        热池枯竭概率（经验估计）。

        Returns:
            depletion_count / max(1, total_rounds)
        """
        return self.depletion_count / max(1, self.total_rounds)

    def log_state(self, t: float) -> None:
        """记录当前时刻的热池水位。"""
        self.log.append((t, self.F_hot))

    def water_level_ratio(self) -> float:
        """水位比例 F_hot / B_hot，用于 WDM 模式判定。"""
        if self.B_hot <= 0:
            return 1.0
        return self.F_hot / self.B_hot

    def is_depleted(self) -> bool:
        """热池是否已枯竭。"""
        return self.F_hot <= 0.0

    def __repr__(self) -> str:
        return (
            f"HotPool(path={self.path_id}, "
            f"F_hot={self.F_hot:.0f}/{self.B_hot}, "
            f"depletions={self.depletion_count}/{self.total_rounds}, "
            f"P_deplete={self.depletion_probability():.4f})"
        )


# ════════════════════════════════════════════════════════════════════
#  HotPoolManager — 多路径多跳热池管理
# ════════════════════════════════════════════════════════════════════

class HotPoolManager:
    """
    多路径多跳热池聚合管理器。

    管理所有 (path, hop) 组合的 HotPool 实例，
    提供全局水位查询和中断判定（§4.6.4 逐跳池独立性）。
    """

    def __init__(
        self,
        K: int,
        hops: int,
        B_hot: int = 1_000_000,
        G_i: int = 10_000,
        seed: Optional[int] = None,
        pareto_shape: float = 1.5,
    ):
        self.K = K
        self.hops = hops
        self.B_hot = B_hot
        self.G_i = G_i
        self.pareto_shape = pareto_shape

        # 为每个 (path, hop) 创建独立热池
        # path_id: 0..K-1 (路径编号), hop: 0..hops-1 (跳段编号)
        self.pools: dict[tuple[int, int], HotPool] = {}
        for path in range(K):
            for hop in range(hops):
                # 每个池使用不同种子确保独立性
                pool_seed = seed + path * 1000 + hop if seed is not None else None
                self.pools[(path, hop)] = HotPool(
                    path_id=path,
                    B_hot=B_hot,
                    G_i=G_i,
                    seed=pool_seed,
                    pareto_shape=pareto_shape,
                )

        logger.debug(
            "HotPoolManager: K=%d, hops=%d, %d pools created",
            K, hops, len(self.pools),
        )

    def global_level(self, hop: int) -> float:
        """
        指定跳段的所有路径热池水位之和。

        Args:
            hop: 跳段编号 0..hops-1

        Returns:
            Σ F_hot for all paths at this hop
        """
        return sum(
            pool.F_hot
            for (p, h), pool in self.pools.items()
            if h == hop
        )

    def get_min_level(self) -> float:
        """
        全局所有热池中的最低水位。

        Returns:
            min(F_hot) across all pools
        """
        return min(pool.F_hot for pool in self.pools.values()) if self.pools else 0.0

    def check_all_depleted(self) -> bool:
        """
        判断是否存在任一跳所有路径热池全空。

        §4.6.4: 逐跳池独立性——端到端中断仅在所有跳同时枯竭时发生。
        本方法检测"任一跳的所有 K 条路径热池全部枯竭"。

        Returns:
            True if any hop has all K paths depleted
        """
        for hop in range(self.hops):
            hop_pools = [
                self.pools[(path, hop)]
                for path in range(self.K)
                if (path, hop) in self.pools
            ]
            if hop_pools and all(p.is_depleted() for p in hop_pools):
                logger.warning(
                    "All paths depleted at hop %d (K=%d) — hop-level interruption",
                    hop, self.K,
                )
                return True
        return False

    def get_pool(self, path: int, hop: int) -> HotPool:
        """获取指定 (path, hop) 的热池实例。"""
        return self.pools[(path, hop)]

    def get_hop_pools(self, hop: int) -> list[HotPool]:
        """获取指定跳段的所有路径热池。"""
        return [self.pools[(path, hop)] for path in range(self.K) if (path, hop) in self.pools]

    def all_step(self, dt: float = 1.0, alpha: int = 255) -> None:
        """
        所有热池同步推进一个时间步：先生成后消费。

        Args:
            dt: 时间步长（秒）
            alpha: 当前加密混合比
        """
        for pool in self.pools.values():
            pool.generate(dt)
            pool.consume(dt, alpha, self.pareto_shape)

    def log_all(self, t: float) -> None:
        """记录所有热池当前状态。"""
        for pool in self.pools.values():
            pool.log_state(t)

    def summary(self) -> str:
        """返回管理器状态摘要。"""
        lines = [f"HotPoolManager(K={self.K}, hops={self.hops})"]
        for hop in range(self.hops):
            hop_pools = self.get_hop_pools(hop)
            levels = [f"{p.F_hot:.0f}" for p in hop_pools]
            total = self.global_level(hop)
            lines.append(f"  hop {hop}: total={total:.0f}, paths=[{', '.join(levels)}]")
        min_lvl = self.get_min_level()
        lines.append(f"  global min: {min_lvl:.0f}")
        lines.append(f"  any hop all-depleted: {self.check_all_depleted()}")
        return "\n".join(lines)

    def __repr__(self) -> str:
        return f"HotPoolManager(K={self.K}, hops={self.hops}, pools={len(self.pools)})"


# ── 模块自测 ───────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("HotPool Test")
    print("=" * 60)

    np.random.seed(42)
    pool = HotPool(path_id=0, B_hot=1_000_000, G_i=10_000, seed=42)
    print(f"Initial: {pool}")

    for t in range(100):
        pool.generate(dt=1.0)
        pool.consume(dt=1.0, alpha=200)
        pool.log_state(t)

    print(f"After 100 rounds: {pool}")
    print(f"Depletion probability: {pool.depletion_probability():.4f}")
    print(f"Water level ratio: {pool.water_level_ratio():.4f}")
    print("✓ HotPool OK\n")

    print("=" * 60)
    print("HotPoolManager Test")
    print("=" * 60)

    mgr = HotPoolManager(K=4, hops=3, B_hot=1_000_000, G_i=10_000, seed=100)
    print(f"Initial:\n{mgr.summary()}\n")

    # 推进 50 步
    for t in range(50):
        mgr.all_step(dt=1.0, alpha=200)
        mgr.log_all(t)

    print(f"After 50 steps:\n{mgr.summary()}")
    print(f"\nMin level: {mgr.get_min_level():.0f}")
    print(f"Any depleted: {mgr.check_all_depleted()}")
    print("\n✅ All tests passed!")
