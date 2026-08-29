"""
Utility Functions
==================

跨模块共享的数学工具函数。
"""

import math


def binary_entropy(x: float) -> float:
    """二进制熵函数 h₂(x) = -x·log₂(x) - (1-x)·log₂(1-x)"""
    if x <= 0 or x >= 1:
        return 0.0
    return -x * math.log2(x) - (1.0 - x) * math.log2(1.0 - x)
