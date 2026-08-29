#!/usr/bin/env python3
"""Generate graphical-abstract.pdf using matplotlib."""

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import numpy as np

fig, ax = plt.subplots(1, 1, figsize=(12, 4))
ax.set_xlim(0, 12)
ax.set_ylim(0, 4)
ax.axis('off')
fig.patch.set_facecolor('white')

# Title
ax.text(6, 3.7, 'Multi-Path QKD Transport Protocol', fontsize=14, fontweight='bold',
        ha='center', va='center', color='#1a1a2e')

# === Left: Alice ===
alice_box = FancyBboxPatch((0.3, 1.5), 1.2, 1.0, boxstyle="round,pad=0.1",
                            facecolor='#e8f4f8', edgecolor='#1f77b4', linewidth=1.5)
ax.add_patch(alice_box)
ax.text(0.9, 2.0, 'Alice', fontsize=11, fontweight='bold', ha='center', va='center')

# === 4 Paths (colored arrows) ===
path_colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728']
for i, color in enumerate(path_colors):
    y = 0.5 + i * 0.25
    ax.annotate('', xy=(3.5, 2.0 + (i-1.5)*0.15), xytext=(1.6, 2.0),
                arrowprops=dict(arrowstyle='->', color=color, lw=2))

# Label for paths
ax.text(2.5, 3.0, 'K=4 Paths', fontsize=9, ha='center', va='center', color='#555')
ax.text(2.5, 0.2, 'WDM + Address Rotation', fontsize=8, ha='center', va='center', color='#777')

# === Middle: Trusted Relay ===
relay_box = FancyBboxPatch((3.5, 1.0), 1.5, 2.0, boxstyle="round,pad=0.1",
                           facecolor='#fff3e0', edgecolor='#ff7f0e', linewidth=1.5)
ax.add_patch(relay_box)
ax.text(4.25, 2.8, 'Trusted Relay', fontsize=10, fontweight='bold', ha='center', va='center')
ax.text(4.25, 2.2, 'XOR Multi-Hop', fontsize=8, ha='center', va='center', color='#555')
ax.text(4.25, 1.7, 'Segment Group', fontsize=8, ha='center', va='center', color='#555')
ax.text(4.25, 1.3, 'Hot+Cold Pool', fontsize=8, ha='center', va='center', color='#555')

# === Arrow from Relay to Aggregation ===
ax.annotate('', xy=(6.5, 2.0), xytext=(5.1, 2.0),
            arrowprops=dict(arrowstyle='->', color='#333', lw=2))

# === Aggregation Box ===
agg_box = FancyBboxPatch((6.5, 1.3), 1.8, 1.4, boxstyle="round,pad=0.1",
                          facecolor='#f0f8e8', edgecolor='#2ca02c', linewidth=1.5)
ax.add_patch(agg_box)
ax.text(7.4, 2.5, 'Aggregation', fontsize=10, fontweight='bold', ha='center', va='center')
ax.text(7.4, 2.0, r'$\pi_1$'+r'$\rightarrow$'+r'$\pi_2$'+r'$\rightarrow$'+r'$\pi_3$'+r'$\rightarrow$'+r'$\pi_4$',
        fontsize=9, ha='center', va='center', color='#2ca02c')
ax.text(7.4, 1.6, 'Four-Order Theorem Chain', fontsize=8, ha='center', va='center', color='#555')

# === Arrow from Aggregation to Application ===
ax.annotate('', xy=(9.5, 2.0), xytext=(8.4, 2.0),
            arrowprops=dict(arrowstyle='->', color='#333', lw=2))

# === Right: Application Layer ===
app_box = FancyBboxPatch((9.5, 1.0), 2.0, 2.0, boxstyle="round,pad=0.1",
                          facecolor='#f8e8f4', edgecolor='#9467bd', linewidth=1.5)
ax.add_patch(app_box)
ax.text(10.5, 2.8, 'Application Layer', fontsize=10, fontweight='bold', ha='center', va='center')
ax.text(10.5, 2.3, r'Quantum OTP ($\alpha{=}255$)', fontsize=8, ha='center', va='center', color='#555')
ax.text(10.5, 1.9, r'Kyber-768 PQC ($\alpha{=}0$)', fontsize=8, ha='center', va='center', color='#555')
ax.text(10.5, 1.5, r'Matrix Data (PSNR$\geq$28dB)', fontsize=8, ha='center', va='center', color='#555')

# === Bottom: Key Metrics Box ===
metrics_box = FancyBboxPatch((2.5, 0.2), 7.0, 0.6, boxstyle="round,pad=0.05",
                              facecolor='#f5f5f5', edgecolor='#999', linewidth=1)
ax.add_patch(metrics_box)
ax.text(6.0, 0.5, r'Zero Interruptions | 14,400s simulated | $\varepsilon_{\rm total} \leq 10^{-8}$ | K=4 paths | N=16 addresses',
        fontsize=9, ha='center', va='center', color='#333')

plt.tight_layout(pad=0.5)
plt.savefig('graphical-abstract.pdf', format='pdf', dpi=150, bbox_inches='tight')
plt.close()

import os
print(f'Generated: graphical-abstract.pdf ({os.path.getsize("graphical-abstract.pdf")} bytes)')
