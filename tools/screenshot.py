"""
Sprout Valley · 截图工具
=======================
在无窗口环境下渲染游戏画面并输出 PNG，用于视觉检查。

用法：
    python -m tools.screenshot [输出目录]
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame  # noqa: E402

from sprout.config import BASE_H, BASE_W, SCALE  # noqa: E402
from sprout.game import Game, Scene  # noqa: E402


def shot(game: Game, name: str, out_dir: str) -> str:
    surf = pygame.transform.scale(game.canvas, (BASE_W * SCALE, BASE_H * SCALE))
    path = os.path.join(out_dir, f"{name}.png")
    pygame.image.save(surf, path)
    return path


def main() -> int:
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "screenshots"
    os.makedirs(out_dir, exist_ok=True)

    pygame.init()
    pygame.display.set_mode((BASE_W, BASE_H))

    g = Game(headless=True)
    g.start_new_game()

    # 1. 标题
    g.scene = Scene.TITLE
    for _ in range(30):
        g.update(1 / 60)
    g.render()
    print("saved:", shot(g, "01_title", out_dir))

    # 2. 农场白天
    g.scene = Scene.PLAY
    g.clock_sys.minute = 10 * 60
    g.player.x = g.world.spawn[0] * 16 + 8
    g.player.y = g.world.spawn[1] * 16 + 8
    for _ in range(10):
        g.update(1 / 60)
    g.render()
    print("saved:", shot(g, "02_farm_day", out_dir))

    # 3. 田地（耕作 + 作物）
    from sprout.systems import Interaction
    # 田地坐标从地图上动态取
    _plots = sorted(g.world.plots.keys())
    _px, _py = _plots[0]
    for i, (tx, ty) in enumerate([(_px + dx, _py + dy)
                                  for dy in range(3) for dx in range(4)]):
        Interaction.use_tool(g.player, g.world, tx, ty, "hoe")
        Interaction.use_tool(g.player, g.world, tx, ty, "can")
        plot = g.world.plots[(tx, ty)]
        plot.crop = ["turnip", "potato", "cauliflower", "corn"][i % 4]
        plot.stage = 3
    g.player.x = 21 * 16 + 8
    g.player.y = 35 * 16 + 8
    for _ in range(6):
        g.update(1 / 60)
    g.render()
    print("saved:", shot(g, "03_farmland", out_dir))

    # 4. 小镇
    g.goto("town")
    g.clock_sys.minute = 13 * 60
    g.player.x = 30 * 16 + 8
    g.player.y = 22 * 16 + 8
    for _ in range(10):
        g.update(1 / 60)
    g.render()
    print("saved:", shot(g, "04_town", out_dir))

    # 5. 商店
    g.shop_kind = "general"
    from sprout.systems import Shop
    g.shop_stock = Shop().ensure_stock("general", 1, g.rng)
    g.scene = Scene.SHOP
    g.render()
    print("saved:", shot(g, "05_shop", out_dir))

    # 6. 夜晚农场
    g.scene = Scene.PLAY
    g.goto("farm")
    g.clock_sys.minute = 22 * 60
    g.player.x = 29 * 16 + 8
    g.player.y = 25 * 16 + 8
    for _ in range(10):
        g.update(1 / 60)
    g.render()
    print("saved:", shot(g, "06_night", out_dir))

    # 7. 雨天
    g.clock_sys.weather = "rain"
    g.weather_fx.set("rain", BASE_W, BASE_H)
    for _ in range(40):
        g.update(1 / 60)
    g.render()
    print("saved:", shot(g, "07_rain", out_dir))

    # 8. 对话
    g.clock_sys.weather = "clear"
    g.weather_fx.set("clear", BASE_W, BASE_H)
    g.scene = Scene.DIALOG
    from sprout.systems import Social
    g.social = Social()
    g.social.start("mira", g.player, 1)
    for _ in range(80):
        g.social.update(0.05)
    g.render()
    print("saved:", shot(g, "08_dialog", out_dir))

    # 9. 背包
    g.scene = Scene.INVENTORY
    g.player.add_item("turnip", 12)
    g.player.add_item("potato", 5)
    g.player.add_item("coal", 30)
    g.player.add_item("iron_ore", 8)
    g.player.add_item("turnip_seed", 9)
    g.player.add_item("pickaxe", 1)
    g.player.add_item("diamond", 1)
    g.render()
    print("saved:", shot(g, "09_inventory", out_dir))

    # 10. 矿洞
    g.scene = Scene.PLAY
    g.goto("mine")
    for _ in range(10):
        g.update(1 / 60)
    g.render()
    print("saved:", shot(g, "10_mine", out_dir))

    # 11. 荒野
    g.goto("wild")
    g.clock_sys.minute = 9 * 60
    for _ in range(10):
        g.update(1 / 60)
    g.render()
    print("saved:", shot(g, "11_wild", out_dir))

    # 12. 结算
    g.scene = Scene.DAY_END
    g.day_end_report = {"crops": [("turnip", 3), ("potato", 2), ("corn", 4)]}
    g.render()
    print("saved:", shot(g, "12_day_end", out_dir))

    # 13. 暂停
    g.scene = Scene.PAUSED
    g.render()
    print("saved:", shot(g, "13_pause", out_dir))

    print("\n全部截图完成 ->", os.path.abspath(out_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
