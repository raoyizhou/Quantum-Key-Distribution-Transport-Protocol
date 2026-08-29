#!/usr/bin/env python
"""
Real-QKD-Parameter Simulation
=============================

使用真实 QKD 实验参数（来自 Tokyo QKD Network 和 Beijing-Shanghai Backbone）
运行仿真，增强论文说服力。

参数来源:
- Tokyo QKD Network (Sasaki et al., 2011): 45 km, ~10-100 kbps
- Beijing-Shanghai Backbone (Chen et al., Nature 2018): 2000 km, ~10 kbps
- Micius Satellite (Liao et al., Nature 2017): 1200 km, ~1 kHz

Usage:
    python run_real_qkd_simulation.py --scenario metropolitan
    python run_real_qkd_simulation.py --scenario long_distance
    python run_real_qkd_simulation.py --scenario all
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from qkd_network import QKDTopology
from qkd_protocol import QKDSession
from transport_layer import TransportLayer
from hot_pool import HotPool, HotPoolManager
from cold_pool import ColdPool
from wdm_control import WDMController
from address_rotation import AddressPool, DoSAttacker
from delay_detection import DelayMonitor

logger = logging.getLogger("qkd_real_sim")


# ════════════════════════════════════════════════════════════════════
#  Real QKD Experimental Parameters
# ════════════════════════════════════════════════════════════════════

REAL_QKD_PARAMS = {
    "metropolitan": {
        "description": "Metropolitan-scale QKD (Tokyo QKD Network-like, Sasaki et al. 2011)",
        "distance_per_hop_km": 45.0,
        "attenuation_db_per_km": 0.2,
        "detector_efficiency": 0.30,
        "dark_count_prob": 1e-6,
        "clock_rate": 1e9,
        "misalignment_error": 0.01,
        "qber_typical": 0.025,
        "B_hot": 2_000_000,
        "G_i": 50_000,
        "K": 4,
        "hops": 3,
        "duration": 3600,
        "t_hop": 2.0,
        "pareto_shape": 1.5,
        "seed": 42,
        "decoy_mu_signal": 0.5,
        "decoy_mu_decoy": 0.1,
        "decoy_ratio_signal": 0.6,
        "decoy_ratio_decoy": 0.3,
        "decoy_ratio_vacuum": 0.1,
    },
    "long_distance": {
        "description": "Long-distance QKD (Beijing-Shanghai Backbone-like, Chen et al. 2018)",
        "distance_per_hop_km": 100.0,
        "attenuation_db_per_km": 0.2,
        "detector_efficiency": 0.25,
        "dark_count_prob": 5e-7,
        "clock_rate": 1e9,
        "misalignment_error": 0.01,
        "qber_typical": 0.03,
        "B_hot": 5_000_000,
        "G_i": 100_000,
        "K": 4,
        "hops": 3,
        "duration": 3600,
        "t_hop": 2.0,
        "pareto_shape": 1.5,
        "seed": 42,
        "decoy_mu_signal": 0.5,
        "decoy_mu_decoy": 0.1,
        "decoy_ratio_signal": 0.6,
        "decoy_ratio_decoy": 0.3,
        "decoy_ratio_vacuum": 0.1,
    },
}


# ════════════════════════════════════════════════════════════════════
#  Simulation Runner (adapted for real parameters)
# ════════════════════════════════════════════════════════════════════

class RealQKDSimulation:
    """使用真实 QKD 参数的仿真运行器。"""

    def __init__(self, params: dict):
        self.params = params
        self.rng = np.random.default_rng(params["seed"])

        # ── 1. 初始化拓扑 ─────────────────────────────────────────
        self.topology = QKDTopology(
            K=params["K"],
            hops=params["hops"],
            distance_per_hop_km=params["distance_per_hop_km"],
            attenuation_db_per_km=params["attenuation_db_per_km"],
            dark_count_prob=params["dark_count_prob"],
            detector_efficiency=params["detector_efficiency"],
        )

        # ── 2. 热池管理器 ─────────────────────────────────────────
        self.B_hot = params["B_hot"]
        self.G_i = params["G_i"]
        self.hot_mgr = HotPoolManager(
            K=params["K"],
            hops=params["hops"],
            B_hot=self.B_hot,
            G_i=self.G_i,
            seed=params["seed"],
            pareto_shape=params["pareto_shape"],
        )

        # ── 3. 冷池 ───────────────────────────────────────────────
        self.cold_pool = ColdPool(B_hot=self.B_hot)

        # ── 4. WDM 控制器 ─────────────────────────────────────────
        self.wdm_controllers: list[WDMController] = [
            WDMController(N_qkd=8, N_reduce=3, theta_high_ratio=0.8, theta_low_ratio=0.3)
            for _ in range(params["hops"])
        ]

        # ── 5. 传输层 ─────────────────────────────────────────────
        self.transport = TransportLayer(K=params["K"])

        # ── 6. 地址池 ─────────────────────────────────────────────
        self.address_pools: list[AddressPool] = [
            AddressPool(relay_id=f"relay_{h}", N=16)
            for h in range(params["hops"])
        ]

        # ── 7. 延迟检测器 ─────────────────────────────────────────
        self.delay_monitors: dict[int, DelayMonitor] = {}
        for path_id in range(self.topology.get_total_paths()):
            self.delay_monitors[path_id] = DelayMonitor(
                path_id=path_id,
                fiber_length_km=params["distance_per_hop_km"],
            )

        # ── 8. QKD 会话 ───────────────────────────────────────────
        self.sessions: dict[int, QKDSession] = {}
        all_paths = self.topology.get_all_paths()
        for src, dst, path_id in all_paths:
            path_params = self.topology.get_path_params(path_id)
            self.sessions[path_id] = QKDSession(
                src_node=src,
                dst_node=dst,
                params=path_params,
                clock_rate=params["clock_rate"],
                misalignment_error=params["misalignment_error"],
                seed=params["seed"] + path_id,
            )

        # ── 9. 攻击者 ─────────────────────────────────────────────
        self.attacker: Optional[DoSAttacker] = None

        # 仿真状态
        self.events: list[dict] = []
        self.interruption_time: Optional[float] = None
        self.total_depletions: int = 0
        self.wdm_mode_changes: int = 0
        self.alpha_values: list[int] = []
        self.current_alpha: int = 255

        logger.info(
            "RealQKDSimulation initialised: %s",
            params["description"],
        )

    def run(self, attack: str = "none") -> dict:
        """执行仿真主循环。"""
        p = self.params
        T_hop: float = p["t_hop"]
        dt: float = 1.0

        logger.info("=== Real-QKD Simulation started: %s ===", p["description"])
        logger.info(
            "K=%d, hops=%d, distance=%.1fkm, duration=%ds, attack=%s",
            p["K"], p["hops"], p["distance_per_hop_km"], p["duration"], attack,
        )

        for t in range(p["duration"]):
            # ── a. 密钥生成 ─────────────────────────────────────────
            for path_id in range(self.topology.get_total_paths()):
                hop_idx = self.topology.channels[path_id].hop_index
                wdm = self.wdm_controllers[hop_idx]

                if wdm.current_mode == "power":
                    rate_mult = 1.25
                elif wdm.current_mode == "throttling":
                    rate_mult = 0.625
                else:
                    rate_mult = 1.0

                session = self.sessions[path_id]
                qber_est = p["qber_typical"]

                if self.delay_monitors[path_id].is_untrusted():
                    key_bits = 0
                else:
                    skr = session.estimate_skr(qber=qber_est) * rate_mult
                    key_bits = int(skr * dt)

                pool = self.hot_mgr.get_pool(
                    path=path_id % p["K"],
                    hop=hop_idx,
                )
                pool.F_hot = min(pool.F_hot + key_bits, float(pool.B_hot))

            # ── b. α 混合加密 ───────────────────────────────────────
            F_min = self.hot_mgr.get_min_level()
            alpha = self.transport.compute_alpha(F_min, self.B_hot)
            self.current_alpha = alpha
            self.alpha_values.append(alpha)

            # ── c. 热池消费 ─────────────────────────────────────────
            for (path, hop), pool in self.hot_mgr.pools.items():
                was_depleted = pool.is_depleted()
                consumed = pool.consume(dt=dt, alpha=alpha)
                if pool.is_depleted() and not was_depleted:
                    self.total_depletions += 1

            # ── d. 冷池补充 ─────────────────────────────────────────
            most_depleted = None
            most_depleted_level = float('inf')
            for (path, hop), pool in self.hot_mgr.pools.items():
                if pool.F_hot < 0.1 * self.B_hot and pool.F_hot < most_depleted_level:
                    most_depleted = pool
                    most_depleted_level = pool.F_hot
            if most_depleted is not None:
                target = 0.5 * self.B_hot
                need = max(target - most_depleted.F_hot, 0)
                if need > 0:
                    refill = self.cold_pool.transfer_to_hot(need, t=float(t))
                    most_depleted.F_hot += refill

            # ── e. WDM 模式评估 ─────────────────────────────────────
            for hop_idx in range(p["hops"]):
                wdm = self.wdm_controllers[hop_idx]
                F_total_hop = self.hot_mgr.global_level(hop_idx)
                B_total_hop = self.B_hot * p["K"]
                new_mode = wdm.evaluate_mode(F_total_hop, B_total_hop)
                old_mode = wdm.current_mode
                rate_mult = wdm.apply_mode(new_mode, t=float(t), F_total=F_total_hop)
                if old_mode != new_mode:
                    self.wdm_mode_changes += 1

            # ── f. 地址轮转 ─────────────────────────────────────────
            if t % T_hop == 0:
                seq = t // T_hop
                for ap in self.address_pools:
                    ap.rotate(t=float(t), seq_number=seq)

            # ── g. 攻击注入 ─────────────────────────────────────────
            if attack in ("dos", "combined"):
                if self.attacker is None:
                    self.attacker = DoSAttacker(attack_type="random", rng=self.rng)
                self.attacker.attack(self.address_pools, t=float(t))

            if attack in ("delay", "combined"):
                target_path = int(self.rng.integers(0, p["K"] * p["hops"]))
                dm = self.delay_monitors[target_path]
                d_attack = dm.simulate_intercept_resend(t=float(t))
                dm.check_delay(d_attack, t=float(t))

            # ── h. 延迟检测 ─────────────────────────────────────────
            for path_id, dm in self.delay_monitors.items():
                if attack not in ("delay", "combined"):
                    d_normal = dm.simulate_normal_transmission(t=float(t))
                    dm.check_delay(d_normal, t=float(t))

            # ── i. 中断检测 ─────────────────────────────────────────
            interrupted = self.cold_pool.check_interruption(self.hot_mgr)

            # ── j. 记录事件 ─────────────────────────────────────────
            F_hot_levels = []
            for hop in range(p["hops"]):
                for path in range(p["K"]):
                    pool = self.hot_mgr.get_pool(path, hop)
                    F_hot_levels.append(round(pool.F_hot, 1))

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
            self.events.append(event)

            # ── k. 中断处理 ─────────────────────────────────────────
            if interrupted:
                self.interruption_time = t
                logger.critical("=== INTERRUPTION at t=%d ===", t)
                break

            # ── l. 每 60s 打印状态 ──────────────────────────────────
            if t > 0 and t % 60 == 0:
                logger.info(
                    "[t=%4d] F_min=%.0f, Q_cold=%.0f (%.2f%%), "
                    "mode=%s, α=%d, depletions=%d",
                    t,
                    self.hot_mgr.get_min_level(),
                    self.cold_pool.Q_cold,
                    self.cold_pool.utilization() * 100,
                    self.wdm_controllers[0].current_mode,
                    alpha,
                    self.total_depletions,
                )

        # ── 汇总结果 ─────────────────────────────────────────────
        total_time = len(self.events)
        addr_hit_rate = self.attacker.get_hit_rate() if self.attacker else 0.0

        results = {
            "params": {
                "scenario": p["description"],
                "K": p["K"],
                "hops": p["hops"],
                "distance_per_hop_km": p["distance_per_hop_km"],
                "duration": p["duration"],
                "attack": attack,
                "alpha_pareto": p["pareto_shape"],
                "seed": p["seed"],
                "B_hot": self.B_hot,
                "G_i": self.G_i,
                "clock_rate": p["clock_rate"],
                "detector_efficiency": p["detector_efficiency"],
                "dark_count_prob": p["dark_count_prob"],
                "attenuation_db_per_km": p["attenuation_db_per_km"],
                "qber_typical": p["qber_typical"],
                "decoy_mu_signal": p["decoy_mu_signal"],
                "decoy_mu_decoy": p["decoy_mu_decoy"],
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
        description="Real-QKD-Parameter Simulation",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--scenario", type=str, default="all",
        choices=["metropolitan", "long_distance", "all"],
        help="QKD scenario to simulate",
    )
    parser.add_argument(
        "--attack", type=str, default="none",
        choices=["none", "dos", "delay", "combined"],
        help="Attack type",
    )
    parser.add_argument("--output-dir", type=str, default=".", help="Output directory")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")

    args = parser.parse_args()
    setup_logging(args.verbose)

    logger.info("=" * 70)
    logger.info("Real-QKD-Parameter Simulation")
    logger.info("=" * 70)

    scenarios = []
    if args.scenario in ("metropolitan", "all"):
        scenarios.append("metropolitan")
    if args.scenario in ("long_distance", "all"):
        scenarios.append("long_distance")

    all_results = {}
    for scenario_name in scenarios:
        params = REAL_QKD_PARAMS[scenario_name]
        logger.info("\n--- Running scenario: %s ---", scenario_name)
        logger.info("Description: %s", params["description"])

        sim = RealQKDSimulation(params)
        results = sim.run(attack=args.attack)

        # Save results
        output_path = os.path.join(
            args.output_dir,
            f"results_real_qkd_{scenario_name}.json",
        )
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False, default=str)

        # Print summary
        s = results["summary"]
        print("\n" + "=" * 70)
        print(f"SCENARIO: {scenario_name}")
        print(f"Description: {params['description']}")
        print("=" * 70)
        print(f"  Total time simulated:  {s['total_time_simulated']}s")
        print(f"  Interruption time:     {s['interruption_time']}")
        print(f"  Total depletions:      {s['total_depletions']}")
        print(f"  Cold pool utilization: {s['cold_pool_utilization']:.4f} ({s['cold_pool_utilization']*100:.2f}%)")
        print(f"  Cold pool remaining:   {s['cold_pool_remaining']:.0f}")
        print(f"  WDM mode changes:      {s['wdm_mode_changes']}")
        print(f"  Address hit rate:      {s['address_hit_rate']:.4f}")
        print(f"  Average alpha:         {s['avg_alpha']:.1f}")
        print(f"  Min F_hot:             {s['min_F_hot']:.0f}")
        print(f"  Output:                {output_path}")
        print("=" * 70)

        all_results[scenario_name] = results

    # Save combined results
    if len(all_results) > 1:
        combined_path = os.path.join(args.output_dir, "results_real_qkd_all.json")
        with open(combined_path, "w", encoding="utf-8") as f:
            json.dump(all_results, f, indent=2, ensure_ascii=False, default=str)
        logger.info("Combined results saved to %s", combined_path)

    logger.info("\n✅ All scenarios completed!")
    return all_results


if __name__ == "__main__":
    main()
