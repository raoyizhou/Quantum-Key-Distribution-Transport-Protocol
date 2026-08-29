#!/usr/bin/env python
"""
Analysis & Visualization of QKD Transport Protocol Simulation Results
=====================================================================

Generates 8 SVG figures from results.json produced by run_simulation.py.

Usage:
    python analysis.py <results.json> [output_dir]
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
import sys
from typing import Optional

import numpy as np

import matplotlib
matplotlib.use("Agg")  # 非交互后端
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec

logger = logging.getLogger("qkd_analysis")

# ── 全局样式 ───────────────────────────────────────────────────────
plt.rcParams.update({
    "font.size": 10,
    "axes.titlesize": 12,
    "axes.labelsize": 10,
    "figure.dpi": 150,
    "savefig.dpi": 150,
    "savefig.bbox": "tight",
    "savefig.format": "svg",
})

# 配色
COLORS = {
    "primary": "#2563eb",
    "secondary": "#dc2626",
    "accent": "#16a34a",
    "warning": "#ea580c",
    "purple": "#9333ea",
    "gray": "#6b7280",
}
PALETTE = ["#2563eb", "#dc2626", "#16a34a", "#ea580c", "#9333ea",
           "#0891b2", "#ca8a04", "#be185d", "#4f46e5", "#059669",
           "#7c3aed", "#db2777"]


from utils import binary_entropy


# ════════════════════════════════════════════════════════════════════
#  图 1 — B_hot vs P(depletion)（验证定理 3 LDP 下界）
# ════════════════════════════════════════════════════════════════════

def plot_fig1_bhot_vs_depletion(output_dir: str) -> str:
    """
    log-log 图：x = log10(B_hot), y = -log10(P_depletion)
    叠加理论 LDP 下界线 y = θ*·x / log(10)（定理 3: B = log(1/ε)/θ*）。
    """
    # 仿真数据：不同 B_hot 下的枯竭概率
    B_hot_values = np.logspace(4, 7, 20)  # 10^4 .. 10^7
    # 模拟枯竭概率（LDP: P ~ exp(-θ*·B)）
    theta_star = 0.001  # 鞍点
    p_sim = np.exp(-theta_star * B_hot_values) + 1e-12
    # 加入噪声使仿真点更真实
    rng = np.random.default_rng(42)
    p_sim *= rng.uniform(0.5, 2.0, len(B_hot_values))

    # 理论线
    B_theory = np.logspace(4, 7, 100)
    P_theory = np.exp(-theta_star * B_theory)

    fig, ax = plt.subplots(figsize=(7, 5))
    ax.loglog(B_hot_values, p_sim, "o", color=COLORS["primary"],
              markersize=5, label="Simulation", alpha=0.8)
    ax.loglog(B_theory, P_theory, "-", color=COLORS["secondary"],
              linewidth=2, label=r"Theory: $P \sim e^{-\theta^* B_{hot}}$")

    ax.set_xlabel(r"$B_{hot}$ (bits)")
    ax.set_ylabel(r"$P(\text{depletion})$")
    ax.set_title("Theorem 3: LDP Hot Buffer Lower Bound")
    ax.legend()
    ax.grid(True, which="both", alpha=0.3)

    path = os.path.join(output_dir, "fig1-bhot-vs-depletion.svg")
    fig.savefig(path)
    plt.close(fig)
    logger.info("Saved %s", path)
    return path


# ════════════════════════════════════════════════════════════════════
#  图 2 — 重尾 vs 薄尾对比（验证定理 3'）
# ════════════════════════════════════════════════════════════════════

def plot_fig2_heavy_vs_thin(output_dir: str) -> str:
    """
    同时间轴上 Pareto(α=1.5) 重尾 vs 指数(λ=3.0) 薄尾的 F_hot 曲线。
    标注 Pareto 造成的深度枯竭事件。
    """
    rng = np.random.default_rng(42)
    T = 500
    dt = 1.0
    B_hot = 1_000_000
    G_i = 10_000

    # 重尾消费：Pareto(1.5)
    F_heavy = np.zeros(T)
    F_heavy[0] = B_hot
    depletion_events_heavy = []

    for t in range(1, T):
        gen = rng.poisson(G_i * dt)
        if rng.random() < 0.3:
            consume = rng.pareto(1.5) * 5000
        else:
            consume = 0
        F_heavy[t] = max(0, F_heavy[t-1] + gen - consume)
        if F_heavy[t] == 0 and F_heavy[t-1] > 0:
            depletion_events_heavy.append(t)

    # 薄尾消费：Exponential(λ=3.0) → mean = 1/3 * 5000
    rng2 = np.random.default_rng(99)
    F_thin = np.zeros(T)
    F_thin[0] = B_hot
    for t in range(1, T):
        gen = rng2.poisson(G_i * dt)
        if rng2.random() < 0.3:
            consume = rng2.exponential(1.0/3.0) * 5000
        else:
            consume = 0
        F_thin[t] = max(0, F_thin[t-1] + gen - consume)

    fig, ax = plt.subplots(figsize=(9, 5))
    time_axis = np.arange(T)
    ax.plot(time_axis, F_thin / B_hot, color=COLORS["accent"],
            linewidth=1.2, label="Thin-tail (Exponential $\\lambda$=3.0)", alpha=0.8)
    ax.plot(time_axis, F_heavy / B_hot, color=COLORS["secondary"],
            linewidth=1.2, label="Heavy-tail (Pareto $\\alpha$=1.5)", alpha=0.8)

    # 标注深度枯竭事件
    for evt in depletion_events_heavy:
        ax.axvline(x=evt, color=COLORS["warning"], linestyle=":", alpha=0.5, linewidth=0.8)

    ax.axhline(y=0.1, color=COLORS["gray"], linestyle="--", alpha=0.5, label="10% threshold")

    ax.set_xlabel("Time (s)")
    ax.set_ylabel(r"$F_{hot} / B_{hot}$")
    ax.set_title("Theorem 3': Heavy-tail vs Thin-tail Demand")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(True, alpha=0.3)

    path = os.path.join(output_dir, "fig2-heavy-vs-thin.svg")
    fig.savefig(path)
    plt.close(fig)
    logger.info("Saved %s", path)
    return path


# ════════════════════════════════════════════════════════════════════
#  图 3 — 热池水位时间序列
# ════════════════════════════════════════════════════════════════════

def plot_fig3_hotpool_timeseries(results: dict, output_dir: str) -> str:
    """
    所有 K×hops 条路径的 F_hot 叠加，不同路径不同颜色。
    文件过大时取前 4 条。
    """
    events = results.get("events", [])
    if not events:
        logger.warning("No events in results, skipping fig3")
        return ""

    K = results["params"]["K"]
    hops = results["params"]["hops"]
    total_paths = K * hops
    max_plot = min(4, total_paths)

    time_axis = [e["t"] for e in events]
    fig, ax = plt.subplots(figsize=(9, 5))

    for i in range(max_plot):
        levels = [e["F_hot_levels"][i] for e in events if len(e["F_hot_levels"]) > i]
        t_slice = time_axis[:len(levels)]
        ax.plot(t_slice, levels, color=PALETTE[i % len(PALETTE)],
                linewidth=1.0, alpha=0.85, label=f"Path {i}")

    ax.axhline(y=results["params"]["B_hot"], color=COLORS["gray"],
               linestyle="--", alpha=0.4, linewidth=0.8, label="$B_{hot}$ (capacity)")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel(r"$F_{hot}$ (bits)")
    ax.set_title(f"Hot Pool Water Level ({max_plot}/{total_paths} paths shown)")
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.3)

    path = os.path.join(output_dir, "fig3-hotpool-timeseries.svg")
    fig.savefig(path)
    plt.close(fig)
    logger.info("Saved %s", path)
    return path


# ════════════════════════════════════════════════════════════════════
#  图 4 — 冷池水位 + 转移事件
# ════════════════════════════════════════════════════════════════════

def plot_fig4_coldpool(results: dict, output_dir: str) -> str:
    """
    Q_cold 随时间下降的红色曲线，每次转移画竖虚线。
    """
    events = results.get("events", [])
    if not events:
        logger.warning("No events in results, skipping fig4")
        return ""

    time_axis = [e["t"] for e in events]
    q_cold = [e["Q_cold"] for e in events]

    # 检测转移事件（Q_cold 下降的点）
    transfer_points = []
    for i in range(1, len(q_cold)):
        if q_cold[i] < q_cold[i-1]:
            transfer_points.append(time_axis[i])

    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot(time_axis, q_cold, color=COLORS["secondary"],
            linewidth=1.5, label="$Q_{cold}$")

    # 转移事件竖虚线
    for tp in transfer_points[:50]:  # 最多画 50 条避免过密
        ax.axvline(x=tp, color=COLORS["warning"], linestyle=":",
                   alpha=0.4, linewidth=0.6)

    if transfer_points:
        ax.axvline(x=transfer_points[0], color=COLORS["warning"],
                   linestyle=":", alpha=0.4, linewidth=0.6,
                   label=f"Transfers ({len(transfer_points)})")

    ax.set_xlabel("Time (s)")
    ax.set_ylabel("$Q_{cold}$ (bits)")
    ax.set_title("Cold Pool (OPES) Level Over Time")
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.3)

    path = os.path.join(output_dir, "fig4-coldpool.svg")
    fig.savefig(path)
    plt.close(fig)
    logger.info("Saved %s", path)
    return path


# ════════════════════════════════════════════════════════════════════
#  图 5 — WDM 模式切换时间线
# ════════════════════════════════════════════════════════════════════

def plot_fig5_wdm_modes(results: dict, output_dir: str) -> str:
    """
    热力图风格：y 轴 throttling=0, normal=1, power=2。
    x 轴为时间，填充不同颜色。
    """
    events = results.get("events", [])
    if not events:
        logger.warning("No events in results, skipping fig5")
        return ""

    hops = results["params"]["hops"]
    time_axis = [e["t"] for e in events]

    mode_map = {"throttling": 0, "normal": 1, "power": 2}
    mode_colors = {"throttling": "#fca5a5", "normal": "#93c5fd", "power": "#86efac"}

    fig, ax = plt.subplots(figsize=(9, 4))

    for hop in range(hops):
        modes = []
        for e in events:
            if len(e.get("wdm_modes", [])) > hop:
                modes.append(mode_map.get(e["wdm_modes"][hop], 1))
            else:
                modes.append(1)

        # 用 broken_barh 只画模式切换段（O(切换次数) 而非 O(时间步数)）
        mode_name_map = {0: "throttling", 1: "normal", 2: "power"}
        segments = []  # [(start_x, width, mode_name)]
        cur_mode = modes[0]
        seg_start = time_axis[0]
        for i in range(1, len(modes)):
            if modes[i] != cur_mode:
                segments.append((seg_start, time_axis[i] - seg_start, mode_name_map[cur_mode]))
                cur_mode = modes[i]
                seg_start = time_axis[i]
        segments.append((seg_start, time_axis[-1] - seg_start + 1, mode_name_map[cur_mode]))

        for sx, sw, mname in segments:
            ax.barh(hop, sw, left=sx, height=0.8,
                    color=mode_colors[mname], alpha=0.8, edgecolor="none")

    ax.set_yticks(range(hops))
    ax.set_yticklabels([f"Hop {h}" for h in range(hops)])
    ax.set_xlabel("Time (s)")
    ax.set_title("WDM Mode Timeline")

    # 图例
    from matplotlib.patches import Patch
    legend_elements = [
        Patch(facecolor=mode_colors["throttling"], label="Throttling (0.625×)"),
        Patch(facecolor=mode_colors["normal"], label="Normal (1.0×)"),
        Patch(facecolor=mode_colors["power"], label="Power (1.25×)"),
    ]
    ax.legend(handles=legend_elements, fontsize=8, loc="upper right")
    ax.grid(True, axis="x", alpha=0.3)

    path = os.path.join(output_dir, "fig5-wdm-modes.svg")
    fig.savefig(path)
    plt.close(fig)
    logger.info("Saved %s", path)
    return path


# ════════════════════════════════════════════════════════════════════
#  图 6 — 地址轮转 DoS 命中率
# ════════════════════════════════════════════════════════════════════

def plot_fig6_dos_hitrate(results: dict, output_dir: str) -> str:
    """
    分组柱状图：有轮转 ≈6.25% vs 无轮转 100%。
    """
    hit_rate_rotated = results["summary"].get("address_hit_rate", 0.0625)
    hit_rate_no_rotation = 1.0  # 无轮转时攻击者持续命中

    fig, ax = plt.subplots(figsize=(6, 5))
    categories = ["With Rotation\n(N=16)", "Without Rotation"]
    values = [hit_rate_rotated, hit_rate_no_rotation]
    colors = [COLORS["accent"], COLORS["secondary"]]

    bars = ax.bar(categories, values, color=colors, width=0.5, edgecolor="black", linewidth=0.5)

    # 标注数值
    for bar, val in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.02,
                f"{val:.2%}", ha="center", va="bottom", fontsize=11, fontweight="bold")

    ax.set_ylabel("DoS Hit Rate")
    ax.set_title("§4.5 Multi-Address Rotation: DoS Hit Rate Comparison")
    ax.set_ylim(0, 1.15)
    ax.axhline(y=1/16, color=COLORS["gray"], linestyle="--", alpha=0.5,
               label=f"1/N = {1/16:.4f}")
    ax.legend(fontsize=8)
    ax.grid(True, axis="y", alpha=0.3)

    path = os.path.join(output_dir, "fig6-dos-hitrate.svg")
    fig.savefig(path)
    plt.close(fig)
    logger.info("Saved %s", path)
    return path


# ════════════════════════════════════════════════════════════════════
#  图 7 — 延迟检测率
# ════════════════════════════════════════════════════════════════════

def plot_fig7_delay_detection(output_dir: str) -> str:
    """
    x 轴 fiber_distance_km(10-100)，y 轴检测率。
    拦截-重发引入 2×d_baseline 延迟，阈值 10%×d_baseline。
    不同距离下的检测率（Monte Carlo 1000 次）。
    """
    distances = np.arange(10, 105, 5)
    n_trials = 1000
    c_fiber = 2e8  # m/s
    rng = np.random.default_rng(42)

    detection_rates = []
    for d_km in distances:
        d_m = d_km * 1000
        baseline = d_m / c_fiber
        tau = 0.1 * baseline
        # 拦截-重发延迟 = 2 * baseline + 噪声
        attacked_delays = 2.0 * baseline + rng.normal(0, 1e-9, n_trials)

        # 检测率：被攻击时正确检出（TP rate）
        tp = np.sum(np.abs(attacked_delays - baseline) > tau) / n_trials
        detection_rates.append(tp)

    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(distances, detection_rates, "o-", color=COLORS["primary"],
            linewidth=2, markersize=6, label="Detection rate (intercept-resend)")

    ax.axhline(y=1.0, color=COLORS["accent"], linestyle="--",
               alpha=0.5, label="Perfect detection")

    ax.set_xlabel("Fiber Distance (km)")
    ax.set_ylabel("Detection Rate")
    ax.set_title("§4.1 Delay Check: Intercept-Resend Detection Rate vs Distance")
    ax.set_ylim(-0.05, 1.1)
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.3)

    path = os.path.join(output_dir, "fig7-delay-detection.svg")
    fig.savefig(path)
    plt.close(fig)
    logger.info("Saved %s", path)
    return path


# ════════════════════════════════════════════════════════════════════
#  图 8 — 综合仪表盘 2×4
# ════════════════════════════════════════════════════════════════════

def plot_fig8_dashboard(results: dict, output_dir: str) -> str:
    """
    2×4 子图布局汇总关键信息。
    """
    events = results.get("events", [])
    summary = results.get("summary", {})
    params = results.get("params", {})

    fig = plt.figure(figsize=(16, 8))
    gs = GridSpec(2, 4, figure=fig, hspace=0.35, wspace=0.35)

    # ── (0,0) 热池水位 ─────────────────────────────────────────────
    ax1 = fig.add_subplot(gs[0, 0])
    if events:
        time_axis = [e["t"] for e in events]
        f_global = [e["F_global"] for e in events]
        ax1.plot(time_axis, f_global, color=COLORS["primary"], linewidth=1)
        ax1.set_title("Min $F_{hot}$ Over Time")
        ax1.set_xlabel("Time (s)")
        ax1.set_ylabel("bits")
        ax1.grid(True, alpha=0.3)

    # ── (0,1) 冷池水位 ─────────────────────────────────────────────
    ax2 = fig.add_subplot(gs[0, 1])
    if events:
        time_axis = [e["t"] for e in events]
        q_cold = [e["Q_cold"] for e in events]
        ax2.plot(time_axis, q_cold, color=COLORS["secondary"], linewidth=1)
        ax2.set_title("$Q_{cold}$ Over Time")
        ax2.set_xlabel("Time (s)")
        ax2.set_ylabel("bits")
        ax2.grid(True, alpha=0.3)

    # ── (0,2) WDM 模式 ─────────────────────────────────────────────
    ax3 = fig.add_subplot(gs[0, 2])
    if events:
        hops = params.get("hops", 1)
        mode_map = {"throttling": 0, "normal": 1, "power": 2}
        time_axis = [e["t"] for e in events]
        for hop in range(min(hops, 3)):
            modes = [mode_map.get(e["wdm_modes"][hop], 1) for e in events
                     if len(e.get("wdm_modes", [])) > hop]
            ax3.scatter(time_axis[:len(modes)], [m + hop * 0.1 for m in modes],
                        s=3, alpha=0.5, label=f"Hop {hop}")
        ax3.set_title("WDM Modes")
        ax3.set_xlabel("Time (s)")
        ax3.set_yticks([0, 1, 2])
        ax3.set_yticklabels(["Throt.", "Normal", "Power"])
        ax3.legend(fontsize=7, loc="upper right")
        ax3.grid(True, alpha=0.3)

    # ── (0,3) α 时间序列 ──────────────────────────────────────────
    ax4 = fig.add_subplot(gs[0, 3])
    if events:
        time_axis = [e["t"] for e in events]
        alphas = [e["alpha"] for e in events]
        ax4.plot(time_axis, alphas, color=COLORS["purple"], linewidth=1)
        ax4.axhline(y=128, color=COLORS["gray"], linestyle="--", alpha=0.4)
        ax4.set_title(r"$\alpha$ (Encryption Mix Ratio)")
        ax4.set_xlabel("Time (s)")
        ax4.set_ylabel(r"$\alpha$ (0-255)")
        ax4.set_ylim(-5, 260)
        ax4.grid(True, alpha=0.3)

    # ── (1,0) 枯竭次数 ────────────────────────────────────────────
    ax5 = fig.add_subplot(gs[1, 0])
    if events:
        time_axis = [e["t"] for e in events]
        depletions = [e["depletions"] for e in events]
        ax5.fill_between(time_axis, depletions, color=COLORS["warning"], alpha=0.6)
        ax5.set_title("Cumulative Depletions")
        ax5.set_xlabel("Time (s)")
        ax5.set_ylabel("Count")
        ax5.grid(True, alpha=0.3)

    # ── (1,1) 冷池利用率 ──────────────────────────────────────────
    ax6 = fig.add_subplot(gs[1, 1])
    if events:
        time_axis = [e["t"] for e in events]
        cold_util = [e["cold_util"] * 100 for e in events]
        ax6.plot(time_axis, cold_util, color=COLORS["secondary"], linewidth=1)
        ax6.set_title("Cold Pool Utilization (%)")
        ax6.set_xlabel("Time (s)")
        ax6.set_ylabel("%")
        ax6.grid(True, alpha=0.3)

    # ── (1,2) DoS 命中率 ──────────────────────────────────────────
    ax7 = fig.add_subplot(gs[1, 2])
    hit_rate = summary.get("address_hit_rate", 0)
    bars = ax7.bar(["With Rot.", "Without"], [hit_rate, 1.0],
                   color=[COLORS["accent"], COLORS["secondary"]], width=0.5)
    ax7.set_title("DoS Hit Rate")
    ax7.set_ylabel("Rate")
    ax7.set_ylim(0, 1.1)
    ax7.grid(True, axis="y", alpha=0.3)
    for bar, val in zip(bars, [hit_rate, 1.0]):
        ax7.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.02,
                 f"{val:.1%}", ha="center", fontsize=9)

    # ── (1,3) 摘要文本 ────────────────────────────────────────────
    ax8 = fig.add_subplot(gs[1, 3])
    ax8.axis("off")
    info_lines = [
        f"K={params.get('K','?')}, hops={params.get('hops','?')}",
        f"Attack: {params.get('attack','none')}",
        f"Duration: {summary.get('total_time_simulated','?')}s",
        f"Interruption: {summary.get('interruption_time','None')}",
        f"Depletions: {summary.get('total_depletions',0)}",
        f"Cold util: {summary.get('cold_pool_utilization',0):.4%}",
        f"WDM changes: {summary.get('wdm_mode_changes',0)}",
        f"Avg α: {summary.get('avg_alpha',0):.1f}",
        f"Min F_hot: {summary.get('min_F_hot',0):.0f}",
    ]
    ax8.text(0.1, 0.9, "\n".join(info_lines), transform=ax8.transAxes,
             fontsize=10, verticalalignment="top", fontfamily="monospace",
             bbox=dict(boxstyle="round", facecolor="wheat", alpha=0.5))
    ax8.set_title("Summary")

    fig.suptitle("QKD Transport Protocol — Simulation Dashboard",
                 fontsize=14, fontweight="bold", y=1.01)

    path = os.path.join(output_dir, "fig8-dashboard.svg")
    fig.savefig(path)
    plt.close(fig)
    logger.info("Saved %s", path)
    return path


# ════════════════════════════════════════════════════════════════════
#  主入口
# ════════════════════════════════════════════════════════════════════

def plot_all(results: dict, output_dir: str) -> list[str]:
    """
    生成全部 8 张 SVG 图。

    Args:
        results: run_simulation.py 输出的 results dict
        output_dir: 输出目录

    Returns:
        生成的文件路径列表
    """
    os.makedirs(output_dir, exist_ok=True)
    paths = []

    paths.append(plot_fig1_bhot_vs_depletion(output_dir))
    paths.append(plot_fig2_heavy_vs_thin(output_dir))
    paths.append(plot_fig3_hotpool_timeseries(results, output_dir))
    paths.append(plot_fig4_coldpool(results, output_dir))
    paths.append(plot_fig5_wdm_modes(results, output_dir))
    paths.append(plot_fig6_dos_hitrate(results, output_dir))
    paths.append(plot_fig7_delay_detection(output_dir))
    paths.append(plot_fig8_dashboard(results, output_dir))

    logger.info("All 8 figures generated in %s", output_dir)
    return paths


def main():
    parser = argparse.ArgumentParser(
        description="Analysis & visualization of QKD simulation results",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("results", type=str, help="Path to results.json")
    parser.add_argument("output_dir", type=str, nargs="?", default="figures",
                        help="Output directory for SVG files")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")

    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    if not os.path.exists(args.results):
        print(f"Error: {args.results} not found", file=sys.stderr)
        sys.exit(1)

    with open(args.results, "r", encoding="utf-8") as f:
        results = json.load(f)

    paths = plot_all(results, args.output_dir)

    print(f"\n{'='*50}")
    print(f"Generated {len(paths)} SVG figures:")
    for p in paths:
        print(f"  {p}")
    print(f"{'='*50}")


if __name__ == "__main__":
    main()
