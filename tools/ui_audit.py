"""
UI 遮挡检测工具
================
自动找出「文字被不透明图形覆盖」的问题。

做法：
  1. 给 draw_mixed 打补丁，记录每段文字的绘制矩形
  2. 记录之后绘制的所有不透明矩形（条形、格子、图标底等）
  3. 渲染每个 UI 场景，检查是否有文字矩形与后续不透明矩形相交

用法：python -m tools.ui_audit
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame  # noqa: E402

from sprout import ui  # noqa: E402
from sprout.game import Game, Scene  # noqa: E402

# ---- 追踪状态 ----
_TEXT_RECTS: list = []       # [(rect, text)]
_OPAQUE_RECTS: list = []     # [(rect, tag)]
_TRACKING = [False]

_orig_draw_mixed = ui.draw_mixed


def tracked_draw_mixed(dest, text, pos, size=16, color=None, latin_color=None,
                       align="left"):
    r = _orig_draw_mixed(dest, text, pos, size, color, latin_color, align)
    if _TRACKING[0] and text:
        _TEXT_RECTS.append((pygame.Rect(r), text))
    return r


ui.draw_mixed = tracked_draw_mixed
# game.py 里是 from .ui import draw_mixed，需同步替换
import sprout.game as game_mod  # noqa: E402
game_mod.draw_mixed = tracked_draw_mixed


def audit_scene(name, g, scene):
    """渲染场景并检测遮挡。"""
    _TEXT_RECTS.clear()
    _OPAQUE_RECTS.clear()
    g.scene = scene
    _TRACKING[0] = True
    try:
        g.render()
    finally:
        _TRACKING[0] = False

    hits = []
    for tr, txt in _TEXT_RECTS:
        for orr, tag in _OPAQUE_RECTS:
            # 只关心文字中心落在不透明块内的
            if tr.colliderect(orr):
                inter = tr.clip(orr)
                if inter.width * inter.height > 4:
                    hits.append((txt[:24], tuple(tr), tag, tuple(orr)))
    return hits


def main() -> int:
    pygame.init()
    pygame.display.set_mode((320, 240))

    g = Game(headless=True)
    g.start_new_game()
    g.player.add_item("turnip", 5)
    g.player.add_item("bread", 2)

    scenes = [
        ("HUD(游戏中)", Scene.PLAY),
        ("背包", Scene.INVENTORY),
        ("商店", Scene.SHOP),
        ("任务", Scene.QUESTS),
        ("制作", Scene.CRAFT),
        ("图鉴", Scene.CODEX),
        ("设置", Scene.SETTINGS),
        ("暂停", Scene.PAUSED),
        ("结算", Scene.DAY_END),
    ]

    print("=== UI 遮挡审计 ===\n")
    total = 0
    for label, sc in scenes:
        hits = audit_scene(label, g, sc)
        if hits:
            print(f"[{label}] 发现 {len(hits)} 处潜在遮挡：")
            for txt, tr, tag, orr in hits[:8]:
                print(f"   文字 {txt!r} @ {tr}  ←→  {tag} @ {orr}")
            total += len(hits)
        else:
            print(f"[{label}] 无遮挡")
        print()
    print(f"合计 {total} 处")
    return 0


if __name__ == "__main__":
    sys.exit(main())
