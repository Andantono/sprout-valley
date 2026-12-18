"""
Sprout Valley · NPC 日程与制作系统
==================================
日程：NPC 按时段在农舍 / 工作地 / 商店 / 家之间移动，形成"活着的村庄"。
制作：配方系统，把采集物加工成高价值商品。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .config import CROPS, ITEMS, NPC_DEFS, TILE


# --------------------------------------------------------------------------
# NPC 日程
# --------------------------------------------------------------------------
@dataclass
class ScheduleSlot:
    """某个时段 NPC 应该在的位置。"""
    start_min: int
    end_min: int
    place: str            # home / work / shop / square / pond


# 通用日程模板（分钟）
SCHEDULES: Dict[str, List[ScheduleSlot]] = {
    "farmer": [
        ScheduleSlot(0, 360, "home"),
        ScheduleSlot(360, 540, "work"),
        ScheduleSlot(540, 780, "work"),
        ScheduleSlot(780, 1080, "square"),
        ScheduleSlot(1080, 1320, "home"),
        ScheduleSlot(1320, 1560, "home"),
    ],
    "shopkeeper": [
        ScheduleSlot(0, 480, "home"),
        ScheduleSlot(480, 720, "shop"),
        ScheduleSlot(720, 1080, "shop"),
        ScheduleSlot(1080, 1320, "square"),
        ScheduleSlot(1320, 1560, "home"),
    ],
    "scholar": [
        ScheduleSlot(0, 360, "home"),
        ScheduleSlot(360, 600, "work"),
        ScheduleSlot(600, 900, "pond"),
        ScheduleSlot(900, 1260, "work"),
        ScheduleSlot(1260, 1560, "home"),
    ],
    "child": [
        ScheduleSlot(0, 480, "home"),
        ScheduleSlot(480, 780, "square"),
        ScheduleSlot(780, 1080, "pond"),
        ScheduleSlot(1080, 1320, "square"),
        ScheduleSlot(1320, 1560, "home"),
    ],
}

# NPC -> 日程类型
NPC_SCHEDULE_TYPE: Dict[str, str] = {
    "mira": "farmer",
    "barn": "farmer",
    "luo": "scholar",
    "sprout": "child",
}


class Scheduler:
    """按当前时间计算 NPC 的目标位置。"""

    def __init__(self, world) -> None:
        self.world = world

    def place_for(self, npc_key: str, minute: float) -> str:
        t = NPC_SCHEDULE_TYPE.get(npc_key, "farmer")
        slots = SCHEDULES[t]
        for sl in slots:
            if sl.start_min <= minute < sl.end_min:
                return sl.place
        return "home"

    def target_tile(self, npc_key: str, minute: float,
                    npc_pos: Tuple[int, int]) -> Optional[Tuple[int, int]]:
        """返回 NPC 此刻应前往的瓦片坐标（同一张地图内）。"""
        place = self.place_for(npc_key, minute)
        defn = next((d for d in NPC_DEFS if d.key == npc_key), None)
        if not defn:
            return None

        if place == "home":
            return defn.home
        if place == "work":
            return defn.work
        if place == "shop":
            # 商店在小镇 (10, 10)，农场地图上则待在家附近
            if self.world.md.key == "town":
                return (13, 13)
            return defn.home
        if place == "square":
            if self.world.md.key == "town":
                return (30, 22)
            return (29, 24)
        if place == "pond":
            if self.world.md.key == "farm":
                return (44, 15)      # 湖边
            return defn.work
        return defn.home


# --------------------------------------------------------------------------
# 制作系统
# --------------------------------------------------------------------------
@dataclass
class Recipe:
    key: str
    name_cn: str
    name_en: str
    inputs: Dict[str, int]
    output: str
    output_n: int = 1
    station: str = ""          # 需要的工位："" 任意 / workshop / kitchen
    desc_cn: str = ""
    desc_en: str = ""


RECIPES: List[Recipe] = [
    # ---- 基础建材 ----
    Recipe("r_chest", "木箱", "Wood Chest",
           {"wood": 10}, "chest", 1, "",
           "把木材加工成储物箱。", "Turn lumber into a storage chest."),
    Recipe("r_scarecrow", "稻草人", "Scarecrow",
           {"wood": 8, "spice_berry": 2}, "scarecrow", 1, "",
           "立在田里驱赶鸟雀。", "Keeps birds away from your crops."),
    Recipe("r_sprinkler", "洒水器", "Sprinkler",
           {"copper_ore": 4, "iron_ore": 2}, "sprinkler", 1, "workshop",
           "每天自动浇灌四块地。", "Waters four tiles every morning."),
    Recipe("r_furnace", "熔炉", "Furnace",
           {"stone": 20, "coal": 4}, "furnace", 1, "workshop",
           "冶炼矿石的必需设施。", "Required for smelting ore."),
    Recipe("r_jar", "罐头瓶", "Preserves Jar",
           {"glass": 6, "wood": 4}, "preserves_jar", 1, "workshop",
           "把作物封存成高价商品。", "Turns crops into premium goods."),
    Recipe("r_kitchen", "厨房", "Kitchen",
           {"wood": 25, "stone": 15}, "kitchen", 1, "workshop",
           "可以烹饪料理。", "Unlocks cooking."),
    # ---- 料理 ----
    Recipe("r_bread", "面包", "Bread",
           {"wheat": 3}, "bread", 1, "kitchen",
           "简单却管饱的面包。", "Simple and filling."),
    Recipe("r_salad", "沙拉", "Salad",
           {"turnip": 2, "leek": 1, "spice_berry": 1}, "salad", 1, "kitchen",
           "新鲜蔬菜做的沙拉。", "A fresh vegetable salad."),
    Recipe("r_coffee", "咖啡", "Coffee",
           {"coffee_bean": 3}, "coffee", 1, "kitchen",
           "提神醒脑。", "A wake-up brew."),
    Recipe("r_snack", "野外简餐", "Field Snack",
           {"berry_mix": 2, "wood": 1}, "field_snack", 1, "",
           "随手能做的便携食物。", "A quick portable meal."),
    # ---- 加工品 ----
    Recipe("r_preserved", "蜜饯", "Preserved Fruit",
           {"grape": 2, "honey": 1}, "preserves_jar", 1, "workshop",
           "时间封存的甜味。", "Sweetness sealed by time."),
    Recipe("r_juice", "果汁", "Fruit Juice",
           {"lemon": 2, "clementine": 2}, "coffee", 1, "kitchen",
           "一杯清亮的夏日饮品。", "A bright summer drink."),
    # ---- 装备 ----
    Recipe("r_straw_hat", "草帽", "Straw Hat",
           {"fiber": 6, "sap": 2}, "straw_hat", 1, "",
           "遮阳挡雨的草编帽。", "A woven hat for sun and rain."),
    Recipe("r_linen_shirt", "粗布衫", "Linen Shirt",
           {"fiber": 10, "sap": 3}, "linen_shirt", 1, "",
           "结实耐穿的粗布衣。", "A sturdy shirt of coarse linen."),
    Recipe("r_cloth_pants", "布裤", "Cloth Trousers",
           {"fiber": 8, "sap": 2}, "cloth_pants", 1, "",
           "轻便的布裤。", "Light, comfortable trousers."),
    Recipe("r_straw_sandals", "草鞋", "Straw Sandals",
           {"fiber": 5, "sap": 1, "wood": 2}, "straw_sandals", 1, "",
           "踩在草丛里也不打滑。", "Grip well in tall grass."),
    Recipe("r_rope_belt", "麻绳腰带", "Rope Belt",
           {"fiber": 8, "sap": 1}, "rope_belt", 1, "",
           "把工具牢牢捆在腰上。", "Keeps your tools snug."),
    Recipe("r_wide_hat", "宽檐斗笠", "Wide Hat",
           {"fiber": 8, "wood": 3, "sap": 3}, "wide_hat", 1, "",
           "能挡住正午的太阳。", "Keeps off the midday sun."),
    Recipe("r_hunter_coat", "猎装外套", "Hunter's Coat",
           {"fiber": 12, "wood": 4, "copper_ore": 2}, "hunter_coat", 1, "",
           "抵御山里的寒气。", "For the cold of the hills."),
    Recipe("r_sturdy_boots", "硬底靴", "Sturdy Boots",
           {"wood": 6, "copper_ore": 2, "fiber": 4}, "sturdy_boots", 1, "",
           "碎石地也走得稳。", "Sure-footed on rocky ground."),
    Recipe("r_copper_ring", "铜戒", "Copper Ring",
           {"copper_ore": 3, "sap": 2}, "copper_ring", 1, "",
           "在水里会泛起微光。", "Glimmers under water."),
    Recipe("r_iron_bracer", "铁护腕", "Iron Bracer",
           {"iron_ore": 3, "wood": 3, "fiber": 4}, "iron_bracer", 1, "",
           "挥斧时多出一分力气。", "A little extra force per swing."),
    Recipe("r_miner_helm", "矿工头盔", "Miner's Helm",
           {"iron_ore": 6, "wood": 4, "glass": 2}, "miner_helm", 1, "workshop",
           "矿洞里磕碰也不怕。", "Takes a beating in the mines."),
    Recipe("r_gem_pendant", "宝石吊坠", "Gem Pendant",
           {"gold_ore": 2, "quartz": 2, "amethyst": 1}, "gem_pendant", 1, "",
           "洞窟深处寻得的宝石。", "A gem from the deep caverns."),
]


class Crafting:
    """制作台：检查配方、消耗材料、产出物品。"""

    def __init__(self) -> None:
        self.recipe_by_key: Dict[str, Recipe] = {r.key: r for r in RECIPES}

    def can_craft(self, recipe: Recipe, player, station: str = "") -> Tuple[bool, str]:
        if recipe.station and recipe.station != station:
            return False, f"需要{recipe.station}工位"
        for k, n in recipe.inputs.items():
            if player.count(k) < n:
                item = ITEMS.get(k)
                nm = item.name_cn if item else k
                return False, f"缺少 {nm} ×{n}"
        return True, ""

    def craft(self, recipe: Recipe, player, station: str = "") -> Tuple[bool, str]:
        ok, why = self.can_craft(recipe, player, station)
        if not ok:
            return False, why
        for k, n in recipe.inputs.items():
            player.remove_item(k, n)
        player.add_item(recipe.output, recipe.output_n)
        player.gain_exp(6)
        return True, f"制作了 {ITEMS[recipe.output].name_cn}"

    def available(self, player, station: str = "") -> List[Recipe]:
        out = []
        for r in RECIPES:
            ok, _ = self.can_craft(r, player, station)
            if ok:
                out.append(r)
        return out


# --------------------------------------------------------------------------
# 钓鱼点
# --------------------------------------------------------------------------
@dataclass
class FishingSpot:
    x: int
    y: int
    quality: float = 1.0        # 稀有度倍率
    label_cn: str = ""
    label_en: str = ""


def fishing_spots(world) -> List[FishingSpot]:
    """从地图上收集可钓鱼的水边格。"""
    spots: List[FishingSpot] = []
    w = world.w
    h = world.h
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if int(world.tile(x, y)) != int(3):   # WATER
                continue
            # 找相邻的陆地作为站立点
            for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                if int(world.tile(x + dx, y + dy)) in (0, 1, 2, 5):
                    spots.append(FishingSpot(x, y, 1.0))
                    break
    return spots
