"""
Sprout Valley · 世界生成与地图
==============================
采用 2.5D 表现：地面为正交瓦片，物件（树、建筑等）为立柱精灵，
按 Y 轴深度排序绘制，从而产生纵深感。
"""

from __future__ import annotations

import enum
import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pygame

from .config import CROPS, SEASONS, TILE


class Tile(enum.IntEnum):
    GRASS = 0
    DIRT = 1
    PATH = 2
    WATER = 3
    STONE = 4
    SAND = 5
    FLOOR = 6
    WALL = 7
    FARMLAND = 8
    FARMLAND_WET = 9
    CAVE = 10         # 矿洞地面（深色岩层）
    CAVE_WALL = 11    # 矿洞岩壁


WALKABLE = {
    Tile.GRASS, Tile.DIRT, Tile.PATH, Tile.SAND, Tile.FLOOR,
    Tile.FARMLAND, Tile.FARMLAND_WET, Tile.STONE, Tile.CAVE,
}
NON_WALKABLE = {Tile.WATER, Tile.WALL, Tile.CAVE_WALL}

# --- 水面瓦片缓存（永久，按世界坐标唯一） ---
_WATER_CACHE: Dict[Tuple[int, int], pygame.Surface] = {}


def water_tile(tx: int, ty: int) -> pygame.Surface:
    """按世界坐标取水面瓦片。

    每块水格的纹理由世界坐标唯一决定，生成一次后永久复用，
    因此运行时没有任何逐帧开销；同时整片水域连成一体，
    不会出现重复花纹或瓦片接缝。
    """
    key = (tx, ty)
    img = _WATER_CACHE.get(key)
    if img is None:
        from .art import water_surface_at
        img = water_surface_at(tx, ty)
        _WATER_CACHE[key] = img
    return img


@dataclass
class Object:
    """场景物件（树、石头、建筑、箱子…）。"""
    kind: str
    x: int
    y: int
    variant: int = 0
    solid: bool = True
    hp: int = 0
    data: Dict = field(default_factory=dict)
    growth: int = 0            # 作物/树成长阶段
    watered: bool = False
    harvest_ready: bool = False
    respawn_days: int = 0

    @property
    def depth(self) -> float:
        """深度排序键（Y 越大越靠前）。"""
        return self.y + 0.5


@dataclass
class FarmPlot:
    """农田格（带作物状态）。"""
    x: int
    y: int
    tilled: bool = False
    watered: bool = False
    crop: str = ""             # 作物 key
    stage: int = 0
    day_stage: int = 0         # 距离下次成长的天数
    regrow: int = 0


@dataclass
class MapDef:
    key: str
    name_cn: str
    name_en: str
    w: int
    h: int
    kind: str                  # farm / town / mine / wild
    music: str = "bgm_spring_day"


