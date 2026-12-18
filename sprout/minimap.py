"""
Sprout Valley · 小地图
=====================
右上角显示当前地图的缩略图：
  * 玩家位置与朝向
  * NPC 位置
  * 已探索区域（进入过的地块才显示细节）
  * 可点击小地图切换场景
"""

from __future__ import annotations

from typing import Dict, List, Optional, Set, Tuple

import pygame

from .config import TILE
from .world import Tile, World


class Minimap:
    """小地图管理器。"""

    def __init__(self) -> None:
        self.explored: Dict[str, Set[Tuple[int, int]]] = {}   # 地图 -> 已探索格
        self.zoom = 1
        self.show = True
        self._last_x = 0
        self._last_y = 0
        # 地形缓存：(地图, 格尺寸, 已探索数) -> Surface
        self._terrain_cache: Dict[Tuple[str, int], pygame.Surface] = {}
        # 每个缓存版本里「已点亮」的格子集合（用于增量更新）
        self._terrain_seen: Dict[Tuple[str, int], Set[Tuple[int, int]]] = {}

    def mark_explored(self, key: str, x: int, y: int) -> None:
        self.explored.setdefault(key, set()).add((x, y))

    def explored_ratio(self, key: str, world: World) -> float:
        s = self.explored.get(key)
        if not s:
            return 0.0
        total = world.w * world.h
        return min(1.0, len(s) / max(1, total))

    # ------------------------------------------------------------------
    def render(self, surf: pygame.Surface, world: World, world_key: str,
               player, npcs: List, cam_x: int, cam_y: int,
               map_defs: Dict[str, object]) -> None:
        """绘制小地图面板。"""
        if not self.show:
            return
        # 缩略图尺寸：每格 2px
        cell = 2
        mw = world.w * cell
        mh = world.h * cell
        pad = 8
        w = mw + pad * 2
        h = mh + pad * 2 + 18

        x = surf.get_width() - w - 14
        y = 58          # 避开右上角的金币面板
        self._last_x = x
        self._last_y = y

        # 面板底
        panel = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(panel, (245, 241, 233, 216),
                         pygame.Rect(0, 0, w, h), border_radius=3)
        pygame.draw.rect(panel, (40, 36, 46, 150),
                         pygame.Rect(0, 0, w, h), 1, border_radius=3)
        pygame.draw.line(panel, (200, 170, 96, 200),
                         (6, 1), (w - 6, 1), 1)
        surf.blit(panel, (x, y))

        # 标题
        from .ui import draw_mixed
        md = map_defs.get(world_key)
        title = getattr(md, "name_cn", world_key)
        draw_mixed(surf, title, (x + pad, y + 5), 11, (60, 56, 66))
        ratio = self.explored_ratio(world_key, world)
        draw_mixed(surf, f"{int(ratio * 100)}%", (x + w - pad, y + 6), 10,
                   (150, 120, 70), align="right")

        # 地块 + 建筑（静态，缓存后每帧只 blit 一次）
        ox = x + pad
        oy = y + 20
        seen = self.explored.get(world_key, set())
        cached = self._get_terrain_cache(world, world_key, seen, cell)
        surf.blit(cached, (ox, oy))

        # NPC
        for n in npcs:
            if world.md.kind == "interior":
                continue
            pygame.draw.rect(surf, (120, 178, 208),
                             (ox + n.tile_x * cell, oy + n.tile_y * cell,
                              cell, cell))

        # 玩家
        px_ = ox + player.tile_x * cell
        py_ = oy + player.tile_y * cell
        pygame.draw.rect(surf, (250, 250, 244), (px_ - 1, py_ - 1,
                                                  cell + 2, cell + 2))
        pygame.draw.rect(surf, (40, 36, 46), (px_, py_, cell, cell))

        # 视口框
        vx = ox + (cam_x // TILE) * cell
        vy = oy + (cam_y // TILE) * cell
        vw = (surf.get_width() // TILE) * cell
        vh = (surf.get_height() // TILE) * cell
        pygame.draw.rect(surf, (250, 246, 236, 130),
                         (vx, vy, vw, vh), 1)

    # ------------------------------------------------------------------
    def _get_terrain_cache(self, world: World, world_key: str,
                           seen: Set[Tuple[int, int]], cell: int) -> pygame.Surface:
        """取小地图的地形缓存（增量更新）。

        地形本身是静态的，只有「已探索范围」会随玩家移动增长。
        早期版本把已探索格数放进缓存键，玩家每走到一个新格子
        就会把整张图重建一遍 —— 地图放大后每帧要重画上万格。
        现在改成：地形图只建一次，之后只补画新探索的那几格。
        """
        key = (world_key, cell)
        surf = self._terrain_cache.get(key)
        if surf is None:
            surf = self._build_terrain(world, cell)
            self._terrain_cache[key] = surf
            self._terrain_seen[key] = set()
        # 增量：把新探索的格子改成亮色
        drawn = self._terrain_seen.setdefault(key, set())
        new_cells = seen - drawn
        if new_cells:
            for (tx, ty) in new_cells:
                if not (0 <= tx < world.w and 0 <= ty < world.h):
                    continue
                c = self._terrain_color(world, tx, ty)
                surf.fill(c, (tx * cell, ty * cell, cell, cell))
            drawn |= new_cells
        return surf

    def _terrain_color(self, world: World, tx: int, ty: int):
        """某一格在「已探索」状态下的颜色。"""
        t = world.tile(tx, ty)
        if t == int(Tile.WATER):
            return (108, 142, 168)
        if t in (int(Tile.CAVE), int(Tile.CAVE_WALL)):
            return (86, 82, 100)
        if t == int(Tile.FLOOR):
            return (196, 176, 150)
        if t == int(Tile.PATH):
            return (196, 176, 148)
        if t in (int(Tile.FARMLAND), int(Tile.FARMLAND_WET)):
            return (150, 110, 78)
        if t == int(Tile.STONE):
            return (168, 164, 158)
        if t == int(Tile.WALL):
            return (120, 96, 78)
        return (176, 196, 168)

    def _build_terrain(self, world: World, cell: int) -> pygame.Surface:
        """首次构建整张地形图（全部按未探索的暗色绘制）。"""
        mw = world.w * cell
        mh = world.h * cell
        surf = pygame.Surface((mw, mh))
        for ty in range(world.h):
            for tx in range(world.w):
                c = self._terrain_color(world, tx, ty)
                c = tuple(int(v * 0.42) for v in c)     # 未探索压暗
                surf.fill(c, (tx * cell, ty * cell, cell, cell))

        # 建筑 / 重要标记
        for o in world.objects:
            if o.kind in ("house", "shop"):
                surf.fill((196, 106, 88), (o.x * cell, o.y * cell,
                                          cell + 1, cell + 1))
            elif o.kind == "bin":
                surf.fill((226, 186, 96), (o.x * cell, o.y * cell,
                                           cell, cell))
        return surf

    # ------------------------------------------------------------------
    def hit_test(self, world: World, mouse: Tuple[int, int]) -> Optional[Tuple[int, int]]:
        """点击小地图，返回对应的地图格坐标（不在小地图上则返回 None）。"""
        cell = 2
        pad = 8
        mw = world.w * cell
        mh = world.h * cell
        w = mw + pad * 2
        x = self._last_x
        y = self._last_y
        mx, my = mouse
        # 地图区域从标题行下方开始（标题占 20px）
        map_top = y + 20
        if not (x <= mx < x + w and map_top <= my < map_top + mh):
            return None
        tx = (mx - x - pad) // cell
        ty = (my - map_top) // cell
        if 0 <= tx < world.w and 0 <= ty < world.h:
            return int(tx), int(ty)
        return None

    # ------------------------------------------------------------------
    def draw_world_switcher(self, surf: pygame.Surface, map_defs: Dict[str, object],
                            current: str, mouse: Tuple[int, int]) -> None:
        """底部地图切换栏。"""
        from .ui import draw_mixed
        keys = [k for k in map_defs if k in ("farm", "town", "wild", "mine")]
        if not keys:
            return
        slot = 62
        gap = 6
        total = len(keys) * slot + (len(keys) - 1) * gap
        x0 = surf.get_width() // 2 - total // 2
        y = 6
        for i, k in enumerate(keys):
            md = map_defs.get(k)
            name = getattr(md, "name_cn", k)
            en = getattr(md, "name_en", k)
            r = pygame.Rect(x0 + i * (slot + gap), y, slot, 34)
            sel = (k == current)
            box = pygame.Surface((r.w, r.h), pygame.SRCALPHA)
            pygame.draw.rect(box, (245, 241, 233, 224 if sel else 190),
                             pygame.Rect(0, 0, r.w, r.h), border_radius=3)
            pygame.draw.rect(box, (40, 36, 46, 200 if sel else 110),
                             pygame.Rect(0, 0, r.w, r.h), 1, border_radius=3)
            surf.blit(box, r.topleft)
            if sel:
                pygame.draw.rect(surf, (200, 170, 96),
                                 (r.x + 4, r.y + r.h - 3, r.w - 8, 2))
            draw_mixed(surf, name, (r.centerx, r.y + 4), 11,
                       (40, 36, 46) if sel else (90, 86, 96), align="center")
            draw_mixed(surf, en[:10], (r.centerx, r.y + 19), 9,
                       (150, 120, 70) if sel else (160, 156, 166),
                       align="center")
