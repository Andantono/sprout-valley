"""
Sprout Valley · 实体
====================
玩家、NPC、怪物。全部支持 2.5D 深度排序与平滑像素动画。
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pygame

from .config import NPC_DEFS, TILE
from .world import World


# --------------------------------------------------------------------------
# 动画工具
# --------------------------------------------------------------------------
class AnimTimer:
    """像素动画计时器：按帧率推进帧索引。"""

    def __init__(self, fps: float = 10.0) -> None:
        self.fps = fps
        self.t = 0.0
        self.frame = 0

    def update(self, dt: float, moving: bool, n_frames: int = 4) -> None:
        self.t += dt
        step = 1.0 / self.fps
        if moving:
            while self.t >= step:
                self.t -= step
                self.frame = (self.frame + 1) % max(1, n_frames)
        else:
            # 静止时缓慢回到 0 帧并保留呼吸感
            self.t = min(self.t, step)
            if self.t >= step:
                self.t = 0.0
                self.frame = 0


# --------------------------------------------------------------------------
# 实体基类
# --------------------------------------------------------------------------
class Entity:
    def __init__(self, x: float, y: float) -> None:
        self.x = x              # 像素坐标（脚底中心）
        self.y = y
        self.facing = "down"    # down / up / side
        self.anim = AnimTimer(11)
        self.moving = False
        self.speed = 60.0
        self.hp = 100
        self.max_hp = 100
        self.dead = False

    @property
    def tile_x(self) -> int:
        return int(self.x // TILE)

    @property
    def tile_y(self) -> int:
        return int(self.y // TILE)

    @property
    def depth(self) -> float:
        return self.y

    def rect(self) -> pygame.Rect:
        """碰撞盒（脚部）。"""
        return pygame.Rect(int(self.x) - 5, int(self.y) - 6, 10, 7)

    def try_move(self, dx: float, dy: float, world: World) -> bool:
        """带碰撞的移动，分别尝试 X / Y 轴以便沿墙滑动。"""
        moved = False
        if dx:
            nx = self.x + dx
            if self._can_stand(nx, self.y, world):
                self.x = nx
                moved = True
            else:
                # 小步试探，贴墙更顺滑
                for frac in (0.5, 0.25):
                    tx = self.x + dx * frac
                    if self._can_stand(tx, self.y, world):
                        self.x = tx
                        moved = True
                        break
        if dy:
            ny = self.y + dy
            if self._can_stand(self.x, ny, world):
                self.y = ny
                moved = True
            else:
                for frac in (0.5, 0.25):
                    ty = self.y + dy * frac
                    if self._can_stand(self.x, ty, world):
                        self.y = ty
                        moved = True
                        break
        if moved:
            if abs(dx) > abs(dy):
                self.facing = "side"
            elif dy > 0:
                self.facing = "down"
            elif dy < 0:
                self.facing = "up"
        return moved

    def _can_stand(self, x: float, y: float, world: World) -> bool:
        r = pygame.Rect(int(x) - 5, int(y) - 6, 10, 7)
        # 只检查角色覆盖到的（最多 4 个）格子。
        # 早期版本会遍历整张地图的所有物件，地图一扩大就变成 O(n²)。
        for ty in (r.top // TILE, (r.bottom - 1) // TILE):
            for tx in (r.left // TILE, (r.right - 1) // TILE):
                if not world.walkable(tx, ty):
                    return False
        # 物件碰撞：只看这几格里的物件
        for ty in (r.top // TILE, (r.bottom - 1) // TILE):
            for tx in (r.left // TILE, (r.right - 1) // TILE):
                for o in world.objects_at(tx, ty):
                    if not o.solid:
                        continue
                    if o.kind in ("tree", "rock", "rock_coal", "rock_copper",
                                  "rock_iron", "rock_gold", "rock_quartz",
                                  "rock_amethyst", "rock_topaz",
                                  "rock_emerald", "rock_diamond", "house",
                                  "shop", "fence", "boulder", "sapling"):
                        ob = pygame.Rect(o.x * TILE + 2, o.y * TILE + 2,
                                         TILE - 4, TILE - 4)
                        if r.colliderect(ob):
                            return False
        return True


# --------------------------------------------------------------------------
# 玩家
# --------------------------------------------------------------------------
@dataclass
class ToolState:
    equipped: str = "hoe"
    swing_t: float = 0.0
    swing_dir: str = "down"


class Player(Entity):
    def __init__(self, x: float, y: float) -> None:
        super().__init__(x, y)
        self.name = "你"
        self.name_en = "You"
        self.gold = 500
        self.energy = 100
        self.max_energy = 100
        self.energy_today = 100
        self.hp = 100
        self.max_hp = 100
        self.inventory: Dict[str, int] = {}
        self.hotbar: List[Optional[str]] = [None] * 10
        self.selected = 0
        self.tool = ToolState()
        self.fishing = False
        self.fish_progress = 0.0
        self.level = 1
        self.exp = 0
        self.exp_next = 100
        self.money_earned_today = 0
        self.money_earned_total = 0
        self.basket: Dict[str, int] = {}       # 出货箱暂存
        self.chests: Dict[str, Dict[str, int]] = {}
        self.friendship: Dict[str, int] = {}
        self.gifts_today: Dict[str, int] = {}
        self.talents: Dict[str, int] = {}
        self.stats = {
            "harvest": 0, "mined": 0, "caught": 0, "cooked": 0,
            "sold": 0, "days": 0,
        }
        # 当前季节，由 Game 每帧同步，用于播种季节校验
        self.clock_season = "spring"
        # 移动速度（像素/秒），由 Game 每帧按加速度平滑逼近目标值
        self.vx = 0.0
        self.vy = 0.0
        # --- 装备 ---
        self.equipment: Dict[str, str] = {}      # 槽位 -> 装备 key
        self.gear_stats: Dict[str, int] = {}      # 装备属性加总
        self.base_max_energy = 100
        self.base_max_hp = 100
        self.base_speed = 60.0
        self.palette = {
            "hair": (72, 52, 44), "skin": (240, 206, 178),
            "top": (108, 138, 156), "bottom": (74, 68, 82),
        }

    # ---- 装备 ----
    def equip(self, gear_key: str) -> str:
        """穿上装备。返回被替换下来的装备 key（没有则空串）。

        装备从背包里取出；同槽位的旧装备会退回背包。
        """
        from .equipment import GEAR
        g = GEAR.get(gear_key)
        if not g:
            return ""
        if self.inventory.get(gear_key, 0) <= 0:
            return ""
        self.remove_item(gear_key, 1)
        old = self.equipment.get(g.slot, "")
        if old:
            self.add_item(old, 1)
        self.equipment[g.slot] = gear_key
        self.recalc_stats()
        return old

    def unequip(self, slot: str) -> str:
        """脱下某个槽位的装备，返回装备 key（没有则空串）。"""
        key = self.equipment.pop(slot, "")
        if key:
            self.add_item(key, 1)
            self.recalc_stats()
        return key

    def recalc_stats(self) -> None:
        """按当前装备重算属性。"""
        from .equipment import total_stats
        self.gear_stats = total_stats(self.equipment.values())
        st = self.gear_stats
        # 体力 / 生命上限变化时，当前值同步跟上
        prev_max_e = self.max_energy
        prev_max_h = self.max_hp
        self.max_energy = self.base_max_energy + st.get("energy", 0)
        self.max_hp = self.base_max_hp + st.get("hp", 0)
        if self.max_energy != prev_max_e:
            self.energy = min(self.max_energy, self.energy)
        if self.max_hp != prev_max_h:
            self.hp = min(self.max_hp, self.hp)
        self.speed = self.base_speed * (1.0 + st.get("move", 0) / 100.0)

    def tool_power(self) -> int:
        """工具效率加成（砍树 / 挖矿一次多削一点）。"""
        return self.gear_stats.get("power", 0)

    def attack_bonus(self) -> int:
        return self.gear_stats.get("atk", 0)

    def fishing_bonus(self) -> int:
        """钓鱼速度加成（百分比）。"""
        return self.gear_stats.get("fish", 0)

    def equipped_list(self):
        """当前穿戴的装备列表（按槽位顺序）。"""
        return [(slot, self.equipment[slot])
                for slot in ("hat", "shirt", "pants", "boots", "trinket")
                if slot in self.equipment]
        self.palette = {
            "hair": (72, 52, 44), "skin": (240, 206, 178),
            "top": (108, 138, 156), "bottom": (74, 68, 82),
        }

    # ---- 背包 ----
    def add_item(self, key: str, n: int = 1) -> None:
        self.inventory[key] = self.inventory.get(key, 0) + n

    def remove_item(self, key: str, n: int = 1) -> bool:
        have = self.inventory.get(key, 0)
        if have < n:
            return False
        if have == n:
            del self.inventory[key]
        else:
            self.inventory[key] = have - n
        return True

    def has(self, key: str, n: int = 1) -> bool:
        return self.inventory.get(key, 0) >= n

    def count(self, key: str) -> int:
        return self.inventory.get(key, 0)

    def total_items(self) -> int:
        return sum(self.inventory.values())

    def equip_hotbar(self, slot: int) -> None:
        self.selected = slot % len(self.hotbar)
        eq = self.hotbar[self.selected]
        if eq:
            self.tool.equipped = eq

    def use_tool(self) -> str:
        """返回当前应使用的工具（优先手持槽位）。"""
        eq = self.hotbar[self.selected]
        if eq:
            return eq
        return self.tool.equipped

    def gain_exp(self, amount: int) -> bool:
        """返回是否升级。"""
        self.exp += amount
        leveled = False
        while self.exp >= self.exp_next:
            self.exp -= self.exp_next
            self.level += 1
            self.exp_next = int(self.exp_next * 1.45)
            self.max_energy += 10
            self.energy = self.max_energy
            self.max_hp += 10
            self.hp = self.max_hp
            leveled = True
        return leveled

    def spend_energy(self, n: int) -> bool:
        if self.energy < n:
            return False
        self.energy = max(0, self.energy - n)
        return True

    def restore(self) -> None:
        self.energy = self.max_energy
        self.hp = self.max_hp


# --------------------------------------------------------------------------
# NPC
# --------------------------------------------------------------------------
class NPC(Entity):
    def __init__(self, defn, x: float, y: float) -> None:
        super().__init__(x, y)
        self.defn = defn
        self.key = defn.key
        self.name = defn.name_cn
        self.name_cn = defn.name_cn      # 别名，与 NPCDef 字段名一致
        self.name_en = defn.name_en
        self.palette = defn.palette
        self.target: Optional[Tuple[float, float]] = None
        self.wait_t = 0.0
        self.line_t = 0.0
        self.talked_today = False
        self.schedule = "home"
        self.speed = 34.0
        self.gift_today = 0

    def wander(self, world: World, dt: float, rng: random.Random) -> None:
        self.wait_t -= dt
        if self.target is None:
            if self.wait_t <= 0:
                ox, oy = int(self.x // TILE), int(self.y // TILE)
                for _ in range(12):
                    nx = ox + rng.randint(-3, 3)
                    ny = oy + rng.randint(-3, 3)
                    if world.walkable(nx, ny):
                        self.target = (nx * TILE + TILE / 2, ny * TILE + TILE / 2)
                        break
                self.wait_t = rng.uniform(1.0, 3.0)
            self.moving = False
            return

        dx = self.target[0] - self.x
        dy = self.target[1] - self.y
        d = math.hypot(dx, dy)
        if d < 2:
            self.target = None
            self.wait_t = rng.uniform(1.0, 4.0)
            self.moving = False
            return
        vx, vy = dx / d * self.speed * dt, dy / d * self.speed * dt
        self.moving = self.try_move(vx, vy, world)


# --------------------------------------------------------------------------
# 怪物
# --------------------------------------------------------------------------
class Slime(Entity):
    """矿洞中的史莱姆，会追击玩家。"""

    def __init__(self, x: float, y: float, tier: int = 1) -> None:
        super().__init__(x, y)
        self.tier = tier
        self.speed = 26.0 + tier * 6
        self.hp = 20 + tier * 15
        self.max_hp = self.hp
        self.damage = 5 + tier * 3
        self.drops: List[str] = []
        self.anim_t = 0.0
        self.hop_t = 0.0

    def update(self, target: Entity, world: World, dt: float) -> None:
        self.anim_t += dt
        dx = target.x - self.x
        dy = target.y - self.y
        d = math.hypot(dx, dy)
        if d < 220 and d > 1:
            vx, vy = dx / d * self.speed * dt, dy / d * self.speed * dt
            self.moving = self.try_move(vx, vy, world)
            self.hop_t += dt * 6
        else:
            self.moving = False
            self.hop_t = 0.0


# --------------------------------------------------------------------------
# 实体绘制
# --------------------------------------------------------------------------
def draw_entity(surf: pygame.Surface, ent: Entity, cam_x: int, cam_y: int,
                frames: Dict[str, List[pygame.Surface]],
                shadow: bool = True) -> None:
    """绘制一个实体（带落地阴影 + 高帧率像素动画）。"""
    if ent.dead:
        return
    fset = frames.get(ent.facing)
    if not fset:
        return
    idx = ent.anim.frame % len(fset)
    img = fset[idx]

    sx = int(ent.x - cam_x)
    sy = int(ent.y - cam_y)

    # 影子
    if shadow:
        sh = pygame.Surface((12, 5), pygame.SRCALPHA)
        pygame.draw.ellipse(sh, (20, 18, 24, 70), pygame.Rect(0, 0, 12, 5))
        surf.blit(sh, (sx - 6, sy - 3))

    # 弹跳（史莱姆）
    if isinstance(ent, Slime):
        sy -= int(math.sin(ent.hop_t) * 3)

    surf.blit(img, (sx - img.get_width() // 2, sy - img.get_height() + 4))


def make_slime_frame(color: Tuple[int, int, int], squash: float) -> pygame.Surface:
    """史莱姆精灵：随呼吸压扁。"""
    from .art import outline, px, new_surface
    s = new_surface(16, 14)
    w = 6 * squash
    h = 5 / squash
    pygame.draw.ellipse(s, color, pygame.Rect(8 - w, 12 - h * 2, w * 2, h * 2))
    pygame.draw.ellipse(s, (255, 255, 255, 70),
                        pygame.Rect(8 - w * 0.55, 12 - h * 1.55, w * 0.7, h * 0.6))
    px(s, 6, 9, (30, 28, 34))
    px(s, 10, 9, (30, 28, 34))
    outline(s)
    return s


def make_slime_frames(color: Tuple[int, int, int]) -> List[pygame.Surface]:
    return [make_slime_frame(color, s) for s in (1.0, 1.14, 0.88, 1.05)]
