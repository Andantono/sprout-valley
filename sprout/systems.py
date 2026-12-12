"""
Sprout Valley · 游戏系统
========================
时间与天气、耕作、工具交互、商店、对话、钓鱼、战斗、存档。
"""

from __future__ import annotations

import json
import math
import os
import random
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Tuple

import pygame

from .config import (
    CROPS,
    DAYS_PER_MONTH,
    DAY_END_MIN,
    DAY_START_MIN,
    ITEMS,
    MINUTES_PER_REAL_SECOND,
    NPC_DEFS,
    SAVE_DIR,
    SEASONS,
    SEASON_CN,
    TOOLS,
    TIME_LINES,
    WEATHERS,
    WEATHER_CN,
    WEATHER_LINES,
    day_phase,
)
from .entities import Player
from .seasons import (season_fish_pool, season_forage_pool,
                      weighted_pick)
from .world import FarmPlot, Object, Tile, World


# --------------------------------------------------------------------------
# 时间与天气
# --------------------------------------------------------------------------
@dataclass
class Clock:
    year: int = 1
    season_idx: int = 0
    day: int = 1
    minute: float = float(DAY_START_MIN)
    weather: str = "clear"
    tomorrow_weather: str = "clear"

    @property
    def season(self) -> str:
        return SEASONS[self.season_idx]

    @property
    def phase(self) -> str:
        # 24:00 之后视作深夜
        m = self.minute % 1440
        if self.minute >= 24 * 60:
            return "late_night"
        return day_phase(m)

    @property
    def clock_text(self) -> str:
        m = int(self.minute)
        if m >= 24 * 60:
            m = 0
        m %= 1440
        return f"{m // 60:02d}:{m % 60:02d}"

    @property
    def date_text(self) -> str:
        return f"第{self.year}年 {SEASON_CN[self.season]} {self.day}日"

    @property
    def date_en(self) -> str:
        return f"Year {self.year} · {self.season.capitalize()} {self.day}"

    def is_over(self) -> bool:
        return self.minute >= DAY_END_MIN

    def tick(self, dt: float) -> bool:
        """推进时间，返回是否跨天。"""
        self.minute += dt * MINUTES_PER_REAL_SECOND
        if self.minute >= DAY_END_MIN:
            return True
        return False

    def next_day(self) -> None:
        self.minute = float(DAY_START_MIN)
        self.day += 1
        if self.day > DAYS_PER_MONTH:
            self.day = 1
            self.season_idx = (self.season_idx + 1) % 4
            if self.season_idx == 0:
                self.year += 1
        self.weather = self.tomorrow_weather

    def roll_weather(self, rng: random.Random) -> None:
        """根据季节决定明日天气。"""
        s = self.season
        if s == "winter":
            pool = ["clear", "clear", "snow", "snow", "cloudy", "wind"]
        elif s == "spring":
            pool = ["clear", "clear", "cloudy", "rain", "rain", "wind"]
        elif s == "summer":
            pool = ["clear", "clear", "clear", "cloudy", "rain", "storm"]
        else:
            pool = ["clear", "clear", "cloudy", "cloudy", "rain", "wind"]
        self.tomorrow_weather = rng.choice(pool)


