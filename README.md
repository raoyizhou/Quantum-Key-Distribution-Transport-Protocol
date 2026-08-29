# Multi-Path Quantum Key Distribution Transport Protocol(MP-QKD-TP)

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-QuNetSim-orange.svg)](https://github.com/tqsd/QuNetSim)
[![DOI](https://img.shields.io/badge/DOI-10.21203%2Frs.3.rs--10507319%2Fv1-brightgreen.svg)](https://doi.org/10.21203/rs.3.rs-10507319/v1)

**Multi-Path Quantum Key Distribution Transport: A Four-Order Mathematical Framework with Provable Zero-Interruption**

---

## Overview

QKD networks face three fundamental bottlenecks at scale: (1) single-path key generation rates fall orders of magnitude short of high-throughput demands; (2) standby key pools introduce a single point of security failure; (3) point-to-point architectures are structurally incompatible with trusted-relay topologies.

We resolve all three within a **single, coherent four-order mathematical framework** — proving that they are not independent engineering problems, but manifestations of one information-theoretic structure.

```
  Theorem 1            Theorem 2             Theorem 3 / 4            Theorem 5
  (Decoupling)  →      (Allocation)    →     (Buffering)      →     (Backstop)
  Multi-path           KKT shadow-price       LDP + Subexponential    OPES cold pool
  upper bound          optimal routing        buffer dimensioning     zero-interruption
```

The protocol is fully specified with adaptive encryption (modes A/B/C), WDM channel management, multi-address rotation DoS defense, physical delay-based intercept-resend detection, and a complete Python simulation suite (10 modules, 8 SVG figures, 4 attack scenarios).

---

## Architecture

![Framework Overview](figures/fig1-complete-framework.svg)

**Framework Overview.** Complete multi-path QKD transport protocol framework — four layers (physical → transport) with the theorem chain (green) that underpins the zero-interruption guarantee.

![Protocol Architecture](figures/fig1-protocol-architecture.svg)

**Protocol Architecture.** Solid arrows denote data/key flow; double-headed arrows denote bidirectional interactions. Shaded blocks are key components introduced in this work.

![System Data-Flow](figures/fig2-system-architecture.svg)

**System Data-Flow.** Horizontal data-flow view of the four-order framework across layers.

---

## Core Innovations

### 1. Multi-Path Independent Processing (Theorem 1, §3.1)

Proves via **Jensen's inequality** that concatenating raw keys from heterogeneous QKD channels incurs irreversible entropy loss — establishing independent per-path processing as the **asymptotic capacity upper bound**.

> $H(Z_1 \| Z_2 \| \cdots \| Z_K) \leq \frac{1}{K} \sum_{i=1}^{K} H(Z_i)$

### 2. Shadow-Price Optimal Traffic Allocation (Theorem 2, §3.2)

Formulates traffic allocation as a **convex optimization** problem with key-supply constraints. Derives the globally optimal allocation rule governed by **marginal key shadow prices** λᵢ — depleted paths automatically receive reduced traffic weight.

> $w_i = \frac{1/\lambda_i}{\sum_j 1/\lambda_j}$  |  $\alpha_i \in \{0, 75, 200, 255\}$

### 3. LDP Hot-Buffer Lower Bound (Theorem 3, §3.3)

Applies **Cramér's large deviation principle** to transient topology shocks, yielding the saddle-point equation $\Lambda'_p(\theta^*) = B_{\text{hot}} / \Delta t$. For light-tailed demand, the depletion probability decays exponentially:

> $P(\mathcal{D}_{B_{\text{hot}}}) \geq \exp(-\theta^* \cdot B_{\text{hot}})$

### 4. Subexponential Heavy-Tail Extension (Theorem 4, §S2)

Extends the LDP bound to **heavy-tailed demand** (Pareto, lognormal) via **Pollaczek-Khinchine renewal theory**, where classical Cramér conditions fail. The depletion probability decays polynomially:

> $P(\mathcal{D}) \geq \frac{\rho}{1-\rho} \cdot \frac{1}{\alpha} \left( \frac{x_m}{B_{\text{hot}}} \right)^{\alpha-1}$

| Property | Theorem 3 (LDP) | Theorem 4 (Subexponential) |
|----------|-----------------|---------------------------|
| Decay | $e^{-\theta^* B}$ (exponential) | $B^{-(\alpha-1)}$ (polynomial) |
| Buffer scaling | $B \sim \log(1/\varepsilon)$ | $B \sim \varepsilon^{-1/(\alpha-1)}$ |
| Dominant event | Many small excesses | One big jump |
| Gap at ε=10⁻⁹, α=1.5 | ~2×10⁴ bits | ~4×10¹⁴ bits |

### 5. OPES Cold Pool — Zero Interruption (Theorem 5, §3.4)

Introduces **One-Way Physical Erasure Storage** (OPES) — a custom read-only HDD whose sectors auto-zero upon read — governed by three physical axioms:

| Axiom | Description |
|-------|-------------|
| **A1. Offline injection** | Key material injected via physically disconnected channel |
| **A2. Read-only** | No write/modify operations possible after injection |
| **A3. Read-after-self-destruct** | Each sector is zeroed immediately after its first read |

Proves that when $Q_{\text{cold}}(0) \geq S_{\max}(T_{\text{life}})$, the **service interruption probability is mathematically zero**.

### 6. Adaptive Dynamic Encryption (§4.4)

Three-tier encryption based on the α ratio (Q-Segment Header, byte 1, range 0–255):

| α range | Encryption mode | Security |
|---------|----------------|----------|
| α ≥ 200 | Mode A: Pure quantum OTP | Information-theoretic |
| 75 ≤ α < 200 | Mode B: QKD + AES-256 hybrid | Quantum + classical |
| α < 75 | Mode C: PQC (Kyber-1024) only | Quantum-resistant |

**Downgrade rules:** When $F_{\text{hot}} < B_{\text{hot}}(\varepsilon)$, all levels except L4 downgrade one tier. Recovery requires $F_{\text{hot}} \geq 2 B_{\text{hot}}$ for two consecutive readings.

### 7. WDM Three-Mode Adaptive Control (§4.2)

Per-hop WDM controllers dynamically switch between three modes based on total buffer level $F_{\text{total}}$:

| Mode | Rate multiplier | Trigger | Effect |
|------|:---:|------|------|
| **Power** | 1.25× | $F_{\text{total}} \geq 0.7 \cdot B_{\text{hot}}$ | Maximum key generation throughput |
| **Normal** | 1.0× | $0.3 \cdot B_{\text{hot}} \leq F_{\text{total}} < 0.7 \cdot B_{\text{hot}}$ | Balanced operation |
| **Throttling** | 0.625× | $F_{\text{total}} < 0.3 \cdot B_{\text{hot}}$ | Conservation mode |

### 8. Multi-Address Rotation DoS Defense (§4.5)

N=16 address pool per relay with **HMAC-SHA256** deterministic rotation. Each hop independently rotates addresses every $T_{\text{hop}}$ seconds, reducing DoS hit rate from 100% to ~6.25% (1/N).

**Attack models:**
| Model | Pattern | Detection |
|-------|---------|-----------|
| Random | Uniform random address jamming | ~93.75% deflection |
| Sweep | Sequential address sweep | Early detection via consecutive hit count |
| Burst | Simultaneous multi-address attack | Matrix multi-path sharding + PowerPaint restoration |

### 9. Physical Delay-Based Intercept-Resend Detection (§4.1)

Each path continuously monitors round-trip quantum transmission delay against a calibrated baseline. Intercept-resend attacks introduce $2 \times d_{\text{baseline}}$ delay, exceeding the threshold $\tau = 0.1 \cdot d_{\text{baseline}}$.

| Parameter | Value |
|-----------|-------|
| Baseline (30 km fiber) | 0.15 ms |
| Detection threshold | 10% of baseline |
| Restoration | 5 consecutive clean rounds |
| Monte Carlo detection rate | ~100% (10–100 km) |

### 10. Cross-Hop XOR Relay (§4.6)

Relay nodes perform XOR operations before forwarding — an intercepted XOR result on any single relay reveals no information about the original key, providing hop-by-hop information-theoretic security.

### 11. Session Handshake State Machine (§4.7)

Three-stage session management: **Setup** (path negotiation + capability exchange) → **Active** (key streaming + monitoring) → **Teardown** (graceful shutdown or emergency interrupt). Includes timeout recovery with exponential backoff.

---

## Encryption Levels

| Level | Name | Key Source | Method | Security Level |
|:---:|------|------|------|------|
| **L0** | Public | None | None | — |
| **L1** | Ordinary | S1 (Pre-shared) | AES-256-GCM | Classical |
| **L2** | Sensitive | S2 (PQC KEM) | Kyber-1024 | Quantum-Resistant |
| **L3** | Confidential | S3 (QKD) | QKD + AES-256 | Information-Theoretic |
| **L4** | Top-Secret | S3 + S2 | QKD + PQC + AES | Multi-Layer |

> L4 **never** downgrades — it relies on OPES cold-pool replenishment (Theorem 5). All other levels have one-tier downgrade capability.

---

## Key Parameters

| Parameter | Symbol | Default | Description |
|-----------|--------|:---:|------|
| Parallel paths | $K$ | 4 | Number of independent quantum channels |
| Relay hops | $H$ | 3 | Number of intermediate trusted-relay nodes |
| Fiber distance per hop | $d_{\text{hop}}$ | 30 km | Physical fiber length between adjacent nodes |
| Fiber attenuation | $\alpha_{\text{fiber}}$ | 0.2 dB/km | Standard SMF-28 attenuation at 1550 nm |
| Channel transmittance | $T$ | 0.251 | $10^{-\alpha_{\text{fiber}} \cdot d_{\text{hop}} / 10}$ |
| Hot pool capacity | $B_{\text{hot}}$ | $10^6$ bits | Per-path hot buffer size |
| Cold pool capacity | $Q_{\text{cold}}$ | $10^9$ bits | OPES offline reserve ($1000 \times B_{\text{hot}}$) |
| Key generation rate | $G_i$ | $10^4$ bps | Per-path Poisson key generation |
| Demand tail index | $\alpha$ | 1.5 | Pareto shape parameter for demand distribution |
| ON probability | $\rho$ | 0.3 | Probability of demand in a given time slot |
| Address pool size | $N$ | 16 | Number of relay addresses for DoS rotation |
| Rotation interval | $T_{\text{hop}}$ | 2 s | Time between address rotations |
| Delay baseline | $d_0$ | 0.15 ms | Baseline RTD at 30 km |
| Delay threshold | $\tau$ | 10% | Anomaly detection threshold (relative to baseline) |
| History buffer | $M$ | 4 | WDM decision history window size |
| Clock rate | $f_{\text{clock}}$ | 1 GHz | QKD pulse repetition rate |
| Detector efficiency | $\eta$ | 0.3 | Single-photon detection efficiency |
| Dark count probability | $p_{\text{dark}}$ | $10^{-6}$ | Detector dark count per gate |
| BB84 mean photon number | $\mu$ | 0.5 | Signal state intensity |
| Decoy state intensities | $\nu_1 : \nu_2 : 0$ | 0.1 : 0 : 6:3:1 | Three-decoy protocol signal ratios |
| QBER (30 km) | QBER | 0.03 | Estimated quantum bit error rate |
| Cascade rounds | — | ~4 | Multi-round binary parity correction |
| Toeplitz compression ratio | — | $1 - h_2(\text{QBER}) - \text{leak}_{\text{EC}}$ | Privacy amplification factor |

---

## Installation

### Prerequisites

- Python ≥ 3.9
- pip or conda

### Option 1: pip (Quick Start)

```bash
# Clone the repository
git clone https://github.com/MP-QKD-TP/Quantum-Key-Distribution-Transport-Protocol.git
cd Quantum-Key-Distribution-Transport-Protocol/sim/qunetsim

# Install dependencies
pip install -r requirements.txt
```

### Option 2: Anaconda (Recommended)

```bash
# Create isolated environment
conda create -n qkd python=3.11
conda activate qkd
pip install qunetsim numpy matplotlib scipy
```

### Dependencies

| Package | Version | Purpose | Link |
|----------|---------|------|------|
| **QuNetSim** | latest | Quantum network simulation framework (BB84, decoy-state, QKD primitives) | [tqsd/QuNetSim](https://github.com/tqsd/QuNetSim) |
| **NumPy** | ≥1.24.0 | Numerical computation, random sampling (Poisson, Pareto, Exponential) | [numpy.org](https://numpy.org) |
| **SciPy** | ≥1.10.0 | Statistical functions, optimization (`brentq` saddle-point solver) | [scipy.org](https://scipy.org) |
| **Matplotlib** | ≥3.7.0 | Publication-quality SVG figures (Agg backend, 150 dpi) | [matplotlib.org](https://matplotlib.org) |

> **Fallback mode:** When QuNetSim is not installed, the simulation automatically falls back to pure-Python/NumPy models with **identical mathematical output**. All reproducible results in this repository can be generated without QuNetSim.

---

## Quick Start

### Basic Simulation

```bash
cd sim/qunetsim

# 1-hour simulation with 4 paths, 3 hops, no attack
python run_simulation.py --K 4 --hops 3 --duration 3600 --output results.json

# Generate 8 SVG publication-quality figures
python analysis.py results.json ../../figures
```

### Attack Scenarios

```bash
# DoS attack — validates multi-address rotation defense (§4.5)
python run_simulation.py --K 4 --hops 3 --duration 3600 --attack dos --output results_dos.json

# Delay attack — validates intercept-resend detection (§4.1)
python run_simulation.py --K 4 --hops 3 --duration 3600 --attack delay --output results_delay.json

# Combined attack — validates full protocol stack resilience
python run_simulation.py --K 4 --hops 3 --duration 3600 --attack combined --output results_combined.json
```

### Simulation Parameters

| Parameter | Type | Default | Description |
|-----------|------|:---:|------|
| `--K` | `int` | 4 | Number of parallel quantum paths |
| `--hops` | `int` | 3 | Number of relay hops |
| `--duration` | `int` | 3600 | Simulation duration (seconds) |
| `--attack` | `str` | `none` | Attack type: `none` / `delay` / `dos` / `combined` |
| `--alpha` | `float` | 1.5 | Pareto tail index (demand distribution shape) |
| `--output` | `str` | `results.json` | Output JSON file path |
| `--seed` | `int` | 42 | Random seed for reproducibility |
| `-v` | `flag` | `false` | Verbose (DEBUG-level) logging |

---

## Simulation Results

### Performance Characteristics

| Metric | Value |
|--------|-------|
| Simulated time | 3,600 s (1 hour) |
| Wall-clock time | < 0.6 s |
| Key generation model | SKR formula estimation (not per-photon BB84) |
| SVGs generated | 8 figures in ~5 s |

### Scenario Validation (4 × 3600s)

| Scenario | Interruption | Depletions | Cold Pool % | WDM Switches | DoS Hit Rate |
|----------|:---:|:---:|:---:|:---:|:---:|
| **None** | 0 | 7 | 0.65% | 11 | 0% |
| **DoS** | 0 | 7 | 0.65% | 11 | 100%* |
| **Delay** | 0 | 8 | 0.65% | 11 | 0% |
| **Combined** | 0 | 8 | 0.65% | 11 | 100%* |

> Interruptions observed: 0 / 4 runs. One-sided 95% upper bound on interruption probability per 3600s run: < 0.75 (rule of three, N=4).
>
> \* DoS hit rate = 100% means all N=16 addresses were jammed within the simulation window, but **zero service interruption** was maintained due to OPES cold-pool fallback and matrix multi-path sharding.

### Output Figures

| Figure | File | Content |
|:---:|------|------|
| 1 | `fig1-bhot-vs-depletion.svg` | Theorem 3: $B_{\text{hot}}$ vs $P(\text{depletion})$ — log-log with LDP theory line |
| 2 | `fig2-heavy-vs-thin.svg` | Theorem 4: Pareto(α=1.5) vs Exponential(λ=3) $F_{\text{hot}}$ trajectories |
| 3 | `fig3-hotpool-timeseries.svg` | Hot pool water level time series (4 paths) |
| 4 | `fig4-coldpool.svg` | $Q_{\text{cold}}$ level with transfer event markers |
| 5 | `fig5-wdm-modes.svg` | WDM mode timeline as color-filled heatmap |
| 6 | `fig6-dos-hitrate.svg` | DoS hit rate with rotation (~6.25%) vs without (100%) |
| 7 | `fig7-delay-detection.svg` | Intercept-resend detection rate vs fiber distance (10–100 km) |
| 8 | `fig8-dashboard.svg` | 2×4 comprehensive dashboard |

---

## Repository Structure

```
Quantum-Key-Distribution-Transport-Protocol/
├── sim/
│   ├── README.md                    # Full simulation documentation
│   └── qunetsim/
│       ├── __init__.py              # Package metadata (10 modules documented)
│       ├── qkd_network.py           # QKDTopology — K×hops network model with 12 channels
│       ├── qkd_protocol.py          # QKDSession — BB84 + decoy state + Cascade + privacy amplification
│       ├── transport_layer.py       # QSegmentHeader (4B) + SegmentGroup + TransportLayer (§4.3)
│       ├── hot_pool.py              # HotPool + HotPoolManager — §4.2 FIFO hot buffer management
│       ├── cold_pool.py             # ColdPool — §3.2 OPES cold pool (Theorem 5)
│       ├── wdm_control.py           # WDMController — 3-mode (0.625×/1.0×/1.25×) adaptive control
│       ├── address_rotation.py       # AddressPool (N=16) + DoSAttacker — §4.5 HMAC-SHA256 rotation
│       ├── delay_detection.py        # DelayMonitor — §4.1 baseline + 10% threshold detection
│       ├── run_simulation.py         # Full simulation runner (all 10 modules integrated)
│       ├── analysis.py               # 8-figure SVG visualization generator
│       └── requirements.txt          # Module-level dependencies
├── figures/
│   ├── fig1-protocol-architecture.svg
│   ├── fig1-complete-framework.svg
│   ├── fig2-system-architecture.svg
│   ├── fig2-theorem-progression.svg
│   ├── fig1-bhot-vs-depletion.svg
│   ├── fig2-heavy-vs-thin.svg
│   ├── fig3-hotpool-timeseries.svg
│   ├── fig4-coldpool.svg
│   ├── fig5-wdm-modes.svg
│   ├── fig6-dos-hitrate.svg
│   ├── fig7-delay-detection.svg
│   └── fig8-dashboard.svg
├── LICENSE
├── CITATION.cff
├── .gitignore
└── README.md
```

---

## Mathematical Framework

| Theorem | Domain | Statement | Tool |
|:---:|------|------|------|
| **1** | Information theory | Per-path independent processing achieves asymptotic capacity upper bound | Jensen's inequality |
| **2** | Convex optimization | Shadow price λᵢ governs globally optimal traffic allocation | KKT conditions |
| **3** | Large deviations | $\Lambda'_p(\theta^*) = B_{\text{hot}} / \Delta t$ gives minimum buffer for bounded depletion | Cramér-Lundberg saddle point |
| **4** | Subexponential theory | Polynomial buffer scaling $B \sim \varepsilon^{-1/(\alpha-1)}$ for heavy-tailed demand | Pollaczek-Khinchine renewal |
| **5** | OPES cold pool | $P(\text{interrupt}) = 0$ when $Q_{\text{cold}}(0) \geq S_{\max}(T_{\text{life}})$ | Physical information redundancy |

![Theorem Progression](figures/fig2-theorem-progression.svg)

**Theorem Progression.** Theorem chain from decoupling (Theorem 1) through allocation (2), buffering (3/4), to zero-interruption backstop (5).

---

## References

40 citations spanning QKD protocols (BB84, E91, MDI-QKD), trusted-relay networks (Tokyo, SECOQC, Beijing-Shanghai), large deviation theory, subexponential theory, post-quantum cryptography (Kyber/Dilithium), and quantum internet architecture.

Preprint: [Research Square, DOI: 10.21203/rs.3.rs-10507319/v1](https://doi.org/10.21203/rs.3.rs-10507319/v1)

---

## Citation

```bibtex
@misc{mpqkdtp2026,
  title   = {Multi-Path Quantum Key Distribution Transport: A Four-Order Mathematical Framework with Provable Zero-Interruption},
  year    = {2026},
  note    = {Preprint on Research Square, DOI: 10.21203/rs.3.rs-10507319/v1}
}
```

---

## License

MIT License — see [LICENSE](LICENSE) for full text.