class World:
    """单张地图。"""

    def __init__(self, md: MapDef) -> None:
        self.md = md
        self.w = md.w
        self.h = md.h
        self.tiles: List[List[int]] = [
            [int(Tile.GRASS)] * md.w for _ in range(md.h)
        ]
        self.objects: List[Object] = []
        self.plots: Dict[Tuple[int, int], FarmPlot] = {}
        # 地面预渲染缓存（按季节）+ 农田 overlay
        self._ground_cache: Dict[str, pygame.Surface] = {}
        self._farmland_cache = None
        self._farmland_origin = (0, 0)
        self.spawn: Tuple[int, int] = (md.w // 2, md.h // 2)
        self.warp: Dict[Tuple[int, int], str] = {}     # 传送点 -> 目标地图
        self.interiors: Dict[str, "World"] = {}        # 室内地图
        self.building_doors: Dict[Tuple[int, int], str] = {}
        # 从室内走出时返回的地点
        self.return_to: str = ""
        self.return_pos: Tuple[int, int] = (0, 0)

    # ---- 基础访问 ----
    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.w and 0 <= y < self.h

    def tile(self, x: int, y: int) -> int:
        if not self.in_bounds(x, y):
            return int(Tile.WATER)
        return self.tiles[y][x]

    def set_tile(self, x: int, y: int, t: int) -> None:
        if self.in_bounds(x, y):
            old = self.tiles[y][x]
            self.tiles[y][x] = t
            # 农田状态变化时让 overlay 缓存失效
            if old != t and (old in (int(Tile.FARMLAND), int(Tile.FARMLAND_WET))
                             or t in (int(Tile.FARMLAND), int(Tile.FARMLAND_WET))):
                self._farmland_cache = None
                # 地面大图里农田位是按草地画的，也要重建
                for key in list(self._ground_cache):
                    self._ground_cache.pop(key, None)

    def walkable(self, x: int, y: int) -> bool:
        t = self.tile(x, y)
        if int(t) not in WALKABLE:
            return False
        # 物件阻挡
        for o in self.objects:
            if o.x == x and o.y == y and o.solid:
                return False
        return True

    def object_at(self, x: int, y: int) -> Optional[Object]:
        for o in self.objects:
            if o.x == x and o.y == y:
                return o
        return None

    def plot_at(self, x: int, y: int) -> Optional[FarmPlot]:
        return self.plots.get((x, y))

    def add(self, obj: Object) -> Object:
        self.objects.append(obj)
        return obj

    def remove(self, obj: Object) -> None:
        if obj in self.objects:
            self.objects.remove(obj)

    # ---- 绘制 ----
    def _tile_img(self, t: int, tx: int, ty: int, tiles: Dict[str, List],
                  season: str) -> pygame.Surface:
        """取某个格子的瓦片图。"""
        if t == int(Tile.GRASS):
            variants = tiles.get(f"grass_{season}") or tiles["grass_spring"]
            return variants[(tx * 7 + ty * 13) % len(variants)]
        if t == int(Tile.WATER):
            return water_tile(tx, ty)
        if t == int(Tile.DIRT):
            return tiles["dirt"][0]
        if t == int(Tile.PATH):
            return tiles["path"][0]
        if t == int(Tile.STONE):
            return tiles["stone"][0]
        if t == int(Tile.SAND):
            return tiles["sand"][0]
        if t == int(Tile.FLOOR):
            return tiles["floor"][0]
        if t == int(Tile.WALL):
            return tiles["wall"][0]
        if t == int(Tile.CAVE):
            return tiles["cave"][0]
        if t == int(Tile.CAVE_WALL):
            return tiles["cave_wall"][0]
        return tiles["dirt"][0]

    def _build_ground(self, season: str, tiles: Dict[str, List]) -> pygame.Surface:
        """把整张地图的静态地面预渲染成一张大图。

        农田格（会随耕作变化）不画进这张图，由 _build_farmland 单独渲染，
        这样地面只需一次 blit 就能铺满屏幕。
        """
        big = pygame.Surface((self.w * TILE, self.h * TILE))
        for ty in range(self.h):
            row = self.tiles[ty]
            for tx in range(self.w):
                t = row[tx]
                if t in (int(Tile.FARMLAND), int(Tile.FARMLAND_WET)):
                    # 农田位用草地打底，耕地时再覆盖
                    t = int(Tile.GRASS)
                big.blit(self._tile_img(t, tx, ty, tiles, season),
                         (tx * TILE, ty * TILE))
        return big

    def _build_farmland(self, tiles: Dict[str, List]) -> pygame.Surface:
        """把农田格预渲染成一张透明 overlay（随耕作状态重建）。"""
        if not self.plots:
            return None
        # 只覆盖有田地的区域
        xs = [k[0] for k in self.plots]
        ys = [k[1] for k in self.plots]
        minx, maxx = min(xs) - 1, max(xs) + 1
        miny, maxy = min(ys) - 1, max(ys) + 1
        w = (maxx - minx + 1) * TILE
        h = (maxy - miny + 1) * TILE
        ov = pygame.Surface((w, h), pygame.SRCALPHA)
        for (px_, py_), plot in self.plots.items():
            if px_ < minx or px_ > maxx or py_ < miny or py_ > maxy:
                continue
            if not plot.tilled:
                continue
            key = "farmland_wet" if plot.watered else "farmland_dry"
            ov.blit(tiles[key][0], ((px_ - minx) * TILE, (py_ - miny) * TILE))
        self._farmland_origin = (minx, miny)
        return ov

    def invalidate_farmland(self) -> None:
        """农田状态变化后调用，下次绘制时重建 overlay。"""
        self._farmland_cache = None

    def draw_ground(self, surf: pygame.Surface, cam_x: int, cam_y: int,
                    tiles: Dict[str, List], view_w: int, view_h: int,
                    season: str, frame: int) -> None:
        """绘制地面瓦片层（整图一次 blit）。"""
        # 静态地面：按季节缓存
        ground = self._ground_cache.get(season)
        if ground is None:
            ground = self._build_ground(season, tiles)
            self._ground_cache[season] = ground

        gw = self.w * TILE
        gh = self.h * TILE
        # 地图比屏幕小时，cam 为负值（居中），需要裁掉超出部分
        sx = max(0, cam_x)
        sy = max(0, cam_y)
        sw = min(view_w - (sx - cam_x), gw - sx)
        sh = min(view_h - (sy - cam_y), gh - sy)
        if sw > 0 and sh > 0:
            src = ground.subsurface((sx, sy, sw, sh))
            surf.blit(src, (sx - cam_x, sy - cam_y))

        # 农田 overlay（会随耕作变化，单独重建）
        if self.plots:
            if self._farmland_cache is None:
                self._farmland_cache = self._build_farmland(tiles)
            ov = self._farmland_cache
            if ov is not None:
                ox, oy = self._farmland_origin
                # overlay 在世界坐标 (ox, oy) 处
                dx = ox * TILE - cam_x
                dy = oy * TILE - cam_y
                surf.blit(ov, (dx, dy))

        # --- 水面反光：稀疏的移动高光，表现水的流动感 ---
        from .art import CACHE
        glint = CACHE.misc.get("glint")
        if glint:
            x0 = max(0, cam_x // TILE)
            y0 = max(0, cam_y // TILE)
            x1 = min(self.w, (cam_x + view_w) // TILE + 1)
            y1 = min(self.h, (cam_y + view_h) // TILE + 1)
            t = frame * 0.055
            for ty in range(y0, y1):
                for tx in range(x0, x1):
                    if self.tile(tx, ty) != int(Tile.WATER):
                        continue
                    # 稀疏分布：约 1/9 的水格有高光
                    h = (tx * 7 + ty * 13) % 9
                    if h:
                        continue
                    # 每个高光有自己的相位，缓慢明灭并轻微漂移
                    phase = (tx * 0.7 + ty * 1.3 + t) % (math.pi * 2)
                    alpha = (math.sin(phase) * 0.5 + 0.5) ** 3
                    if alpha < 0.12:
                        continue
                    gx = tx * TILE - cam_x + 4 + int(math.sin(t * 1.7 + tx) * 2)
                    gy = ty * TILE - cam_y + 4 + int(math.cos(t * 1.3 + ty) * 2)
                    prev = glint.get_alpha()
                    glint.set_alpha(int(30 + alpha * 170))
                    surf.blit(glint, (gx - 3, gy - 3))
                    glint.set_alpha(prev)

    def draw_plots(self, surf: pygame.Surface, cam_x: int, cam_y: int,
                   crop_art: Dict[str, List], view_w: int, view_h: int) -> None:
        """绘制农田作物（按阶段）。"""
        x0 = max(0, cam_x // TILE)
        y0 = max(0, cam_y // TILE)
        x1 = min(self.w, (cam_x + view_w) // TILE + 1)
        y1 = min(self.h, (cam_y + view_h) // TILE + 1)
        for (px_, py_), plot in self.plots.items():
            if not (x0 <= px_ <= x1 and y0 <= py_ <= y1):
                continue
            if plot.crop:
                cd = CROPS.get(plot.crop)
                if cd:
                    stage = min(plot.stage, cd.stages - 1)
                    art = crop_art.get(plot.crop)
                    if art:
                        surf.blit(art[stage], (px_ * TILE - cam_x, py_ * TILE - cam_y))


# --------------------------------------------------------------------------
# 地图生成
# --------------------------------------------------------------------------
def _rect_fill(w: World, x0: int, y0: int, x1: int, y1: int, t: int) -> None:
    for y in range(max(0, y0), min(w.h, y1)):
        for x in range(max(0, x0), min(w.w, x1)):
            w.set_tile(x, y, int(t))


def gen_farm(seed: int = 1) -> World:
    """玩家农场：开阔草地 + 湖泊 + 树林 + 田地预留。"""
    rng = random.Random(seed)
    md = MapDef("farm", "穗谷农场", "Sprout Farm", 60, 44, "farm")
    w = World(md)

    # 草地基底（带草簇装饰）
    for y in range(w.h):
        for x in range(w.w):
            w.tiles[y][x] = int(Tile.GRASS)

    # 小路：贯穿东西
    _rect_fill(w, 0, 22, w.w, 25, Tile.PATH)
    # 小路向下分支
    _rect_fill(w, 28, 25, 31, w.h, Tile.PATH)

    # 湖泊（右上方）——用噪声扰动岸线，避免生硬的正圆
    rng_lake = random.Random(4242)
    wobble = [[rng_lake.uniform(-0.22, 0.22) for _ in range(20)]
              for _ in range(16)]
    for y in range(4, 16):
        for x in range(40, 55):
            dx = (x - 47) / 7.0
            dy = (y - 10) / 6.0
            d = math.hypot(dx, dy)
            # 用噪声扰动半径，得到自然的不规则岸线
            jitter = wobble[y - 4][x - 40]
            if d + jitter < 1.0:
                w.set_tile(x, y, int(Tile.WATER))
    # 湖边沙地
    for y in range(3, 18):
        for x in range(38, 57):
            if w.tile(x, y) == int(Tile.GRASS):
                near = False
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if w.tile(x + dx, y + dy) == int(Tile.WATER):
                            near = True
                if near and rng.random() < 0.5:
                    w.set_tile(x, y, int(Tile.SAND))

    # 森林（左下 & 上方）——避开农田区域 (18-30, 30-38)
    def _free_farm(x: int, y: int) -> bool:
        return 16 <= x <= 31 and 28 <= y <= 39

    for _ in range(46):
        x = rng.randrange(2, 22)
        y = rng.randrange(28, w.h - 2)
        if w.tile(x, y) == int(Tile.GRASS) and not _free_farm(x, y):
            w.add(Object("tree", x, y, variant=rng.randrange(3)))
    for _ in range(26):
        x = rng.randrange(2, 30)
        y = rng.randrange(2, 12)
        if w.tile(x, y) == int(Tile.GRASS):
            w.add(Object("tree", x, y, variant=rng.randrange(3)))

    # 灌木与杂草
    for _ in range(30):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if (w.tile(x, y) == int(Tile.GRASS)
                and w.object_at(x, y) is None and not _free_farm(x, y)):
            w.add(Object("bush", x, y, variant=rng.randrange(2),
                         solid=False, data={"berry": rng.random() < 0.4}))
    for _ in range(40):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if (w.tile(x, y) == int(Tile.GRASS)
                and w.object_at(x, y) is None and not _free_farm(x, y)):
            w.add(Object("weed", x, y, variant=rng.randrange(3), solid=False))

    # 岩石
    for _ in range(12):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if (w.tile(x, y) == int(Tile.GRASS)
                and w.object_at(x, y) is None and not _free_farm(x, y)):
            w.add(Object("rock", x, y, variant=rng.randrange(2), hp=2))

    # 建筑：农舍
    hx, hy = 10, 8
    w.add(Object("house", hx, hy, variant=0, solid=False,
                 data={"label": "穗谷农舍", "sub": "Home"}))
    w.building_doors[(hx, hy + 2)] = "farm_house"

    # 商店（镇上）
    # 出货箱
    w.add(Object("bin", 32, 21, solid=False))
    # 招牌
    w.add(Object("sign", 29, 21, solid=False, data={"text": "穗谷农场"}))
    # 路灯
    for lx, ly in [(24, 22), (34, 22), (40, 24)]:
        w.add(Object("lamp", lx, ly, solid=False))

    # 田地区（南侧开垦，12x8 共 96 格）
    for ty in range(30, 38):
        for tx in range(18, 30):
            w.plots[(tx, ty)] = FarmPlot(tx, ty)

    # 农田边界围栏（视觉标识）
    for tx in range(17, 31):
        w.add(Object("fence", tx, 29, solid=False))
        w.add(Object("fence", tx, 38, solid=False))
    for ty in range(29, 39):
        w.add(Object("fence", 17, ty, solid=False))
        w.add(Object("fence", 30, ty, solid=False))

    # 传送：农场 -> 镇上
    w.warp[(29, 42)] = "town"
    w.spawn = (29, 23)
    return w


def gen_town(seed: int = 2) -> World:
    """小镇：商店、工匠铺、民居、集市广场、码头。"""
    rng = random.Random(seed)
    md = MapDef("town", "穗谷镇", "Sprout Town", 64, 46, "town",
                music="bgm_town_day")
    w = World(md)
    for y in range(w.h):
        for x in range(w.w):
            w.tiles[y][x] = int(Tile.GRASS)

    # 十字主路
    _rect_fill(w, 0, 20, w.w, 24, Tile.PATH)
    _rect_fill(w, 28, 0, 32, w.h, Tile.PATH)
    # 支路
    _rect_fill(w, 0, 12, 12, 20, Tile.PATH)
    _rect_fill(w, 48, 12, 52, 20, Tile.PATH)

    # 广场（石板铺装）——边缘做不规则过渡，避免生硬的矩形
    rng_p = random.Random(991)
    for y in range(15, 29):
        for x in range(23, 37):
            # 距离中心的归一化距离，越靠边越可能保持草地
            dx = (x - 30) / 7.0
            dy = (y - 22) / 7.0
            d = math.hypot(dx, dy)
            if d > 1.25:
                continue
            edge = d > 0.72
            if edge and rng_p.random() < (d - 0.72) / 0.53 * 0.85:
                continue          # 边缘留出草地斑块
            w.set_tile(x, y, int(Tile.STONE))

    # 河流（底部）+ 桥
    for y in range(38, w.h):
        for x in range(w.w):
            w.set_tile(x, y, int(Tile.WATER))
    _rect_fill(w, 27, 38, 33, 42, Tile.PATH)
    for bx in range(28, 33):
        w.add(Object("fence", bx, 39, solid=False))

    # 建筑
    w.add(Object("shop", 10, 10, variant=0, solid=False,
                 data={"label": "谷仓杂货铺", "sub": "General Store",
                       "shop": "general"}))
    w.building_doors[(10, 11)] = "store"
    w.add(Object("house", 44, 8, variant=1, solid=False,
                 data={"label": "老栓工坊", "sub": "Workshop"}))
    w.building_doors[(44, 9)] = "workshop"
    w.add(Object("house", 52, 16, variant=2, solid=False,
                 data={"label": "洛的小屋", "sub": "Luo's Cottage"}))
    w.building_doors[(52, 17)] = "cottage"
    w.add(Object("house", 14, 30, variant=0, solid=False,
                 data={"label": "茶屋", "sub": "Tea House"}))
    w.building_doors[(14, 31)] = "teahouse"
    # 农舍（穗谷农舍就在镇上）
    w.add(Object("house", 20, 6, variant=3, solid=False,
                 data={"label": "穗谷农舍", "sub": "Farm House"}))
    w.building_doors[(20, 7)] = "farm_house"
    # 磨坊 / 仓房 / 钟楼
    w.add(Object("house", 6, 26, variant=1, solid=False,
                 data={"label": "谷仓", "sub": "Granary"}))
    w.add(Object("house", 54, 30, variant=2, solid=False,
                 data={"label": "钟楼", "sub": "Clocktower"}))

    # 广场市集摊位（用木箱表示），沿广场北侧一字排开
    for mx_ in (27, 29, 31, 33):
        w.add(Object("chest", mx_, 18, solid=False,
                     data={"label": "市集摊位", "sub": "Market Stall"}))

    # 告示牌
    for sx_, sy_, txt in [(30, 16, "集市公告"), (30, 28, "穗谷镇"),
                          (12, 20, "杂货铺"), (48, 20, "工坊")]:
        w.add(Object("sign", sx_, sy_, solid=False, data={"text": txt}))

    # 装饰
    for _ in range(30):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) == int(Tile.GRASS) and w.object_at(x, y) is None:
            w.add(Object("bush", x, y, variant=rng.randrange(2), solid=False))
    for _ in range(24):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) == int(Tile.GRASS) and w.object_at(x, y) is None:
            w.add(Object("tree", x, y, variant=rng.randrange(3)))
    for _ in range(26):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) == int(Tile.STONE) or w.tile(x, y) == int(Tile.PATH):
            continue
        if w.object_at(x, y) is None:
            w.add(Object("weed", x, y, variant=rng.randrange(3), solid=False))
    # 路灯：沿主路两侧
    for lx, ly in [(26, 19), (33, 19), (27, 26), (32, 26), (30, 8), (30, 36),
                   (24, 20), (36, 20), (24, 24), (36, 24),
                   (30, 14), (30, 32), (28, 22), (32, 22)]:
        w.add(Object("lamp", lx, ly, solid=False))

    # 广场花坛：只在四角做短围栏，避免围成"牢房"
    for fx in range(25, 30):
        w.add(Object("fence", fx, 15, solid=False))
        w.add(Object("fence", fx, 29, solid=False))
    for fy in range(15, 20):
        w.add(Object("fence", 24, fy, solid=False))
        w.add(Object("fence", 36, fy, solid=False))

    # 篝火（广场东侧，避免被站在中心的玩家遮挡）
    w.add(Object("campfire", 33, 20, solid=False))

    # 传送
    w.warp[(30, 3)] = "farm"
    w.warp[(30, 44)] = "wild"
    w.spawn = (30, 12)
    return w


def gen_wild(seed: int = 3) -> World:
    """荒野：树林、矿石、采集点，通往矿洞。"""
    rng = random.Random(seed)
    md = MapDef("wild", "穗谷荒野", "The Wilds", 56, 46, "wild",
                music="bgm_spring_day")
    w = World(md)
    for y in range(w.h):
        for x in range(w.w):
            w.tiles[y][x] = int(Tile.GRASS)

    # 溪流
    for y in range(w.h):
        x = 8 + int(math.sin(y * 0.16) * 4)
        w.set_tile(x, y, int(Tile.WATER))
        w.set_tile(x + 1, y, int(Tile.WATER))

    for _ in range(70):
        x, y = rng.randrange(2, w.w - 2), rng.randrange(2, w.h - 2)
        if w.tile(x, y) == int(Tile.GRASS) and w.object_at(x, y) is None:
            w.add(Object("tree", x, y, variant=rng.randrange(3)))
    for _ in range(40):
        x, y = rng.randrange(2, w.w - 2), rng.randrange(2, w.h - 2)
        if w.tile(x, y) == int(Tile.GRASS) and w.object_at(x, y) is None:
            w.add(Object("bush", x, y, variant=rng.randrange(2), solid=False,
                         data={"berry": rng.random() < 0.5}))
    for _ in range(26):
        x, y = rng.randrange(2, w.w - 2), rng.randrange(2, w.h - 2)
        if w.tile(x, y) == int(Tile.GRASS) and w.object_at(x, y) is None:
            w.add(Object("weed", x, y, variant=rng.randrange(3), solid=False))

    # 矿石：越靠右下越稀有
    ore_pool = ["rock_coal", "rock_copper", "rock_iron", "rock_gold",
                "rock_quartz", "rock_amethyst", "rock_topaz",
                "rock_emerald", "rock_diamond"]
    for _ in range(34):
        x, y = rng.randrange(2, w.w - 2), rng.randrange(2, w.h - 2)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        depth = (x + y) / float(w.w + w.h)
        idx = min(len(ore_pool) - 1, int(depth * len(ore_pool) * 1.4))
        kind = ore_pool[idx] if rng.random() < 0.62 else "rock"
        w.add(Object(kind, x, y, variant=0, hp=3))

    # 矿洞入口
    w.add(Object("sign", 30, 8, solid=False, data={"text": "山洞口"}))
    w.warp[(30, 6)] = "mine"
    w.warp[(30, 40)] = "town"
    w.spawn = (30, 10)
    return w


def gen_mine(seed: int = 4, depth: int = 1) -> World:
    """矿洞：程序化洞穴，含矿石与史莱姆。"""
    rng = random.Random(seed + depth * 97)
    md = MapDef(f"mine{depth}", f"矿洞 {depth} 层", f"Mine Lv.{depth}",
                44, 40, "mine", music="bgm_mine")
    w = World(md)
    for y in range(w.h):
        for x in range(w.w):
            w.tiles[y][x] = int(Tile.CAVE_WALL)

    # 挖掘出房间与通道
    rooms = []
    for _ in range(18):
        rw = rng.randint(5, 9)
        rh = rng.randint(4, 7)
        rx = rng.randrange(2, w.w - rw - 2)
        ry = rng.randrange(2, w.h - rh - 2)
        rooms.append((rx, ry, rw, rh))
        _rect_fill(w, rx, ry, rx + rw, ry + rh, Tile.CAVE)
    # 房间之间连线（通道宽 3 格，容得下矿石与史莱姆）
    for i in range(1, len(rooms)):
        ax, ay = rooms[i - 1][0] + rooms[i - 1][2] // 2, rooms[i - 1][1] + rooms[i - 1][3] // 2
        bx, by = rooms[i][0] + rooms[i][2] // 2, rooms[i][1] + rooms[i][3] // 2
        if rng.random() < 0.5:
            _rect_fill(w, min(ax, bx), ay - 1, max(ax, bx) + 1, ay + 2, Tile.CAVE)
        else:
            _rect_fill(w, ax - 1, min(ay, by), ax + 2, max(ay, by) + 1, Tile.CAVE)
    # 额外打通几处侧向通道，避免地图过于死板
    for _ in range(8):
        rx, ry, rw, rh = rng.choice(rooms)
        ex = rx + rng.choice((-1, 1)) * rng.randint(4, 9)
        ey = ry + rng.randint(-2, rh + 2)
        ex = max(1, min(w.w - 2, ex))
        ey = max(1, min(w.h - 2, ey))
        _rect_fill(w, min(rx, ex), ey, max(rx, ex) + 1, ey + 1, Tile.CAVE)

    # 矿洞出生点：第一个房间的中心
    if rooms:
        rx, ry, rw, rh = rooms[0]
        w.spawn = (rx + rw // 2, ry + rh // 2)

    # 矿石
    ore_pool = ["rock_coal", "rock_copper", "rock_iron", "rock_gold",
                "rock_quartz", "rock_amethyst", "rock_topaz",
                "rock_emerald", "rock_diamond"]
    for _ in range(40 + depth * 10):
        x, y = rng.randrange(1, w.w - 1), rng.randrange(1, w.h - 1)
        if w.tile(x, y) != int(Tile.CAVE) or w.object_at(x, y) is not None:
            continue
        idx = min(len(ore_pool) - 1, int(rng.random() ** 1.6 * len(ore_pool)))
        w.add(Object(ore_pool[idx], x, y, variant=0, hp=3))

    # 宝箱
    for _ in range(5):
        x, y = rng.randrange(2, w.w - 2), rng.randrange(2, w.h - 2)
        if w.tile(x, y) == int(Tile.CAVE) and w.object_at(x, y) is None:
            w.add(Object("chest", x, y, solid=False))

    # 火把：沿通道两侧点亮
    for _ in range(16):
        x, y = rng.randrange(1, w.w - 1), rng.randrange(1, w.h - 1)
        if w.tile(x, y) == int(Tile.CAVE) and w.object_at(x, y) is None:
            w.add(Object("campfire", x, y, solid=False))

    # 史莱姆（由 Game.summon_slimes 负责，这里不放）
    # 出生点：找第一个可站立的洞穴格
    spawn_set = False
    for rx, ry, rw, rh in rooms:
        cx, cy = rx + rw // 2, ry + rh // 2
        if w.tile(cx, cy) == int(Tile.CAVE):
            w.spawn = (cx, cy)
            spawn_set = True
            break
    if not spawn_set:
        w.spawn = (2, 2)
    return w


# --------------------------------------------------------------------------
# 地图注册表
# --------------------------------------------------------------------------
def build_worlds() -> Dict[str, World]:
    return {
        "farm": gen_farm(),
        "town": gen_town(),
        "wild": gen_wild(),
        "mine": gen_mine(),
        "farm_house": gen_interior_house(),
        "store": gen_interior_store(),
        "workshop": gen_interior_workshop(),
        "cottage": gen_interior_cottage(),
        "teahouse": gen_interior_teahouse(),
    }


def _base_interior(key: str, cn: str, en: str, w: int, h: int,
                   exit_to: str = "farm", exit_x: int = 0,
                   exit_y: int = 0) -> World:
    md = MapDef(key, cn, en, w, h, "interior", music="bgm_spring_day")
    world = World(md)
    for y in range(h):
        for x in range(w):
            world.tiles[y][x] = int(Tile.FLOOR)
    # 墙
    for x in range(w):
        world.set_tile(x, 0, int(Tile.WALL))
        world.set_tile(x, h - 1, int(Tile.WALL))
    for y in range(h):
        world.set_tile(0, y, int(Tile.WALL))
        world.set_tile(w - 1, y, int(Tile.WALL))
    # 出口（底边中间）
    world.set_tile(w // 2, h - 1, int(Tile.PATH))
    world.spawn = (w // 2, h - 2)
    # 记录返回地点，供走出室内时使用
    world.return_to = exit_to
    world.return_pos = (exit_x, exit_y)
    return world


def gen_interior_house() -> World:
    world = _base_interior("farm_house", "穗谷农舍", "Farm House", 18, 13,
                       exit_to="farm", exit_x=10, exit_y=11)
    world.add(Object("chest", 4, 4, solid=False))
    world.add(Object("sign", 13, 4, solid=False, data={"text": "床铺"}))
    world.add(Object("lamp", 2, 8, solid=False))
    # 床：与 sign 同格，玩家站在旁边按 E 即可睡觉
    world.add(Object("bed", 13, 4, solid=False,
                     data={"label": "睡觉 Sleep", "sub": "Rest"}))
    world.add(Object("furnace", 5, 4, solid=False))
    return world


def gen_interior_store() -> World:
    world = _base_interior("store", "谷仓杂货铺", "General Store", 20, 13,
                       exit_to="town", exit_x=10, exit_y=12)
    world.add(Object("shelf", 4, 3, solid=False))
    world.add(Object("shelf", 15, 3, solid=False))
    return world


def gen_interior_workshop() -> World:
    world = _base_interior("workshop", "老栓工坊", "Workshop", 18, 13,
                       exit_to="town", exit_x=44, exit_y=10)
    world.add(Object("furnace", 5, 4, solid=False))
    world.add(Object("shelf", 12, 4, solid=False))
    return world


def gen_interior_cottage() -> World:
    world = _base_interior("cottage", "洛的小屋", "Luo's Cottage", 18, 13,
                       exit_to="town", exit_x=52, exit_y=18)
    world.add(Object("shelf", 5, 4, solid=False))
    world.add(Object("lamp", 12, 4, solid=False))
    return world


def gen_interior_teahouse() -> World:
    world = _base_interior("teahouse", "茶屋", "Tea House", 20, 13,
                       exit_to="town", exit_x=14, exit_y=32)
    world.add(Object("shelf", 5, 3, solid=False))
    world.add(Object("shelf", 14, 3, solid=False))
    return world
