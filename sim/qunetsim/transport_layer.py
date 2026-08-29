"""
Transport Layer Module
======================

§4.3 多路径传输 + §4.4 Q-Segment Header + §5.2 影子价格分配。
实现固定段长传输、分片组管理、NACK 重传和多路径流量调度。
"""

from __future__ import annotations

import logging
import math
import os
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════════
#  类 1 — QSegmentHeader（4 字节段头）
# ════════════════════════════════════════════════════════════════════

class QSegmentHeader:
    """
    Q-Segment Header（§4.4 Mode A），固定 4 字节结构。

    Layout:
        byte[0]: bits[7:2] = sub_path_id (0-63), bits[1:0] = segment_flags
            - flags bit 1: 1=QEC expansion active, 0=no expansion
            - flags bit 0: 1=last segment of group, 0=continuation
        byte[1]: alpha (0-255)
            - 0   = 全 S2 抗量子加密（α=0.0）
            - 255 = 全 S3 量子 OTP（α=1.0）
        byte[2]: segment_group_id (0-255)
        byte[3]: delta_pad (0-255)
            - QEC 扩充后的填充字节数，接收端据此剥离尾部填充
    """

    __slots__ = ("sub_path_id", "segment_flags", "alpha", "segment_group_id", "delta_pad")

    def __init__(
        self,
        sub_path_id: int = 0,
        segment_flags: int = 0,
        alpha: int = 255,
        segment_group_id: int = 0,
        delta_pad: int = 0,
    ):
        if not 0 <= sub_path_id <= 63:
            raise ValueError(f"sub_path_id must be 0-63, got {sub_path_id}")
        if not 0 <= segment_flags <= 3:
            raise ValueError(f"segment_flags must be 0-3, got {segment_flags}")
        if not 0 <= alpha <= 255:
            raise ValueError(f"alpha must be 0-255, got {alpha}")
        if not 0 <= segment_group_id <= 255:
            raise ValueError(f"segment_group_id must be 0-255, got {segment_group_id}")
        if not 0 <= delta_pad <= 255:
            raise ValueError(f"delta_pad must be 0-255, got {delta_pad}")

        self.sub_path_id = sub_path_id
        self.segment_flags = segment_flags
        self.alpha = alpha
        self.segment_group_id = segment_group_id
        self.delta_pad = delta_pad

    def to_bytes(self) -> bytes:
        """序列化为 4 字节 bytes。"""
        byte0 = ((self.sub_path_id & 0x3F) << 2) | (self.segment_flags & 0x03)
        byte1 = self.alpha & 0xFF
        byte2 = self.segment_group_id & 0xFF
        byte3 = self.delta_pad & 0xFF
        return bytes([byte0, byte1, byte2, byte3])

    @classmethod
    def from_bytes(cls, data: bytes) -> "QSegmentHeader":
        """从 4 字节 bytes 反序列化。"""
        if len(data) < 4:
            raise ValueError(f"Need at least 4 bytes, got {len(data)}")
        b0, b1, b2, b3 = data[0], data[1], data[2], data[3]
        return cls(
            sub_path_id=(b0 >> 2) & 0x3F,
            segment_flags=b0 & 0x03,
            alpha=b1,
            segment_group_id=b2,
            delta_pad=b3,
        )

    @property
    def alpha_ratio(self) -> float:
        """alpha 归一化到 [0.0, 1.0]。"""
        return self.alpha / 255.0

    @property
    def is_qec(self) -> bool:
        """是否启用了 QEC 扩充。"""
        return bool(self.segment_flags & 0x02)

    @property
    def is_last_segment(self) -> bool:
        """是否为分片组的最后一个段。"""
        return bool(self.segment_flags & 0x01)

    def __repr__(self) -> str:
        return (
            f"QSegmentHeader(sub_path_id={self.sub_path_id}, "
            f"flags=0b{self.segment_flags:02b}, "
            f"alpha={self.alpha}({self.alpha_ratio:.2f}), "
            f"group_id={self.segment_group_id}, "
            f"delta_pad={self.delta_pad})"
        )


