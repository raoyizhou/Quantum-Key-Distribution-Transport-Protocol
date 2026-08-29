"""
QKD Network Topology Module
===========================

§3.1 节点不相交多路径拓扑构建。
基于 QuNetSim 的 Network API 构建 K 条独立路径，每条路径包含可信中继节点链。
若 QuNetSim 未安装，回退到纯 Python dict 模拟拓扑。
"""

from __future__ import annotations

import math
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# ── 尝试导入 QuNetSim ──────────────────────────────────────────────

_QUNETSIM_AVAILABLE = False
try:
    from qunetsim.components import Host, Network
    from qunetsim.objects import Qubit
    _QUNETSIM_AVAILABLE = True
    logger.info("QuNetSim detected — using full network backend.")
except ImportError:
    logger.info("QuNetSim not installed — falling back to pure-Python topology simulation.")


# ── 数据类 ─────────────────────────────────────────────────────────

@dataclass
class NodeInfo:
    """节点元数据"""
    host_id: str
    position: int                    # 在链路中的位置索引 (0 = source, hops = destination)
    relay_name: Optional[str] = None # alice / relay_1 / ... / bob


@dataclass
class ChannelParams:
    """单条量子信道物理参数"""
    path_id: int                     # 全局路径编号 0 .. K*hops-1
    hop_index: int                   # 跳段索引 0 .. hops-1
    fiber_index: int                 # 同一跳段内的光纤编号 0 .. K-1
    distance_km: float
    attenuation_db_per_km: float
    dark_count_prob: float
    detector_efficiency: float
    # 派生量
    total_attenuation_db: float = 0.0
    transmittance: float = 0.0

    def __post_init__(self):
        self.total_attenuation_db = self.attenuation_db_per_km * self.distance_km
        # T = 10^(-α·d / 10)  其中 α 单位 dB/km, d 单位 km
        self.transmittance = 10 ** (-self.total_attenuation_db / 10.0)


# ── 拓扑类 ─────────────────────────────────────────────────────────

