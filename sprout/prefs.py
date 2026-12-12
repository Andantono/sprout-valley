"""
Sprout Valley · 偏好设置持久化
==============================
把音量、缩放、存档槽位等偏好写入用户配置文件，
下次启动时自动恢复。
"""

from __future__ import annotations

import json
import os
from typing import Dict

from .config import SAVE_DIR

CONFIG_PATH = os.path.join(SAVE_DIR, "settings.json")


def load_config() -> Dict:
    """读取配置文件（不存在或损坏时返回空 dict）。"""
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(values: Dict) -> None:
    """写入配置文件（失败时静默忽略，不影响游戏运行）。"""
    try:
        os.makedirs(SAVE_DIR, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(values, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