# ════════════════════════════════════════════════════════════════════
#  类 2 — SegmentGroup（分片组，NACK 重传）
# ════════════════════════════════════════════════════════════════════

class SegmentGroup:
    """
    分片组管理（§4.3 Fragment Loss Retransmission）。

    每个段组由 group_id 标识，包含 total_segments 个分片。
    跟踪已接收和缺失的分片，支持 NACK 重传列表生成。
    """

    __slots__ = ("group_id", "total_segments", "received", "missing", "_segments")

    def __init__(self, group_id: int, total_segments: int):
        if total_segments <= 0:
            raise ValueError(f"total_segments must be > 0, got {total_segments}")
        self.group_id = group_id
        self.total_segments = total_segments
        self.received: set[int] = set()
        self.missing: set[int] = set(range(total_segments))
        self._segments: dict[int, bytes] = {}

    def add_segment(self, seg_id: int, payload: bytes | None = None) -> None:
        """
        记录已接收的分片。

        Args:
            seg_id: 分片编号 (0 .. total-1)
            payload: 可选的分片载荷，存储用于后续重组
        """
        if not 0 <= seg_id < self.total_segments:
            raise ValueError(f"seg_id {seg_id} out of range (0..{self.total_segments-1})")
        self.received.add(seg_id)
        self.missing.discard(seg_id)
        if payload is not None:
            self._segments[seg_id] = payload

    def is_complete(self) -> bool:
        """所有分片是否已到齐。"""
        return len(self.missing) == 0

    def get_nack_list(self) -> list[int]:
        """
        返回缺失分片 ID 列表（排序），用于 NACK 消息。

        Returns:
            sorted list of missing segment IDs
        """
        return sorted(self.missing)

    def get_completion_ratio(self) -> float:
        """返回完成比例 [0.0, 1.0]。"""
        if self.total_segments == 0:
            return 0.0
        return len(self.received) / self.total_segments

    def reassemble(self) -> bytes:
        """
        重组所有已接收的分片（按 seg_id 顺序拼接）。

        仅在 is_complete() 为 True 时调用以获取完整数据。
        若不完整，返回已接收分片的拼接（用于增强修复场景）。
        """
        ordered = []
        for i in range(self.total_segments):
            if i in self._segments:
                ordered.append(self._segments[i])
        return b"".join(ordered)

    def __repr__(self) -> str:
        return (
            f"SegmentGroup(group_id={self.group_id}, "
            f"total={self.total_segments}, "
            f"received={len(self.received)}, "
            f"missing={len(self.missing)})"
        )


# ════════════════════════════════════════════════════════════════════
#  类 3 — TransportLayer（多路径传输协调）
# ════════════════════════════════════════════════════════════════════

