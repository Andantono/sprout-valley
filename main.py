#!/usr/bin/env python3
"""
穗谷镇 / Sprout Valley —— 启动入口
====================================
用法：
    python main.py                # 正常启动
    python main.py --headless     # 无窗口运行（自检）
"""

import os
import sys

# 确保从任意目录启动都能正确导入
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sprout.game import main  # noqa: E402

if __name__ == "__main__":
    main()