# --------------------------------------------------------------------------
# 天气效果
# --------------------------------------------------------------------------
class WeatherFX:
    """雨雪粒子系统。

    雨用「无缝滚动雨幕」实现：预渲染一张首尾相接的雨纹，
    每帧只 blit 两次即可，比逐个画 280 条线快一个数量级。
    雪需要摆动轨迹，仍用逐粒子绘制（数量少）。
    """

    def __init__(self) -> None:
        self.parts: List[Dict] = []
        self.kind = "clear"
        self._rain_tex: Optional[pygame.Surface] = None
        self._rain_off = 0.0

    def set(self, kind: str, view_w: int, view_h: int, n: int = 140) -> None:
        self.kind = kind
        self.parts = []
        self._rain_off = 0.0
        if kind in ("rain", "storm"):
            self._rain_tex = self._make_rain_tex(view_w, view_h,
                                               n * 2 if kind == "storm" else n)
        elif kind == "snow":
            for _ in range(n):
                self.parts.append({
                    "x": random.uniform(0, view_w),
                    "y": random.uniform(-50, view_h),
                    "v": random.uniform(18, 55),
                    "phase": random.uniform(0, 6.28),
                    "amp": random.uniform(6, 18),
                })

    @staticmethod
    def _make_rain_tex(w: int, h: int, count: int) -> pygame.Surface:
        """生成一张竖直方向无缝的雨幕纹理。

        每滴雨画两遍（本体 + 向下偏移一整圈），
        这样滚动时上下接缝处雨滴能自然衔接。
        """
        tex = pygame.Surface((w, h), pygame.SRCALPHA)
        for _ in range(count):
            x = random.uniform(0, w)
            y = random.uniform(0, h)
            ln = random.uniform(7, 15)
            alpha = random.randint(70, 130)
            col = (172, 200, 220, alpha)
            pygame.draw.line(tex, col, (x, y), (x - 3.2, y + ln), 1)
            # 跨越底边的那一份，保证接缝连续
            if y + ln > h:
                pygame.draw.line(tex, col, (x, y - h), (x - 3.2, y - h + ln), 1)
        return tex

    def update(self, dt: float, view_w: int, view_h: int) -> None:
        if self.kind == "clear":
            return
        if self.kind in ("rain", "storm"):
            # 雨幕向下滚动
            speed = 620.0 if self.kind == "storm" else 420.0
            self._rain_off = (self._rain_off + speed * dt) % max(1, view_h)
            return
        for p in self.parts:
            p["phase"] += dt * 1.4
            p["y"] += p["v"] * dt
            p["_ox"] = math.sin(p["phase"]) * p["amp"]
            if p["y"] > view_h:
                p["y"] = random.uniform(-40, -5)
                p["x"] = random.uniform(0, view_w)

    def draw(self, surf: pygame.Surface, drop: pygame.Surface,
             flake: pygame.Surface, cam_x: int, cam_y: int) -> None:
        if self.kind in ("rain", "storm"):
            tex = self._rain_tex
            if tex is None:
                return
            w, h = tex.get_size()
            off = int(self._rain_off)
            # 画两遍填满屏幕，中间无缝衔接
            surf.blit(tex, (0, off - h))
            surf.blit(tex, (0, off))
            if off + h < surf.get_height():
                surf.blit(tex, (0, off + h))
            return
        if self.kind == "snow":
            for p in self.parts:
                x = int(p["x"] + p.get("_ox", 0)) - cam_x % 1
                y = int(p["y"])
                if flake:
                    surf.blit(flake, (x, y))
                else:
                    pygame.draw.circle(surf, (250, 252, 255), (x, y), 1)


# --------------------------------------------------------------------------
# 钓鱼
# --------------------------------------------------------------------------
@dataclass
class FishingState:
    active: bool = False
    phase: str = "idle"      # cast / wait / bite / reel / fail / success
    t: float = 0.0
    bar_pos: float = 0.0     # 0..1
    fish_pos: float = 0.0
    bar_speed: float = 0.0
    fish_speed: float = 0.0
    catch: str = ""
    difficulty: float = 1.0


