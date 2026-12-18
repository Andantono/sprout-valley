"""
穗谷镇 · 统一输入层
==================
把键盘与手柄的输入收敛成「动作（action）」，而不是散落的按键常量。

设计要点
--------
1. **双通道取并集** —— 按键状态同时来自两处：
   * 事件通道：KEYDOWN / KEYUP 事件维护的 ``down`` 集合
   * SDL 快照：``pygame.key.get_pressed()`` 每帧读到的 ``raw_down`` 集合
   任何一路失效（比如窗口失焦导致 SDL 全局状态不可靠，或某次按键事件
   被系统吞掉），另一路仍然有效。这正是旧版「只有 get_pressed()」
   时角色完全动不了的根因。

2. **焦点丢失即清键** —— 切走窗口时 KEYUP 事件可能永远不来，
   不清键会出现「角色一直往一个方向走」的卡键问题。

3. **动作绑定** —— 上层只问「confirm 键按下了吗」，不关心具体是
   回车还是空格；玩家可在设置里改键。

4. **按键重复** —— 菜单里长按方向键能连续滚动，不用一次次点。

5. **手柄支持** —— 左摇杆 / 十字键移动，A 确认，B 取消。
"""

from __future__ import annotations

import time
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

import pygame

# --------------------------------------------------------------------------
# 默认绑定
# --------------------------------------------------------------------------
# 每个动作可以绑多个键；同一组键可以绑多个动作。
DEFAULT_BINDINGS: Dict[str, List[int]] = {
    # 移动
    "up": [pygame.K_w, pygame.K_UP],
    "down": [pygame.K_s, pygame.K_DOWN],
    "left": [pygame.K_a, pygame.K_LEFT],
    "right": [pygame.K_d, pygame.K_RIGHT],
    "run": [pygame.K_LSHIFT, pygame.K_RSHIFT],
    # 动作
    "confirm": [pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE],
    "cancel": [pygame.K_ESCAPE],
    "interact": [pygame.K_e],
    "tool": [pygame.K_LCTRL, pygame.K_RCTRL, pygame.K_j],
    # 面板
    "inventory": [pygame.K_i, pygame.K_TAB],
    "quests": [pygame.K_q],
    "codex": [pygame.K_c],
    "craft": [pygame.K_k],
    "map": [pygame.K_m],
    "pause": [pygame.K_ESCAPE],
    "fullscreen": [pygame.K_F11],
}

# 需要「长按可重复」的导航键（菜单滚动）
REPEATABLE_ACTIONS = ("up", "down", "left", "right")

# 长按重复参数：首次延迟 / 重复间隔（秒）
REPEAT_DELAY = 0.38
REPEAT_INTERVAL = 0.085

# 手柄按钮编号 → 动作
JOY_BUTTON_ACTIONS: Dict[int, str] = {
    0: "confirm",       # A / ×
    1: "cancel",        # B / ○
    2: "tool",          # X / □
    3: "codex",         # Y / △
    4: "map",           # LB
    5: "inventory",     # RB
    7: "run",           # RT
    8: "quests",        # LT
}