class QKDTopology:
    """
    节点不相交多路径拓扑（§3.1 Definition 1）。

    构建 hops+1 个节点（alice → relay_1 → ... → bob），
    每对相邻节点之间部署 K 条独立量子信道 + K 条经典信道。
    全局路径编号 path_id = hop_index * K + fiber_index，共 K × hops 条。
    """

    # 默认物理参数
    DEFAULT_ATTENUATION = 0.2        # dB/km (标准单模光纤)
    DEFAULT_DARK_COUNT = 1e-6        # 暗计数概率
    DEFAULT_DETECTOR_EFFICIENCY = 0.3

    def __init__(
        self,
        K: int = 4,
        hops: int = 3,
        distance_per_hop_km: float = 30.0,
        attenuation_db_per_km: float = DEFAULT_ATTENUATION,
        dark_count_prob: float = DEFAULT_DARK_COUNT,
        detector_efficiency: float = DEFAULT_DETECTOR_EFFICIENCY,
    ):
        self.K = K
        self.hops = hops
        self.distance_per_hop_km = distance_per_hop_km
        self.attenuation_db_per_km = attenuation_db_per_km
        self.dark_count_prob = dark_count_prob
        self.detector_efficiency = detector_efficiency

        # ── 构建节点 ───────────────────────────────────────────────
        self.nodes: list[NodeInfo] = []
        node_names = ["alice"] + [f"relay_{i}" for i in range(1, hops)] + ["bob"]
        for idx, name in enumerate(node_names):
            self.nodes.append(NodeInfo(
                host_id=name,
                position=idx,
                relay_name=name,
            ))

        # ── 构建信道 ───────────────────────────────────────────────
        # channels[path_id] = ChannelParams
        self.channels: dict[int, ChannelParams] = {}
        path_id_counter = 0
        for hop_idx in range(hops):
            for fiber_idx in range(K):
                ch = ChannelParams(
                    path_id=path_id_counter,
                    hop_index=hop_idx,
                    fiber_index=fiber_idx,
                    distance_km=distance_per_hop_km,
                    attenuation_db_per_km=attenuation_db_per_km,
                    dark_count_prob=dark_count_prob,
                    detector_efficiency=detector_efficiency,
                )
                self.channels[path_id_counter] = ch
                path_id_counter += 1

        # ── QuNetSim 后端（可选）────────────────────────────────────
        self._qnet_network: Optional[Network] = None
        self._qnet_hosts: dict[str, Host] = {}
        if _QUNETSIM_AVAILABLE:
            self._build_qunetsim_backend()

        logger.info(
            "QKDTopology initialised: K=%d, hops=%d, nodes=%d, channels=%d, "
            "distance/hop=%.1f km, QuNetSim=%s",
            K, hops, len(self.nodes), len(self.channels),
            distance_per_hop_km, _QUNETSIM_AVAILABLE,
        )

    # ── QuNetSim 后端构建 ───────────────────────────────────────────

    def _build_qunetsim_backend(self) -> None:
        """用 QuNetSim Network / Host API 搭建底层网络拓扑。"""
        net = Network.get_instance()
        net.start()

        hosts: dict[str, Host] = {}
        for node in self.nodes:
            h = Host(node.host_id)
            h.start()
            hosts[node.host_id] = h
            net.add_host(h)

        # 为每对相邻节点添加 K 条量子信道 + K 条经典信道
        for hop_idx in range(self.hops):
            src_name = self.nodes[hop_idx].host_id
            dst_name = self.nodes[hop_idx + 1].host_id
            for fiber_idx in range(self.K):
                # QuNetSim 的 add_connection 接受 channel_name 区分
                q_channel = f"q_{hop_idx}_{fiber_idx}"
                c_channel = f"c_{hop_idx}_{fiber_idx}"
                hosts[src_name].add_connection(
                    dst_name,
                    q_channel_name=q_channel,
                    c_channel_name=c_channel,
                )
                hosts[dst_name].add_connection(
                    src_name,
                    q_channel_name=q_channel,
                    c_channel_name=c_channel,
                )

        self._qnet_network = net
        self._qnet_hosts = hosts

    # ── 公共接口 ───────────────────────────────────────────────────

    def get_all_paths(self) -> list[tuple[str, str, int]]:
        """
        返回所有 (src, dst, path_id) 三元组列表。

        每条路径对应一跳的一段光纤（而非端到端路径），
        端到端路径由多跳串联（§4.6.1 XOR relay）组合而成。
        """
        result: list[tuple[str, str, int]] = []
        for path_id, ch in self.channels.items():
            src = self.nodes[ch.hop_index].host_id
            dst = self.nodes[ch.hop_index + 1].host_id
            result.append((src, dst, path_id))
        return result

    def get_path_params(self, path_id: int) -> dict:
        """
        返回指定 path_id 的信道参数字典。

        Returns:
            dict with keys:
                path_id, hop_index, fiber_index, distance (km),
                attenuation (dB/km), total_attenuation (dB),
                T (transmittance), detector_efficiency, dark_count_prob
        """
        if path_id not in self.channels:
            raise KeyError(f"path_id {path_id} not found (valid: 0..{len(self.channels)-1})")
        ch = self.channels[path_id]
        return {
            "path_id": ch.path_id,
            "hop_index": ch.hop_index,
            "fiber_index": ch.fiber_index,
            "distance": ch.distance_km,
            "attenuation": ch.attenuation_db_per_km,
            "total_attenuation": ch.total_attenuation_db,
            "T": ch.transmittance,
            "detector_efficiency": ch.detector_efficiency,
            "dark_count_prob": ch.dark_count_prob,
        }

    def get_total_paths(self) -> int:
        """返回总路径数 = K × hops"""
        return len(self.channels)

    def get_node(self, position: int) -> NodeInfo:
        """按位置索引返回节点信息。"""
        if 0 <= position < len(self.nodes):
            return self.nodes[position]
        raise IndexError(f"position {position} out of range (0..{len(self.nodes)-1})")

    def get_node_by_name(self, name: str) -> NodeInfo:
        """按名称返回节点信息。"""
        for n in self.nodes:
            if n.host_id == name:
                return n
        raise KeyError(f"node '{name}' not found")

    def get_hop_channels(self, hop_index: int) -> list[ChannelParams]:
        """返回指定跳段的 K 条信道参数。"""
        return [ch for ch in self.channels.values() if ch.hop_index == hop_index]

    def summary(self) -> str:
        """返回拓扑可读摘要字符串。"""
        lines = [
            f"QKDTopology(K={self.K}, hops={self.hops})",
            f"  Nodes ({len(self.nodes)}):",
        ]
        for n in self.nodes:
            lines.append(f"    [{n.position}] {n.host_id}")
        lines.append(f"  Channels ({self.get_total_paths()}):")
        for pid, ch in self.channels.items():
            lines.append(
                f"    path_id={pid}  hop={ch.hop_index} fiber={ch.fiber_index}  "
                f"d={ch.distance_km:.1f}km  T={ch.transmittance:.6f}  "
                f"atten={ch.total_attenuation_db:.2f}dB"
            )
        return "\n".join(lines)

    def shutdown(self) -> None:
        """关闭 QuNetSim 网络（若已启动）。"""
        if self._qnet_network is not None:
            self._qnet_network.stop()
            self._qnet_network = None
            self._qnet_hosts.clear()
            logger.info("QuNetSim network stopped.")