class TransportLayer:
    """
    多路径传输协调层（§4.3 + §5.2）。

    职责：
      - 按影子价格 λ_i 计算各路径流量权重
      - 将数据按权重拆分为 K 个分片
      - 为每个分片构建 Q-Segment（Header + payload + padding）
      - 接收端重组：排序 → 剥 header → 去 pad → 拼接
    """

    # 默认段载荷长度（字节），不含 4 字节 Header
    # 论文 §4.4: L_bytes = 1494 (Ethernet MTU 1500 - Header 4 - MAC 2)
    DEFAULT_SEGMENT_PAYLOAD = 1494

    def __init__(self, K: int = 4, segment_payload_size: int = DEFAULT_SEGMENT_PAYLOAD):
        self.K = K
        self.segment_payload_size = segment_payload_size
        # 初始均匀权重 1/K
        self.weights: list[float] = [1.0 / K] * K
        # 段组计数器
        self._group_counter: int = 0
        logger.debug("TransportLayer initialised: K=%d, seg_payload=%d bytes", K, segment_payload_size)

    # ── 影子价格权重更新（§5.2 定理 2）──────────────────────────────

    def update_weights(self, lambda_values: list[float]) -> None:
        """
        根据边际密钥影子价格 λ_i 更新流量分配权重（§5.2 Theorem 2 KKT）。

        weights[i] = (1/λ_i) / Σ(1/λ_j)

        λ_i → ∞ 时该路径权重趋零（热池耗尽，强制掐断流量）。
        λ_i → 0 时该路径权重趋大（密钥充足，多分配流量）。

        Args:
            lambda_values: K 个路径的影子价格列表
        """
        if len(lambda_values) != self.K:
            raise ValueError(f"Expected {self.K} lambda values, got {len(lambda_values)}")

        # 防止除零：λ_i = 0 视为极小值
        inv_lambdas = []
        for lam in lambda_values:
            if lam <= 0:
                # λ=0 表示密钥极度充足，分配最大权重
                inv_lambdas.append(float('inf'))
            else:
                inv_lambdas.append(1.0 / lam)

        total_inv = sum(inv_lambdas)
        if total_inv == 0 or math.isinf(total_inv):
            # 全部 λ=∞（所有路径密钥耗尽）→ 均匀分配等待恢复
            self.weights = [1.0 / self.K] * self.K
        else:
            # 有无穷大的项：仅给那些路径分配
            has_inf = any(math.isinf(x) for x in inv_lambdas)
            if has_inf:
                inf_count = sum(1 for x in inv_lambdas if math.isinf(x))
                self.weights = [
                    (1.0 / inf_count) if math.isinf(x) else 0.0
                    for x in inv_lambdas
                ]
            else:
                self.weights = [x / total_inv for x in inv_lambdas]

        logger.debug("Weights updated: λ=%s → w=%s", lambda_values, self.weights)

    # ── 数据拆分（§4.3）─────────────────────────────────────────────

    def split_data(self, data: bytes, weights: list[float] | None = None) -> list[bytes]:
        """
        按权重将数据拆分为 K 个分片。

        分片长度 ∝ weights[i]，每个分片长度对齐到 segment_payload_size。
        最后一个分片可能较短。

        Args:
            data: 原始数据字节串
            weights: 可选权重覆盖，默认使用 self.weights

        Returns:
            list of K payload fragments
        """
        w = weights if weights is not None else self.weights
        if len(w) != self.K:
            raise ValueError(f"Expected {self.K} weights, got {len(w)}")

        total = len(data)
        if total == 0:
            return [b""] * self.K

        # 计算各分片的字节边界
        boundaries = [0]
        cumulative = 0.0
        for i in range(self.K - 1):
            cumulative += w[i]
            split_point = int(total * cumulative)
            boundaries.append(split_point)
        boundaries.append(total)

        fragments = []
        for i in range(self.K):
            start = boundaries[i]
            end = boundaries[i + 1]
            fragments.append(data[start:end])

        logger.debug(
            "split_data: total=%d bytes → %s",
            total, [len(f) for f in fragments],
        )
        return fragments

    # ── 段构建（§4.4 Q-Segment Header + payload + pad）──────────────

    def build_segment(
        self,
        payload: bytes,
        path_id: int,
        alpha: int,
        group_id: int,
        delta_pad: int = 0,
        is_last: bool = False,
        is_qec: bool = False,
    ) -> bytes:
        """
        构建完整传输段：QSegmentHeader + payload + random_padding。

        结构：[4B Header][payload][delta_pad bytes random padding]

        Args:
            payload: 分片载荷
            path_id: 子路径编号 (0-63)，写入 sub_path_id
            alpha: 加密混合比 (0-255)
            group_id: 段组编号 (0-255)
            delta_pad: 填充字节数 (0-255)
            is_last: 是否为段组最后一个段
            is_qec: 是否启用了 QEC 扩充

        Returns:
            完整段字节串
        """
        # 构建 flags
        flags = 0
        if is_qec:
            flags |= 0x02
        if is_last:
            flags |= 0x01

        header = QSegmentHeader(
            sub_path_id=path_id,
            segment_flags=flags,
            alpha=alpha,
            segment_group_id=group_id,
            delta_pad=delta_pad,
        )

        # 随机填充（模拟 QEC 扩充或对齐填充）
        if delta_pad > 0:
            padding = os.urandom(delta_pad)
        else:
            padding = b""

        segment = header.to_bytes() + payload + padding

        logger.debug(
            "build_segment: path=%d, alpha=%d, group=%d, pad=%d, "
            "payload=%d, total=%d bytes",
            path_id, alpha, group_id, delta_pad, len(payload), len(segment),
        )
        return segment

    # ── 段重组（接收端）─────────────────────────────────────────────

    def reassemble(self, segments: list[bytes]) -> bytes:
        """
        接收端重组：解析 header → 按 sub_path_id 排序 → 剥 header → 去 pad → 拼接。

        Args:
            segments: 收到的段字节串列表（每个段含 4B Header + payload + pad）

        Returns:
            重组后的原始载荷字节串
        """
        if not segments:
            return b""

        parsed: list[tuple[int, bytes]] = []
        for seg in segments:
            if len(seg) < 4:
                logger.warning("Segment too short (%d bytes), skipping", len(seg))
                continue

            header = QSegmentHeader.from_bytes(seg[:4])
            payload = seg[4:]

            # 剥离 delta_pad 尾部填充
            if header.delta_pad > 0 and header.delta_pad <= len(payload):
                payload = payload[:len(payload) - header.delta_pad]

            parsed.append((header.sub_path_id, payload))

        # 按 sub_path_id 排序后拼接
        parsed.sort(key=lambda x: x[0])
        result = b"".join(payload for _, payload in parsed)

        logger.debug(
            "reassemble: %d segments → %d bytes (path_ids: %s)",
            len(segments), len(result), [p for p, _ in parsed],
        )
        return result

    # ── α 计算（§4.4 Mode A 动态混合比）────────────────────────────

    @staticmethod
    def compute_alpha(hot_pool_level: float, B_hot: float) -> int:
        """
        根据热池水位计算 α 混合加密比例（§4.4 Mode A）。

        α 映射规则：
            - ratio ≥ 0.8 → α=255（全 S3 量子 OTP）
            - ratio ≥ 0.3 → α=int(255 × ratio)（S3+S2 混合）
            - ratio < 0.3 → α=0（全 S2 抗量子加密）

        其中 ratio = hot_pool_level / (2 × B_hot)
        （分母 2×B_hot 因为 §4.2 定义上界为 2·B_hot(ε)）

        Args:
            hot_pool_level: 当前热池水位（bits 或 bytes，与 B_hot 同单位）
            B_hot: 热缓冲下界（定理 3 鞍点解）

        Returns:
            alpha int (0-255)
        """
        if B_hot <= 0:
            # B_hot=0 表示无需缓冲，密钥永远充足
            return 255

        ratio = hot_pool_level / (2.0 * B_hot)

        if ratio >= 0.8:
            alpha = 255
        elif ratio >= 0.3:
            alpha = int(255 * ratio)
        else:
            alpha = 0

        logger.debug(
            "compute_alpha: pool=%.1f, B_hot=%.1f, ratio=%.3f → α=%d",
            hot_pool_level, B_hot, ratio, alpha,
        )
        return alpha

    # ── 段组创建（批量分片传输）─────────────────────────────────────

    def create_segment_group(
        self,
        data: bytes,
        alpha: int,
        group_id: int | None = None,
    ) -> tuple[int, list[bytes]]:
        """
        将数据拆分为 K 个分片并为每个分片构建传输段。

        Args:
            data: 待传输数据
            alpha: 加密混合比 (0-255)
            group_id: 段组编号，默认自增

        Returns:
            (group_id, list of K segments)
        """
        if group_id is None:
            group_id = self._group_counter
            self._group_counter = (self._group_counter + 1) % 256

        fragments = self.split_data(data)

        segments = []
        for i, frag in enumerate(fragments):
            is_last = (i == self.K - 1)
            seg = self.build_segment(
                payload=frag,
                path_id=i,
                alpha=alpha,
                group_id=group_id,
                is_last=is_last,
            )
            segments.append(seg)

        logger.info(
            "create_segment_group: group_id=%d, %d segments, total=%d bytes",
            group_id, len(segments), len(data),
        )
        return group_id, segments

    # ── 状态查询 ───────────────────────────────────────────────────

    def get_weights(self) -> list[float]:
        """返回当前流量分配权重副本。"""
        return list(self.weights)

    def __repr__(self) -> str:
        return (
            f"TransportLayer(K={self.K}, "
            f"weights={[f'{w:.3f}' for w in self.weights]}, "
            f"seg_payload={self.segment_payload_size})"
        )