class InputManager:
    """把键盘 / 手柄事件翻译成「动作」状态。"""

    def __init__(self, bindings: Optional[Dict[str, List[int]]] = None) -> None:
        self.bindings: Dict[str, List[int]] = {
            k: list(v) for k, v in (bindings or DEFAULT_BINDINGS).items()
        }

        # --- 键盘状态 ---
        self.down: Set[int] = set()        # 事件通道：当前按住的键
        self.just_down: Set[int] = set()   # 本帧刚按下
        self.just_up: Set[int] = set()     # 本帧刚松开
        self.raw_down: Set[int] = set()    # SDL 快照通道

        # --- 焦点 ---
        self.focused = True

        # --- 手柄 ---
        self.joystick: Optional[pygame.joystick.Joystick] = None
        self.joy_axis: Tuple[float, float] = (0.0, 0.0)
        self.joy_buttons: Set[int] = set()
        self.joy_just_down: Set[int] = set()

        # --- 按键重复 ---
        self._repeat_next: Dict[int, float] = {}   # 键 -> 下次触发时刻
        self._repeat_hold: Dict[int, float] = {}   # 键 -> 已按住时长
        self.repeats: Set[int] = set()              # 本帧需要重复触发的键

        # 缓存所有绑定键，避免每帧重建列表
        self._bound_keys: List[int] = self._collect_bound_keys()

        # --- 鼠标 ---
        self.mouse_pos: Tuple[int, int] = (0, 0)
        self.mouse_down: Set[int] = set()
        self.mouse_just_down: Set[int] = set()
        self.mouse_just_up: Set[int] = set()
        self.wheel = 0

    # ------------------------------------------------------------------
    # 事件接入
    # ------------------------------------------------------------------
    def handle_event(self, ev: pygame.event.Event) -> None:
        t = ev.type
        if t == pygame.KEYDOWN:
            # 过滤系统保留键，避免吞掉 Alt+F4 之类的组合
            if ev.key in (pygame.K_LSUPER, pygame.K_RSUPER):
                return
            self.down.add(ev.key)
            self.just_down.add(ev.key)
            self._repeat_hold[ev.key] = 0.0
            self._repeat_next[ev.key] = time.perf_counter() + REPEAT_DELAY
        elif t == pygame.KEYUP:
            self.down.discard(ev.key)
            self.just_up.add(ev.key)
            self._repeat_hold.pop(ev.key, None)
            self._repeat_next.pop(ev.key, None)
        elif t == pygame.WINDOWFOCUSLOST:
            # 失焦：KEYUP 可能永远不来，必须手动清空，否则会卡键
            self.focused = False
            self.clear_held()
        elif t == pygame.WINDOWFOCUSGAINED:
            self.focused = True
            self.resync()
        elif t == pygame.MOUSEMOTION:
            self.mouse_pos = (ev.pos[0], ev.pos[1])
        elif t == pygame.MOUSEBUTTONDOWN:
            self.mouse_pos = (ev.pos[0], ev.pos[1])
            self.mouse_down.add(ev.button)
            self.mouse_just_down.add(ev.button)
        elif t == pygame.MOUSEBUTTONUP:
            self.mouse_pos = (ev.pos[0], ev.pos[1])
            self.mouse_down.discard(ev.button)
            self.mouse_just_up.add(ev.button)
        elif t == pygame.MOUSEWHEEL:
            self.wheel += ev.y
        elif t == pygame.JOYDEVICEADDED:
            self.open_joystick(ev.device_id)
        elif t == pygame.JOYDEVICEREMOVED:
            if self.joystick is not None and \
                    ev.device_id == self.joystick.get_id():
                self.joystick = None
                self.joy_axis = (0.0, 0.0)
                self.joy_buttons.clear()
        elif t == pygame.JOYAXISMOTION:
            self._update_joy_axis(ev.axis, ev.value)
        elif t == pygame.JOYHATMOTION:
            self._update_joy_hat(ev.value)
        elif t == pygame.JOYBUTTONDOWN:
            self.joy_buttons.add(ev.button)
            self.joy_just_down.add(ev.button)
        elif t == pygame.JOYBUTTONUP:
            self.joy_buttons.discard(ev.button)

    # ------------------------------------------------------------------
    # 每帧更新
    # ------------------------------------------------------------------
    def begin_frame(self) -> None:
        """在处理事件之后、逻辑更新之前调用。"""
        self.just_down.clear()
        self.just_up.clear()
        self.mouse_just_down.clear()
        self.mouse_just_up.clear()
        self.joy_just_down.clear()
        self.wheel = 0

        # SDL 快照通道：与事件通道取并集，双保险
        try:
            raw = pygame.key.get_pressed()
        except Exception:
            raw = None
        if raw is not None:
            self.raw_down = {k for k in self._all_bound_keys() if raw[k]}
        else:
            self.raw_down = set()

        # 按键重复
        self.repeats.clear()
        now = time.perf_counter()
        for key in list(self._repeat_next.keys()):
            if key not in self.down and key not in self.raw_down:
                self._repeat_next.pop(key, None)
                self._repeat_hold.pop(key, None)
                continue
            self._repeat_hold[key] = self._repeat_hold.get(key, 0.0) + 1
            if now >= self._repeat_next[key]:
                self.repeats.add(key)
                self._repeat_next[key] = now + REPEAT_INTERVAL

    def clear_held(self) -> None:
        """清空所有「按住」状态（失焦时用）。"""
        self.down.clear()
        self.raw_down.clear()
        self._repeat_next.clear()
        self._repeat_hold.clear()
        self.joy_buttons.clear()
        self.joy_axis = (0.0, 0.0)

    def resync(self) -> None:
        """重新获得焦点时，用 SDL 快照重建按住状态。"""
        try:
            raw = pygame.key.get_pressed()
        except Exception:
            return
        self.down = {k for k in self._all_bound_keys() if raw[k]}
        self.raw_down = set(self.down)

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------
    def _all_bound_keys(self) -> List[int]:
        return self._bound_keys

    def _collect_bound_keys(self) -> List[int]:
        keys: List[int] = []
        for ks in self.bindings.values():
            keys.extend(ks)
        # 数字键快捷栏
        for i in range(10):
            keys.append(getattr(pygame, f"K_{i}"))
            keys.append(getattr(pygame, f"K_KP{i}"))
        return list(dict.fromkeys(keys))

    def key_down(self, key: int) -> bool:
        """某个物理键当前是否按住（事件通道或 SDL 快照任一为真）。"""
        return key in self.down or key in self.raw_down

    def is_down(self, action: str) -> bool:
        """某个动作对应的键是否按住。"""
        for k in self.bindings.get(action, ()):
            if k in self.down or k in self.raw_down:
                return True
        return self._joy_action_down(action)

    def just_pressed(self, action: str) -> bool:
        """某个动作本帧是否刚按下（含按键重复触发）。"""
        for k in self.bindings.get(action, ()):
            if k in self.just_down or k in self.repeats:
                return True
        for btn, act in JOY_BUTTON_ACTIONS.items():
            if act == action and btn in self.joy_just_down:
                return True
        return False

    def was_released(self, action: str) -> bool:
        for k in self.bindings.get(action, ()):
            if k in self.just_up:
                return True
        return False

    def axis(self) -> Tuple[float, float]:
        """返回归一化的移动方向 (x, y)，范围约 -1..1。"""
        x = y = 0.0
        if self.is_down("left"):
            x -= 1.0
        if self.is_down("right"):
            x += 1.0
        if self.is_down("up"):
            y -= 1.0
        if self.is_down("down"):
            y += 1.0

        # 手柄摇杆（死区 0.22，超过则覆盖键盘方向）
        jx, jy = self.joy_axis
        if abs(jx) > abs(x):
            x = jx
        if abs(jy) > abs(y):
            y = jy

        mag = (x * x + y * y) ** 0.5
        if mag > 1.0:
            x /= mag
            y /= mag
        return x, y

    # ------------------------------------------------------------------
    # 手柄
    # ------------------------------------------------------------------
    def open_joystick(self, device_id: int) -> None:
        try:
            if not pygame.joystick.get_init():
                pygame.joystick.init()
            joy = pygame.joystick.Joystick(device_id)
            joy.init()
            self.joystick = joy
        except Exception:
            self.joystick = None

    def _update_joy_axis(self, axis: int, value: float) -> None:
        if axis == 0:
            self.joy_axis = (self._deadzone(value), self.joy_axis[1])
        elif axis == 1:
            self.joy_axis = (self.joy_axis[0], self._deadzone(value))

    def _update_joy_hat(self, value: Tuple[int, int]) -> None:
        x = y = 0.0
        if value[0] == -1:
            x = -1.0
        elif value[0] == 1:
            x = 1.0
        if value[1] == -1:
            y = -1.0
        elif value[1] == 1:
            y = 1.0
        self.joy_axis = (x, y)

    @staticmethod
    def _deadzone(value: float, dz: float = 0.22) -> float:
        if abs(value) < dz:
            return 0.0
        # 线性重映射到 0..1，避免死区边缘跳变
        sign = 1.0 if value > 0 else -1.0
        return sign * (abs(value) - dz) / (1.0 - dz)

    def _joy_action_down(self, action: str) -> bool:
        for btn, act in JOY_BUTTON_ACTIONS.items():
            if act == action and btn in self.joy_buttons:
                return True
        return False

    # ------------------------------------------------------------------
    # 绑定
    # ------------------------------------------------------------------
    def rebind(self, action: str, key: int) -> None:
        """给某个动作换一个键（保留原有键列表里的其它键）。"""
        self.bindings.setdefault(action, []).append(key)
        self._bound_keys = self._collect_bound_keys()

    def key_for(self, action: str) -> int:
        ks = self.bindings.get(action) or []
        return ks[0] if ks else -1

    def action_names(self) -> Iterable[str]:
        return self.bindings.keys()