class Fishing:
    """简化钓鱼玩法：抛竿 → 等待 → 咬钩 → 拉锯小游戏。"""

    def __init__(self) -> None:
        self.state = FishingState()
        self.rng = random.Random()

    def cast(self) -> None:
        self.state = FishingState(active=True, phase="wait", t=0.0)

    def update(self, dt: float, player: Player) -> Optional[str]:
        """返回 'bite' | 'caught:<key>' | 'escaped' | None。"""
        s = self.state
        if not s.active:
            return None
        s.t += dt

        if s.phase == "wait":
            if s.t > random.uniform(1.2, 4.0):
                s.phase = "bite"
                s.t = 0.0
                return "bite"
        elif s.phase == "bite":
            if s.t > 1.1:
                s.phase = "fail"
                return "escaped"
        elif s.phase == "reel":
            # 鱼上下移动，玩家用空格控制条
            s.fish_speed += (random.uniform(-1, 1)) * dt * 2.2
            s.fish_speed *= 0.94
            s.fish_pos += s.fish_speed * dt
            if s.fish_pos < 0:
                s.fish_pos = 0
                s.fish_speed = abs(s.fish_speed) * 0.4
            elif s.fish_pos > 1:
                s.fish_pos = 1
                s.fish_speed = -abs(s.fish_speed) * 0.4

            s.bar_speed += (random.uniform(-1, 1)) * dt * 1.1
            s.bar_speed *= 0.9
            s.bar_pos += s.bar_speed * dt
            if s.bar_pos < 0:
                s.bar_pos = 0
                s.bar_speed = abs(s.bar_speed) * 0.5
            elif s.bar_pos > 1:
                s.bar_pos = 1
                s.bar_speed = -abs(s.bar_speed) * 0.5

            # 判定：鱼在条内则进度上升
            if s.fish_pos > s.bar_pos - 0.16 and s.fish_pos < s.bar_pos + 0.16:
                s.catch += dt * 0.42
            else:
                s.catch = max(0.0, s.catch - dt * 0.22)

            if s.catch >= 1.0:
                s.phase = "success"
                key = self._pick_fish(player.clock_season)
                s.catch = key
                return f"caught:{key}"
            if s.catch <= 0.0 and s.t > 14:
                s.phase = "fail"
                return "escaped"
        return None

    def reel_input(self, up: bool) -> None:
        s = self.state
        if s.phase != "reel":
            return
        s.bar_speed += (0.9 if up else -0.9)
        s.bar_speed = max(-1.4, min(1.4, s.bar_speed))

    def start_reel(self) -> None:
        s = self.state
        if s.phase == "bite":
            s.phase = "reel"
            s.catch = 0.0
            s.bar_pos = random.uniform(0.2, 0.8)
            s.fish_pos = random.uniform(0.0, 1.0)
            s.t = 0.0
            s.difficulty = random.uniform(0.8, 1.8)

    def _pick_fish(self, season: str = "spring") -> str:
        """按季节抽取鱼种。"""
        return weighted_pick(season_fish_pool(season))

    def end(self) -> None:
        self.state = FishingState()


# --------------------------------------------------------------------------
# 商店
# --------------------------------------------------------------------------
SHOP_STOCK: Dict[str, List[str]] = {
    "general": [
        "turnip_seed", "potato_seed", "cauliflower_seed", "kale_seed",
        "melon_seed", "pumpkin_seed", "corn_seed",
        "wood", "stone", "sap",
    ],
    "workshop": [
        "pickaxe", "axe", "hoe", "can", "sword", "rod",
        "chest", "furnace", "scarecrow", "sprinkler", "preserves_jar",
    ],
    "kitchen": ["bread", "salad", "coffee", "field_snack"],
}


class Shop:
    """商店数据与交易。"""

    def __init__(self) -> None:
        self.rotating: List[str] = []
        self.rot_day: int = -1

    def ensure_stock(self, shop: str, day: int, rng: random.Random) -> List[str]:
        if self.rot_day != day:
            self.rot_day = day
            seeds = [k for k in ITEMS if k.endswith("_seed")]
            self.rotating = rng.sample(seeds, min(3, len(seeds)))
        base = list(SHOP_STOCK.get(shop, []))
        stock = base + [s for s in self.rotating if s not in base]
        return stock

    @staticmethod
    def price_of(key: str, shop: str) -> int:
        """商店售价。item.price 即标价，item.sell 是玩家出售时回收价。"""
        item = ITEMS.get(key)
        if not item:
            return 0
        if key in TOOLS:
            return item.price or {
                "pickaxe": 350, "axe": 300, "hoe": 250, "can": 300,
                "sword": 500, "rod": 400, "scythe": 220,
            }.get(key, 200)
        return item.price or 20


# --------------------------------------------------------------------------
# 对话与社交
# --------------------------------------------------------------------------
@dataclass
class DialogueLine:
    speaker: str
    speaker_en: str
    text: str
    text_en: str
    portrait: str = ""


