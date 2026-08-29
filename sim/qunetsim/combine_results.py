#!/usr/bin/env python3
"""Combine results from 4 scenarios into a single JSON file."""

import json

scenarios = ['baseline', 'dos', 'delay', 'combined']
all_results = {}

for s in scenarios:
    fname = f'results_{s}.json'
    with open(fname, 'r') as f:
        all_results[s] = json.load(f)

# Save combined results
with open('results_all.json', 'w') as f:
    json.dump(all_results, f, indent=2)

# Print summary
print('=' * 60)
print('SIMULATION RESULTS SUMMARY (4 scenarios x 3600s = 14,400s)')
print('=' * 60)
for s in scenarios:
    r = all_results[s]
    summary = r.get('summary', {})
    int_time = summary.get('interruption_time', 'N/A')
    deps = summary.get('total_depletions', 0)
    cold_util = summary.get('cold_pool_utilization', 0)
    hit_rate = summary.get('address_hit_rate', 0)
    wdm_changes = summary.get('wdm_mode_changes', 0)
    avg_alpha = summary.get('avg_alpha', 0)
    min_fhot = summary.get('min_F_hot', 0)
    print(f'  [{s:10s}] Int: {int_time}, Dep: {deps}, ColdPool: {cold_util:.4f} ({cold_util*100:.2f}%)')
    print(f'             WDM: {wdm_changes}, HitRate: {hit_rate:.4f}, AvgAlpha: {avg_alpha:.1f}, MinFhot: {min_fhot:.0f}')

print()
print(f'Combined results saved to: results_all.json')
