# QKD Transport Protocol — Simulation Suite

## Overview

This directory contains the complete simulation suite for the multi-path QKD transport protocol, implementing all protocol mechanisms (§4.1–4.7) and mathematical frameworks (Theorems 1–5) described in the paper.

Preprint: [Research Square, DOI: 10.21203/rs.3.rs-10507319/v1](https://doi.org/10.21203/rs.3.rs-10507319/v1)

## QuNetSim Environment

### Installation

```bash
# Option 1: Anaconda (recommended)
conda create -n qkd python=3.11
conda activate qkd
pip install qunetsim numpy matplotlib scipy

# Option 2: pip only (QuNetSim optional — simulations run in pure-Python fallback mode)
pip install numpy matplotlib scipy
# pip install qunetsim  # optional, for full quantum backend
```

### Requirements

| Package | Version | Purpose |
|---------|---------|---------|
| numpy | ≥1.24.0 | Numerical computation, Poisson/Pareto sampling |
| matplotlib | ≥3.7.0 | Visualization (SVG output) |
| scipy | ≥1.10.0 | Statistical functions |
| qunetsim | latest | Quantum network simulation (optional) |

> **Note:** When QuNetSim is not installed, the simulation automatically falls back to a pure-Python/numpy backend with identical mathematical models. All results are reproducible without QuNetSim.

## Quick Start

### Basic Simulation (no attack)

```bash
cd sim/qunetsim
python run_simulation.py --K 4 --hops 3 --duration 3600
```

This runs a 1-hour simulation with 4 parallel paths, 3 relay hops, and no attack. Output: `results.json`.

### Attack Scenarios

```bash
# DoS attack only (§4.5 multi-address rotation defense)
python run_simulation.py --attack dos --duration 3600

# Intercept-resend attack only (§4.1 delay detection)
python run_simulation.py --attack delay --duration 3600

# Combined attack (DoS + intercept-resend)
python run_simulation.py --attack combined --duration 3600 --output results_combined.json
```

### Generate Figures

```bash
python analysis.py results.json figures
```

## Parameter Reference

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `--K` | int | 4 | Number of parallel quantum paths |
| `--hops` | int | 3 | Number of relay hops |
| `--duration` | int | 3600 | Simulation duration in seconds |
| `--attack` | str | none | Attack type: `none`, `delay`, `dos`, `combined` |
| `--alpha` | float | 1.5 | Pareto tail index (demand distribution shape) |
| `--output` | str | results.json | Output JSON filename |
| `--seed` | int | 42 | Random seed for reproducibility |
| `-v` | flag | false | Verbose (DEBUG-level) logging |

## Module Architecture

```
sim/qunetsim/
├── __init__.py            # Package metadata (10 modules documented)
├── qkd_network.py         # QKDTopology — K×hops network topology
├── qkd_protocol.py        # QKDSession — BB84 + decoy state + Cascade + privacy amplification
├── transport_layer.py     # QSegmentHeader + SegmentGroup + TransportLayer
├── hot_pool.py            # HotPool + HotPoolManager — §4.2 hot buffer management
├── cold_pool.py           # ColdPool — §3.2 OPES cold pool (Theorem 5)
├── wdm_control.py         # WDMController — §4.2 three-mode WDM control
├── address_rotation.py    # AddressPool + DoSAttacker — §4.5 DoS defense
├── delay_detection.py     # DelayMonitor — §4.1 intercept-resend detection
├── run_simulation.py      # Full simulation runner (all modules integrated)
├── analysis.py            # 8-figure SVG visualization generator
├── requirements.txt       # Python dependencies
└── figures/               # Generated SVG output directory
```

## Output Figures

Running `analysis.py` generates 8 SVG files:

| Figure | Filename | Content |
|--------|----------|---------|
| 1 | fig1-bhot-vs-depletion.svg | Theorem 3: $B_{\mathrm{hot}}$ vs $P(\text{depletion})$ on log-log axes with LDP theory line |
| 2 | fig2-heavy-vs-thin.svg | Theorem 3$'$: Pareto(α=1.5) heavy-tail vs Exponential(λ=3) thin-tail $F_{\mathrm{hot}}$ trajectories |
| 3 | fig3-hotpool-timeseries.svg | Hot pool water level time series (first 4 paths) |
| 4 | fig4-coldpool.svg | Cold pool $Q_{\mathrm{cold}}$ level over time with transfer event markers |
| 5 | fig5-wdm-modes.svg | WDM mode timeline (throttling/normal/power) as color-filled heatmap |
| 6 | fig6-dos-hitrate.svg | DoS hit rate comparison: with rotation (~6.25%) vs without (100%) |
| 7 | fig7-delay-detection.svg | Intercept-resend detection rate vs fiber distance (10–100 km) |
| 8 | fig8-dashboard.svg | 2×4 comprehensive dashboard (hot pool, cold pool, WDM, α, depletions, utilization, DoS, summary) |

## Simulation Output Format

`results.json` contains three sections:

```json
{
  "params": { "K": 4, "hops": 3, "duration": 3600, "attack": "none", ... },
  "events": [
    { "t": 0, "F_hot_levels": [...], "F_global": ..., "Q_cold": ..., "wdm_modes": [...], "alpha": ..., "interrupted": false, "depletions": 0, "cold_util": 0.0 }
  ],
  "summary": {
    "total_time_simulated": 3600,
    "interruption_time": null,
    "total_depletions": 0,
    "cold_pool_utilization": 0.001,
    "wdm_mode_changes": 5,
    "address_hit_rate": 0.0,
    "avg_alpha": 127.0,
    "min_F_hot": 636228
  }
}
```

## Queueing-Theory Lightweight Simulation (Option 2)

For rapid validation without running the full agent-based simulation, a queueing-theory analytical model is available:

```python
import numpy as np

# Parameters
K, hops = 4, 3
B_hot = 1_000_000  # bits
G_i = 10_000        # generation rate (bits/s)
alpha_pareto = 1.5  # tail index
T = 3600             # simulation time (s)

# Analytical SKR per path (BB84 + decoy state, 30km fiber)
T_fiber = 10**(-0.2 * 30 / 10)  # transmittance ≈ 0.251
qber = 0.03
h2 = -qber * np.log2(qber) - (1-qber) * np.log2(1-qber)
skr = 1e9 * T_fiber * (1 - h2) * 0.5  # ≈ 1.18e8 bps

# Steady-state: E[generation] = E[consumption]?
rho = 0.3  # ON probability
mean_consume = rho * (alpha_pareto / (alpha_pareto - 1)) * 5000
print(f"SKR per path: {skr:.0f} bps")
print(f"Mean consumption: {mean_consume:.0f} bps")
print(f"Stability: {'stable' if skr > mean_consume else 'unstable'}")

# LDP bound (Theorem 3)
from scipy.optimize import brentq
theta_star = brentq(lambda th: np.log(1 + 0.3/(1-th)) - B_hot/(T), 0.01, 0.99)
P_depletion = np.exp(-theta_star * B_hot)
print(f"θ* = {theta_star:.6f}, P(depletion) ≤ {P_depletion:.2e}")
```

This provides a sanity check on the full simulation results — the analytical bounds should bracket the empirical depletion probabilities.

## Reproducibility

All simulations use a fixed random seed (`--seed 42` by default). To reproduce results exactly:

```bash
python run_simulation.py --K 4 --hops 3 --duration 3600 --seed 42 --output results.json
python analysis.py results.json figures
```

## Performance Notes

- The simulation uses SKR formula estimation (not per-photon BB84 simulation) for performance: 1-hour (3600s) simulation completes in < 1 second.
- Per-photon BB84 simulation is available via `QKDSession.generate_key_block()` but is intended for short-duration validation only (clock_rate = 1 GHz → 10⁹ photons/s).
- 8 figures generate in ~5 seconds total.
