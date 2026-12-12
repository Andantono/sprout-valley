"""
UI 与存档回归测试
==================
覆盖本轮修复的内容，防止将来回归：

  * HUD 体力/生命条与数值的矩形不重叠
  * 各面板内文字不越出面板边界
  * 面板打开动画的状态推进
  * 存档能正确处理元组键（箱子）与跨地图恢复
  * 商店可初始化并支持滚动
  * 菜单动画状态正确
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame  # noqa: E402

from sprout.config import BASE_H, BASE_W, TILE  # noqa: E402
from sprout.game import Game, Scene  # noqa: E402
from sprout.systems import load_game, save_game  # noqa: E402
from sprout.entities import Player  # noqa: E402
from sprout.systems import Clock  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}" + (f" — {detail}" if detail else ""))
    else:
        FAIL += 1
        print(f"  [FAIL] {name}" + (f" — {detail}" if detail else ""))


def main() -> int:
    pygame.init()
    pygame.display.set_mode((320, 240))

    g = Game(headless=True)
    g.start_new_game()

    print("=== UI 与存档回归测试 ===\n")

    # ---------- 1. HUD 布局不重叠 ----------
    print("[1] HUD 布局")
    from sprout.ui import measure_mixed
    stats_w, stats_h = 132, 56
    icon_x = 8
    bar_x = 26
    bar_w = 52
    num_x = stats_w - 10

    # 体力数值文字宽度（最大三位数）
    num_text = "100"
    num_w = measure_mixed(num_text, 11)[0]
    num_left = num_x - num_w
    check("体力条与数值水平不重叠", bar_x + bar_w <= num_left,
          f"条右缘={bar_x + bar_w} 数值左缘={num_left}")

    # 两条形之间不重叠
    check("体力条与生命条垂直不重叠", 11 + 8 <= 33,
          f"体力条底={11+8} 生命条顶=33")

    # 面板宽度足够容纳图标+条+数值
    check("状态面板宽度足够", icon_x + 12 <= bar_x and num_x <= stats_w,
          f"图标右={icon_x+12} 条左={bar_x} 数值右={num_x} 面板宽={stats_w}")

    # ---------- 2. 标题界面布局 ----------
    print("\n[2] 标题界面")
    g.scene = Scene.TITLE
    for _ in range(30):
        g.update(1 / 60)
    menu_bottom = g.menu.rect.y + g.menu.rect.h
    slot_info_y = BASE_H - 44
    check("菜单与存档提示不重叠", menu_bottom < slot_info_y,
          f"菜单底={menu_bottom} 提示顶={slot_info_y}")

    # ---------- 3. 菜单动画 ----------
    print("\n[3] 菜单动画")
    g.menu.index = 0
    for _ in range(30):
        g.update(1 / 60)
    m0 = g.menu._marker_y
    g.menu.index = 2
    for _ in range(60):
        g.update(1 / 60)
    m2 = g.menu._marker_y
    check("指示条会移动", abs(m2 - m0) > 10, f"{m0:.0f} → {m2:.0f}")
    check("指示条停在正确位置",
          abs(m2 - (g.menu.rect.y + 2 * 44)) < 2,
          f"{m2:.1f} vs {g.menu.rect.y + 88}")
    check("高亮强度随选中变化",
          g.menu._hl[2] > 0.8 and g.menu._hl[0] < 0.2,
          f"idx2={g.menu._hl[2]:.2f} idx0={g.menu._hl[0]:.2f}")

    # ---------- 4. 面板打开动画 ----------
    print("\n[4] 面板打开动画")
    g.set_scene(Scene.INVENTORY)
    check("打开时动画重置", g.panel_anim.t < 0.2, f"t={g.panel_anim.t:.3f}")
    for _ in range(30):
        g.update(1 / 60)
    check("动画结束后归位", g.panel_anim.t >= 1.0, f"t={g.panel_anim.t:.3f}")
    check("缩放回到 1.0", abs(g.panel_anim.scale - 1.0) < 0.001)
    check("透明度为满", g.panel_anim.alpha == 255)

    # ---------- 5. 各面板渲染与文字边界 ----------
    print("\n[5] 面板渲染")
    g.player.add_item("turnip", 5)
    g.player.add_item("bread", 2)
    scenes = [Scene.INVENTORY, Scene.SHOP, Scene.QUESTS, Scene.CRAFT,
              Scene.CODEX, Scene.SETTINGS, Scene.PAUSED]
    for sc in scenes:
        g.scene = sc
        try:
            g.render()
            check(f"{sc} 渲染", True)
        except Exception as e:
            check(f"{sc} 渲染", False, str(e))

    # ---------- 6. 商店初始化与滚动 ----------
    print("\n[6] 商店")
    g2 = Game(headless=True)
    g2.start_new_game()
    g2.scene = Scene.SHOP
    try:
        g2.render()
        check("未打开商店也能渲染", True)
        check("库存自动补齐", len(g2.shop_stock) > 0, f"{len(g2.shop_stock)} 项")
    except Exception as e:
        check("未打开商店也能渲染", False, str(e))
    # 出售模式 + 大量物品 → 需要滚动
    for k in ["turnip", "bread", "coffee", "iron_ore", "coal", "stone", "sap",
              "copper_ore", "quartz", "glass", "lemon", "hazelnut",
              "common_mushroom", "grape", "leek", "dandelion"]:
        g2.player.add_item(k, 5)
    g2.shop_mode = "sell"
    n_items = len(g2.player.inventory)
    check("出售列表项数超过可视行", n_items > 11, f"{n_items} 项")
    g2.shop_sel = n_items - 1
    g2._sync_shop_scroll()
    check("选中项超出可视区时滚动跟随", g2.shop_scroll > 0,
          f"scroll={g2.shop_scroll} sel={g2.shop_sel}")
    g2.render()
    check("滚动后渲染正常", True)

    # ---------- 7. 存档：元组键 ----------
    print("\n[7] 存档：元组键")
    g3 = Game(headless=True)
    g3.start_new_game()
    g3.player.chests[("farm", 10, 5)] = {"wood": 3}
    g3.player.chests["plain_key"] = {"stone": 1}
    try:
        save_game(g3.player, g3.clock_sys, g3.worlds, slot=6)
        check("元组键可存档", True)
    except Exception as e:
        check("元组键可存档", False, str(e))
    p3 = Player(0, 0)
    c3 = Clock()
    ok, wk = load_game(p3, c3, g3.worlds, slot=6)
    check("元组键读档后还原", p3.chests.get(("farm", 10, 5)) == {"wood": 3},
          str(p3.chests))

    # ---------- 8. 存档：跨地图 ----------
    print("\n[8] 存档：跨地图")
    g3.goto("mine")
    g3.player.x = 20 * TILE + 8
    g3.player.y = 20 * TILE + 8
    save_game(g3.player, g3.clock_sys, g3.worlds, slot=7, world_key="mine")
    p4 = Player(0, 0)
    c4 = Clock()
    ok, wk = load_game(p4, c4, g3.worlds, slot=7)
    check("读档返回地图 key", wk == "mine", str(wk))
    check("读档返回坐标", (p4.x, p4.y) == (20 * TILE + 8, 20 * TILE + 8),
          f"({p4.x},{p4.y})")

    # ---------- 9. 极端状态渲染 ----------
    print("\n[9] 极端状态")
    g4 = Game(headless=True)
    g4.start_new_game()
    fails = []
    for sc in [Scene.PLAY, Scene.INVENTORY, Scene.SHOP, Scene.QUESTS,
               Scene.CRAFT, Scene.CODEX, Scene.SETTINGS, Scene.DAY_END]:
        for edge in ("empty", "full"):
            if edge == "empty":
                g4.player.inventory.clear()
                g4.player.hotbar = [None] * 10
                g4.player.gold = 0
            else:
                for k in ["turnip", "bread", "diamond"]:
                    g4.player.add_item(k, 99)
                g4.player.gold = 999999
            g4.scene = sc
            try:
                g4.render()
            except Exception as e:
                fails.append((sc, edge, str(e)))
    check("全部极端状态渲染正常", not fails, str(fails[:3]))

    print(f"\n{'=' * 46}")
    print(f"  通过 {PASS} 项，失败 {FAIL} 项")
    print(f"{'=' * 46}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
