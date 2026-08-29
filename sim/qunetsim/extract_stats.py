#!/usr/bin/env python3
"""Extract detailed statistics from new simulation results."""

import json

scenarios = ['baseline', 'dos', 'delay', 'combined']

for s in scenarios:
    fname = f'results_{s}.json'
    with open(fname, 'r') as f:
        data = json.load(f)
    
    events = data['events']
    
    # Extract F_hot levels per path per event
    # Each event has F_hot_levels (list of K values) and alpha
    f_hot_mins = []
    f_hot_means = []
    alphas = []
    
    for e in events:
        f_hot = e.get('F_hot_levels', [])
        if f_hot:
            f_hot_mins.append(min(f_hot))
            f_hot_means.append(sum(f_hot) / len(f_hot))
        alpha = e.get('alpha', 127)
        alphas.append(alpha)
    
    # Compute statistics
    import numpy as np
    f_hot_means = np.array(f_hot_means)
    f_hot_mins = np.array(f_hot_mins)
    alphas = np.array(alphas)
    
    print(f"\n=== {s} ===")
    print(f"  mu(F_hot) = {np.mean(f_hot_means):.2e}")
    print(f"  sigma(F_hot) = {np.std(f_hot_means):.2e}")
    print(f"  min(F_hot) = {np.min(f_hot_mins):.2e}")
    print(f"  mu(alpha) = {np.mean(alphas):.1f}")
    print(f"  Events: {len(events)}")
