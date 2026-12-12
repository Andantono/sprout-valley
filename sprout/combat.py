"""
Sprout Valley · 战斗
==================
矿洞里的遭遇战设计：

  * 史莱姆有主动攻击（蓄力 → 突进 → 硬直）的三段行为
  * 受击有击退与闪白，伤害数字飘出
  * 不同 tier 有不同招式与掉落
  * 玩家受击有短暂无敌与击退
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# 史莱姆的招式表
#  state: idle -> windup -> charge -> recover
SLIME_AI = {
    1: {
        "aggro": 170,          # 索敌距离
        "windup": 0.45,       # 蓄力时间
        "charge": 0.34,       # 突进时间
        "recover": 0.75,      # 硬直时间
        "charge_speed": 165,  # 突进速度
        "damage": 6,
        "cooldown": 1.5,      # 招式间隔
        "xp": 10,
        "drops": ["coal", "copper_ore", "sap"],
    },
    2: {
        "aggro": 210,
        "windup": 0.36,
        "charge": 0.42,
        "recover": 0.6,
        "charge_speed": 205,
        "damage": 11,
        "cooldown": 1.2,
        "xp": 22,
        "drops": ["iron_ore", "coal", "quartz", "glass"],
    },
    3: {
        "aggro": 250,
        "windup": 0.28,
        "charge": 0.5,
        "recover": 0.48,
        "charge_speed": 250,
        "damage": 18,
        "cooldown": 0.95,
        "xp": 40,
        "drops": ["gold_ore", "amethyst", "emerald", "topaz"],
    },
}


@dataclass
class DamageNumber:
    """飘出的伤害数字。"""
    x: float
    y: float
    text: str
    color: Tuple[int, int, int]
    life: float = 1.0
    max_life: float = 1.0
    crit: bool = False


class CombatSystem:
    """管理战斗状态：史莱姆 AI、伤害结算、掉落。"""

    def __init__(self) -> None:
        self.damage_numbers: List[DamageNumber] = []
        self.hit_flash: Dict[int, float] = {}    # 实体 id -> 剩余闪白时间
        self.player_iframes = 0.0
        self.shake = 0.0

    # ------------------------------------------------------------------
    def update_slime(self, slime, target, world, dt: float) -> Optional[str]:
        """更新史莱姆 AI，返回 'attack' 表示命中玩家。"""
        ai = SLIME_AI.get(slime.tier, SLIME_AI[1])
        state = getattr(slime, "ai_state", "idle")
        t = getattr(slime, "ai_t", 0.0)
        cd = getattr(slime, "ai_cd", 0.0)

        dx = target.x - slime.x
        dy = target.y - slime.y
        d = math.hypot(dx, dy)

        slime.anim_t += dt

        if state == "idle":
            if cd > 0:
                cd -= dt
                slime.ai_cd = cd
            if d < ai["aggro"] and cd <= 0:
                slime.ai_state = "windup"
                slime.ai_t = 0.0
                state = "windup"
            else:
                # 缓慢靠近
                if d > 1:
                    vx, vy = dx / d * slime.speed * dt, dy / d * slime.speed * dt
                    slime.moving = slime.try_move(vx, vy, world)
                else:
                    slime.moving = False
                return None

        if state == "windup":
            slime.moving = False
            slime.ai_t += dt
            slime.hop_t += dt * 3
            # 面向目标蓄力
            if abs(dx) > abs(dy):
                slime.facing = "side"
                slime.face_right = dx > 0
            else:
                slime.facing = "down" if dy > 0 else "up"
            if slime.ai_t >= ai["windup"]:
                slime.ai_state = "charge"
                slime.ai_t = 0.0
                # 锁定突进方向
                if d > 1:
                    slime.charge_dx = dx / d
                    slime.charge_dy = dy / d
                else:
                    slime.charge_dx, slime.charge_dy = 0, 0
                state = "charge"
            return None

        if state == "charge":
            slime.ai_t += dt
            speed = ai["charge_speed"]
            vx = slime.charge_dx * speed * dt
            vy = slime.charge_dy * speed * dt
            slime.moving = slime.try_move(vx, vy, world)
            # 突进中命中判定（史莱姆半径 ~6px + 玩家半径 ~8px，留一点余量）
            if math.hypot(target.x - slime.x, target.y - slime.y) < 22:
                return "attack"
            if slime.ai_t >= ai["charge"]:
                slime.ai_state = "recover"
                slime.ai_t = 0.0
                state = "recover"
            return None

        if state == "recover":
            slime.moving = False
            slime.ai_t += dt
            if slime.ai_t >= ai["recover"]:
                slime.ai_state = "idle"
                slime.ai_t = 0.0
                slime.ai_cd = ai["cooldown"]
        return None

    # ------------------------------------------------------------------
    def damage_slime(self, slime, amount: int, player) -> Optional[str]:
        """对史莱姆造成伤害，返回掉落的物品 key。"""
        slime.hp -= amount
        self.hit_flash[id(slime)] = 0.18
        # 击退
        ai = SLIME_AI.get(slime.tier, SLIME_AI[1])
        if not slime.dead:
            self.add_number(slime.x, slime.y - 10, str(amount),
                            (226, 120, 110))
        if slime.hp <= 0:
            slime.dead = True
            drops = ai["drops"]
            got = random.choice(drops)
            player.add_item(got, 1)
            player.gain_exp(ai["xp"])
            self.add_number(slime.x, slime.y - 22, f"+{got}", (240, 200, 110))
            return got
        return None

    def damage_player(self, player, amount: int, src_x: float,
                      src_y: float, world=None) -> bool:
        """对玩家造成伤害，有无敌帧则忽略。返回是否命中。"""
        if self.player_iframes > 0:
            return False
        player.hp = max(0, player.hp - amount)
        self.player_iframes = 0.85
        self.shake = 0.32
        self.add_number(player.x, player.y - 18, f"-{amount}",
                        (214, 100, 96), crit=True)
        # 击退
        dx = player.x - src_x
        dy = player.y - src_y
        d = math.hypot(dx, dy) or 1
        player.try_move(dx / d * 22, dy / d * 22, world)
        return True

    # ------------------------------------------------------------------
    def add_number(self, x: float, y: float, text: str,
                   color: Tuple[int, int, int], crit: bool = False) -> None:
        self.damage_numbers.append(DamageNumber(x, y, text, color,
                                                1.0, 1.0, crit))

    def update(self, dt: float) -> None:
        for n in self.damage_numbers:
            n.life -= dt
            n.y -= 30 * dt
        self.damage_numbers = [n for n in self.damage_numbers if n.life > 0]

        for k in list(self.hit_flash):
            self.hit_flash[k] -= dt
            if self.hit_flash[k] <= 0:
                del self.hit_flash[k]

        if self.player_iframes > 0:
            self.player_iframes -= dt
        if self.shake > 0:
            self.shake -= dt

    def flash_of(self, ent) -> float:
        return self.hit_flash.get(id(ent), 0.0)

    def is_invulnerable(self) -> bool:
        return self.player_iframes > 0