class Social:
    """好感度与对话管理。"""

    def __init__(self) -> None:
        self.lines: List[DialogueLine] = []
        self.speaker = ""
        self.speaker_en = ""
        self.portrait = ""
        self.char_idx = 0        # 当前行索引
        self.char_pos = 0        # 当前行已显示的字符数
        self.char_timer = 0.0
        self.choice: Optional[Tuple[str, str]] = None
        self.callback = None
        # 对话子模式：talk（普通）/ choice（选项）/ gift（送礼）
        self.mode = "talk"
        self.npc_key = ""
        self.gift_candidates: List[str] = []
        self.gift_index = 0
        self.choice_index = 0
        # 最后一句说过的台词，进入选项/送礼界面时仍显示
        self.last_line: Optional[DialogueLine] = None

    def start(self, npc_key: str, player: Player, day: int,
              weather: str = "clear", phase: str = "morning") -> None:
        """开始一段对话。"""
        defn = next((d for d in NPC_DEFS if d.key == npc_key), None)
        if not defn:
            return
        pts = defn.lines
        # 好感度越高，越可能说到特别的台词
        fr = player.friendship.get(npc_key, 0)
        if fr >= 200 and len(pts) > 2:
            pick = pts[2]
        else:
            pick = random.choice(pts)

        lines = [DialogueLine(defn.name_cn, defn.name_en, pick[0], pick[1])]

        # 30% 概率追加一句与天气或时段相关的话
        extra = None
        if random.random() < 0.30:
            pool = (TIME_LINES.get(phase) or []) + (WEATHER_LINES.get(weather) or [])
            if pool:
                extra = random.choice(pool)
        if extra:
            lines.append(DialogueLine(defn.name_cn, defn.name_en,
                                       extra[0], extra[1]))

        self.lines = lines
        self.speaker = defn.name_cn
        self.speaker_en = defn.name_en
        self.portrait = npc_key
        self.char_idx = 0
        self.char_pos = 0
        self.char_timer = 0.0
        self.npc_key = npc_key

    def open_gift_menu(self, player: Player) -> None:
        """打开送礼界面（列出背包里可送出的物品）。"""
        self.gift_candidates = [
            k for k, n in player.inventory.items()
            if n > 0 and ITEMS.get(k) and ITEMS[k].category in
            ("crop", "forage", "food", "mineral", "fish", "misc")
        ]
        self.gift_index = 0
        self.mode = "gift"

    def open_choices(self) -> None:
        """打开对话选项。"""
        self.mode = "choice"

    def deliver_gift(self, key: str, player: Player) -> str:
        """送出选中的礼物，返回提示文本。"""
        if not key:
            return ""
        item = ITEMS.get(key)
        if not item:
            return ""
        player.remove_item(key, 1)
        msg = self.gift_reaction(self.npc_key, key, player)
        self.mode = "talk"
        return msg

    def gift_reaction(self, npc_key: str, gift: str, player: Player) -> str:
        defn = next((d for d in NPC_DEFS if d.key == npc_key), None)
        if not defn:
            return ""
        if gift in defn.loves:
            pts = 180
            msg = (f"{defn.name_cn}的眼睛亮了起来。", f"{defn.name_en}'s eyes light up.")
        elif gift in defn.likes:
            pts = 80
            msg = (f"{defn.name_cn}很喜欢这份心意。", f"{defn.name_en} likes this a lot.")
        else:
            pts = 20
            msg = (f"{defn.name_cn}礼貌地收下了。", f"{defn.name_en} accepts it politely.")
        player.friendship[npc_key] = player.friendship.get(npc_key, 0) + pts
        self.lines = [DialogueLine(defn.name_cn, defn.name_en, msg[0], msg[1])]
        self.speaker = defn.name_cn
        self.speaker_en = defn.name_en
        self.portrait = npc_key
        self.char_idx = 0
        self.char_pos = 0
        self.char_timer = 0.0
        return msg[0]

    def update(self, dt: float) -> None:
        """逐字显示当前行。char_idx = 行索引，char_pos = 已显示字符数。"""
        if not self.lines:
            return
        if self.char_idx >= len(self.lines):
            self.char_idx = len(self.lines) - 1
        cur = self.lines[self.char_idx]
        self.char_timer += dt
        if self.char_timer > 0.035:
            self.char_timer = 0.0
            if self.char_pos < len(cur.text) - 1:
                self.char_pos += 1

    @property
    def active(self) -> bool:
        return bool(self.lines)

    @property
    def finished(self) -> bool:
        """当前行是否已完整显示。"""
        if not self.lines:
            return True
        if self.char_idx >= len(self.lines):
            return True
        cur = self.lines[self.char_idx]
        return self.char_pos >= len(cur.text) - 1

    def advance(self) -> bool:
        """推进对话，返回是否结束。

        * 当前行未显示完 → 立即显示完整该行
        * 当前行已显示完 → 切到下一行；没有下一行则结束
        """
        if not self.lines:
            return True
        if self.char_idx >= len(self.lines):
            self.char_idx = len(self.lines) - 1
        cur = self.lines[self.char_idx]
        if self.char_pos < len(cur.text) - 1:
            self.char_pos = len(cur.text) - 1
            return False
        # 本行结束 —— 记住它，切到下一行
        self.last_line = cur
        self.lines.pop(self.char_idx)
        if self.lines:
            self.char_idx = min(self.char_idx, len(self.lines) - 1)
            self.char_pos = 0
            self.char_timer = 0.0
            return False
        self.char_idx = 0
        self.char_pos = 0
        return True


