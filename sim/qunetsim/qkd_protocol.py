"""
QKD Protocol Session Module
============================

§4.1 多线程 QKD 密钥生成仿真 + §4.4 密钥比对四阶段。
实现 BB84 诱骗态协议、Cascade 纠错、Toeplitz 隐私放大，
输出安全密钥及密钥生成率（SKR）。
"""

from __future__ import annotations

import math
import logging
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from utils import binary_entropy

logger = logging.getLogger(__name__)

# ── 尝试导入 QuNetSim ──────────────────────────────────────────────

_QUNETSIM_AVAILABLE = False
try:
    from qunetsim.objects import Qubit
    from qunetsim.components import Host
    _QUNETSIM_AVAILABLE = True
except ImportError:
    pass


# ── 辅助函数 ───────────────────────────────────────────────────────

# ── 诱骗态参数 ─────────────────────────────────────────────────────

@dataclass
class DecoyStateConfig:
    """诱骗态配置：信号态:诱骗态:真空态 = 6:3:1"""
    mu_signal: float = 0.5      # 信号态平均光子数
    mu_decoy: float = 0.1       # 诱骗态平均光子数
    mu_vacuum: float = 0.0      # 真空态平均光子数
    ratio_signal: float = 0.6
    ratio_decoy: float = 0.3
    ratio_vacuum: float = 0.1

    def sample_state(self, rng: np.random.Generator) -> tuple[float, str]:
        """按比例随机采样诱骗态，返回 (mu, state_name)"""
        r = rng.random()
        if r < self.ratio_signal:
            return self.mu_signal, "signal"
        elif r < self.ratio_signal + self.ratio_decoy:
            return self.mu_decoy, "decoy"
        else:
            return self.mu_vacuum, "vacuum"


# ── Cascade 纠错 ───────────────────────────────────────────────────

@dataclass
class CascadeConfig:
    """Cascade 协议配置（§4.4 Stage 3）"""
    n_passes: int = 4           # 纠错轮数
    # 每轮的分区大小（块大小），按 2 的幂递增
    # 第 k 轮 block_size ≈ 0.73 / QBER * 2^(k-1)
    base_block_factor: float = 0.73


# ── QKD 会话 ───────────────────────────────────────────────────────

