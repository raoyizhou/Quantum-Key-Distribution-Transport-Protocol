"""
QKD Transport Protocol Simulation Package
==========================================

基于 QuNetSim 框架的多路径 QKD 传输协议仿真套件。

本包实现论文 "Multi-Path Quantum Key Distribution Transport: A Four-Order Mathematical Framework with Provable Zero-Interruption"
中提出的四阶渐进数学框架及其工程实例化协议栈，包含以下 10 个模块：

1. qkd_network.py
   节点不相交多路径拓扑构建（§3.1）。基于 QuNetSim 的 Network API 构建 K 条独立路径，
   每条路径包含可信中继节点链。若 QuNetSim 未安装，回退到纯 Python dict 模拟拓扑。

2. qkd_protocol.py
   单路径 QKD 会话（§4.1 + §4.4）。实现 BB84 诱骗态协议、Cascade 纠错、Toeplitz 隐私放大。
   包含完整密钥生成管线和 SKR 快速估算方法。

3. transport_layer.py
   多路径传输协调层（§4.3 + §5.2）。实现 Q-Segment Header 编解码、分片组管理、
   NACK 重传和影子价格流量分配。

4. hot_pool.py
   热池缓冲管理（§4.2）。实现泊松生成 / Pareto 重尾消费 / 枯竭统计，
   以及多路径多跳热池聚合管理。

5. cold_pool.py
   OPES 冷池模型（§3.2 + §5.4）。实现单向物理擦除存储（读后即焚），
   以及热-冷级联中断判定。

6. wdm_control.py
   WDM 三模式控制器（§4.2）。根据热池总水位动态调整密钥生成速率倍率。

7. address_rotation.py
   多地址池轮转 DoS 防御（§4.5）。N 个地址标识由 HMAC-SHA256 派生，
   攻击者命中率降为 1/N。

8. delay_detection.py
   物理延迟检测器（§4.1）。通过光子飞行时间偏差检测拦截-重发攻击。

9. run_simulation.py
   完整协议栈仿真运行器。集成所有模块，支持四种攻击场景。

10. analysis.py
    仿真结果可视化。生成 8 张 SVG 论文图表。

依赖：
    - QuNetSim (可选)
    - numpy >= 1.24.0
    - scipy >= 1.10.0
    - matplotlib >= 3.7.0
"""

__version__ = "0.1.0"
__all__ = [
    "qkd_network",
    "qkd_protocol",
    "transport_layer",
    "hot_pool",
    "cold_pool",
    "wdm_control",
    "address_rotation",
    "delay_detection",
    "run_simulation",
    "analysis",
]
