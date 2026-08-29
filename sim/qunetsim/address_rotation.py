"""
Address Rotation Module
=======================

§4.5 多地址池轮转 DoS 防御。
N 个地址标识在物理链路上共享同一无线信道但逻辑隔离，
活跃地址由热池密钥 HMAC 派生，攻击者命中率降为 1/N。
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════════
#  AddressPool — 多地址池轮转
# ════════════════════════════════════════════════════════════════════

class AddressPool:
    """
    §4.5 多地址池轮转。

    每个中继站维护 N 个地址标识（默认 N=16）。
    活跃地址索引 = HMAC-SHA256(K_hot, seq_number) % N。
    攻击者单地址盲猜命中率 = 1/N，且每 T_hop 切换一次。
    """

    def __init__(
        self,
        relay_id: str,
        N: int = 16,
        K_hot: Optional[bytes] = None,
    ):
        """
        Args:
            relay_id: 中继站标识
            N: 地址池大小（默认 16）
            K_hot: 热池密钥（32 bytes），若为空则随机生成
        """
        self.relay_id = relay_id
        self.N = N
        if K_hot is None:
            K_hot = os.urandom(32)
        self.K_hot = K_hot

        self.jammed: set[int] = set()
        self.rotation_log: list[tuple[float, int]] = []  # [(t, address_index)]
        self._seq_counter: int = 0

        logger.debug(
            "AddressPool(relay=%s, N=%d, K_hot=%s...)",
            relay_id, N, self.K_hot[:4].hex(),
        )

    def current_address(self, seq_number: int) -> int:
        """
        计算当前活跃地址索引。

        index = HMAC-SHA256(K_hot, str(seq_number)) % N

        Args:
            seq_number: 当前序列号（由热池密钥流确定切换时序）

        Returns:
            地址索引 [0, N-1]
        """
        msg = str(seq_number).encode()
        h = hmac.new(self.K_hot, msg, hashlib.sha256)
        return int(h.hexdigest(), 16) % self.N

    def rotate(self, t: float, seq_number: int) -> int:
        """
        地址轮转切换。

        每 T_hop 时间或每 M 帧切换一次活跃地址。
        切换时序由收发双方共享的热池密钥流确定，无需额外同步信令。

        Args:
            t: 当前仿真时间
            seq_number: 当前序列号

        Returns:
            新的活跃地址索引
        """
        new_addr = self.current_address(seq_number)
        self.rotation_log.append((t, new_addr))
        self._seq_counter = seq_number
        logger.debug(
            "rotate(relay=%s, t=%.1f, seq=%d) → addr=%d",
            self.relay_id, t, seq_number, new_addr,
        )
        return new_addr

    def is_jammed(self, addr: int) -> bool:
        """指定地址是否被干扰。"""
        return addr in self.jammed

    def mark_jammed(self, addr: int) -> None:
        """标记地址被干扰。"""
        self.jammed.add(addr)
        logger.warning(
            "Address %d jammed on relay %s (jammed: %d/%d)",
            addr, self.relay_id, len(self.jammed), self.N,
        )

    def clear_jam(self, addr: int) -> None:
        """清除指定地址的干扰标记。"""
        self.jammed.discard(addr)
        logger.info(
            "Address %d jam cleared on relay %s",
            addr, self.relay_id,
        )

    def hit_rate(self) -> float:
        """
        返回当前干扰命中率 = jammed / N。

        攻击者干扰全部 N 个地址需 N× 发射功率，物理上不可持续。
        正常运行时 hit_rate 应远小于 1.0。

        Returns:
            len(jammed) / N
        """
        return len(self.jammed) / self.N

    def get_rotation_count(self) -> int:
        """返回累计轮转次数。"""
        return len(self.rotation_log)

    def get_current_seq(self) -> int:
        """返回当前序列号。"""
        return self._seq_counter

    def __repr__(self) -> str:
        return (
            f"AddressPool(relay={self.relay_id}, N={self.N}, "
            f"jammed={len(self.jammed)}/{self.N}, "
            f"hit_rate={self.hit_rate():.3f}, "
            f"rotations={len(self.rotation_log)})"
        )


# ════════════════════════════════════════════════════════════════════
#  DoSAttacker — 攻击者模型
# ════════════════════════════════════════════════════════════════════

class DoSAttacker:
    """
    DoS 攻击者模型（§4.5 无线层 DoS）。

    attack_type:
        - "random": 每次随机选 1 个地址干扰（对应单地址盲猜，命中率 1/N）
        - "sweep":  依次扫描地址（N 次覆盖全部）
        - "burst":  集中干扰 1 个地址持续 K 帧
    """

    def __init__(self, attack_type: str = "random", seed: Optional[int] = None, rng: Optional[np.random.Generator] = None):
        self.attack_type = attack_type
        self.rng = rng if rng is not None else np.random.default_rng(seed)
        self._sweep_pos = 0
        self._burst_target = None
        self._burst_remaining = 0
        self.attack_log: list[dict] = []

        logger.debug("DoSAttacker(type=%s, seed=%s)", attack_type, seed)

    def attack(self, pools: list[AddressPool], t: float) -> dict:
        """
        对一组地址池执行 DoS 攻击。

        Args:
            pools: 目标 AddressPool 列表
            t: 当前仿真时间

        Returns:
            {relay_id: (attacked_addr, was_active_addr)} 字典
        """
        results: dict[str, tuple[int, bool]] = {}

        for pool in pools:
            # 获取当前活跃地址
            if pool.rotation_log:
                active_addr = pool.rotation_log[-1][1]
            else:
                active_addr = pool.current_address(pool.get_current_seq())

            # 根据攻击类型选择干扰地址
            if self.attack_type == "random":
                # 随机选 1 个地址干扰（命中率 1/N）
                attacked_addr = int(self.rng.integers(0, pool.N))
            elif self.attack_type == "sweep":
                # 依次扫描
                attacked_addr = self._sweep_pos % pool.N
                self._sweep_pos += 1
            elif self.attack_type == "burst":
                # 集中干扰
                if self._burst_remaining <= 0 or self._burst_target is None:
                    self._burst_target = int(self.rng.integers(0, pool.N))
                    self._burst_remaining = 5
                attacked_addr = self._burst_target
                self._burst_remaining -= 1
            else:
                attacked_addr = int(self.rng.integers(0, pool.N))

            # 标记干扰
            pool.mark_jammed(attacked_addr)
            was_active = (attacked_addr == active_addr)

            results[pool.relay_id] = (attacked_addr, was_active)

            self.attack_log.append({
                "t": t,
                "relay": pool.relay_id,
                "attacked": attacked_addr,
                "active": active_addr,
                "hit": was_active,
            })

            logger.debug(
                "attack(t=%.1f, relay=%s): attacked=%d, active=%d, hit=%s",
                t, pool.relay_id, attacked_addr, active_addr, was_active,
            )

        return results

    def get_hit_rate(self) -> float:
        """返回历史命中率。"""
        if not self.attack_log:
            return 0.0
        hits = sum(1 for e in self.attack_log if e["hit"])
        return hits / len(self.attack_log)

    def __repr__(self) -> str:
        return f"DoSAttacker(type={self.attack_type}, attacks={len(self.attack_log)}, hit_rate={self.get_hit_rate():.3f})"


# ── 模块自测 ───────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("AddressPool Test")
    print("=" * 60)

    pool = AddressPool(relay_id="relay_1", N=16, K_hot=b"\x42" * 32)
    print(f"Initial: {pool}")

    # 地址派生确定性测试
    addr1 = pool.current_address(0)
    addr2 = pool.current_address(0)
    assert addr1 == addr2, "Same seq should produce same address"
    print(f"seq=0 → addr={addr1} (deterministic ✓)")

    addr3 = pool.current_address(1)
    print(f"seq=1 → addr={addr3}")

    # 轮转
    for seq in range(10):
        addr = pool.rotate(t=seq * 2.0, seq_number=seq)
    print(f"After 10 rotations: {pool}")

    # 干扰标记
    pool.mark_jammed(5)
    pool.mark_jammed(8)
    print(f"After jamming 5,8: hit_rate={pool.hit_rate():.3f}")
    assert pool.is_jammed(5)
    assert not pool.is_jammed(3)

    pool.clear_jam(5)
    print(f"After clearing 5: hit_rate={pool.hit_rate():.3f}")
    assert not pool.is_jammed(5)
    print("✓ AddressPool OK\n")

    print("=" * 60)
    print("DoSAttacker Test")
    print("=" * 60)

    pools = [AddressPool(f"relay_{i}", N=16) for i in range(3)]

    # random 攻击
    attacker = DoSAttacker(attack_type="random", seed=99)
    for t in range(20):
        # 先轮转
        for p in pools:
            p.rotate(t=float(t), seq_number=t)
        # 攻击
        result = attacker.attack(pools, t=float(t))

    print(f"After 20 random attacks: {attacker}")
    print(f"Hit rate: {attacker.get_hit_rate():.3f} (expected ~1/16=0.0625)")

    # 检查命中率在合理范围
    assert attacker.get_hit_rate() < 0.3, "Random attack hit rate too high"
    print("✓ DoSAttacker OK\n")

    print("✅ All tests passed!")