# --------------------------------------------------------------------------
# 工具交互
# --------------------------------------------------------------------------
@dataclass
class ActionResult:
    ok: bool
    message: str = ""
    message_en: str = ""
    sound: str = ""
    particles: str = ""
    float_text: str = ""


class Interaction:
    """处理使用工具时的世界交互。"""

    @staticmethod
    def use_tool(player: Player, world: World, tx: int, ty: int,
                 tool: str) -> ActionResult:
        # 优先处理面前物件
        obj = world.object_at(tx, ty)
        plot = world.plot_at(tx, ty)

        if tool == "hoe":
            if plot is not None and not plot.tilled:
                if player.spend_energy(2):
                    plot.tilled = True
                    world.set_tile(tx, ty, int(Tile.FARMLAND))
                    return ActionResult(True, "土地翻好了", "Soil tilled",
                                        "hoe", "dust")
                return ActionResult(False, "太累了", "Too tired")
            if plot is not None and plot.tilled and not plot.crop:
                return ActionResult(True, "这里已经翻过了", "Already tilled", "hoe")
            if obj and obj.kind == "weed":
                player.spend_energy(1)
                world.remove(obj)
                player.gain_exp(2)
                return ActionResult(True, "清除了杂草", "Cleared the weeds",
                                    "hoe", "dust")
            if obj and obj.kind == "rock":
                return ActionResult(False, "需要用镐", "Use a pickaxe")

        if tool == "can":
            if plot is not None and plot.tilled and not plot.watered:
                player.spend_energy(2)
                plot.watered = True
                world.set_tile(tx, ty, int(Tile.FARMLAND_WET))
                return ActionResult(True, "浇好了水", "Watered", "can", "water")
            if obj and obj.kind == "bush":
                return ActionResult(False, "这里不需要浇水", "Nothing to water here")
            return ActionResult(False, "这里不需要浇水", "Nothing to water here")

        # ---- 种子：种到已翻好的地里 ----
        if tool.endswith("_seed") and tool in ITEMS:
            base = tool[:-5]
            cd = CROPS.get(base)
            if cd is None:
                return ActionResult(False, "这不是种子", "Not a seed")
            if plot is None or not plot.tilled:
                return ActionResult(False, "要先用锄头翻地", "Till the soil first")
            if plot.crop:
                return ActionResult(False, "这里已经有作物了", "Something is growing here")
            if cd.seasons and player.clock_season not in cd.seasons:
                names = "/".join(SEASON_CN[s] for s in cd.seasons)
                return ActionResult(False, f"这个季节种不了（{names}）",
                                    f"Out of season ({names})")
            if not player.spend_energy(2):
                return ActionResult(False, "太累了", "Too tired")
            if not player.remove_item(tool, 1):
                return ActionResult(False, "没有种子了", "Out of seeds")
            plot.crop = base
            plot.stage = 0
            world.invalidate_farmland()
            plot.day_stage = 0
            return ActionResult(True, f"种下了 {cd.name_cn}",
                                f"Planted {cd.name_cn}", "plant", "dust",
                                f"+{cd.name_cn}")

        if tool == "axe":
            if obj and obj.kind in ("tree", "fruit_tree", "pine"):
                obj.hp -= 1
                player.spend_energy(3)
                if obj.hp <= 0:
                    world.remove(obj)
                    player.add_item("wood", random.randint(2, 5))
                    player.stats["mined"] += 1
                    player.gain_exp(6)
                    return ActionResult(True, "砍倒了树", "Felled the tree",
                                        "axe", "chips")
                return ActionResult(True, "咔嚓——树干还在", "Chopped! Still standing",
                                    "axe", "chips")
            if obj and obj.kind == "fence":
                return ActionResult(False, "这不是树", "That's not a tree")

        if tool == "pickaxe":
            if obj and obj.kind.startswith("rock"):
                obj.hp -= 1
                player.spend_energy(3)
                if obj.hp <= 0:
                    world.remove(obj)
                    drop = {
                        "rock": "stone", "rock_coal": "coal",
                        "rock_copper": "copper_ore", "rock_iron": "iron_ore",
                        "rock_gold": "gold_ore", "rock_quartz": "quartz",
                        "rock_amethyst": "amethyst", "rock_topaz": "topaz",
                        "rock_emerald": "emerald", "rock_diamond": "diamond",
                    }.get(obj.kind, "stone")
                    n = random.randint(1, 3)
                    player.add_item(drop, n)
                    player.stats["mined"] += 1
                    player.gain_exp(8)
                    return ActionResult(True, f"获得了 {ITEMS[drop].name_cn} x{n}",
                                        f"Gained {ITEMS[drop].name_en} x{n}",
                                        "pick", "chips", f"+{ITEMS[drop].name_cn} x{n}")
                return ActionResult(True, "石头裂开了", "The stone cracks",
                                    "pick", "chips")
            if obj and obj.kind == "tree":
                return ActionResult(False, "需要用斧头", "Use an axe")

        if tool == "scythe":
            if obj and obj.kind == "weed":
                world.remove(obj)
                player.spend_energy(0)
                player.gain_exp(2)
                return ActionResult(True, "割掉了杂草", "Cut the weeds",
                                    "scythe", "dust")
            if plot is not None and plot.crop and plot.stage >= 1:
                # 镰刀只清理成熟作物需手收
                return ActionResult(False, "请手动收获", "Harvest by hand")

        if tool == "sword":
            return ActionResult(False, "没有可以砍的东西", "Nothing to strike")

        return ActionResult(False, "", "")


