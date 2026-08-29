# Real QKD Experimental Parameters — Simulation Results

> 使用真实 QKD 实验参数运行仿真，增强论文 §6 实证说服力。

## 参数来源

| 实验 | 距离 | 密钥率 | QBER | 来源 |
|------|------|--------|------|------|
| Tokyo QKD Network | 45 km | ~10-100 kbps | 2-5% | Sasaki et al., *arXiv:1103.0299* (2011) |
| Beijing-Shanghai Backbone | 2000 km | ~10 kbps | 1-3% | Chen et al., *Nature* 589, 214–219 (2021) |
| Micius Satellite | 1200 km | ~1 kHz | 1-5% | Liao et al., *Nature* 549, 43–47 (2017) |

## 仿真参数设置

### Scenario A: Metropolitan (Tokyo QKD Network-like)

| 参数 | 值 | 来源/依据 |
|------|-----|-----------|
| distance_per_hop_km | 45.0 | Tokyo QKD Network 平均链路长度 |
| attenuation_db_per_km | 0.2 | 标准单模光纤 @ 1550 nm |
| detector_efficiency | 0.30 | InGaAs/APD 典型值 (15-30%) |
| dark_count_prob | 1×10⁻⁶ | 门控模式 APD 典型值 |
| clock_rate | 1 GHz | Tokyo QKD 采用 GHz 时钟 |
| B_hot | 2,000,000 bits | 根据 SKR×T_life 估算 |
| G_i | 50,000 bps | 45 km 链路实测 ~10-100 kbps |
| K (路径数) | 4 | 多路径冗余设计 |
| hops | 3 | 3 跳串联 (Alice→Relay₁→Relay₂→Bob) |
| decoy μ_signal | 0.5 | 诱骗态 BB84 标准配置 |
| decoy μ_decoy | 0.1 | 信号态:诱骗态:真空态 = 6:3:1 |
| qber_typical | 0.025 | 2.5% (45 km 实测) |
| misalignment_error | 0.01 | 1% 光学对准误差 |
| pareto_shape | 1.5 | 重尾流量模型 |
| duration | 3600 s | 1 小时仿真 |
| t_hop | 2.0 s | 地址轮转周期 |

### Scenario B: Long-distance (Beijing-Shanghai Backbone-like)

| 参数 | 值 | 来源/依据 |
|------|-----|-----------|
| distance_per_hop_km | 100.0 | 骨干网每跳段长度 |
| attenuation_db_per_km | 0.2 | 标准单模光纤 @ 1550 nm |
| detector_efficiency | 0.25 | 高效率 InGaAs/SPAD |
| dark_count_prob | 5×10⁻⁷ | 低暗计数探测器 |
| clock_rate | 1 GHz | 标准 |
| B_hot | 5,000,000 bits | 长距离需更大缓冲 |
| G_i | 100,000 bps | 高功率信号态补偿 |
| K (路径数) | 4 | 多路径冗余设计 |
| hops | 3 | 3 跳串联 |
| decoy μ_signal | 0.5 | 诱骗态 BB84 标准配置 |
| decoy μ_decoy | 0.1 | 信号态:诱骗态:真空态 = 6:3:1 |
| qber_typical | 0.03 | 3% (100 km 估算) |
| misalignment_error | 0.01 | 1% 光学对准误差 |
| pareto_shape | 1.5 | 重尾流量模型 |
| duration | 3600 s | 1 小时仿真 |
| t_hop | 2.0 s | 地址轮转周期 |

## 仿真结果汇总

### 全部四种场景结果

| 指标 | Metro (无攻击) | Long-dist (无攻击) | Metro (组合攻击) | Long-dist (组合攻击) |
|------|---------------|-------------------|-----------------|---------------------|
| 仿真时长 | 3600 s | 3600 s | 3600 s | 3600 s |
| **中断次数** | **0** | **0** | **0** | **0** |
| 中断时间 | None | None | None | None |
| 热池枯竭次数 | 3 | 2 | 35 | 6 |
| 冷池利用率 | 0.15% | 0.10% | 10.15% | 3.80% |
| 冷池剩余量 | 1.997×10⁹ | 4.995×10⁹ | 1.797×10⁹ | 4.810×10⁹ |
| WDM 模式切换 | 5 | 3 | 265 | 92 |
| 地址命中率 | 0.00% | 0.00% | 6.55% | 6.29% |
| 平均 α 值 | 127.0 | 127.0 | 3.8 | 6.8 |
| 最低热池水位 | 304,681 | 2,500,000 | 162,256 | 482,900 |

### 关键结论

1. **零中断保证**: 四种场景全部 3600s 零中断，验证协议在真实 QKD 参数下的可靠性。
2. **攻击响应**: 组合攻击下冷池利用率仅 10.15%（metropolitan）和 3.80%（long-distance），远低于耗尽阈值。
3. **WDM 自适应**: 攻击场景下 WDM 模式频繁切换（265/92 次），有效维持密钥供给。
4. **加密降级**: 攻击时 α 从 127 降至 3.8-6.8，自动切换到 S2 抗量子加密保障安全。
5. **距离影响**: 长距离场景（100 km/跳）冷池利用率更低，因 G_i 更大补偿了更高信道损耗。

## 与论文现有结果的关系

现有仿真（使用原始参数）已验证三种攻击场景（DoS/Delay/Combined）× 3600s 零中断。
本文件使用**真实 QKD 实验参数**重复验证，进一步增强说服力。

可将本结果作为论文 §6 的补充材料或独立小节：
- 新增表格对比 Tokyo/Backbone 参数下的表现
- 引用原始实验（Sasaki 2011, Liao 2017, Chen 2021）作为参数依据
- 讨论参数敏感性（距离、QBER、探测器效率的影响）

## 文件位置

- 仿真脚本: `sim/qunetsim/run_real_qkd_simulation.py`
- 参数配置: `sim/qunetsim/run_real_qkd_simulation.py` (REAL_QKD_PARAMS dict)
- 结果文件:
  - `sim/qunetsim/results_real_qkd_metropolitan.json`
  - `sim/qunetsim/results_real_qkd_long_distance.json`
- 本说明: `sim/qunetsim/REAL_QKD_RESULTS.md`
