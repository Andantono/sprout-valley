"""
Sprout Valley · 核心常量与配置
===========================
游戏名：穗谷镇 / Sprout Valley
一个 2.5D 像素风沙盒经营游戏。

本模块集中定义：
  * 分辨率、缩放、帧率等全局技术参数
  * 调色板（Minimal Serif Palette）——极简、高级、克制
  * 季节 / 天气 / 光照常量
  * 物品与工具的注册表
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

# --------------------------------------------------------------------------
# 路径
# --------------------------------------------------------------------------
# 资源定位统一走这里，这样源码运行与 PyInstaller 打包后行为一致：
#   * 源码运行 —— 资源在 <项目>/sprout/assets
#   * 单文件 EXE —— 资源被解包到 sys._MEIPASS/sprout/assets
# 存档永远放在用户目录，绝不写进程序包内。
def resource_dir() -> str:
    """返回 sprout 包所在目录（源码树 / 解包临时目录）。"""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        return os.path.join(base, "sprout")
    return os.path.dirname(os.path.abspath(__file__))


PKG_DIR = resource_dir()
ROOT_DIR = os.path.dirname(PKG_DIR)
ASSET_DIR = os.path.join(PKG_DIR, "assets")
SPRITE_DIR = os.path.join(ASSET_DIR, "sprites")
AUDIO_DIR = os.path.join(ASSET_DIR, "audio")
FONT_DIR = os.path.join(ASSET_DIR, "fonts")
SAVE_DIR = os.path.join(os.path.expanduser("~"), ".sprout_valley")

# 存档目录必须在用户目录下，任何时候都要建。
os.makedirs(SAVE_DIR, exist_ok=True)
if not getattr(sys, "frozen", False):
    # 源码模式下才创建资源目录（打包后目录已在包内，无需也不该写入）
    for _d in (ASSET_DIR, SPRITE_DIR, AUDIO_DIR, FONT_DIR):
        os.makedirs(_d, exist_ok=True)

# --------------------------------------------------------------------------
# 显示参数
# --------------------------------------------------------------------------
BASE_W, BASE_H = 960, 540          # 逻辑分辨率（默认 16:9 基准）

# 运行时分辨率：由 Game 在启动时按桌面大小设定，
# 让内部画布与窗口 1:1 像素对应 —— 文字不需要任何缩放，锐利且省去一次重采样。
VIEW_W, VIEW_H = BASE_W, BASE_H


def set_resolution(w: int, h: int) -> None:
    """设定运行时逻辑分辨率（保持最小 640x360）。"""
    global BASE_W, BASE_H, VIEW_W, VIEW_H
    BASE_W = max(640, int(w))
    BASE_H = max(360, int(h))
    VIEW_W, VIEW_H = BASE_W, BASE_H
TILE = 16                          # 瓦片边长（像素）
SAPLING_DAYS = 5                    # 树苗长成大树需要的天数
SCALE = 2                          # 默认放大倍率（内部 960x540 -> 1920x1080）
FPS = 60                           # 逻辑帧率上限
TITLE = "穗谷镇"
TITLE_EN = "SPROUT VALLEY"

# --------------------------------------------------------------------------
# 调色板
# --------------------------------------------------------------------------
# 极简高级感 = 低饱和大地色 + 高对比墨线 + 极少点缀色。
PALETTE: Dict[str, Tuple[int, int, int]] = {
    # 墨色系（描边 / 文字）
    "ink":        (26, 24, 30),
    "ink_soft":   (58, 54, 64),
    "paper":      (245, 241, 233),
    "paper_warm": (238, 230, 214),
    "paper_dim":  (214, 205, 188),

    # 大地系
    "soil":       (122, 92, 66),
    "soil_dark":  (94, 70, 50),
    "soil_wet":   (86, 62, 44),
    "sand":       (214, 194, 154),
    "stone":      (150, 150, 156),
    "stone_dark": (104, 104, 112),

    # 植被系
    "leaf":       (96, 142, 92),
    "leaf_dark":  (66, 104, 68),
    "leaf_pale":  (140, 178, 120),
    "grass":      (122, 166, 104),
    "grass_dark": (92, 132, 84),
    "wood":       (138, 100, 66),
    "wood_dark":  (102, 72, 48),

    # 水系
    "water":      (104, 158, 186),
    "water_deep": (66, 116, 152),
    "water_pale": (168, 208, 222),

    # 点缀色
    "gold":       (226, 184, 96),
    "rose":       (206, 122, 122),
    "sky":        (186, 214, 226),
    "amber":      (224, 158, 78),
    "violet":     (146, 124, 176),
}

RGB = PALETTE


def mix(a: Tuple[int, int, int], b: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    """线性插值两个颜色，t∈[0,1]。"""
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


def shade(c: Tuple[int, int, int], factor: float) -> Tuple[int, int, int]:
    """明暗调整，factor>1 提亮，<1 压暗。"""
    return (
        max(0, min(255, int(c[0] * factor))),
        max(0, min(255, int(c[1] * factor))),
        max(0, min(255, int(c[2] * factor))),
    )


# --------------------------------------------------------------------------
# 季节
# --------------------------------------------------------------------------
SEASONS: List[str] = ["spring", "summer", "autumn", "winter"]
SEASON_CN = {"spring": "春", "summer": "夏", "autumn": "秋", "winter": "冬"}
SEASON_LEN = 28           # 每季天数
SEASON_NAMES = {
    "spring": "spring", "summer": "summer", "autumn": "autumn", "winter": "winter"
}

# 每个季节的整体色调偏移（作用于地表格子）
SEASON_TINT: Dict[str, Tuple[int, int, int]] = {
    "spring": (250, 252, 246),
    "summer": (255, 250, 232),
    "autumn": (252, 240, 226),
    "winter": (232, 238, 248),
}


# --------------------------------------------------------------------------
# 天气
# --------------------------------------------------------------------------
WEATHERS = ["clear", "cloudy", "rain", "storm", "snow", "wind"]
WEATHER_CN = {
    "clear": "晴", "cloudy": "多云", "rain": "雨",
    "storm": "暴雨", "snow": "雪", "wind": "大风",
}


# --------------------------------------------------------------------------
# 时间
# --------------------------------------------------------------------------
DAY_START_MIN = 6 * 60        # 06:00 起床
DAY_END_MIN = 24 * 60         # 24:00 强制收工（进入次日结算）
MINUTES_PER_REAL_SECOND = 10  # 一现实秒 = 游戏 10 分钟
DAYS_PER_MONTH = 28


def day_phase(minute: float) -> str:
    """返回当前时段 key，用于配乐与光照。"""
    if minute < 5 * 60:
        return "late_night"
    if minute < 8 * 60:
        return "dawn"
    if minute < 12 * 60:
        return "morning"
    if minute < 17 * 60:
        return "afternoon"
    if minute < 20 * 60:
        return "evening"
    if minute < 22 * 60:
        return "dusk"
    return "night"


PHASE_CN = {
    "late_night": "深夜", "dawn": "黎明", "morning": "上午",
    "afternoon": "午后", "evening": "傍晚", "dusk": "黄昏", "night": "夜晚",
}


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Tool:
    key: str
    name_cn: str
    name_en: str
    energy: int
    tier: int = 1


TOOLS: Dict[str, Tool] = {
    "hoe":      Tool("hoe", "锄头", "Hoe", 2),
    "can":      Tool("can", "洒水壶", "Watering Can", 2),
    "axe":      Tool("axe", "斧头", "Axe", 3),
    "pickaxe":  Tool("pickaxe", "镐", "Pickaxe", 3),
    "sword":    Tool("sword", "短剑", "Shortsword", 4),
    "rod":      Tool("rod", "钓竿", "Fishing Rod", 4),
    "scythe":   Tool("scythe", "镰刀", "Scythe", 0),
}


# --------------------------------------------------------------------------
# 物品注册表
# --------------------------------------------------------------------------
@dataclass
class Item:
    key: str
    name_cn: str
    name_en: str
    category: str          # tool / seed / crop / forage / mineral / food / gift / misc
    price: int = 0
    sell: int = 0
    energy: int = 0
    health: int = 0
    stack: int = 999
    desc_cn: str = ""
    desc_en: str = ""
    season: Tuple[str, ...] = ()
    tags: Tuple[str, ...] = field(default_factory=tuple)

    @property
    def display(self) -> str:
        """中英混排显示名：中文名 English Name"""
        return f"{self.name_cn} {self.name_en}"


def _mk_items() -> Dict[str, Item]:
    d: Dict[str, Item] = {}

    # ---- 工具（不可堆叠，图标走 sprites 独立渲染） ----
    for t in TOOLS.values():
        d[t.key] = Item(t.key, t.name_cn, t.name_en, "tool", 0, 0,
                        desc_cn="", desc_en="")

    # ---- 种子 ----
    seeds = [
        ("turnip", "芜菁", "Turnip", 20, 8, ("spring",), "根茎作物，生长迅速"),
        ("potato", "马铃薯", "Potato", 40, 14, ("spring",), "春季常见作物"),
        ("cauliflower", "花椰菜", "Cauliflower", 80, 32, ("spring",), "春季的高价蔬菜"),
        ("kale", "羽衣甘蓝", "Kale", 70, 28, ("winter",), "耐寒作物"),
        ("melon", "甜瓜", "Melon", 120, 56, ("summer",), "夏季的甜味果实"),
        ("pumpkin", "南瓜", "Pumpkin", 100, 46, ("autumn",), "秋季巨型果实"),
        ("corn", "玉米", "Corn", 150, 52, ("summer", "autumn"), "夏季生长的作物"),
        ("starfruit", "杨桃", "Starfruit", 200, 88, ("summer",), "稀有的黄色果实"),
        ("pomegranate", "石榴", "Pomegranate", 180, 78, ("autumn",), "秋日宝石"),
    ]
    for k, cn, en, p, s, seasons, desc in seeds:
        d[f"{k}_seed"] = Item(f"{k}_seed", f"{cn}种子", f"{cn} Seed", "seed", p,
                              int(p * 0.5), desc_cn=desc, desc_en=desc,
                              season=seasons, tags=("seed",))
        d[k] = Item(k, cn, en, "crop", 0, s, energy=4, health=2,
                    desc_cn=desc, desc_en=desc, season=seasons, tags=("crop",))

    # ---- 采集物 ----
    forage = [
        ("wild_horseyhair", "马尾草", "Wild Horsetail", 50, "常见野草"),
        ("spice_berry", "香莓", "Spice Berry", 80, "辛辣可口的浆果"),
        ("grape", "葡萄", "Grape", 60, "一串紫水晶般的果实"),
        ("sweet_pea", "甜豌豆", "Sweet Pea", 60, "春日香甜"),
        ("common_mushroom", "普通蘑菇", "Common Mushroom", 40, "林荫下的菌类"),
        ("blackberry", "黑莓", "Blackberry", 20, "酸甜浆果"),
        ("hazelnut", "榛果", "Hazelnut", 90, "坚硬的小坚果"),
        ("leek", "韭葱", "Leek", 60, "野外蔬菜"),
        ("dandelion", "蒲公英", "Dandelion", 30, "风中飘散的黄色花朵"),
        ("daffodil", "水仙花", "Daffodil", 30, "春日清晨的花"),
        ("chicory", "菊苣", "Chicory", 30, "蓝色小花"),
        ("lemon", "柠檬", "Lemon", 40, "明亮的黄色"),
        ("clementine", "小橘子", "Clementine", 40, "秋日甜果"),
        ("wheat", "小麦", "Wheat", 45, "金黄的麦穗"),
        ("coffee_bean", "咖啡豆", "Coffee Bean", 90, "深褐色的香气"),
        ("honey", "蜂蜜", "Honey", 110, "琥珀色的甜"),
        ("glass", "玻璃", "Glass", 30, "透明的材料"),
        ("berry_mix", "什锦莓果", "Mixed Berries", 65, "混合的浆果"),
    ]
    for k, cn, en, p, desc in forage:
        d[k] = Item(k, cn, en, "forage", 0, p, energy=3, health=1,
                    desc_cn=desc, desc_en=desc, tags=("forage",))

    # ---- 矿物 ----
    minerals = [
        ("wood", "木材", "Wood", 8, "砍伐树木得到的建材"),
        ("stone", "石块", "Stone", 6, "敲碎岩石得到的建材"),
        ("sap", "树液", "Sap", 5, "树木渗出的黏稠液体"),
        ("coal", "煤", "Coal", 30, "锻造燃料"),
        ("copper_ore", "铜矿石", "Copper Ore", 45, "泛着橙光的原矿"),
        ("iron_ore", "铁矿石", "Iron Ore", 55, "沉甸甸的原矿"),
        ("gold_ore", "金矿石", "Gold Ore", 120, "闪亮的贵金属原矿"),
        ("quartz", "石英", "Quartz", 50, "透明的结晶"),
        ("amethyst", "紫水晶", "Amethyst", 110, "洞穴深处的紫色宝石"),
        ("topaz", "黄玉", "Topaz", 90, "金色的棱面"),
        ("emerald", "祖母绿", "Emerald", 220, "翠绿的珍贵宝石"),
        ("diamond", "钻石", "Diamond", 400, "永不褪色的璀璨"),
    ]
    for k, cn, en, p, desc in minerals:
        d[k] = Item(k, cn, en, "mineral", 0, p, desc_cn=desc, desc_en=desc,
                    tags=("mineral",))

    # ---- 加工品 ----
    crafted = [
        ("chest", "箱子", "Chest", 200, "可存放 24 格物品"),
        ("furnace", "熔炉", "Furnace", 300, "将矿石冶炼为锭"),
        ("scarecrow", "稻草人", "Scarecrow", 500, "保护附近的作物"),
        ("sprinkler", "洒水器", "Sprinkler", 800, "每日自动浇灌四格"),
        ("kitchen", "厨房", "Kitchen", 1200, "将作物加工为菜品"),
        ("preserves_jar", "罐头瓶", "Preserves Jar", 600, "把作物变成高价商品"),
        ("fiber", "纤维", "Fiber", 12, "割取杂草得到的柔韧纤维"),
        ("sapling", "树苗", "Sapling", 30, "砍树得到的树苗，种下会长成大树"),
    ]
    for k, cn, en, p, desc in crafted:
        d[k] = Item(k, cn, en, "misc", p, int(p * 0.4), desc_cn=desc, desc_en=desc,
                    tags=("craftable",))

    # ---- 装备（属性见 sprout/equipment.py）----
    from .equipment import GEAR as _GEAR
    for gk, g in _GEAR.items():
        d[gk] = Item(gk, g.name_cn, g.name_en, "gear", 0, 0,
                     desc_cn=g.desc_cn, desc_en=g.desc_en,
                     tags=("gear", g.slot))

    # ---- 食物 ----
    foods = [
        ("bread", "面包", "Bread", 60, "每日体力 +25", 25),
        ("salad", "沙拉", "Salad", 70, "每日体力 +30", 30),
        ("coffee", "咖啡", "Coffee", 40, "每日体力 +15", 15),
        ("field_snack", "野外简餐", "Field Snack", 55, "随时补充体力", 18),
    ]
    for k, cn, en, p, desc, en_val in foods:
        d[k] = Item(k, cn, en, "food", p, int(p * 0.5), energy=en_val,
                    desc_cn=desc, desc_en=desc, tags=("food",))

    # ---- 鱼类 ----
    fishes = [
        ("anchovy", "鳀鱼", "Anchovy", 30, "常见的小鱼"),
        ("bream", "鲷鱼", "Bream", 45, "湖中的银白身影"),
        ("carp", "鲤鱼", "Carp", 30, "池塘里的老住户"),
        ("catfish", "鲶鱼", "Catfish", 80, "夜行的大鱼"),
        ("rainbow_trout", "虹鳟", "Rainbow Trout", 100, "溪流中的彩虹"),
        ("sturgeon", "鲟鱼", "Sturgeon", 200, "古老而珍贵的鱼"),
        ("legend", "传说鱼", "The Legend", 500, "据说湖底沉睡的巨物"),
    ]
    for k, cn, en, p, desc in fishes:
        d[k] = Item(k, cn, en, "forage", 0, p, energy=5, health=3,
                    desc_cn=desc, desc_en=desc, tags=("fish",))

    return d


ITEMS: Dict[str, Item] = _mk_items()

# 作物 -> 种子 key
SEED_OF: Dict[str, str] = {
    k[:-5]: k for k in ITEMS if k.endswith("_seed")
}


@dataclass
class CropDef:
    key: str
    name_cn: str
    stages: int            # 成长阶段数
    days: List[int]        # 每阶段所需天数
    harvest: str           # 收获物品 key
    regrow: int = 0        # 收获后再生天数，0=不再生
    seasons: Tuple[str, ...] = ()


CROPS: Dict[str, CropDef] = {
    "turnip":      CropDef("turnip", "芜菁", 4, [1, 1, 1, 1], "turnip", 0, ("spring",)),
    "potato":      CropDef("potato", "马铃薯", 5, [1, 1, 1, 2, 1], "potato", 0, ("spring",)),
    "cauliflower": CropDef("cauliflower", "花椰菜", 6, [1, 2, 3, 4, 4, 1], "cauliflower", 0, ("spring",)),
    "kale":        CropDef("kale", "羽衣甘蓝", 5, [1, 2, 2, 3, 1], "kale", 0, ("winter",)),
    "melon":       CropDef("melon", "甜瓜", 6, [1, 2, 3, 3, 3, 1], "melon", 0, ("summer",)),
    "pumpkin":     CropDef("pumpkin", "南瓜", 7, [1, 2, 3, 4, 4, 4, 1], "pumpkin", 0, ("autumn",)),
    "corn":        CropDef("corn", "玉米", 6, [2, 2, 2, 3, 3, 1], "corn", 0, ("summer", "autumn")),
    "starfruit":   CropDef("starfruit", "杨桃", 5, [2, 3, 4, 4, 1], "starfruit", 0, ("summer",)),
    "pomegranate": CropDef("pomegranate", "石榴", 5, [2, 3, 3, 4, 1], "pomegranate", 0, ("autumn",)),
}


# --------------------------------------------------------------------------
# NPC
# --------------------------------------------------------------------------
@dataclass
class NPCDef:
    key: str
    name_cn: str
    name_en: str
    home: Tuple[int, int]
    work: Tuple[int, int]
    palette: Dict[str, Tuple[int, int, int]]
    likes: Tuple[str, ...] = ()
    loves: Tuple[str, ...] = ()
    birthday: str = "spring"
    lines: List[Tuple[str, str]] = field(default_factory=list)


NPC_DEFS: List[NPCDef] = [
    NPCDef(
        "mira", "米拉", "Mira", (18, 22), (30, 14),
        {"hair": (86, 58, 44), "skin": (238, 200, 172), "top": (168, 96, 96),
         "bottom": (72, 82, 104)},
        likes=("coffee", "sweet_pea", "blackberry"),
        loves=("bread", "legend"),
        birthday="spring",
        lines=[
            ("今天的天气不错，适合在田里走走。", "Lovely weather, isn't it?"),
            ("我在研究这片土地的节律，土地会回应人的。", "I'm studying the rhythm of the land."),
            ("如果你愿意，我可以教你怎么让作物长得更好。", "I could teach you a thing or two about crops."),
            ("刚下过雨的土地最软，也最容易翻。", "Soil after rain is softest — easiest to till."),
            ("作物和人一样，需要被照顾，但更需要被等待。", "Crops need care. But mostly, they need patience."),
            ("播种之前先想想，这块地适合什么。", "Before you sow, think about what suits this ground."),
            ("你手上沾着泥，看起来像个农人了。", "You've soil on your hands. You look like a farmer now."),
            ("山谷里的时间很慢，别急着赶路。", "Time moves slowly in the valley. Don't rush."),
        ],
    ),
    NPCDef(
        "barn", "老栓", "Old Barn", (52, 30), (44, 18),
        {"hair": (222, 222, 226), "skin": (226, 188, 160), "top": (128, 108, 78),
         "bottom": (86, 78, 68)},
        likes=("coal", "copper_ore", "field_snack"),
        loves=("gold_ore", "pumpkin"),
        birthday="autumn",
        lines=[
            ("锄头要用得巧，不是用得勤。", "Use the hoe with wit, not with sweat."),
            ("石头下面也藏着答案。", "Answers hide beneath the stone."),
            ("你今天的锄头挥得比昨天利落。", "Your swing is cleaner than yesterday."),
            ("累的时候就去干点别的，体力也会回。", "When you're tired, do something else. Rest comes back."),
            ("我年轻时也想过离开这个山谷。", "I once thought about leaving this valley."),
            ("后来发现，留下来的理由才刚开始冒出来。", "Then I found the reasons to stay started to appear."),
            ("矿洞深处黑，可石头不会骗人。", "The mine is dark, but stone never lies."),
            ("把工具磨好，就是给自己省力。", "Sharpen your tools. It saves your arms."),
        ],
    ),
    NPCDef(
        "luo", "洛", "Luo", (76, 20), (72, 26),
        {"hair": (44, 44, 52), "skin": (242, 210, 186), "top": (96, 128, 152),
         "bottom": (56, 62, 78)},
        likes=("amethyst", "emerald", "coffee"),
        loves=("diamond", "starfruit"),
        birthday="winter",
        lines=[
            ("水面倒映的东西，有时候比真的更真。", "What's reflected can be truer than what's real."),
            ("我收集石头，你收集故事，各有所好。", "I collect stones. You collect stories."),
            ("夜里湖面最安静，适合思考。", "The lake is quietest at night."),
            ("棱晶会折射光，普通的石头不会。", "Crystals bend the light. Ordinary stone doesn't."),
            ("湖底有东西，我捡过很多年。", "There are things at the bottom. I've been picking for years."),
            ("你看久了水，眼睛会休息。", "Look at the water long enough and your eyes rest."),
            ("石头上的纹路，是它自己的年轮。", "The veins in stone are its own growth rings."),
            ("有时候最好的线索，是最不起眼的那块。", "The best clue is often the plainest stone."),
        ],
    ),
    NPCDef(
        "sprout", "小芽", "Sprout", (26, 44), (34, 38),
        {"hair": (140, 96, 60), "skin": (244, 214, 190), "top": (156, 176, 116),
         "bottom": (96, 104, 76)},
        likes=("dandelion", "daffodil", "chicory"),
        loves=("lemon", "clementine"),
        birthday="spring",
        lines=[
            ("今天也要记得喝水！", "Remember to drink water today!"),
            ("我在数云朵，一共有三朵。", "I counted the clouds. There are three."),
            ("你送我的东西，我都会好好留着。", "I keep everything you give me."),
            ("你知道吗，蒲公英的种子会飞很远。", "Did you know dandelion seeds travel far?"),
            ("我把贝壳藏在石头底下了。", "I hid a shell under a stone."),
            ("下雨天最适合找蘑菇！", "Rainy days are best for finding mushrooms!"),
            ("河水看起来凉，其实泡着脚很舒服。", "The river looks cold, but your feet feel nice in it."),
            ("长大是慢慢发生的，不用着急。", "Growing takes a long time. There's no hurry."),
        ],
    ),
]

# 依据天气给出的通用观察（随机插入对话）
WEATHER_LINES: Dict[str, List[Tuple[str, str]]] = {
    "clear": [
        ("今天云很少，很适合干活。", "Few clouds today. Good day for work."),
        ("这种天气最适合下田。", "This is exactly the weather for the fields."),
    ],
    "cloudy": [
        ("云把太阳挡住了，正午也不晒。", "The clouds keep the noon sun off."),
        ("阴天看东西都温柔一点。", "Everything looks gentler under clouds."),
    ],
    "rain": [
        ("雨滴落在土上，是最自然的声音。", "Rain on soil is the most natural sound."),
        ("雨天记得带把伞，别感冒。", "Take an umbrella today. Don't catch cold."),
    ],
    "storm": [
        ("打雷的时候，矿石会发出回声。", "Thunder echoes off the ore."),
        ("这种天最好待在屋里。", "Best to stay indoors in weather like this."),
    ],
    "snow": [
        ("雪把山谷盖住了，像换了一层。", "Snow covers the valley, like a new sheet."),
        ("雪天柴火消耗得特别快。", "Firewood burns fast in the snow."),
    ],
    "wind": [
        ("风从山口那边来，今天不太适合钓鱼。", "Wind from the pass. Not a good day to fish."),
        ("风把叶子吹得满天跑。", "The wind is chasing the leaves."),
    ],
}

# 依据时段的问候
TIME_LINES: Dict[str, List[Tuple[str, str]]] = {
    "morning": [
        ("早啊，今天起得挺早。", "Morning! You're up early today."),
        ("清晨的地最安静。", "The fields are quietest at dawn."),
    ],
    "afternoon": [
        ("下午好，我正打算歇一会儿。", "Good afternoon. I was about to rest."),
        ("这个点的阳光有点晃眼。", "The sun's a bit harsh at this hour."),
    ],
    "evening": [
        ("傍晚了，今天的活儿差不多了吧？", "Evening. You've done enough for today, I'd say."),
        ("黄昏的云是紫色的。", "The clouds turn violet at dusk."),
    ],
    "night": [
        ("这么晚了，还没睡？", "It's late. Still awake?"),
        ("夜里山谷的声音和白天不一样。", "The valley sounds different at night."),
    ],
}