# --------------------------------------------------------------------------
# 收获 / 采集
# --------------------------------------------------------------------------
def harvest_plot(player: Player, world: World, plot: FarmPlot) -> ActionResult:
    if not plot.crop:
        return ActionResult(False, "")
    cd = CROPS.get(plot.crop)
    if not cd:
        return ActionResult(False, "")
    if plot.stage < cd.stages - 1:
        return ActionResult(False, "还没长好", "Not ready yet")
    item = ITEMS[cd.harvest]
    player.add_item(cd.harvest, 1)
    player.stats["harvest"] += 1
    player.gain_exp(12)
    if cd.regrow > 0:
        plot.stage = max(0, cd.stages - 3)
        plot.day_stage = 0
    else:
        plot.crop = ""
        plot.stage = 0
        world.invalidate_farmland()
        plot.day_stage = 0
    return ActionResult(True, f"收获了 {item.name_cn}", f"Harvested {item.name_en}",
                        "harvest", "sparkle", f"+{item.name_cn}")


def forage_object(player: Player, world: World, obj: Object) -> ActionResult:
    """采集灌木 / 野草 / 矿石残渣等。"""
    if obj.kind == "bush":
        player.spend_energy(1)
        if obj.data.get("berry"):
            obj.data["berry"] = False
            got = weighted_pick(season_forage_pool(player.clock_season))
            player.add_item(got, 1)
            player.gain_exp(6)
            player.stats["harvest"] += 1
            return ActionResult(True, f"摘到了 {ITEMS[got].name_cn}",
                                f"Picked {ITEMS[got].name_en}", "harvest",
                                "sparkle", f"+{ITEMS[got].name_cn}")
        return ActionResult(True, "暂时没有收获", "Nothing here yet", "harvest")

    if obj.kind == "weed":
        player.spend_energy(1)
        world.remove(obj)
        got = weighted_pick(season_forage_pool(player.clock_season))
        player.add_item(got, 1)
        player.gain_exp(4)
        return ActionResult(True, f"采集了 {ITEMS[got].name_cn}",
                            f"Foraged {ITEMS[got].name_en}", "harvest",
                            "sparkle", f"+{ITEMS[got].name_cn}")
    return ActionResult(False, "")


