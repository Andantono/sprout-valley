"""
Sprout Valley · 任务 / 成就 / 节日事件
=====================================
给沙盒循环之外加入"目标感"：
  * 任务链：主线委托 + 支线订单
  * 成就：长线统计
  * 节日：特定日期触发的小事件
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .config import CROPS, ITEMS, NPC_DEFS


@dataclass
class Quest:
    key: str
    name_cn: str
    name_en: str
    desc_cn: str
    desc_en: str
    giver: str                       # 委托人 NPC key
    target: Dict[str, int] = field(default_factory=dict)   # 物品 -> 数量
    reward_gold: int = 0
    reward_items: Dict[str, int] = field(default_factory=dict)
    reward_friendship: int = 0
    stage: int = 0                   # 所属章节
    prereq: Tuple[str, ...] = ()     # 前置任务 key


QUESTS: List[Quest] = [
    # ---- 第一章：立足 ----
    Quest(
        "q_first_harvest", "第一次收获", "First Harvest",
        "把 3 个芜菁放进出货箱，交给米拉看看你的成果。",
        "Ship 3 turnips to the bin for Mira.",
        giver="mira", target={"turnip": 3}, reward_gold=200,
        reward_friendship=50, stage=1),
    Quest(
        "q_till_soil", "翻过的土地", "Tilled Soil",
        "老栓想知道你是否能照料好一块地——交给他 2 个芜菁。",
        "Old Barn wants to see your crops. Bring him 2 turnips.",
        giver="barn", target={"turnip": 2}, reward_gold=150,
        reward_items={"can": 1}, reward_friendship=40, stage=1,
        prereq=("q_first_harvest",)),
    Quest(
        "q_stone_ore", "石中矿脉", "Ore in Stone",
        "洛在收集矿石样本。给他 3 块铁矿石和 2 块铜矿石。",
        "Lu is collecting samples: 3 iron ore and 2 copper ore.",
        giver="luo", target={"iron_ore": 3, "copper_ore": 2},
        reward_gold=400, reward_friendship=60, stage=2,
        prereq=("q_till_soil",)),
    Quest(
        "q_forest_gift", "林间的礼物", "Forest Gift",
        "小芽想要一束野花。带给她 3 朵蒲公英。",
        "Sprout wants flowers. Bring her 3 dandelions.",
        giver="sprout", target={"dandelion": 3}, reward_gold=120,
        reward_items={"bread": 2}, reward_friendship=70, stage=1),
    Quest(
        "q_gem_hunt", "宝石猎人", "Gem Hunter",
        "矿洞深处据说藏着祖母绿。带回 1 颗给洛。",
        "Deep in the mine lies an emerald. Bring one to Luo.",
        giver="luo", target={"emerald": 1}, reward_gold=800,
        reward_items={"rod": 1}, reward_friendship=100, stage=3,
        prereq=("q_stone_ore",)),
    Quest(
        "q_pumpkin_king", "南瓜王", "The Pumpkin King",
        "秋天来临时，带一个南瓜给老栓，他会给你看一样东西。",
        "When autumn comes, bring Old Barn a pumpkin.",
        giver="barn", target={"pumpkin": 1}, reward_gold=1000,
        reward_friendship=150, stage=3,
        prereq=("q_gem_hunt",)),
]


@dataclass
class QuestState:
    key: str
    progress: Dict[str, int] = field(default_factory=dict)
    status: str = "locked"       # locked / active / done / turned_in
    turned_in: bool = False

    @property
    def complete(self) -> bool:
        q = QUEST_BY_KEY.get(self.key)
        if not q:
            return False
        return all(self.progress.get(k, 0) >= v for k, v in q.target.items())


QUEST_BY_KEY: Dict[str, Quest] = {q.key: q for q in QUESTS}


class QuestLog:
    """任务日志：追踪进度与交付状态。"""

    def __init__(self) -> None:
        self.states: Dict[str, QuestState] = {
            q.key: QuestState(key=q.key) for q in QUESTS
        }
        self._sync_unlocks()

    def _sync_unlocks(self) -> None:
        """根据前置关系解锁任务。"""
        for q in QUESTS:
            st = self.states[q.key]
            if st.status != "locked":
                continue
            if all(self.states[p].turned_in for p in q.prereq):
                st.status = "active"

    def active(self) -> List[Quest]:
        return [QUEST_BY_KEY[k] for k, s in self.states.items()
                if s.status == "active"]

    def available_npc_quests(self, npc_key: str) -> List[Quest]:
        return [q for q in self.active() if q.giver == npc_key]

    def turn_in(self, quest_key: str, player) -> str:
        """交付任务，返回结果描述。"""
        q = QUEST_BY_KEY.get(quest_key)
        st = self.states.get(quest_key)
        if not q or not st:
            return ""
        if not st.complete:
            return ""
        # 扣除物品
        for k, n in q.target.items():
            player.remove_item(k, n)
        player.gold += q.reward_gold
        for k, n in q.reward_items.items():
            player.add_item(k, n)
        if q.reward_friendship:
            player.friendship[q.giver] = player.friendship.get(q.giver, 0) \
                + q.reward_friendship
        st.status = "done"
        st.turned_in = True
        self._sync_unlocks()
        return (f"任务完成：{q.name_cn}  +{q.reward_gold}G"
                f"　Quest complete: {q.name_en}")

    def progress_text(self, quest_key: str) -> str:
        q = QUEST_BY_KEY.get(quest_key)
        st = self.states.get(quest_key)
        if not q or not st:
            return ""
        parts = []
        for k, need in q.target.items():
            have = st.progress.get(k, 0)
            item = ITEMS.get(k)
            nm = item.name_cn if item else k
            parts.append(f"{nm} {have}/{need}")
        return "　".join(parts)

    def to_dict(self) -> Dict:
        return {
            k: {"progress": s.progress, "status": s.status,
                "turned_in": s.turned_in}
            for k, s in self.states.items()
        }

    def from_dict(self, d: Dict) -> None:
        for k, v in (d or {}).items():
            if k in self.states:
                self.states[k].progress = v.get("progress", {})
                self.states[k].status = v.get("status", "locked")
                self.states[k].turned_in = v.get("turned_in", False)
        self._sync_unlocks()


# --------------------------------------------------------------------------
# 成就
# --------------------------------------------------------------------------
@dataclass
class Achievement:
    key: str
    name_cn: str
    name_en: str
    desc_cn: str
    desc_en: str
    stat: str = ""
    need: int = 0


ACHIEVEMENTS: List[Achievement] = [
    Achievement("a_first_steps", "初来乍到", "First Steps",
                "在这个山谷留下第一个脚印。", "Take your first steps in the valley.",
                "days", 1),
    Achievement("a_harvester", "丰收的开始", "First Harvest",
                "收获 20 次作物。", "Harvest 20 crops.", "harvest", 20),
    Achievement("a_miner", "深地矿工", "Deep Miner",
                "挖掘 50 块矿石。", "Mine 50 ores.", "mined", 50),
    Achievement("a_angler", "垂钓者", "Angler",
                "钓上 10 条鱼。", "Catch 10 fish.", "caught", 10),
    Achievement("a_merchant", "小商人", "Merchant",
                "累计出售 100 件物品。", "Sell 100 items.", "sold", 100),
    Achievement("a_wealthy", "积蓄", "Wealthy",
                "拥有 5000 金币。", "Accumulate 5,000 gold.", "gold", 5000),
    Achievement("a_social", "众口相传", "Well Known",
                "与所有村民成为朋友。", "Befriend every villager.",
                "friends", 4),
    Achievement("a_season", "四季轮转", "Seasons Turn",
                "经历完整的一年。", "Live through a full year.", "days", 28),
]


class Achievements:
    """成就追踪。"""

    def __init__(self) -> None:
        self.unlocked: List[str] = []

    def check(self, player, clock) -> List[Achievement]:
        """检查并返回新解锁的成就。"""
        newly = []
        friends = len([k for k, v in player.friendship.items() if v >= 100])
        values = {
            "days": clock.day + clock.season_idx * 28,
            "harvest": player.stats.get("harvest", 0),
            "mined": player.stats.get("mined", 0),
            "caught": player.stats.get("caught", 0),
            "sold": player.stats.get("sold", 0),
            "gold": player.gold,
            "friends": friends,
        }
        for a in ACHIEVEMENTS:
            if a.key in self.unlocked:
                continue
            if values.get(a.stat, 0) >= a.need:
                self.unlocked.append(a.key)
                newly.append(a)
        return newly

    def to_dict(self) -> List[str]:
        return list(self.unlocked)

    def from_dict(self, d) -> None:
        self.unlocked = list(d or [])


# --------------------------------------------------------------------------
# 节日
# --------------------------------------------------------------------------
@dataclass
class Festival:
    key: str
    name_cn: str
    name_en: str
    season: str
    day: int
    desc_cn: str
    desc_en: str
    gift: str = ""


FESTIVALS: List[Festival] = [
    Festival("f_spring", "播种节", "Sowing Day", "spring", 7,
              "全村人聚在广场，交换种子与祝福。",
              "The village gathers in the square to trade seeds and blessings.",
              "turnip_seed"),
    Festival("f_summer", "萤火节", "Firefly Night", "summer", 14,
              "傍晚的湖畔飘满萤火，人们许下心愿。",
              "Fireflies fill the lake at dusk; the village makes wishes.",
              "sweet_pea"),
    Festival("f_autumn", "丰收祭", "Harvest Festival", "autumn", 21,
              "谷仓挂满灯笼，烤南瓜香气弥漫。",
              "Lanterns line the barn and roasted pumpkin fills the air.",
              "pumpkin"),
    Festival("f_winter", "暖灯节", "Lamp Day", "winter", 25,
              "每户点亮一盏灯，温暖整条街。",
              "Every household lights a lamp, warming the whole street.",
              "coal"),
]


def festival_on(clock) -> Optional[Festival]:
    """判断今天是某个节日。"""
    for f in FESTIVALS:
        if f.season == clock.season and f.day == clock.day:
            return f
    return None


def festival_gift(fest: Festival, player) -> Optional[str]:
    """节日赠礼：给一位随机村民送礼物，获得好感与奖励。"""
    pool = list(NPC_DEFS)
    if not pool:
        return None
    npc = random.choice(pool)
    player.friendship[npc.key] = player.friendship.get(npc.key, 0) + 80
    player.gold += 300
    if fest.gift:
        player.add_item(fest.gift, 1)
    return npc
