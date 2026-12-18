"""
端到端集成测试
==============
模拟一次完整的游戏进程，验证所有系统协同工作：

  新游戏 → 播种 → 浇水 → 过夜 → 收获 → 出货 → 升级
        → 说话 → 送礼 → 接任务 → 交付 → 制作 → 钓鱼 → 采矿 → 存读档
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame  # noqa: E402

from sprout.config import ITEMS, TILE  # noqa: E402
from sprout.game import Game, Scene  # noqa: E402
from sprout.systems import Interaction, Shop, harvest_plot  # noqa: E402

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

    print("=== 端到端集成测试 ===\n")
    g = Game(headless=True)
    g.start_new_game()
    farm = g.worlds["farm"]
    p = g.player
    # 田地坐标从地图上动态取，地图改了测试也不会失效
    PLOT_X, PLOT_Y = sorted(farm.plots.keys())[0]

    # ---------- 1. 完整农事链路 ----------
    print("[1] 农事链路")
    Interaction.use_tool(p, farm, PLOT_X, PLOT_Y, "hoe")
    Interaction.use_tool(p, farm, PLOT_X, PLOT_Y, "can")
    p.add_item("turnip_seed", 3)
    p.hotbar[0] = "turnip_seed"
    p.equip_hotbar(0)
    r = Interaction.use_tool(p, farm, PLOT_X, PLOT_Y, "turnip_seed")
    check("播种成功", r.ok and farm.plots[(PLOT_X, PLOT_Y)].crop == "turnip", r.message)

    # 种下但没浇水 → 不生长
    farm.plots[(PLOT_X, PLOT_Y)].watered = False
    g.clock_sys.minute = 25 * 60
    g.clock_sys.tick(1 / 60)
    g.sleep_transition()
    check("未浇水不生长", farm.plots[(PLOT_X, PLOT_Y)].stage == 0,
          f"stage={farm.plots[(PLOT_X, PLOT_Y)].stage}")

    # 浇水后生长
    for _ in range(4):
        plot = farm.plots[(PLOT_X, PLOT_Y)]
        plot.watered = True
        g.clock_sys.minute = 25 * 60
        g.clock_sys.tick(1 / 60)
        g.sleep_transition()
    check("浇水后生长到成熟", farm.plots[(PLOT_X, PLOT_Y)].stage == 3,
          f"stage={farm.plots[(PLOT_X, PLOT_Y)].stage}")

    res = harvest_plot(p, farm, farm.plots[(PLOT_X, PLOT_Y)])
    check("收获成功", res.ok and p.count("turnip") == 1, res.message)

    # ---------- 2. 经济闭环 ----------
    print("\n[2] 经济闭环")
    gold0 = p.gold
    p.basket["turnip"] = 1
    from sprout.systems import ship_items
    total, _ = ship_items(p)
    check("出货收入", p.gold == gold0 + total, f"+{total}G")
    check("出货箱清空", len(p.basket) == 0)

    # ---------- 3. 商店与制作 ----------
    print("\n[3] 商店与制作")
    shop = Shop()
    stock = shop.ensure_stock("general", 1, g.rng)
    price = Shop.price_of("turnip_seed", "general")
    p.gold = 2000
    g.shop_kind = "general"
    g.shop_stock = stock
    g.shop_sel = stock.index("turnip_seed")
    g.shop_buy()
    check("购买种子", p.count("turnip_seed") >= 1 and p.gold == 2000 - price)

    p.add_item("wood", 20)
    p.add_item("stone", 30)
    from sprout.schedule import Crafting, RECIPES
    cr = Crafting()
    rec = next(r for r in RECIPES if r.key == "r_chest")
    ok, why = cr.craft(rec, p)
    check("制作木箱", ok and p.count("chest") == 1, why)

    # ---------- 4. 社交与任务 ----------
    print("\n[4] 社交与任务")
    npc = g.npcs[0]
    g.talk_to_npc(npc)
    for _ in range(300):
        g.social.update(0.05)
    g.on_dialog_key(pygame.K_RETURN)
    check("对话进入选项", g.social.mode == "choice", g.social.mode)

    p.add_item("bread", 1)
    g.social.choice_index = 1
    g.on_dialog_key(pygame.K_RETURN)
    check("进入送礼", g.social.mode == "gift")
    fr0 = p.friendship.get(npc.key, 0)
    if "bread" in g.social.gift_candidates:
        g.social.gift_index = g.social.gift_candidates.index("bread")
        g.on_dialog_key(pygame.K_RETURN)
        check("送礼提升好感", p.friendship.get(npc.key, 0) > fr0,
              f"{fr0} → {p.friendship.get(npc.key, 0)}")
    else:
        check("送礼提升好感", False, "背包无 bread")

    # ---------- 5. 采矿与战斗 ----------
    print("\n[5] 采矿与战斗")
    from sprout.world import Object
    rock = farm.add(Object("rock_iron", 26, 30, hp=3))
    for _ in range(3):
        Interaction.use_tool(p, farm, 26, 30, "pickaxe")
    check("矿石可开采", rock not in farm.objects)
    check("获得铁矿石", p.count("iron_ore") >= 1)

    # ---------- 6. 钓鱼 ----------
    print("\n[6] 钓鱼")
    from sprout.systems import Fishing
    fs = Fishing()
    fs.cast()
    got = None
    for _ in range(900):
        got = fs.update(0.05, p)
        if got:
            break
    check("钓鱼有结果", got is not None, str(got))
    if got == "bite":
        fs.start_reel()
        for _ in range(1500):
            fs.reel_input(True)
            c = fs.update(0.05, p)
            if c:
                got = c
                break
    check("钓到鱼或逃脱", got and (got.startswith("caught:") or got == "escaped"),
          str(got))

    # ---------- 7. 多日循环 ----------
    print("\n[7] 多日循环")
    days = []
    for _ in range(5):
        g.clock_sys.minute = 25 * 60
        g.clock_sys.tick(1 / 60)
        d0 = g.clock_sys.day
        g.sleep_transition()
        days.append((d0, g.clock_sys.day))
    check("日期连续推进", all(b == a + 1 for a, b in days), str(days))
    check("季节事件已生成",
          bool(g.day_end_report.get("event_cn")),
          g.day_end_report.get("event_cn", ""))

    # ---------- 8. 存读档往返 ----------
    print("\n[8] 存读档")
    from sprout.systems import load_game, save_game
    from sprout.entities import Player
    from sprout.systems import Clock
    p.gold = 54321
    p.add_item("diamond", 3)
    # 记录存档前的农田状态（裸耕地若未浇水会按设计退回草地）
    plot_before = (farm.plots[(PLOT_X, PLOT_Y)].tilled,
                   farm.plots[(PLOT_X, PLOT_Y)].watered,
                   farm.plots[(PLOT_X, PLOT_Y)].crop)
    path = save_game(p, g.clock_sys, g.worlds, slot=5,
                     quests=g.quests, achievements=g.achievements,
                     collection=g.collection)
    p2 = Player(0, 0)
    c2 = Clock()
    from sprout.quests import QuestLog, Achievements
    from sprout.codex import Collection
    q2, a2, col2 = QuestLog(), Achievements(), Collection()
    ok, wk = load_game(p2, c2, g.worlds, slot=5, quests=q2,
                       achievements=a2, collection=col2)
    check("读档成功", ok)
    check("读档返回地图 key", isinstance(wk, str) and wk != "", str(wk))
    check("金币一致", p2.gold == 54321, str(p2.gold))
    check("物品一致", p2.count("diamond") == 3)
    plot_after = (farm.plots[(PLOT_X, PLOT_Y)].tilled,
                  farm.plots[(PLOT_X, PLOT_Y)].watered,
                  farm.plots[(PLOT_X, PLOT_Y)].crop)
    check("农田状态一致", plot_before == plot_after,
          f"{plot_before} vs {plot_after}")
    check("图鉴数据一致", col2.seen_items == g.collection.seen_items)

    # ---------- 9. 全场景渲染 ----------
    print("\n[9] 全部场景渲染")
    scenes = [Scene.TITLE, Scene.PLAY, Scene.INVENTORY, Scene.SHOP,
              Scene.QUESTS, Scene.CRAFT, Scene.CODEX, Scene.SETTINGS,
              Scene.DAY_END, Scene.PAUSED]
    for sc in scenes:
        g.scene = sc
        try:
            g.render()
            check(f"{sc} 渲染", True)
        except Exception as e:
            check(f"{sc} 渲染", False, str(e))
    g.scene = Scene.DIALOG
    g.social.start("mira", p, 1, "rain", "night")
    try:
        g.render()
        check("DIALOG 渲染", True)
    except Exception as e:
        check("DIALOG 渲染", False, str(e))

    # ---------- 10. 性能 ----------
    print("\n[10] 性能")
    import time
    g.scene = Scene.PLAY
    g.goto("farm")
    g.player.x = farm.spawn[0] * 16 + 8
    g.player.y = farm.spawn[1] * 16 + 8
    # 固定条件：正午晴天，测的是稳定态的帧率
    g.clock_sys.minute = 12 * 60
    g.clock_sys.weather = "clear"
    g.weather_fx.set("clear", g.canvas.get_width(), g.canvas.get_height())
    for _ in range(10):
        g.update(1 / 60)
        g.render()
    t0 = time.perf_counter()
    for _ in range(200):
        g.update(1 / 60)
        g.render()
    fps = 200 / (time.perf_counter() - t0)
    check("帧率达标 (>50fps)", fps > 50, f"{fps:.0f} fps")

    # ---------- 11. 操控链路：按键 → 走路 → 交互 ----------
    print("\n[11] 操控链路")
    _test_controls(g)

    print(f"\n{'=' * 46}")
    print(f"  通过 {PASS} 项，失败 {FAIL} 项")
    print(f"{'=' * 46}")
    return 0 if FAIL == 0 else 1


def _test_controls(g) -> None:
    """端到端验证：模拟真实按键，走到一个目标格并触发交互。"""
    import pygame as pg

    class _DeadKeys:
        """把 SDL 的键盘快照通道彻底掐断，只留事件通道。"""

        def __getitem__(self, k):
            return False

    def press(key):
        pg.event.post(pg.event.Event(pg.KEYDOWN, key=key, mod=0))

    def release(key):
        pg.event.post(pg.event.Event(pg.KEYUP, key=key, mod=0))

    orig = pg.key.get_pressed
    pg.key.get_pressed = lambda: _DeadKeys()
    try:
        g.scene = Scene.PLAY
        g.goto("farm")
        g.player.x = 29 * 16 + 8
        g.player.y = 26 * 16 + 8
        g.player.vx = g.player.vy = 0.0
        for _ in range(5):
            g.handle_events()
            g.update(1 / 60)

        # 1) 四个方向都能走
        for name, key, dx, dy in (("右 D", pg.K_d, 1, 0),
                                  ("左 A", pg.K_a, -1, 0),
                                  ("下 S", pg.K_s, 0, 1),
                                  ("上 W", pg.K_w, 0, -1)):
            g.player.vx = g.player.vy = 0.0
            x0, y0 = g.player.x, g.player.y
            press(key)
            for _ in range(40):
                g.handle_events()
                g.update(1 / 60)
            release(key)
            for _ in range(3):
                g.handle_events()
                g.update(1 / 60)
            ddx, ddy = g.player.x - x0, g.player.y - y0
            ok = (ddx * dx + ddy * dy) > 10 and abs(ddx * dy) < 12 \
                and abs(ddy * dx) < 12
            check(f"按 {name} 能朝该方向移动", ok,
                  f"Δ=({ddx:.1f}, {ddy:.1f})")

        # 2) 走到指定格（用按键导航到隔壁格）
        g.player.vx = g.player.vy = 0.0
        g.player.x = 29 * 16 + 8
        g.player.y = 26 * 16 + 8
        for _ in range(3):
            g.handle_events()
            g.update(1 / 60)
        tx, ty = g.player.tile_x + 3, g.player.tile_y
        press(pg.K_d)
        for _ in range(150):
            g.handle_events()
            g.update(1 / 60)
            if g.player.tile_x >= tx:
                break
        release(pg.K_d)
        for _ in range(3):
            g.handle_events()
            g.update(1 / 60)
        check("持续按方向键能走到目标格",
              abs(g.player.tile_x - tx) <= 1 and g.player.tile_y == ty,
              f"到达 ({g.player.tile_x}, {g.player.tile_y})，目标 ({tx}, {ty})")

        # 3) 失焦后不卡键（切走再切回来，角色不应该自己走）
        g.player.vx = g.player.vy = 0.0
        press(pg.K_d)
        for _ in range(5):
            g.handle_events()
            g.update(1 / 60)
        pg.event.post(pg.event.Event(pg.WINDOWFOCUSLOST))
        g.handle_events()
        x0 = g.player.x
        for _ in range(30):
            g.handle_events()
            g.update(1 / 60)
        check("失焦后不会卡键持续移动", abs(g.player.x - x0) < 1.0,
              f"失焦后位移 {g.player.x - x0:.2f}px")
        pg.event.post(pg.event.Event(pg.WINDOWFOCUSGAINED))
        g.handle_events()

        # 4) 快捷键仍然有效
        g.player.hotbar[0] = "hoe"
        g.player.selected = 5
        pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_1, mod=0))
        g.handle_events()
        check("数字键切换快捷栏仍然有效", g.player.selected == 0,
              f"selected={g.player.selected}")
    finally:
        pg.key.get_pressed = orig


if __name__ == "__main__":
    sys.exit(main())
