#!/usr/bin/env python
"""
QKD Transport Protocol — Multi-Scenario Simulation Runner
==========================================================

§4-§5 完整协议栈仿真：拓扑 → 密钥生成 → 热池 → 冷池 → WDM →
多地址轮转 → 延迟检测 → 攻击注入 → 中断判定。

Usage:
    python run_simulation.py --K 4 --hops 3 --duration 3600 --attack none
    python run_simulation.py --attack dos --duration 7200 --alpha 1.5
    python run_simulation.py --attack combined --output results_attack.json
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from typing import Optional

import numpy as np

# ── 同包导入 ───────────────────────────────────────────────────────
# 确保能从 sim/qunetsim/ 目录直接运行
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from qkd_network import QKDTopology
from qkd_protocol import QKDSession
from transport_layer import TransportLayer
from hot_pool import HotPool, HotPoolManager
from cold_pool import ColdPool
from wdm_control import WDMController
from address_rotation import AddressPool, DoSAttacker
from delay_detection import DelayMonitor

logger = logging.getLogger("qkd_sim")


# ════════════════════════════════════════════════════════════════════
#  Simulation Runner
# ════════════════════════════════════════════════════════════════════

class SimulationRunner:
    """完整 QKD 传输协议仿真运行器。"""

    def __init__(self, args):
        self.args = args
        self.rng = np.random.default_rng(args.seed)

        # ── 1. 初始化所有模块 ───────────────────────────────────────

        # 拓扑
        self.topology = QKDTopology(
            K=args.K,
            hops=args.hops,
            distance_per_hop_km=30.0,
        )

        # 热池管理器
        B_hot = 1_000_000  # bits
        G_i = 10_000       # bits/s
        self.B_hot = B_hot
        self.G_i = G_i
        self.hot_mgr = HotPoolManager(
            K=args.K,
            hops=args.hops,
            B_hot=B_hot,
            G_i=G_i,
            seed=args.seed,
            pareto_shape=args.pareto_shape,
        )

        # 冷池
        self.cold_pool = ColdPool(B_hot=B_hot)

        # WDM 控制器（每跳一个）
        self.wdm_controllers: list[WDMController] = [
            WDMController(N_qkd=8, N_reduce=3, theta_high_ratio=0.8, theta_low_ratio=0.3)
            for _ in range(args.hops)
        ]

        # 传输层
        self.transport = TransportLayer(K=args.K)

        # 地址池（每跳一个中继站）
        self.address_pools: list[AddressPool] = [
            AddressPool(relay_id=f"relay_{h}", N=16)
            for h in range(args.hops)
        ]

        # 延迟检测器（每条量子信道一个）
        self.delay_monitors: dict[int, DelayMonitor] = {}
        for path_id in range(self.topology.get_total_paths()):
            self.delay_monitors[path_id] = DelayMonitor(
                path_id=path_id,
                fiber_length_km=30.0,
            )

        # QKD 会话（每条量子信道一个）
        self.sessions: dict[int, QKDSession] = {}
        all_paths = self.topology.get_all_paths()
        for src, dst, path_id in all_paths:
            params = self.topology.get_path_params(path_id)
            self.sessions[path_id] = QKDSession(
                src_node=src,
                dst_node=dst,
                params=params,
                seed=args.seed + path_id,
            )

        # 攻击者（若启用）
        self.attacker: Optional[DoSAttacker] = None
        if args.attack in ("dos", "combined"):
            self.attacker = DoSAttacker(attack_type="random", rng=self.rng)

        # 仿真状态
        self.events: list[dict] = []
        self.interruption_time: Optional[float] = None
        self.total_depletions: int = 0
        self.wdm_mode_changes: int = 0
        self.alpha_values: list[int] = []
        self.current_alpha: int = 255

        logger.info(
            "SimulationRunner initialised: K=%d, hops=%d, duration=%ds, attack=%s",
            args.K, args.hops, args.duration, args.attack,
        )

    def run(self) -> dict:
        """执行仿真主循环。"""
        args = self.args
        T_hop: float = args.t_hop  # 地址轮转周期（秒）
        dt: float = 1.0            # 仿真步长（秒）

        logger.info("=== Simulation started ===")

        for t in range(args.duration):
            # ── a. 所有 QKD 会话生成密钥 ─────────────────────────────
            # 使用 SKR 公式快速估算，而非逐比特 BB84 仿真
            for path_id in range(self.topology.get_total_paths()):
                hop_idx = self.topology.channels[path_id].hop_index
                wdm = self.wdm_controllers[hop_idx]

                # WDM 速率倍率
                if wdm.current_mode == "power":
                    rate_mult = 1.25
                elif wdm.current_mode == "throttling":
                    rate_mult = 0.625
                else:
                    rate_mult = 1.0

                # 用 SKR 公式估算密钥生成量（而非逐比特仿真）
                session = self.sessions[path_id]
                qber_est = 0.03  # 假设 3% QBER（正常链路）
                # 若该路径被标记不可信，跳过密钥生成
                if self.delay_monitors[path_id].is_untrusted():
                    key_bits = 0
                else:
                    skr = session.estimate_skr(qber=qber_est) * rate_mult
                    key_bits = int(skr * dt)

                # 密钥入热池
                pool = self.hot_mgr.get_pool(
                    path=path_id % args.K,
                    hop=hop_idx,
                )
                pool.F_hot = min(pool.F_hot + key_bits, float(pool.B_hot))

            # ── b. 计算 α 混合加密比例 ───────────────────────────────
            F_min = self.hot_mgr.get_min_level()
            alpha = self.transport.compute_alpha(F_min, self.B_hot)
            self.current_alpha = alpha
            self.alpha_values.append(alpha)

            # ── c. 热池消费 ──────────────────────────────────────────
            for (path, hop), pool in self.hot_mgr.pools.items():
                path_id = hop * args.K + path
                was_depleted = pool.is_depleted()
                consumed = pool.consume(dt=dt, alpha=alpha)
                # 仅当 pool 从非枯竭→枯竭的转换时才计数
                if pool.is_depleted() and not was_depleted:
                    self.total_depletions += 1

            # ── d. 冷池补充 ──────────────────────────────────────────
            # 每步仅补充最枯竭的一个池，避免冷池快速耗尽
            most_depleted = None
            most_depleted_level = float('inf')
            for (path, hop), pool in self.hot_mgr.pools.items():
                if pool.F_hot < 0.1 * self.B_hot and pool.F_hot < most_depleted_level:
                    most_depleted = pool
                    most_depleted_level = pool.F_hot
            if most_depleted is not None:
                # 补充到 50% 水位（而非固定 0.5×B_hot）
                target = 0.5 * self.B_hot
                need = max(target - most_depleted.F_hot, 0)
                if need > 0:
                    refill = self.cold_pool.transfer_to_hot(need, t=float(t))
                    most_depleted.F_hot += refill

            # ── e. WDM 模式评估 ──────────────────────────────────────
            for hop_idx in range(args.hops):
                wdm = self.wdm_controllers[hop_idx]
                F_total_hop = self.hot_mgr.global_level(hop_idx)
                B_total_hop = self.B_hot * args.K
                new_mode = wdm.evaluate_mode(F_total_hop, B_total_hop)
                old_mode = wdm.current_mode
                rate_mult = wdm.apply_mode(new_mode, t=float(t), F_total=F_total_hop)
                if old_mode != new_mode:
                    self.wdm_mode_changes += 1

            # ── f. 地址轮转（每 T_hop=2s）─────────────────────────────
            if t % T_hop == 0:
                seq = t // T_hop
                for ap in self.address_pools:
                    ap.rotate(t=float(t), seq_number=seq)

            # ── g. 攻击注入 ──────────────────────────────────────────
            attack_events = [] if args.attack != "none" else None
            if args.attack in ("delay", "combined"):
                # 随机选一条路径进行拦截-重发
                target_path = int(self.rng.integers(0, args.K * args.hops))
                dm = self.delay_monitors[target_path]
                d_attack = dm.simulate_intercept_resend(t=float(t))
                attack_events.append({"type": "delay", "path": target_path, "d": d_attack})

            if args.attack in ("dos", "combined"):
                if self.attacker is not None:
                    result = self.attacker.attack(self.address_pools, t=float(t))
                    attack_events.append({"type": "dos", "result": {k: list(v) for k, v in result.items()}})

            # ── h. 延迟检测 ──────────────────────────────────────────
            for path_id, dm in self.delay_monitors.items():
                if attack_events is not None:
                    # 检查该路径是否被延迟攻击
                    attacked = False
                    for ae in attack_events:
                        if ae.get("path") == path_id and ae["type"] == "delay":
                            dm.check_delay(ae["d"], t=float(t))
                            attacked = True
                            break
                    if not attacked:
                        d_normal = dm.simulate_normal_transmission(t=float(t))
                        dm.check_delay(d_normal, t=float(t))
                else:
                    d_normal = dm.simulate_normal_transmission(t=float(t))
                    dm.check_delay(d_normal, t=float(t))

            # ── i. 中断检测 ──────────────────────────────────────────
            interrupted = self.cold_pool.check_interruption(self.hot_mgr)

            # ── j. 记录事件 ──────────────────────────────────────────
            F_hot_levels = []
            for hop in range(args.hops):
                for path in range(args.K):
                    p = self.hot_mgr.get_pool(path, hop)
                    F_hot_levels.append(round(p.F_hot, 1))

            event = {
                "t": t,
                "F_hot_levels": F_hot_levels,
                "F_global": round(self.hot_mgr.get_min_level(), 1),
                "Q_cold": round(self.cold_pool.Q_cold, 1),
                "wdm_modes": [w.current_mode for w in self.wdm_controllers],
                "alpha": alpha,
                "interrupted": interrupted,
                "depletions": self.total_depletions,
                "cold_util": round(self.cold_pool.utilization(), 6),
            }
            if attack_events is not None:
                event["attacks"] = attack_events
            self.events.append(event)

            # ── k. 中断处理 ──────────────────────────────────────────
            if interrupted:
                self.interruption_time = t
                logger.critical("=== INTERRUPTION at t=%d ===", t)
                break

            # ── l. 每 60s 打印状态 ───────────────────────────────────
            if t > 0 and t % 60 == 0:
                logger.info(
                    "[t=%4d] F_min=%.0f, Q_cold=%.0f (%.2f%%), "
                    "mode=%s, α=%d, depletions=%d, hit_rate=%.3f",
                    t,
                    self.hot_mgr.get_min_level(),
                    self.cold_pool.Q_cold,
                    self.cold_pool.utilization() * 100,
                    self.wdm_controllers[0].current_mode,
                    alpha,
                    self.total_depletions,
                    self.address_pools[0].hit_rate(),
                )

        # ── 3. 汇总结果 ─────────────────────────────────────────────
        total_time = len(self.events)
        addr_hit_rate = self.attacker.get_hit_rate() if self.attacker else 0.0

        results = {
            "params": {
                "K": args.K,
                "hops": args.hops,
                "duration": args.duration,
                "attack": args.attack,
                "alpha_pareto": args.pareto_shape,
                "seed": args.seed,
                "B_hot": self.B_hot,
                "G_i": self.G_i,
            },
            "events": self.events,
            "summary": {
                "total_time_simulated": total_time,
                "interruption_time": self.interruption_time,
                "total_depletions": self.total_depletions,
                "cold_pool_utilization": self.cold_pool.utilization(),
                "cold_pool_remaining": self.cold_pool.Q_cold,
                "wdm_mode_changes": self.wdm_mode_changes,
                "address_hit_rate": float(addr_hit_rate),
                "avg_alpha": float(np.mean(self.alpha_values)) if self.alpha_values else 0.0,
                "min_F_hot": float(min(e["F_global"] for e in self.events)) if self.events else 0.0,
            },
        }

        return results


# ════════════════════════════════════════════════════════════════════
#  CLI Entry Point
# ════════════════════════════════════════════════════════════════════

def setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def main():
    parser = argparse.ArgumentParser(
        description="QKD Transport Protocol — Multi-Scenario Simulation Runner",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--K", type=int, default=4, help="并行路径数")
    parser.add_argument("--hops", type=int, default=3, help="中继跳数")
    parser.add_argument("--duration", type=int, default=3600, help="仿真时长（秒）")
    parser.add_argument(
        "--attack", type=str, default="none",
        choices=["none", "delay", "dos", "combined"],
        help="攻击类型",
    )
    parser.add_argument("--pareto-shape", type=float, default=1.5, help="Pareto 尾指数")
    parser.add_argument("--output", type=str, default="results.json", help="输出文件")
    parser.add_argument("--t-hop", type=float, default=2.0, help="地址轮转周期（秒）")
    parser.add_argument("--seed", type=int, default=42, help="随机种子")
    parser.add_argument("-v", "--verbose", action="store_true", help="详细日志")

    args = parser.parse_args()
    setup_logging(args.verbose)

    logger.info("=" * 60)
    logger.info("QKD Transport Protocol Simulation")
    logger.info("=" * 60)
    logger.info(
        "K=%d, hops=%d, duration=%ds, attack=%s, alpha=%.1f, seed=%d",
        args.K, args.hops, args.duration, args.attack, args.pareto_shape, args.seed,
    )
    logger.info("=" * 60)

    t_start = time.time()
    runner = SimulationRunner(args)
    results = runner.run()
    t_elapsed = time.time() - t_start

    # 输出 JSON
    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), args.output)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False, default=str)

    # 打印摘要
    print("\n" + "=" * 60)
    print("SIMULATION COMPLETE")
    print("=" * 60)
    s = results["summary"]
    print(f"  Total time simulated:  {s['total_time_simulated']}s")
    print(f"  Interruption time:     {s['interruption_time']}")
    print(f"  Total depletions:      {s['total_depletions']}")
    print(f"  Cold pool utilization: {s['cold_pool_utilization']:.4f} ({s['cold_pool_utilization']*100:.2f}%)")
    print(f"  Cold pool remaining:   {s['cold_pool_remaining']:.0f}")
    print(f"  WDM mode changes:      {s['wdm_mode_changes']}")
    print(f"  Address hit rate:      {s['address_hit_rate']:.4f}")
    print(f"  Average alpha:         {s['avg_alpha']:.1f}")
    print(f"  Min F_hot:             {s['min_F_hot']:.0f}")
    print(f"  Elapsed wall time:     {t_elapsed:.1f}s")
    print(f"  Output:                {output_path}")
    print("=" * 60)

    return results


if __name__ == "__main__":
    main()
