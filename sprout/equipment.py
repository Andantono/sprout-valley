"""
穗谷镇 · 装备系统
==================
玩家可以合成并穿戴装备，装备提供属性加成。

设计要点
--------
* **槽位**：帽子 / 上衣 / 下装 / 靴子 / 饰品 —— 同时只能穿一件
* **属性**：移动、体力上限、生命上限、工具效率、攻击、钓鱼
* **分级**：一级（纤维 + 树液）、二级（木材 + 金属）、三级（精铁 + 宝石）
* 属性在穿脱时立刻重算，体力 / 生命上限变化会同步补满当前值

装备本身是普通物品（category = "gear"），可以直接在背包里
点击穿戴或脱下。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# --------------------------------------------------------------------------
# 槽位
# --------------------------------------------------------------------------
SLOTS: Tuple[str, ...] = ("hat", "shirt", "pants", "boots", "trinket")

SLOT_LABELS: Dict[str, Tuple[str, str]] = {
    "hat": ("帽子", "Hat"),
    "shirt": ("上衣", "Shirt"),
    "pants": ("下装", "Pants"),
    "boots": ("靴子", "Boots"),
    "trinket": ("饰品", "Trinket"),
}

# 属性中文名 / 英文名 / 显示格式
STAT_LABELS: Dict[str, Tuple[str, str, str]] = {
    "move": ("移动", "Move", "%"),
    "energy": ("体力", "Stamina", ""),
    "hp": ("生命", "Health", ""),
    "power": ("工具", "Tool", ""),
    "atk": ("攻击", "Attack", ""),
    "fish": ("钓鱼", "Fishing", "%"),
}


@dataclass
class Gear:
    """一件装备。"""
    key: str
    name_cn: str
    name_en: str
    slot: str
    stats: Dict[str, int] = field(default_factory=dict)
    tier: int = 1
    desc_cn: str = ""
    desc_en: str = ""

    @property
    def display(self) -> str:
        return f"{self.name_cn} {self.name_en}"


# --------------------------------------------------------------------------
# 装备表
# --------------------------------------------------------------------------
GEAR: Dict[str, Gear] = {}


def _add(key: str, cn: str, en: str, slot: str, stats: Dict[str, int],
         tier: int, dc: str, de: str) -> None:
    GEAR[key] = Gear(key, cn, en, slot, stats, tier, dc, de)


# ---- 一级：纤维与树液 ----
_add("straw_hat", "草帽", "Straw Hat", "hat",
     {"move": 5, "energy": 5}, 1,
     "用野草编成的帽子，遮阳也挡雨。",
     "A hat woven from wild grass.")
_add("linen_shirt", "粗布衫", "Linen Shirt", "shirt",
     {"hp": 10}, 1,
     "结实耐穿的粗布衣。",
     "A sturdy shirt of coarse linen.")
_add("cloth_pants", "布裤", "Cloth Trousers", "pants",
     {"energy": 8}, 1,
     "轻便的布裤，蹲久了也不累。",
     "Light trousers that tire you less.")
_add("straw_sandals", "草鞋", "Straw Sandals", "boots",
     {"move": 6, "energy": 4}, 1,
     "踩在草丛里也不会打滑。",
     "Grip well even in tall grass.")
_add("rope_belt", "麻绳腰带", "Rope Belt", "trinket",
     {"energy": 10}, 1,
     "把工具牢牢捆在腰上。",
     "Keeps your tools snug at your waist.")

# ---- 二级：木材与金属 ----
_add("wide_hat", "宽檐斗笠", "Wide Hat", "hat",
     {"move": 10, "energy": 8}, 2,
     "能挡太阳的宽檐斗笠。",
     "A broad-brimmed hat that keeps off the sun.")
_add("hunter_coat", "猎装外套", "Hunter's Coat", "shirt",
     {"hp": 18, "atk": 2}, 2,
     "翻领猎装，抵御山里的寒气。",
     "A hunter's coat for cold hills.")
_add("sturdy_boots", "硬底靴", "Sturdy Boots", "boots",
     {"move": 12, "energy": 10}, 2,
     "硬底靴，碎石地也走得稳。",
     "Solid boots for rocky ground.")
_add("copper_ring", "铜戒", "Copper Ring", "trinket",
     {"fish": 20}, 2,
     "铜环在水里会泛起微光。",
     "The copper glimmers under water.")
_add("iron_bracer", "铁护腕", "Iron Bracer", "trinket",
     {"power": 1}, 2,
     "挥斧时多出一分力气。",
     "Adds a little force to every swing.")

# ---- 三级：精铁与宝石 ----
_add("miner_helm", "矿工头盔", "Miner's Helm", "hat",
     {"power": 1, "hp": 12, "energy": 10}, 3,
     "矿洞里磕碰也不怕。",
     "Takes a beating in the mines.")
_add("gem_pendant", "宝石吊坠", "Gem Pendant", "trinket",
     {"move": 5, "hp": 10, "atk": 2, "fish": 10}, 3,
     "在洞窟深处寻得的宝石。",
     "A gem found deep in the caverns.")


# --------------------------------------------------------------------------
# 属性计算
# --------------------------------------------------------------------------
def total_stats(gear_keys) -> Dict[str, int]:
    """把若干件装备的属性加总。"""
    out: Dict[str, int] = {}
    for k in gear_keys:
        g = GEAR.get(k)
        if not g:
            continue
        for stat, val in g.stats.items():
            out[stat] = out.get(stat, 0) + val
    return out


def stats_text(stats: Dict[str, int]) -> str:
    """把属性字典渲染成一行中文说明。"""
    parts: List[str] = []
    for stat in ("move", "energy", "hp", "power", "atk", "fish"):
        v = stats.get(stat, 0)
        if not v:
            continue
        cn, _en, suffix = STAT_LABELS[stat]
        parts.append(f"{cn} {'+' if v > 0 else ''}{v}{suffix}")
    return "  ".join(parts) if parts else "无属性加成"


def slot_of(gear_key: str) -> str:
    g = GEAR.get(gear_key)
    return g.slot if g else ""
