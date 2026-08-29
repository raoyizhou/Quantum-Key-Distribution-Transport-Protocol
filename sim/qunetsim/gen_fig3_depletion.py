#!/usr/bin/env python3
"""Generate fig3-depletion-simulation.pdf with new simulation data.

F_hot_levels is structured as: for hop in range(hops): for path in range(K)
So indices: hop0_path0, hop0_path1, hop0_path2, hop0_path3, hop1_path0, ...
We extract per-path data from the first hop (indices 0-3).
"""

import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

# Load new simulation results
with open('results_baseline.json', 'r') as f:
    data = json.load(f)

events = data['events']
K = 4

# Extract F_hot levels per path (first hop only) over time
times = []
f_hot_all = {i: [] for i in range(K)}

for e in events:
    t = e.get('t', 0)
    f_hot = e.get('F_hot_levels', [])
    if f_hot and len(f_hot) >= K:
        times.append(t)
        for i in range(K):
            f_hot_all[i].append(f_hot[i])

times = np.array(times)
for i in range(K):
    f_hot_all[i] = np.array(f_hot_all[i])

# Create figure
fig, ax = plt.subplots(1, 1, figsize=(10, 5))

colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728']
labels = [f'Path {i+1}' for i in range(K)]

for i in range(K):
    ax.plot(times, f_hot_all[i] / 1e6, color=colors[i], linewidth=1.2, label=labels[i], alpha=0.85)

# Add threshold line (10% of B_hot = 0.1 * 10^6 = 100000 bits = 0.1 Mbits)
ax.axhline(y=0.1, color='red', linestyle='--', linewidth=1.5, alpha=0.7, label='Depletion threshold (10%)')

ax.set_xlabel('Time (s)', fontsize=12)
ax.set_ylabel('Hot-pool level ($F_{\\mathrm{hot}}$) in Mbits', fontsize=12)
ax.set_title('Pool Depletion Dynamics Across $K=4$ Paths (Baseline, 3,600 s)', fontsize=13)
ax.legend(loc='upper right', fontsize=10)
ax.set_xlim(0, 3600)
ax.set_ylim(0, 1.1)
ax.grid(True, alpha=0.3)

plt.tight_layout()
plt.savefig('fig3-depletion-simulation.pdf', format='pdf', dpi=150, bbox_inches='tight')
plt.close()

import os
print(f'Generated: fig3-depletion-simulation.pdf ({os.path.getsize("fig3-depletion-simulation.pdf")} bytes)')
