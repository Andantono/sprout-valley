"""
Sprout Valley · 季节系统
=======================
让四季不只是换色调，而是真正影响玩法：

  * 采集物按季节分布（春天的花 / 夏天的果 / 秋天的菇 / 冬天的根）
  * 季节影响体力自然回复速度
  * 季节专属鱼种与矿石
  * 季节专属野外事件
"""

from __future__ import annotations

import random
from typing import Dict, List, Tuple

# 各季节可采集到的物品（权重越大越常见）
SEASON_FORAGE: Dict[str, List[Tuple[str, int]]] = {
    "spring": [
        ("dandelion", 30), ("daffodil", 24), ("chicory", 20),
        ("sweet_pea", 16), ("wild_horseyhair", 26), ("leek", 18),
        ("spice_berry", 12), ("lemon", 8),
    ],
    "summer": [
        ("spice_berry", 30), ("grape", 24), ("blackberry", 22),
        ("sweet_pea", 18), ("lemon", 20), ("clementine", 16),
        ("wild_horseyhair", 12), ("dandelion", 10),
    ],
    "autumn": [
        ("hazelnut", 28), ("common_mushroom", 26), ("blackberry", 18),
        ("clementine", 20), ("grape", 14), ("chicory", 12),
        ("daffodil", 8),
    ],
    "winter": [
        ("wild_horseyhair", 30), ("hazelnut", 22), ("leek", 18),
        ("common_mushroom", 12), ("chicory", 10),
    ],
}

# 各季节可钓到的鱼
SEASON_FISH: Dict[str, List[Tuple[str, int]]] = {
    "spring": [("anchovy", 40), ("carp", 25), ("bream", 20),
               ("catfish", 10), ("rainbow_trout", 5)],
    "summer": [("bream", 30), ("carp", 24), ("anchovy", 20),
               ("rainbow_trout", 16), ("sturgeon", 8), ("legend", 2)],
    "autumn": [("carp", 28), ("sturgeon", 22), ("catfish", 20),
               ("rainbow_trout", 18), ("legend", 6), ("anchovy", 12)],
    "winter": [("sturgeon", 30), ("catfish", 26), ("carp", 22),
               ("anchovy", 16), ("legend", 6)],
}

# 季节对体力回复的影响（每天恢复体力的倍率）
SEASON_STAMINA: Dict[str, float] = {
    "spring": 1.0,
    "summer": 0.85,      # 夏天累得快
    "autumn": 1.1,       # 秋天精力好
    "winter": 1.25,      # 冬天休息得多
}

# 季节专属野外事件文案（每天早上可能触发）
SEASON_EVENTS: Dict[str, List[Tuple[str, str]]] = {
    "spring": [
        ("第一株野花开了，整个山谷都闻得到。", "The first wildflower opened. The valley smells of it."),
        ("溪水比昨天清，鸟儿开始在枝头吵架。", "The stream runs clearer. Birds quarrel in the branches."),
        ("有只蝴蝶跟着你走了半里路。", "A butterfly followed you half a mile."),
    ],
    "summer": [
        ("午后雷阵雨把路面冲得发亮。", "An afternoon shower left the ground shining."),
        ("蝉鸣从中午就没停过。", "The cicadas haven't stopped since noon."),
        ("西瓜摊摆在广场上，免费尝。", "There's a free watermelon stand in the square."),
    ],
    "autumn": [
        ("落叶铺了满地，踩上去有声音。", "Leaves carpet the ground and crunch underfoot."),
        ("今年的南瓜特别甜。", "This year's pumpkins are especially sweet."),
        ("最后一群燕子往南飞了。", "The last swallows headed south."),
    ],
    "winter": [
        ("夜里下了薄雪，早上像撒了层糖粉。", "It snowed overnight. The morning looks sugared."),
        ("炉火比平时更受欢迎。", "The hearth is especially welcome today."),
        ("河面结了一层薄冰。", "A thin skin of ice formed on the river."),
    ],
}


def weighted_pick(pool: List[Tuple[str, int]]) -> str:
    """按权重随机挑一项。"""
    if not pool:
        return ""
    total = sum(w for _, w in pool)
    r = random.uniform(0, total)
    acc = 0.0
    for key, w in pool:
        acc += w
        if r <= acc:
            return key
    return pool[-1][0]


def season_forage_pool(season: str) -> List[Tuple[str, int]]:
    return SEASON_FORAGE.get(season, SEASON_FORAGE["spring"])


def season_fish_pool(season: str) -> List[Tuple[str, int]]:
    return SEASON_FISH.get(season, SEASON_FISH["spring"])


def season_stamina_factor(season: str) -> float:
    return SEASON_STAMINA.get(season, 1.0)


def random_season_event(season: str):
    pool = SEASON_EVENTS.get(season) or []
    if not pool:
        return None
    return random.choice(pool)
