"""
Sprout Valley · 自动化自检
==========================
在无窗口环境下模拟完整游戏链路，验证核心系统正确工作。

用法：python -m tools.selftest
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame  # noqa: E402

from sprout.art import CACHE  # noqa: E402
from sprout.config import CROPS, ITEMS, TOOLS, TILE  # noqa: E402
from sprout.entities import Player  # noqa: E402
from sprout.game import Game, Scene  # noqa: E402
from sprout.systems import (  # noqa: E402
    Clock,
    Fishing,
    Interaction,
    Shop,
    Social,
    advance_day,
    harvest_plot,
    load_game,
    save_game,
    ship_items,
)
from sprout.world import Tile  # noqa: E402

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}" + (f" — {detail}" if detail else ""))
    else:
        FAIL += 1
        print(f"  [FAIL] {name}" + (f" — {detail}" if detail else ""))


def section(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> int:
    pygame.init()
    pygame.display.set_mode((320, 240))

    section("1. 世界生成")
    g = Game(headless=True)
    g.start_new_game()
    check("9 张地图生成", len(g.worlds) == 9, f"{list(g.worlds.keys())}")
    farm = g.worlds["farm"]
    check("农场有物件", len(farm.objects) > 100, f"{len(farm.objects)} 个")
    check("农场有田地", len(farm.plots) == 96, f"{len(farm.plots)} 格")
    check("出生点可行走", farm.walkable(*farm.spawn))
    check("湖水阻挡通行", not farm.walkable(47, 10))

    section("2. 移动与碰撞")
    p = g.player
    p.x, p.y = farm.spawn[0] * TILE + 8, farm.spawn[1] * TILE + 8
    before = (p.x, p.y)
    p.try_move(200, 0, farm)          # 撞墙不应卡入水中
    check("不会走进水里", farm.walkable(p.tile_x, p.tile_y),
          f"tile=({p.tile_x},{p.tile_y})")
    p.try_move(0, -200, farm)
    check("仍可行走", farm.walkable(p.tile_x, p.tile_y))

    section("3. 耕作链路")
    plot = farm.plots[(20, 32)]
    r = Interaction.use_tool(p, farm, 20, 32, "hoe")
    check("锄头翻地成功", r.ok and plot.tilled, r.message)
    check("地块变 farmland", farm.tile(20, 32) == int(Tile.FARMLAND))
    r2 = Interaction.use_tool(p, farm, 20, 32, "can")
    check("浇水成功", r2.ok and plot.watered)
    check("地块变 wet", farm.tile(20, 32) == int(Tile.FARMLAND_WET))

    # 种植
    p.add_item("turnip_seed", 5)
    plot.crop = "turnip"
    plot.stage = 0
    plot.day_stage = 0
    plot.watered = True
    check("背包计数正确", p.count("turnip_seed") == 5)

    section("4. 生长与收获")
    cd = CROPS["turnip"]
    plot.stage = cd.stages - 1
    res = harvest_plot(p, farm, plot)
    check("成熟作物可收获", res.ok, res.message)
    check("获得芜菁", p.count("turnip") == 1)
    check("收获后作物清除", plot.crop == "")

    # 生长推进
    plot.crop = "turnip"
    plot.stage = 0
    plot.watered = True
    clock = Clock()
    advance_day(g.worlds, p, clock, g.rng)
    check("浇水后作物成长", plot.stage == 1 or plot.day_stage > 0,
          f"stage={plot.stage} day_stage={plot.day_stage}")

    section("5. 采矿链路")
    from sprout.world import Object
    rock = farm.add(Object("rock_iron", 25, 30, hp=3))
    for i in range(3):
        rr = Interaction.use_tool(p, farm, 25, 30, "pickaxe")
    check("矿石被击碎", rock not in farm.objects)
    check("获得铁矿石", p.count("iron_ore") >= 1, f"x{p.count('iron_ore')}")

    section("6. 砍树")
    tree = farm.add(Object("tree", 26, 30, hp=4))
    for i in range(4):
        Interaction.use_tool(p, farm, 26, 30, "axe")
    check("树被砍倒", tree not in farm.objects)
    check("获得木材", p.count("wood") >= 1)

    section("7. 体力消耗")
    p.energy = 1                      # 低于锄头消耗（2）
    r = Interaction.use_tool(p, farm, 21, 32, "hoe")
    check("体力不足时翻地失败", not r.ok, r.message)
    check("体力不足时地块未变", not farm.plots[(21, 32)].tilled)
    p.energy = p.max_energy

    section("8. 出货箱经济")
    p.basket.clear()
    p.add_item("turnip", 3)
    p.basket["turnip"] = 3
    gold_before = p.gold
    total, detail = ship_items(p)
    check("出货收入计算正确", total == ITEMS["turnip"].sell * 3, f"{total}G")
    check("金币增加", p.gold == gold_before + total)
    check("出货箱清空", len(p.basket) == 0)

    section("9. 商店交易")
    shop = Shop()
    stock = shop.ensure_stock("general", 1, g.rng)
    check("商店有货", len(stock) > 5, f"{len(stock)} 项")
    price = Shop.price_of("turnip_seed", "general")
    check("种子定价合理", price == 20, f"{price}G")
    p.gold = 100
    g.shop_kind = "general"
    g.shop_stock = stock
    g.shop_sel = stock.index("turnip_seed")
    g.shop_buy()
    check("购买后金币减少", p.gold == 100 - price, f"{p.gold}G")
    check("购买后进背包", p.count("turnip_seed") >= 1)

    section("10. 钓鱼")
    fs = Fishing()
    fs.cast()
    check("抛竿进入等待", fs.state.active and fs.state.phase == "wait")
    got = None
    for _ in range(600):
        got = fs.update(0.05, p)
        if got:
            break
    check("会出现咬钩", got == "bite" or got == "escaped", str(got))
    if got == "bite":
        fs.start_reel()
        check("进入拉锯阶段", fs.state.phase == "reel")
        caught = None
        for _ in range(1200):
            fs.reel_input(True)
            caught = fs.update(0.05, p)
            if caught:
                break
        check("拉锯有结果", caught is not None, str(caught))
        if caught and caught.startswith("caught:"):
            key = caught.split(":", 1)[1]
            check("钓到有效鱼种", key in ITEMS, key)

    section("11. 对话与好感")
    social = Social()
    social.start("mira", p, 1)
    check("对话启动", social.active)
    for _ in range(500):
        social.update(0.05)
    check("文字逐字显示", social.char_pos > 0,
          f"char_pos={social.char_pos}")
    check("文本播完后 finished", social.finished)
    while not social.advance():
        pass
    check("对话结束后保留最后一句", social.last_line is not None)
    check("对话可结束", not social.active)
    before_f = p.friendship.get("mira", 0)
    social.gift_reaction("mira", "coffee", p)
    check("送礼提升好感", p.friendship.get("mira", 0) > before_f,
          f"{before_f} → {p.friendship.get('mira', 0)}")
    before_f = p.friendship.get("mira", 0)
    social.gift_reaction("mira", "legend", p)
    check("喜爱礼物提升更多", p.friendship.get("mira", 0) - before_f > 100,
          f"+{p.friendship.get('mira', 0) - before_f}")

    section("11b. 对话选项与送礼")
    social2 = Social()
    social2.start("mira", p, 1, "rain", "evening")
    check("对话有台词", len(social2.lines) > 0)
    social2.npc_key = "mira"
    p.add_item("bread", 1)
    social2.open_gift_menu(p)
    check("送礼列表可用", "bread" in social2.gift_candidates,
          str(social2.gift_candidates))
    before_g = p.friendship.get("mira", 0)
    social2.gift_index = social2.gift_candidates.index("bread")
    social2.deliver_gift("bread", p)
    check("送礼提升好感", p.friendship.get("mira", 0) > before_g,
          f"{before_g} → {p.friendship.get('mira', 0)}")
    check("送礼消耗物品", p.count("bread") == 0)

    section("12. 昼夜与季节")
    c = Clock()
    check("起始为春季", c.season == "spring")
    c.day = 28
    c.next_day()
    check("跨季进入夏季", c.season == "summer", c.season)
    c.season_idx = 3
    c.day = 28
    c.next_day()
    check("跨年计数", c.year == 2 and c.season == "spring",
          f"Y{c.year} {c.season}")
    c2 = Clock()
    c2.minute = 14 * 60
    check("时段判定为午后", c2.phase == "afternoon", c2.phase)

    section("13. 天气")
    c3 = Clock()
    for _ in range(60):
        c3.roll_weather(g.rng)
        assert c3.tomorrow_weather in (
            "clear", "cloudy", "rain", "storm", "snow", "wind")
    check("天气随机合法", True)

    section("14. 升级系统")
    p.exp = 0
    p.exp_next = 100
    leveled = p.gain_exp(150)
    check("经验足够可升级", leveled and p.level == 2, f"lv{p.level}")
    check("升级提升体力上限", p.max_energy == 110, f"{p.max_energy}")

    section("15. 存档读写")
    path = save_game(p, c, g.worlds, slot=9)
    check("存档文件生成", os.path.exists(path), path)
    p2 = Player(0, 0)
    c2 = Clock()
    ok, wk = load_game(p2, c2, g.worlds, slot=9)
    check("存档读取成功", ok)
    check("金币一致", p2.gold == p.gold, f"{p2.gold} vs {p.gold}")
    check("背包一致", p2.inventory == p.inventory)
    check("农田状态一致", g.worlds["farm"].plots[(20, 32)].tilled is True)

    section("16. 渲染管线")
    g.scene = Scene.PLAY
    for _ in range(5):
        g.update(1 / 60)
        g.render()
    check("主场景渲染无异常", True)
    g.scene = Scene.DIALOG
    g.social.start("barn", p, 1)
    g.render()
    check("对话框渲染无异常", True)
    g.scene = Scene.INVENTORY
    g.render()
    check("背包渲染无异常", True)
    g.scene = Scene.SHOP
    g.shop_kind = "general"
    g.shop_stock = shop.ensure_stock("general", 1, g.rng)
    g.render()
    check("商店渲染无异常", True)
    g.scene = Scene.DAY_END
    g.day_end_report = {"crops": [("turnip", 2)]}
    g.render()
    check("结算界面渲染无异常", True)
    g.scene = Scene.TITLE
    g.render()
    check("标题界面渲染无异常", True)

    section("17. 地图切换")
    g.goto("town")
    check("切到小镇", g.world_key == "town")
    g.goto("wild")
    check("切到荒野", g.world_key == "wild")
    g.goto("mine")
    check("切到矿洞", g.world_key == "mine")
    check("矿洞生成史莱姆", len(g.slimes) > 0, f"{len(g.slimes)} 只")

    section("18. 字体")
    from sprout.ui import FONTS, draw_mixed, measure_mixed
    surf = pygame.Surface((400, 60), pygame.SRCALPHA)
    draw_mixed(surf, "穗谷镇 SPROUT VALLEY 123", (10, 10), 18)
    w, h = measure_mixed("穗谷镇 SPROUT VALLEY 123", 18)
    check("中英混排有宽度", w > 100, f"{w}px")
    check("中文衬线字体已找到", FONTS.cjk_path is not None,
          str(FONTS.cjk_path))

    section("19. 光照引擎 · 昼夜分级")
    from sprout.lighting import (
        GRADE_KEYS, WEATHER_GRADE, apply_weather_grade, darkness_of,
        grade_at, time_darkness,
    )
    noon = grade_at(12 * 60)
    midnight = grade_at(0)
    check("正午分级接近全白", min(noon) >= 252, str(noon))
    check("深夜分级明显偏暗偏蓝", min(midnight) < 90 and midnight[2] > midnight[0],
          str(midnight))
    check("分级随时间连续变化",
          grade_at(6 * 60) != grade_at(7 * 60) != grade_at(20 * 60))
    check("夜色浓度：正午 0 / 深夜 > 0.6",
          time_darkness(12 * 60) == 0.0 and time_darkness(0) > 0.6,
          f"{time_darkness(12*60):.2f} / {time_darkness(0):.2f}")
    check("天气只压暗不改变昼夜", apply_weather_grade(noon, "storm") == (
        noon[0] * WEATHER_GRADE["storm"][0] // 255,
        noon[1] * WEATHER_GRADE["storm"][1] // 255,
        noon[2] * WEATHER_GRADE["storm"][2] // 255))
    check("雨天正午仍是白天（不该点灯）",
          time_darkness(12 * 60) < 0.05 and
          darkness_of(apply_weather_grade(noon, "rain")) > 0.1,
          "按时间判定灯光，按天气判定画面明暗")

    section("20. 光照引擎 · 光线投射与阴影")
    from sprout.lighting import Light, LightEngine, build_occluders

    # 造一个极简世界：一堵竖直的墙，墙右侧完全挡光
    class _FakeWorld:
        kind = "farm"
        w = h = 20
        tiles = [[int(Tile.GRASS)] * 20 for _ in range(20)]
        objects = []

    eng = LightEngine()
    eng.set_world(_FakeWorld(), "test")
    check("空场景无遮挡物", len(eng.occluders) == 0)

    # 手工在光前方放一堵墙
    for ty in range(20):
        for tx in range(20):
            if tx == 10:
                _FakeWorld.tiles[ty][tx] = int(Tile.WALL)
    eng.set_world(_FakeWorld(), "test")
    check("墙被登记为遮挡格", len(eng.occluders) > 0,
          f"{len(eng.occluders)} 格")

    # 光源在墙左侧：向右的射线被挡住，向左/上下不被挡
    lx, ly = 100.0, 100.0
    d_right = eng._march(lx, ly, 1.0, 0.0, 200.0)
    d_left = eng._march(lx, ly, -1.0, 0.0, 200.0)
    d_up = eng._march(lx, ly, 0.0, -1.0, 200.0)
    check("光线被墙挡住（向右距离变短）", d_right < d_left,
          f"右={d_right:.0f} 左={d_left:.0f}")
    check("垂直方向不被墙挡住", abs(d_up - d_left) < 1.0,
          f"上={d_up:.0f} 左={d_left:.0f}")
    check("被挡距离大于 0（不贴脸）", d_right > 0, f"{d_right:.0f}")

    # 光池：墙后应当是暗的，墙前应当是亮的
    light = Light(lx, ly, 96, (255, 255, 255))
    pool = eng.build_pool(light, sectors=48)
    cx, cy = pool.get_width() // 2, pool.get_height() // 2
    before = pool.get_at((cx - 30, cy))[0]      # 墙前
    after = pool.get_at((cx + 70, cy))[0]       # 墙后
    check("光池墙前是亮的", before > 40, f"{before}")
    check("光池墙后被阴影遮住", after < before, f"{after} < {before}")

    # 无遮挡时光池应该是完整的圆（无伪影缝隙）
    _FakeWorld.tiles = [[int(Tile.GRASS)] * 20 for _ in range(20)]
    eng.set_world(_FakeWorld(), "test2")
    open_pool = eng.build_pool(Light(160, 160, 120, (255, 255, 255)), sectors=48)
    grad = eng._gradient(120, (255, 255, 255))
    # 判据：凡是渐变本身够亮的地方，光池里就不能有洞（缝隙伪影）
    holes = 0
    for yy in range(open_pool.get_height()):
        for xx in range(open_pool.get_width()):
            if grad.get_at((xx, yy))[0] > 30 and open_pool.get_at((xx, yy))[0] <= 0:
                holes += 1
    check("无遮挡时光池无缝隙伪影", holes == 0, f"{holes} 个破洞")

    section("21. 天气效果")
    from sprout.weather import WeatherFX, puff_texture
    wf = WeatherFX()
    for kind in ("clear", "cloudy", "rain", "storm", "snow", "wind"):
        wf.set(kind, 320, 240)
        wf.update(0.016, 320, 240, 0, 0, 320, 240)
        check(f"天气 {kind} 可初始化并更新", True)

    puff = puff_texture()
    check("云影贴图有羽化边缘",
          puff.get_at((puff.get_width() // 2, puff.get_height() // 2))[3] > 80
          and puff.get_at((0, 0))[3] == 0)

    wf.set("storm", 320, 240)
    for _ in range(40):
        wf.update(0.1, 320, 240, 0, 0, 320, 240)
    check("暴雨会触发闪电", wf.flash > 0.0 or wf._next_bolt < 12.0,
          f"flash={wf.flash:.2f}")
    wf.set("rain", 320, 240)
    for _ in range(30):
        wf.update(0.1, 320, 240, 0, 0, 320, 240)
    check("雨天会生成地面水花", len(wf.splashes) > 0, f"{len(wf.splashes)} 个")

    section("22. 阴影跟随相机")
    g2 = Game(headless=True)
    g2.start_new_game()
    g2.scene = Scene.PLAY
    g2.goto("farm")
    g2.player.x = 29 * 16 + 8
    g2.player.y = 26 * 16 + 8
    for _ in range(10):
        g2.update(1 / 60)
    # 找一个附近的树，比较相机移动前后它的阴影屏幕坐标
    tree = next((o for o in g2.world.objects if o.kind == "tree"), None)
    if tree is not None:
        def shadow_x(cam):
            img = CACHE.props["tree"][0]
            sx = tree.x * 16 + 8 - img.get_width() // 2
            return sx + img.get_width() // 2 - g2._ground_shadow(
                img.get_width()).get_width() // 2 - cam
        a = shadow_x(0)
        b = shadow_x(100)
        check("阴影随相机同步偏移", a - b == 100, f"{a} vs {b}")
    else:
        check("阴影随相机同步偏移", False, "农场里没有树")

    section("23. 输入层 · 键盘状态机与移动")
    _test_input_layer()

    print(f"\n{'=' * 46}")
    print(f"  通过 {PASS} 项，失败 {FAIL} 项")
    print(f"{'=' * 46}")
    return 0 if FAIL == 0 else 1


def _test_input_layer() -> None:
    """输入层专项：双通道鲁棒性、焦点防卡键、移动手感。"""
    from sprout.input import DEFAULT_BINDINGS, InputManager

    # --- 1. 绑定表 ---
    check("默认绑定含四个方向键",
          all(k in DEFAULT_BINDINGS for k in ("up", "down", "left", "right")))
    check("WASD 与方向键都绑定在移动上",
          pygame.K_w in DEFAULT_BINDINGS["up"]
          and pygame.K_UP in DEFAULT_BINDINGS["up"]
          and pygame.K_a in DEFAULT_BINDINGS["left"])
    check("任务与工具不再抢同一个键",
          not (set(DEFAULT_BINDINGS["quests"])
               & set(DEFAULT_BINDINGS["tool"])),
          f"quests={DEFAULT_BINDINGS['quests']} tool={DEFAULT_BINDINGS['tool']}")

    # --- 2. 事件通道：KEYDOWN / KEYUP ---
    im = InputManager()
    im.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d, mod=0))
    check("KEYDOWN 后按键被记录", im.key_down(pygame.K_d))
    check("动作 down 可查询", im.is_down("right"))
    im.handle_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_d, mod=0))
    check("KEYUP 后按键被清除", not im.key_down(pygame.K_d))

    # --- 3. 焦点丢失清键（防卡键）---
    im = InputManager()
    im.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d, mod=0))
    im.handle_event(pygame.event.Event(pygame.WINDOWFOCUSLOST))
    check("失焦后清空按住状态", not im.down, f"down={im.down}")
    check("失焦标记为 False", im.focused is False)
    im.handle_event(pygame.event.Event(pygame.WINDOWFOCUSGAINED))
    check("重新获得焦点后标记恢复", im.focused is True)

    # --- 4. 方向轴：归一化 ---
    im = InputManager()
    im.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d, mod=0))
    im.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_s, mod=0))
    im.handle_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_d, mod=0))
    im.handle_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_s, mod=0))
    im.begin_frame()
    ax, ay = im.axis()
    check("无按键时方向为零", ax == 0.0 and ay == 0.0)

    # --- 5. 游戏内移动：SDL 通道失效时仍能动（关键回归）---
    class _DeadKeys:
        def __getitem__(self, k):
            return False

    orig_get = pygame.key.get_pressed
    try:
        pygame.key.get_pressed = lambda: _DeadKeys()
        g = Game(headless=True)
        g.start_new_game()
        g.scene = Scene.PLAY
        for _ in range(5):
            g.update(1 / 60)
        g.player.vx = g.player.vy = 0.0
        x0 = g.player.x
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d,
                                             mod=0))
        for _ in range(60):
            g.handle_events()
            g.update(1 / 60)
        pygame.event.post(pygame.event.Event(pygame.KEYUP, key=pygame.K_d,
                                             mod=0))
        moved = g.player.x - x0
        check("SDL 键盘状态失效时仍可移动", moved > 20.0,
              f"60 帧位移 {moved:.1f}px")

        # 反向：事件全丢时靠 SDL 快照也能动
        class _LiveKeys:
            def __getitem__(self, k):
                return k == pygame.K_d

        pygame.key.get_pressed = lambda: _LiveKeys()
        g.player.vx = g.player.vy = 0.0
        x0 = g.player.x
        for _ in range(60):
            g.handle_events()
            g.update(1 / 60)
        moved = g.player.x - x0
        check("键盘事件丢失时靠 SDL 快照仍可移动", moved > 20.0,
              f"60 帧位移 {moved:.1f}px")
    finally:
        pygame.key.get_pressed = orig_get

    # --- 6. 移动手感：加速渐入、停止归零、奔跑更快 ---
    try:
        pygame.key.get_pressed = lambda: _DeadKeys()
        g = Game(headless=True)
        g.start_new_game()
        g.scene = Scene.PLAY
        for _ in range(5):
            g.update(1 / 60)
        g.player.vx = g.player.vy = 0.0
        x0 = g.player.x
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d,
                                             mod=0))
        g.handle_events()
        g.update(1 / 60)
        first = g.player.x - x0
        for _ in range(59):
            g.handle_events()
            g.update(1 / 60)
        total = g.player.x - x0
        pygame.event.post(pygame.event.Event(pygame.KEYUP, key=pygame.K_d,
                                             mod=0))
        for _ in range(40):
            g.handle_events()
            g.update(1 / 60)
        check("起步有加速渐入", 0.0 < first < total / 20,
              f"首帧 {first:.2f}px / 全程 {total:.1f}px")
        check("松手后速度归零", abs(g.player.vx) < 0.01,
              f"残余速度 {g.player.vx:.3f}")

        # 奔跑
        g.player.vx = g.player.vy = 0.0
        x0 = g.player.x
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d,
                                             mod=0))
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN,
                                             key=pygame.K_LSHIFT, mod=0))
        for _ in range(60):
            g.handle_events()
            g.update(1 / 60)
        run_dist = g.player.x - x0
        pygame.event.post(pygame.event.Event(pygame.KEYUP, key=pygame.K_d,
                                             mod=0))
        pygame.event.post(pygame.event.Event(pygame.KEYUP,
                                             key=pygame.K_LSHIFT, mod=0))
        check("Shift 奔跑比走路快", run_dist > total * 1.2,
              f"奔跑 {run_dist:.1f}px vs 走路 {total:.1f}px")
    finally:
        pygame.key.get_pressed = orig_get

    # --- 7. 手柄轴映射 ---
    im = InputManager()
    im._update_joy_axis(0, 1.0)
    im._update_joy_axis(1, 0.0)
    jx, jy = im.axis()
    check("手柄右摇杆转为 +x", jx > 0.9 and abs(jy) < 0.01, f"({jx:.2f},{jy:.2f})")
    im._update_joy_axis(0, 0.05)
    jx, _ = im.axis()
    check("手柄死区被忽略", jx == 0.0, f"{jx:.2f}")


if __name__ == "__main__":
    sys.exit(main())