# --------------------------------------------------------------------------
# 出货与经济
# --------------------------------------------------------------------------
def ship_items(player: Player) -> tuple:
    """结算出货箱，返回 (总金额, 明细列表)。"""
    total = 0
    detail = []
    for key, n in list(player.basket.items()):
        item = ITEMS.get(key)
        if not item:
            continue
        val = item.sell * n
        total += val
        detail.append((key, n, val))
        player.stats["sold"] += n
    player.basket.clear()
    player.money_earned_today += total
    player.money_earned_total += total
    player.gold += total
    return total, detail


# --------------------------------------------------------------------------
# 每日推进
# --------------------------------------------------------------------------
def advance_day(worlds: Dict[str, World], player: Player, clock: Clock,
                rng: random.Random) -> Dict:
    """一天结束：作物生长、天气重掷、施肥、商店轮换、问候恢复。"""
    report = {"crops": [], "shipped": 0, "shipped_detail": []}

    for w in worlds.values():
        for (px, py), plot in w.plots.items():
            if not plot.crop:
                # 未浇水的耕地会退回草地
                if plot.tilled and not plot.watered:
                    plot.tilled = False
                    if w.tile(px, py) == int(Tile.FARMLAND):
                        w.set_tile(px, py, int(Tile.GRASS))
                    w.invalidate_farmland()
                continue
            cd = CROPS.get(plot.crop)
            if not cd:
                continue
            if plot.watered:
                plot.day_stage += 1
                plot.watered = False
                w.invalidate_farmland()
                if plot.stage < cd.stages - 1:
                    # 按当前阶段所需天数推进
                    need = cd.days[min(plot.stage, len(cd.days) - 1)]
                    if plot.day_stage >= need:
                        plot.day_stage = 0
                        plot.stage += 1
                        report["crops"].append((plot.crop, plot.stage))
                else:
                    # 再生作物
                    plot.day_stage += 1
                    if cd.regrow > 0 and plot.day_stage >= cd.regrow:
                        plot.day_stage = 0
                        plot.stage = cd.stages - 1

    # 井水恢复（受季节影响：冬天休息得更充分，夏天容易累）
    from .seasons import season_stamina_factor
    factor = season_stamina_factor(clock.season)
    player.energy = int(player.max_energy * min(1.0, factor))
    player.energy_today = player.energy
    player.hp = player.max_hp
    player.gifts_today.clear()
    player.stats["days"] += 1

    # 每日季节事件
    from .seasons import random_season_event
    ev = random_season_event(clock.season)
    if ev:
        report["event_cn"] = ev[0]
        report["event_en"] = ev[1]

    return report


