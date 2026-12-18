"""
Sprout Valley · 设置
==================
设置项定义与调整逻辑，供设置界面使用。

包含：
  * 音乐 / 音效音量
  * 显示缩放（整数倍 / 全屏）
  * 存档槽位（3 个）
  * 操作说明
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple


@dataclass
class Setting:
    key: str
    name_cn: str
    name_en: str
    kind: str                 # slider / choice / action
    values: Optional[List] = None       # choice 的可选项
    labels_cn: Optional[List[str]] = None
    labels_en: Optional[List[str]] = None
    action: Optional[str] = None        # action 的标识
    hint_cn: str = ""
    hint_en: str = ""


SETTINGS: List[Setting] = [
    Setting("music", "音乐音量", "Music", "slider",
            hint_cn="← → 调整背景音乐大小", hint_en="Adjust background music"),
    Setting("sfx", "音效音量", "Sound", "slider",
            hint_cn="← → 调整音效大小", hint_en="Adjust sound effects"),
    Setting("scale", "显示缩放", "Scale", "choice",
            values=[1, 2, 3],
            labels_cn=["1x", "2x", "3x"],
            labels_en=["1x", "2x", "3x"],
            hint_cn="改变窗口的放大倍率", hint_en="Change window zoom"),
    Setting("fullscreen", "全屏", "Fullscreen", "choice",
            values=[False, True],
            labels_cn=["关", "开"],
            labels_en=["Off", "On"],
            hint_cn="也可以随时按 F11 切换", hint_en="Or press F11 anytime"),
    Setting("slot", "存档槽位", "Save Slot", "choice",
            values=[0, 1, 2],
            labels_cn=["槽位 1", "槽位 2", "槽位 3"],
            labels_en=["Slot 1", "Slot 2", "Slot 3"],
            hint_cn="选择要使用的存档位置", hint_en="Choose where to save"),
    Setting("controls", "操作说明", "Controls", "action",
            action="controls",
            hint_cn="查看所有按键", hint_en="Show all key bindings"),
]


class SettingsState:
    """设置状态：保存当前值并提供调整方法。"""

    def __init__(self) -> None:
        self.values: Dict[str, object] = {
            "music": 0.55,
            "sfx": 0.6,
            "scale": 2,
            "fullscreen": False,
            "slot": 0,
        }
        self.index = 0
        self.show_controls = False

    # ---- 取值 ----
    def get(self, key: str):
        return self.values.get(key)

    def set(self, key: str, value) -> None:
        self.values[key] = value

    # ---- 调整 ----
    def adjust(self, delta: int, audio=None) -> Optional[str]:
        """按左右方向调整当前项，返回需要执行的副作用标识。"""
        if not SETTINGS:
            return None
        s = SETTINGS[self.index]
        if s.kind == "slider":
            v = float(self.values.get(s.key, 0.5))
            v = max(0.0, min(1.0, round(v + delta * 0.1, 2)))
            self.values[s.key] = v
            if audio is not None:
                if s.key == "music":
                    audio.fade_music(v)
                elif s.key == "sfx":
                    audio.sfx_volume = v
                    for snd in audio.sounds.values():
                        snd.set_volume(v)
            return None
        if s.kind == "choice" and s.values:
            vals = s.values
            cur = self.values.get(s.key)
            try:
                i = vals.index(cur)
            except ValueError:
                i = 0
            i = (i + delta) % len(vals)
            self.values[s.key] = vals[i]
            return s.key
        if s.kind == "action":
            self.show_controls = True
            return s.action
        return None

    def move(self, delta: int) -> None:
        self.index = (self.index + delta) % len(SETTINGS)

    def current(self) -> Setting:
        return SETTINGS[self.index]

    def display(self, key: str) -> str:
        """返回某设置项的显示文本。"""
        s = next((x for x in SETTINGS if x.key == key), None)
        if s is None:
            return ""
        val = self.values.get(key)
        if s.kind == "slider":
            return f"{int(float(val) * 100)}%"
        if s.kind == "choice" and s.labels_cn:
            try:
                return s.labels_cn[s.values.index(val)]
            except (ValueError, AttributeError):
                return str(val)
        if s.kind == "action":
            return "查看 View"
        return str(val)


# 操作说明表
CONTROLS: List[Tuple[str, str]] = [
    ("W A S D / 方向键", "移动 Move"),
    ("Shift", "奔跑 Run"),
    ("Ctrl / J（按住）", "使用工具 Use tool"),
    ("E", "交互 Interact"),
    ("空格", "钓鱼 / 攻击 Fish / Attack"),
    ("1 – 0", "切换快捷栏 Hotbar"),
    ("I / Tab", "背包 Inventory"),
    ("Q", "任务与成就 Quests"),
    ("C", "图鉴 Codex"),
    ("K", "制作 Crafting"),
    ("M", "小地图 Minimap"),
    ("F11", "全屏 Fullscreen"),
    ("Esc", "暂停 Pause"),
    ("手柄 / Gamepad", "左摇杆移动，A 确认，B 取消"),
]