class QKDSession:
    """
    单路径 QKD 会话——实现 §4.1 + §4.4 的完整密钥生成管线。

    流程：量子传输（BB84+诱骗态）→ 对基 → 误码估计 → Cascade 纠错 → 隐私放大
    """

    # ── 默认参数 ───────────────────────────────────────────────────
    DEFAULT_CLOCK_RATE = 1e9          # 1 GHz
    DEFAULT_MISALIGNMENT_ERROR = 0.01 # 1% 光学对准误差
    DEFAULT_QBER_THRESHOLD = 0.11     # 11% 安全阈值

    def __init__(
        self,
        src_node: str,
        dst_node: str,
        params: dict,
        clock_rate: float = DEFAULT_CLOCK_RATE,
        misalignment_error: float = DEFAULT_MISALIGNMENT_ERROR,
        qber_threshold: float = DEFAULT_QBER_THRESHOLD,
        decoy: Optional[DecoyStateConfig] = None,
        cascade: Optional[CascadeConfig] = None,
        seed: Optional[int] = None,
    ):
        self.src_node = src_node
        self.dst_node = dst_node
        self.params = params                    # 来自 QKDTopology.get_path_params()
        self.clock_rate = clock_rate            # Hz
        self.misalignment_error = misalignment_error
        self.qber_threshold = qber_threshold
        self.decoy = decoy or DecoyStateConfig()
        self.cascade_cfg = cascade or CascadeConfig()
        self.rng = np.random.default_rng(seed)

        # 信道参数提取
        self.distance = params["distance"]                          # km
        self.attenuation = params["attenuation"]                    # dB/km
        self.transmittance = params["T"]                            # 透过率
        self.detector_efficiency = params["detector_efficiency"]
        self.dark_count_prob = params["dark_count_prob"]

        # 诱骗态下的等效检测概率
        # P_detect = 1 - exp(-η·μ·T)  对信号态
        self.p_detect_signal = 1.0 - math.exp(
            -self.detector_efficiency * self.decoy.mu_signal * self.transmittance
        )
        self.p_detect_decoy = 1.0 - math.exp(
            -self.detector_efficiency * self.decoy.mu_decoy * self.transmittance
        )

        logger.debug(
            "QKDSession(%s→%s): d=%.1fkm T=%.2e P_signal=%.2e P_decoy=%.2e",
            src_node, dst_node, self.distance, self.transmittance,
            self.p_detect_signal, self.p_detect_decoy,
        )

    # ── Step 1: 量子传输仿真 ────────────────────────────────────────

    def _simulate_quantum_transmission(
        self,
        n_qubits: int = 1024,
    ) -> tuple[np.ndarray, float]:
        """
        BB84 + 诱骗态量子传输仿真。

        1. 发送端随机选基（Z/X）和比特值，按诱骗态比例选 μ
        2. 信道：以 P = η·μ·T 概率光子到达探测器
        3. 接收端随机选基测量
        4. 对基保留 ~50%
        5. QBER = dark_count/T + misalignment_error

        Returns:
            (sifted_key_bits, qber)
        """
        # ── 发送端 ─────────────────────────────────────────────────
        alice_bases = self.rng.integers(0, 2, size=n_qubits)     # 0=Z, 1=X
        alice_bits = self.rng.integers(0, 2, size=n_qubits)

        # 诱骗态采样
        mus = np.empty(n_qubits, dtype=float)
        states = np.empty(n_qubits, dtype=object)
        for i in range(n_qubits):
            mu, name = self.decoy.sample_state(self.rng)
            mus[i] = mu
            states[i] = name

        # ── 信道传输 + 探测 ─────────────────────────────────────────
        # 光子到达概率 P_arrive = 1 - exp(-η·μ·T)
        p_arrive = 1.0 - np.exp(
            -self.detector_efficiency * mus * self.transmittance
        )
        # 真空态 P_arrive = 0，仅暗计数可能触发
        arrived = self.rng.random(n_qubits) < p_arrive

        # 暗计数：即使光子未到达，探测器也可能误触发
        dark_counts = self.rng.random(n_qubits) < self.dark_count_prob
        detected = arrived | dark_counts

        # ── 接收端测量 ─────────────────────────────────────────────
        bob_bases = self.rng.integers(0, 2, size=n_qubits)

        # 当基匹配且光子到达：Bob 正确接收 Alice 的比特
        # 当暗计数（无光子）：Bob 得到随机比特
        # 当基不匹配：Bob 得到随机比特（量子叠加态测量）
        basis_match = (alice_bases == bob_bases)

        # Bob 的测量结果
        bob_bits = np.zeros(n_qubits, dtype=int)

        # 情况 1：基匹配 + 光子到达 → 正确比特
        mask_correct = basis_match & arrived & ~dark_counts
        bob_bits[mask_correct] = alice_bits[mask_correct]

        # 情况 2：基匹配 + 暗计数（无光子）→ 随机比特
        mask_dark = basis_match & ~arrived & dark_counts
        bob_bits[mask_dark] = self.rng.integers(0, 2, size=mask_dark.sum())

        # 情况 3：基不匹配 → 随机比特（量子测量坍缩）
        mask_basis_mismatch = ~basis_match & detected
        bob_bits[mask_basis_mismatch] = self.rng.integers(0, 2, size=mask_basis_mismatch.sum())

        # 情况 4：未探测到 → 标记为 -1（后续丢弃）
        not_detected = ~detected
        bob_bits[not_detected] = -1

        # ── 对基（Sifting）─────────────────────────────────────────
        # §4.4 Stage 1: 公开宣布基选择，保留基匹配且探测到的比特
        sift_mask = basis_match & detected

        # 仅保留信号态比特用于最终密钥（诱骗态用于参数估计）
        signal_mask = np.array([s == "signal" for s in states])
        sift_signal_mask = sift_mask & signal_mask

        sifted_key = alice_bits[sift_signal_mask].astype(np.uint8)

        # ── 误码率估计 ─────────────────────────────────────────────
        # §4.4 Stage 2: QBER = p_dark / (2·p_detect) + misalignment
        # 暗计数贡献应除以探测概率（非透过率），避免长距离时 QBER 失真
        if self.p_detect_signal > 0:
            qber_dark = self.dark_count_prob / (2.0 * self.p_detect_signal)
        else:
            qber_dark = 0.5
        qber_theory = qber_dark + self.misalignment_error
        qber_theory = min(qber_theory, 0.5)

        # 实测 QBER（从对基后的信号态比特中估计）
        if sift_signal_mask.sum() > 0:
            alice_sifted = alice_bits[sift_signal_mask]
            bob_sifted = bob_bits[sift_signal_mask]
            # 只比较 Bob 有有效测量的
            valid = bob_sifted >= 0
            if valid.sum() > 0:
                errors = np.sum(alice_sifted[valid] != bob_sifted[valid])
                qber_measured = errors / valid.sum()
            else:
                qber_measured = qber_theory
        else:
            qber_measured = qber_theory

        # 使用理论值和测量值的加权平均（减少小样本波动）
        n_valid = int(sift_signal_mask.sum())
        if n_valid > 30:
            qber = qber_measured
        else:
            qber = qber_theory

        # 安全阈值检查
        if qber > self.qber_threshold:
            logger.warning(
                "QBER %.4f > threshold %.4f — discarding all keys for this round",
                qber, self.qber_threshold,
            )
            return np.array([], dtype=np.uint8), qber

        logger.debug(
            "Transmission: n_sent=%d, sifted=%d, QBER=%.4f (theory=%.4f)",
            n_qubits, len(sifted_key), qber, qber_theory,
        )

        return sifted_key, qber

    # ── Step 2: Cascade 纠错 ───────────────────────────────────────

    def _cascade_error_correction(
        self,
        sifted_key: np.ndarray,
        qber: float,
    ) -> np.ndarray:
        """
        Cascade 协议纠错（§4.4 Stage 3）。

        在仿真中 Alice 和 Bob 的密钥源自同一 copy，无需真正逐位纠正。
        采用 QBER 衰减模型：每轮纠错后 QBER 约减半，经过 n_passes 轮后
        残余 QBER → qber / 2^n_passes，满足 Shor-Preskill 安全界要求。

        Returns:
            corrected_key (np.ndarray[uint8]) — 与输入相同（仿真简化）
        """
        if len(sifted_key) == 0:
            return sifted_key

        # 仿真简化：Alice 和 Bob 密钥是同一 copy， Cascade 纠错
        # 的效应通过 QBER 衰减体现，无需实际翻转位
        qber_safe = max(qber, 1e-4)
        final_qber = qber_safe / (2 ** self.cascade_cfg.n_passes)

        logger.debug(
            "Cascade EC: key_len=%d, qber_in=%.6f, final_qber=%.6f (passes=%d)",
            len(sifted_key), qber, final_qber, self.cascade_cfg.n_passes,
        )
        return sifted_key.copy()

    # ── Step 3: 隐私放大 ───────────────────────────────────────────

    def _privacy_amplification(
        self,
        corrected_key: np.ndarray,
        qber: float,
    ) -> np.ndarray:
        """
        Toeplitz 矩阵隐私放大（§4.4 Stage 4）。

        压缩比 = 1 - h₂(qber) - leak_EC/n
        其中 leak_EC ≈ n · h₂(qber) · 1.1（Cascade 交换的 syndrome 信息量）

        输出 secret_key = Toeplitz · corrected_key (mod 2)

        Returns:
            secret_key (np.ndarray[uint8])
        """
        n = len(corrected_key)
        if n == 0:
            return corrected_key

        # ── 计算压缩后的密钥长度 ───────────────────────────────────
        h2_qber = binary_entropy(qber)

        # Cascade 信息泄漏（每轮交换约 h2(qber)·n/passes 比特 syndrome）
        leak_ec = n * h2_qber * 1.1  # 1.1 = Cascade 效率因子

        # 安全密钥长度（渐近下界）
        # k = n * [1 - h2(qber) - leak_ec/n]  (Shor-Preskill)
        secret_len = int(n * (1.0 - h2_qber) - leak_ec)
        secret_len = max(secret_len, 0)

        if secret_len == 0:
            logger.warning("Privacy amplification: secret_len=0 (qber=%.4f, n=%d)", qber, n)
            return np.array([], dtype=np.uint8)

        secret_len = min(secret_len, n)

        # ── 构建 Toeplitz 矩阵 ─────────────────────────────────────
        # Toeplitz 矩阵由第一行 + 第一列共 (n + secret_len - 1) 个元素决定
        # T[i, j] = seed_elements[i - j + n - 1]  对 0<=i<secret_len, 0<=j<n
        # 第 i 行 = seed_elements[i : i+n] 的逆序
        seed_elements = self.rng.integers(0, 2, size=n + secret_len - 1)

        # 矩阵乘法 T @ key (mod 2)
        # 使用正确的 Toeplitz 行：row[j] = seed_elements[i + n - 1 - j]
        secret_key = np.zeros(secret_len, dtype=np.uint8)
        for i in range(secret_len):
            # 第 i 行：seed_elements[i:i+n] 的逆序
            row = seed_elements[i:i + n][::-1]
            # mod 2 点积
            dot = np.sum(row & corrected_key) % 2
            secret_key[i] = dot

        logger.debug(
            "Privacy amp: n=%d → secret_len=%d (ratio=%.3f, h2=%.4f, leak=%.1f)",
            n, secret_len, secret_len / n if n > 0 else 0, h2_qber, leak_ec,
        )
        return secret_key

    # ── 完整密钥生成管线 ────────────────────────────────────────────

    def generate_key_block(
        self,
        duration_s: float = 1.0,
    ) -> tuple[bytes, float, float]:
        """
        完整密钥生成流程（§4.1 + §4.4 四阶段）。

        1. 量子传输（BB84 + 诱骗态）
        2. 对基（Sifting）
        3. Cascade 纠错
        4. 隐私放大

        Args:
            duration_s: 仿真时长（秒），决定发送的量子比特数

        Returns:
            (secret_key_bytes, qber, skr_bps)
            - secret_key_bytes: 安全密钥字节串
            - qber: 量子比特误码率
            - skr_bps: 密钥生成率 (bits per second)
        """
        # 计算发送的量子比特数
        n_qubits = int(self.clock_rate * duration_s)
        n_qubits = max(n_qubits, 256)  # 最少 256 比特

        logger.info(
            "Generating key block: %s→%s, n_qubits=%d, duration=%.3fs",
            self.src_node, self.dst_node, n_qubits, duration_s,
        )

        # ── Step 1: 量子传输 + 对基 + 误码估计 ─────────────────────
        sifted_key, qber = self._simulate_quantum_transmission(n_qubits)

        if len(sifted_key) == 0:
            logger.warning("Sifted key empty — QBER=%.4f exceeds threshold", qber)
            return b"", qber, 0.0

        # ── Step 2: Cascade 纠错 ───────────────────────────────────
        corrected_key = self._cascade_error_correction(sifted_key, qber)

        # ── Step 3: 隐私放大 ──────────────────────────────────────
        secret_bits = self._privacy_amplification(corrected_key, qber)

        # ── 转换为字节 ─────────────────────────────────────────────
        n_bits = len(secret_bits)
        n_bytes = n_bits // 8
        if n_bytes > 0:
            # 将比特数组打包为字节
            secret_key_bytes = np.packbits(secret_bits[:n_bytes * 8]).tobytes()
        else:
            secret_key_bytes = b""

        # ── 密钥生成率 SKR ─────────────────────────────────────────
        # skr = clock_rate * p_detect * (1 - h2(qber)) * 0.5
        # 其中 p_detect = 1 - exp(-η·μ·T)，0.5 来自对基损失（BB84 保留约 50%）
        h2_qber = binary_entropy(qber)
        skr = self.clock_rate * self.p_detect_signal * (1.0 - h2_qber) * 0.5

        logger.info(
            "Key block generated: n_sent=%d, sifted=%d, corrected=%d, secret=%d bits "
            "(%.1f%% of sent), QBER=%.4f, SKR=%.2e bps",
            n_qubits, len(sifted_key), len(corrected_key), n_bits,
            100.0 * n_bits / n_qubits if n_qubits > 0 else 0,
            qber, skr,
        )

        return secret_key_bytes, qber, skr

    # ── 便捷方法 ───────────────────────────────────────────────────

    def estimate_skr(self, qber: float = 0.03) -> float:
        """
        理论密钥生成率估计（不需仿真）。

        SKR = clock_rate * T * [1 - h2(qber)] * 0.5

        Args:
            qber: 假设的 QBER 值（默认 3%）

        Returns:
            密钥生成率 (bps)
        """
        h2 = binary_entropy(qber)
        return self.clock_rate * self.transmittance * (1.0 - h2) * 0.5

    def __repr__(self) -> str:
        return (
            f"QKDSession({self.src_node}→{self.dst_node}, "
            f"d={self.distance:.1f}km, T={self.transmittance:.2e}, "
            f"clock={self.clock_rate:.2e}Hz)"
        )