# ── 模块自测 ───────────────────────────────────────────────────────

if __name__ == "__main__":
    import math  # needed by update_weights

    print("=" * 60)
    print("QSegmentHeader Test")
    print("=" * 60)

    h = QSegmentHeader(sub_path_id=5, segment_flags=0b10, alpha=128,
                       segment_group_id=42, delta_pad=7)
    print(f"Original:  {h}")
    raw = h.to_bytes()
    print(f"Bytes:     {raw.hex()} ({len(raw)} bytes)")
    h2 = QSegmentHeader.from_bytes(raw)
    print(f"Restored:  {h2}")
    assert h.sub_path_id == h2.sub_path_id
    assert h.alpha == h2.alpha
    assert h.segment_group_id == h2.segment_group_id
    assert h.delta_pad == h2.delta_pad
    assert h.is_qec == True
    print("✓ Round-trip OK\n")

    print("=" * 60)
    print("SegmentGroup Test")
    print("=" * 60)

    sg = SegmentGroup(group_id=0, total_segments=4)
    print(f"Initial:   {sg}")
    sg.add_segment(0)
    sg.add_segment(2)
    print(f"After 0,2: {sg}, NACK={sg.get_nack_list()}")
    assert not sg.is_complete()
    assert sg.get_nack_list() == [1, 3]
    sg.add_segment(1)
    sg.add_segment(3)
    print(f"Complete:  {sg}, NACK={sg.get_nack_list()}")
    assert sg.is_complete()
    assert sg.get_nack_list() == []
    print("✓ SegmentGroup OK\n")

    print("=" * 60)
    print("TransportLayer Test")
    print("=" * 60)

    tl = TransportLayer(K=4)
    print(f"Initial weights: {tl.get_weights()}")

    # 模拟影子价格：路径0密钥充足(λ=0.1)，路径3密钥紧张(λ=10)
    lambdas = [0.1, 1.0, 2.0, 10.0]
    tl.update_weights(lambdas)
    print(f"After λ={lambdas}: {tl.get_weights()}")
    assert abs(sum(tl.get_weights()) - 1.0) < 1e-10

    # 数据拆分
    data = b"Hello QKD Transport Protocol! " * 100  # 2900 bytes
    frags = tl.split_data(data)
    print(f"Split {len(data)} bytes → {[len(f) for f in frags]}")
    assert sum(len(f) for f in frags) == len(data)

    # 段组创建
    gid, segs = tl.create_segment_group(data, alpha=200)
    print(f"Group {gid}: {len(segs)} segments, sizes={[len(s) for s in segs]}")

    # 重组
    reassembled = tl.reassemble(segs)
    print(f"Reassembled: {len(reassembled)} bytes")
    assert reassembled == data, f"Mismatch! {len(reassembled)} vs {len(data)}"
    print("✓ Round-trip data OK")

    # α 计算
    print("\nα computation:")
    print(f"  pool=2.0*B_hot → α={TransportLayer.compute_alpha(2.0, 1.0)}")  # ratio=1.0 → 255
    print(f"  pool=1.0*B_hot → α={TransportLayer.compute_alpha(1.0, 1.0)}")  # ratio=0.5 → 127
    print(f"  pool=0.5*B_hot → α={TransportLayer.compute_alpha(0.5, 1.0)}")  # ratio=0.25 → 0
    print(f"  pool=0.0       → α={TransportLayer.compute_alpha(0.0, 1.0)}")  # ratio=0.0 → 0

    print("\n✅ All tests passed!")
