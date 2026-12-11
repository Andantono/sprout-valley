"""
Sprout Valley · 图鉴
====================
记录玩家见过的物品、作物、矿物、鱼类与 NPC，按类别展示收集进度。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple

from .config import CROPS, ITEMS, NPC_DEFS


@dataclass
class Collection:
    """收集进度。"""
    seen_items: Set[str] = field(default_factory=set)
    seen_npcs: Set[str] = field(default_factory=set)
    harvested: Set[str] = field(default_factory=set)
    caught: Set[str] = field(default_factory=set)
    mined: Set[str] = field(default_factory=set)

    def note_item(self, key: str) -> bool:
        """记录见到的物品，返回是否首次。"""
        if key in self.seen_items:
            return False
        self.seen_items.add(key)
        return True

    def note_harvest(self, key: str) -> None:
        self.harvested.add(key)
        self.seen_items.add(key)

    def note_caught(self, key: str) -> None:
        self.caught.add(key)
        self.seen_items.add(key)

    def note_mined(self, key: str) -> None:
        self.mined.add(key)
        self.seen_items.add(key)

    def note_npc(self, key: str) -> None:
        self.seen_npcs.add(key)

    # ---- 进度统计 ----
    @staticmethod
    def _keys(category: str) -> List[str]:
        if category == "crop":
            return list(CROPS.keys())
        if category == "seed":
            return [k for k in ITEMS if k.endswith("_seed")]
        if category == "mineral":
            return [k for k, v in ITEMS.items() if v.category == "mineral"]
        if category == "fish":
            return [k for k, v in ITEMS.items() if "fish" in v.tags]
        if category == "forage":
            return [k for k, v in ITEMS.items() if v.category == "forage"]
        if category == "food":
            return [k for k, v in ITEMS.items() if v.category == "food"]
        if category == "tool":
            return [k for k, v in ITEMS.items() if v.category == "tool"]
        return []

    def progress(self, category: str) -> Tuple[int, int]:
        keys = self._keys(category)
        if not keys:
            return 0, 0
        got = sum(1 for k in keys if k in self.seen_items)
        return got, len(keys)

    def category_list(self, category: str) -> List[Tuple[str, bool]]:
        """返回 [(item_key, 是否已获得)]。"""
        return [(k, k in self.seen_items) for k in self._keys(category)]

    def npc_list(self) -> List[Tuple[str, bool]]:
        return [(d.key, d.key in self.seen_npcs) for d in NPC_DEFS]

    # ---- 存档 ----
    def to_dict(self) -> Dict:
        return {
            "seen_items": sorted(self.seen_items),
            "seen_npcs": sorted(self.seen_npcs),
            "harvested": sorted(self.harvested),
            "caught": sorted(self.caught),
            "mined": sorted(self.mined),
        }

    def from_dict(self, d: Dict) -> None:
        if not d:
            return
        self.seen_items = set(d.get("seen_items", []))
        self.seen_npcs = set(d.get("seen_npcs", []))
        self.harvested = set(d.get("harvested", []))
        self.caught = set(d.get("caught", []))
        self.mined = set(d.get("mined", []))