# --------------------------------------------------------------------------
# 存档
# --------------------------------------------------------------------------
def save_game(player: Player, clock: Clock, worlds: Dict[str, World],
              slot: int = 0, quests=None, achievements=None,
              collection=None, world_key: str = "farm") -> str:
    os.makedirs(SAVE_DIR, exist_ok=True)
    path = os.path.join(SAVE_DIR, f"save_{slot}.json")
    data = {
        "version": 1,
        "clock": asdict(clock),
        "player": {
            "x": player.x, "y": player.y,
            "gold": player.gold, "energy": player.energy,
            "max_energy": player.max_energy,
            "hp": player.hp, "max_hp": player.max_hp,
            "level": player.level, "exp": player.exp, "exp_next": player.exp_next,
            "inventory": player.inventory,
            "hotbar": player.hotbar, "selected": player.selected,
            "basket": player.basket,
            # 箱子用元组键做索引，JSON 无法直接序列化 —— 存盘时转成字符串
            "chests": {("|".join(str(x) for x in k) if isinstance(k, tuple)
                        else str(k)): v for k, v in player.chests.items()},
            "friendship": player.friendship,
            "stats": player.stats,
            "money_earned_total": player.money_earned_total,
        },
        "worlds": {},
        # 玩家当前所在的地图（读档时恢复，避免进度错乱）
        "world_key": world_key,
    }
    if quests is not None:
        data["quests"] = quests.to_dict()
    if achievements is not None:
        data["achievements"] = achievements.to_dict()
    if collection is not None:
        data["collection"] = collection.to_dict()
    for key, w in worlds.items():
        data["worlds"][key] = {
            "objects": [
                {"kind": o.kind, "x": o.x, "y": o.y, "variant": o.variant,
                 "hp": o.hp, "data": o.data, "growth": o.growth}
                for o in w.objects
            ],
            "plots": {
                f"{k[0]},{k[1]}": {"tilled": p.tilled, "watered": p.watered,
                                    "crop": p.crop, "stage": p.stage,
                                    "day_stage": p.day_stage}
                for k, p in w.plots.items()
            },
        }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return path

def load_game(player: Player, clock: Clock, worlds: Dict[str, World],
              slot: int = 0, quests=None, achievements=None,
              collection=None) -> Tuple[bool, str]:
    """读档。返回 (是否成功, 所在地图 key)。"""
    path = os.path.join(SAVE_DIR, f"save_{slot}.json")
    if not os.path.exists(path):
        return False, "farm"
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return False, "farm"

    cd = data.get("clock", {})
    for k in ("year", "season_idx", "day", "minute", "weather", "tomorrow_weather"):
        if k in cd:
            setattr(clock, k, cd[k])

    pd = data.get("player", {})
    for k in ("x", "y", "gold", "energy", "max_energy", "hp", "max_hp",
              "level", "exp", "exp_next", "inventory", "hotbar", "selected",
              "basket", "friendship", "stats", "money_earned_total"):
        if k in pd:
            setattr(player, k, pd[k])

    # 箱子：存盘时键被转成字符串，读回来时还原成元组
    chests = {}
    for k, v in (pd.get("chests") or {}).items():
        parts = k.split("|")
        if len(parts) == 3:
            try:
                k = (parts[0], int(parts[1]), int(parts[2]))
            except ValueError:
                k = parts[0]
        chests[k] = v
    player.chests = chests

    wd = data.get("worlds", {})
    for key, w in worlds.items():
        info = wd.get(key)
        if not info:
            continue
        # 重建物件
        w.objects = []
        for o in info.get("objects", []):
            w.add(Object(o["kind"], o["x"], o["y"], o.get("variant", 0),
                         solid=o["kind"] not in ("weed", "bush", "sign", "lamp",
                                                "fence", "bin", "campfire"),
                         hp=o.get("hp", 0), data=o.get("data", {})))
        # 恢复农田
        for k, p in info.get("plots", {}).items():
            x, y = (int(v) for v in k.split(","))
            if (x, y) in w.plots:
                plot = w.plots[(x, y)]
                plot.tilled = p.get("tilled", False)
                plot.watered = p.get("watered", False)
                plot.crop = p.get("crop", "")
                plot.stage = p.get("stage", 0)
                plot.day_stage = p.get("day_stage", 0)
                if plot.tilled:
                    w.set_tile(x, y, int(Tile.FARMLAND))
            w.invalidate_farmland()

    # 恢复任务与成就
    if quests is not None and "quests" in data:
        quests.from_dict(data["quests"])
    if achievements is not None and "achievements" in data:
        achievements.from_dict(data["achievements"])
    if collection is not None and "collection" in data:
        collection.from_dict(data["collection"])
    # 恢复到存档时所在的地图
    wk = data.get("world_key", "farm")
    if wk not in worlds:
        wk = "farm"
    return True, wk


def has_save(slot: int = 0) -> bool:
    return os.path.exists(os.path.join(SAVE_DIR, f"save_{slot}.json"))
