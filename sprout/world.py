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
from .art import CACHE, SHADOW_KINDS, ground_shadow

# 物件种类 -> 美术资源键
_PROP_KEY = {
    "tree": "tree", "fruit_tree": "fruit_tree", "pine": "pine",
    "bush": "bush", "weed": "weed", "fence": "fence", "chest": "chest",
    "bin": "bin", "sign": "sign", "lamp": "lamp", "bed": "bed",
    "campfire": "campfire", "house": "house", "shop": "shop",
    "stump": "stump", "sapling": "sapling", "flower": "flower",
    "log": "log", "reed": "reed", "mushroom": "mushroom",
    "lily": "lily", "boulder": "boulder", "fern": "fern",
}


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

# 矿石种类（由常见到稀有，生成时按深度索引）
ORE_POOL = ["rock_coal", "rock_copper", "rock_iron", "rock_gold",
            "rock_quartz", "rock_amethyst", "rock_topaz",
            "rock_emerald", "rock_diamond"]

# 不阻挡通行的物件（草丛、花朵、倒木等装饰与小型自然物）
NON_SOLID_KINDS = {
    "weed", "bush", "sign", "lamp", "fence", "bin", "campfire", "chest",
    "flower", "log", "reed", "mushroom", "lily", "fern", "stump",
    "sapling", "house", "shop",
}

# 完全静止、不可交互的装饰：直接烘焙进地面大图，省掉每帧的绘制开销
BAKED_DECOR = {"flower", "fern", "lily", "reed", "mushroom", "log"}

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
        # 坐标索引：(x, y) -> 该格上的物件列表
        # object_at 从 O(n) 线性扫描降为 O(1) 查表
        # （地图扩大到几千个物件后，线性扫描会让生成与碰撞变成 O(n²)）
        self._obj_index: Dict[Tuple[int, int], List[Object]] = {}
        self.plots: Dict[Tuple[int, int], FarmPlot] = {}
        # 地面预渲染缓存（按季节）+ 农田 overlay
        self._ground_cache: Dict[str, pygame.Surface] = {}
        self._farmland_cache = None
        self._farmland_origin = (0, 0)
        # 水面高光位置（静态缓存）
        self._glint_cache: Optional[List[Tuple[int, int]]] = None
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
            if old != t:
                # 水面分布变了，水面高光位置要重算
                self._glint_cache = None

    def walkable(self, x: int, y: int) -> bool:
        t = self.tile(x, y)
        if int(t) not in WALKABLE:
            return False
        # 物件阻挡（走坐标索引，O(1)）
        for o in self._obj_index.get((x, y), ()):
            if o.solid:
                return False
        return True

    def object_at(self, x: int, y: int) -> Optional[Object]:
        lst = self._obj_index.get((x, y))
        return lst[0] if lst else None

    def objects_at(self, x: int, y: int) -> List[Object]:
        """同一格上的所有物件（可能有装饰与主体并存）。"""
        return self._obj_index.get((x, y), ())

    def plot_at(self, x: int, y: int) -> Optional[FarmPlot]:
        return self.plots.get((x, y))

    def add(self, obj: Object) -> Object:
        self.objects.append(obj)
        self._obj_index.setdefault((obj.x, obj.y), []).append(obj)
        return obj

    def clear_objects(self) -> None:
        """清空所有物件（读档重建前调用）。"""
        self.objects.clear()
        self._obj_index.clear()

    def remove(self, obj: Object) -> None:
        if obj in self.objects:
            self.objects.remove(obj)
        lst = self._obj_index.get((obj.x, obj.y))
        if lst and obj in lst:
            lst.remove(obj)
            if not lst:
                del self._obj_index[(obj.x, obj.y)]

    def rebuild_index(self) -> None:
        """重建坐标索引（反序列化后调用）。"""
        self._obj_index = {}
        for o in self.objects:
            self._obj_index.setdefault((o.x, o.y), []).append(o)

    def objects_in_view(self, x0: int, y0: int, x1: int, y1: int
                        ) -> List[Object]:
        """取视口范围内的物件（按 Y 排序，用于 2.5D 深度排序）。"""
        out = [o for o in self.objects
               if x0 <= o.x <= x1 and y0 <= o.y <= y1]
        out.sort(key=lambda o: o.depth)
        return out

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

        完全静止的装饰（野花、蕨类、睡莲、芦苇）也一并烘焙进来 ——
        它们既不阻挡也不可交互，没必要每帧单独绘制。
        """
        big = pygame.Surface((self.w * TILE, self.h * TILE)).convert()
        for ty in range(self.h):
            row = self.tiles[ty]
            for tx in range(self.w):
                t = row[tx]
                if t in (int(Tile.FARMLAND), int(Tile.FARMLAND_WET)):
                    # 农田位用草地打底，耕地时再覆盖
                    t = int(Tile.GRASS)
                big.blit(self._tile_img(t, tx, ty, tiles, season),
                         (tx * TILE, ty * TILE))
        # 静态装饰烘焙
        for o in self.objects:
            if o.kind not in BAKED_DECOR:
                continue
            lst = CACHE.props.get(o.kind)
            if not lst:
                continue
            img = lst[o.variant % len(lst)]
            big.blit(img, (o.x * TILE + TILE // 2 - img.get_width() // 2,
                           o.y * TILE + TILE - img.get_height()))
        # 静态落地阴影也一并烘焙 —— 每帧能少画一次 blit
        for o in self.objects:
            if o.kind not in SHADOW_KINDS:
                continue
            lst = CACHE.props.get(_PROP_KEY.get(o.kind, o.kind))
            if not lst:
                continue
            iw = lst[0].get_width()
            sh = ground_shadow(iw)
            big.blit(sh, (o.x * TILE + TILE // 2 - sh.get_width() // 2,
                          o.y * TILE + TILE - 5))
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
            # 直接用源矩形 blit，避免每帧新建 subsurface 表面
            surf.blit(ground, (sx - cam_x, sy - cam_y), (sx, sy, sw, sh))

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
            t = frame * 0.055
            # 高光位置预先算好（水的分布是静态的），不用每帧重扫视野
            for tx, ty in self._glint_positions():
                gx0 = tx * TILE - cam_x
                gy0 = ty * TILE - cam_y
                if gx0 < -16 or gx0 > view_w + 16 or gy0 < -16 or gy0 > view_h + 16:
                    continue
                # 每个高光有自己的相位，缓慢明灭并轻微漂移
                phase = (tx * 0.7 + ty * 1.3 + t) % (math.pi * 2)
                alpha = (math.sin(phase) * 0.5 + 0.5) ** 3
                if alpha < 0.12:
                    continue
                gx = gx0 + 4 + int(math.sin(t * 1.7 + tx) * 2)
                gy = gy0 + 4 + int(math.cos(t * 1.3 + ty) * 2)
                prev = glint.get_alpha()
                glint.set_alpha(int(30 + alpha * 170))
                surf.blit(glint, (gx - 3, gy - 3))
                glint.set_alpha(prev)

    def _glint_positions(self) -> List[Tuple[int, int]]:
        """水面高光所在的格子（静态，缓存一次即可）。"""
        if self._glint_cache is None:
            pts: List[Tuple[int, int]] = []
            for ty in range(self.h):
                row = self.tiles[ty]
                for tx in range(self.w):
                    if row[tx] != int(Tile.WATER):
                        continue
                    # 稀疏分布：约 1/9 的水格有高光
                    if (tx * 7 + ty * 13) % 9:
                        continue
                    pts.append((tx, ty))
            self._glint_cache = pts
        return self._glint_cache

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


def _noise2d(w: int, h: int, seed: int, cell: int = 8) -> List[List[float]]:
    """平滑值噪声（0..1 的密度场）。

    先在极小的随机网格上撒点，再用 smoothscale 放大到目标分辨率 ——
    得到平滑无色阶的噪声，而且几乎不花时间（纯 C 实现）。
    用来生成自然地貌：林线、水岸起伏、土色斑块。

    两个容易踩的坑：
    * 缓冲区的**每行步长**要用 get_pitch()，get_bytesize() 是每像素字节数
    * 平滑插值会把数值向中位数收缩，最后要**重新归一化**到 0..1，
      否则密度阈值会全部失效（比如本该长树的地方一棵树都不长）
    """
    rng = random.Random(seed)
    gw = max(2, w // cell + 2)
    gh = max(2, h // cell + 2)
    small = pygame.Surface((gw, gh))
    small.fill((0, 0, 0))
    for y in range(gh):
        for x in range(gw):
            v = int(rng.random() * 255)
            small.set_at((x, y), (v, v, v))
    big = pygame.transform.smoothscale(small, (w, h))
    pitch = big.get_pitch()          # 每行的字节步长
    bpp = big.get_bytesize()          # 每像素字节数
    r_off = big.get_shifts()[0] // 8  # 红通道在像素内的字节偏移
    raw = bytes(big.get_buffer())

    out: List[List[float]] = []
    lo, hi = 255, 0
    for y in range(h):
        base = y * pitch
        row = [raw[base + x * bpp + r_off] for x in range(w)]
        out.append(row)
        rmin, rmax = min(row), max(row)
        if rmin < lo:
            lo = rmin
        if rmax > hi:
            hi = rmax
    # 归一化到 0..1（不归一化的话阈值会全部失效）
    span = max(1, hi - lo)
    for row in out:
        for x in range(w):
            row[x] = (row[x] - lo) / span
    return out


def gen_farm(seed: int = 1) -> World:
    """穗谷谷地：玩家的农舍只是自然山谷中的一小片开垦地。

    这里没有围栏、路灯和招牌 —— 环绕的是溪流、湖泊、密林与岩坡，
    田地是山谷里唯一被人类整理过的角落。
    """
    rng = random.Random(seed)
    md = MapDef("farm", "穗谷谷地", "Sprout Valley", 100, 76, "farm")
    w = World(md)
    W, H = w.w, w.h

    # ------------------------------------------------------------------
    # 区域规划
    # ------------------------------------------------------------------
    HOUSE_X, HOUSE_Y = 20, 22          # 农舍
    PLOT_X0, PLOT_Y0 = 40, 46          # 田地左上
    PLOT_X1, PLOT_Y1 = 52, 54          # 田地右下（12x8）
    LAKE_CX, LAKE_CY, LAKE_R = 76, 50, 18
    ROCK_CX, ROCK_CY = 74, 16          # 北侧岩坡

    def in_plot(x: int, y: int) -> bool:
        return PLOT_X0 - 2 <= x <= PLOT_X1 + 2 and PLOT_Y0 - 2 <= y <= PLOT_Y1 + 2

    def near_house(x: int, y: int) -> bool:
        return abs(x - HOUSE_X) <= 5 and abs(y - HOUSE_Y) <= 4

    # ------------------------------------------------------------------
    # 地表：草地打底 + 泥土斑块
    # ------------------------------------------------------------------
    dirt = _noise2d(W, H, seed + 11, 6)
    for y in range(H):
        for x in range(W):
            t = Tile.GRASS
            if dirt[y][x] > 0.80:
                t = Tile.DIRT
            w.tiles[y][x] = int(t)

    # ------------------------------------------------------------------
    # 湖泊（东南）
    # ------------------------------------------------------------------
    lake_n = _noise2d(W, H, seed + 22, 8)
    for y in range(H):
        for x in range(W):
            dx = (x - LAKE_CX) / LAKE_R
            dy = (y - LAKE_CY) / (LAKE_R * 0.70)
            d = math.hypot(dx, dy)
            if d + (lake_n[y][x] - 0.5) * 0.55 < 1.0:
                w.set_tile(x, y, int(Tile.WATER))
    # 湖岸沙地与浅滩
    for y in range(H):
        for x in range(W):
            if w.tile(x, y) != int(Tile.GRASS):
                continue
            near_water = False
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if w.tile(x + dx, y + dy) == int(Tile.WATER):
                        near_water = True
            if near_water and rng.random() < 0.28:
                w.set_tile(x, y, int(Tile.SAND))

    # ------------------------------------------------------------------
    # 小溪：从西北山脚蜿蜒流向东南湖
    # ------------------------------------------------------------------
    stream_pts = [(30, 6), (34, 16), (40, 26), (48, 34), (58, 40),
                  (66, 45), (LAKE_CX - 6, LAKE_CY - 4)]
    for i in range(len(stream_pts) - 1):
        x0, y0 = stream_pts[i]
        x1, y1 = stream_pts[i + 1]
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        for s in range(steps + 1):
            t = s / steps
            wob = math.sin(t * math.pi * 2.3 + i * 1.7) * 2.2
            x = x0 + (x1 - x0) * t + wob
            y = y0 + (y1 - y0) * t
            # 水面两格宽，靠抖动形成自然弯曲
            for ox, oy in ((0, 0), (1, 0)):
                w.set_tile(int(round(x)) + ox, int(round(y)) + oy,
                           int(Tile.WATER))
            if abs(math.sin(t * 5.1 + i)) > 0.72:
                w.set_tile(int(round(x)), int(round(y)) + 1, int(Tile.WATER))
    # 溪边不长沙地，只有湖岸才铺沙 —— 溪边保留草坡更自然

    # ------------------------------------------------------------------
    # 溪畔小池塘（农舍旁，给钓鱼用）
    # ------------------------------------------------------------------
    pond_n = _noise2d(W, H, seed + 31, 5)
    for y in range(12, 34):
        for x in range(6, 30):
            dx = (x - 14) / 6.0
            dy = (y - 30) / 4.5
            d = math.hypot(dx, dy)
            if d + (pond_n[y][x] - 0.5) * 0.4 < 1.0:
                w.set_tile(x, y, int(Tile.WATER))

    # ------------------------------------------------------------------
    # 植被密度场：西侧与北侧是密林，中南部是开阔草甸
    # ------------------------------------------------------------------
    forest = _noise2d(W, H, seed + 33, 10)
    for y in range(H):
        for x in range(W):
            if w.tile(x, y) != int(Tile.GRASS):
                continue
            if in_plot(x, y) or near_house(x, y):
                continue
            d = forest[y][x]
            # 林线：噪声越大越密
            if d > 0.72 and rng.random() < (d - 0.72) * 3.0:
                kind = "pine" if d > 0.85 and rng.random() < 0.45 else "tree"
                w.add(Object(kind, x, y, variant=rng.randrange(3), hp=3))
            elif d > 0.45 and rng.random() < 0.07:
                # 林缘灌木与浆果丛
                w.add(Object("bush", x, y, variant=rng.randrange(2),
                             solid=False,
                             data={"berry": rng.random() < 0.42}))

    # ------------------------------------------------------------------
    # 岩坡：北侧的巨石带
    # ------------------------------------------------------------------
    rock_n = _noise2d(W, H, seed + 44, 9)
    for y in range(H):
        for x in range(W):
            if w.tile(x, y) != int(Tile.GRASS) and \
                    w.tile(x, y) != int(Tile.DIRT):
                continue
            dx = (x - ROCK_CX) / 16.0
            dy = (y - ROCK_CY) / 11.0
            if math.hypot(dx, dy) > 1.0:
                continue
            if rock_n[y][x] > 0.52 and w.object_at(x, y) is None:
                if rng.random() < 0.34:
                    w.add(Object("boulder", x, y, variant=rng.randrange(2),
                                 hp=5))
                elif rng.random() < 0.45:
                    w.add(Object("rock", x, y, variant=rng.randrange(2), hp=2))

    # ------------------------------------------------------------------
    # 林间细节：倒木、树桩、蘑菇、蕨类
    # ------------------------------------------------------------------
    trees = [o for o in w.objects if o.kind in ("tree", "pine")]
    for o in trees:
        if rng.random() < 0.05:
            # 早年砍伐留下的树桩（树已被伐倒，原地换成树桩）
            w.remove(o)
            w.add(Object("stump", o.x, o.y, solid=False))
    for _ in range(int(len(trees) * 0.16)):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        if in_plot(x, y) or near_house(x, y):
            continue
        w.add(Object("log", x, y, variant=rng.randrange(2), solid=False))
    for _ in range(int(len(trees) * 0.22)):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        w.add(Object("mushroom", x, y, variant=rng.randrange(2), solid=False))
    for _ in range(int(len(trees) * 0.55)):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        if in_plot(x, y) or near_house(x, y):
            continue
        w.add(Object("fern", x, y, variant=rng.randrange(2), solid=False))

    # ------------------------------------------------------------------
    # 草甸：野花与高草
    # ------------------------------------------------------------------
    for _ in range(150):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        if in_plot(x, y) or near_house(x, y):
            continue
        if forest[y][x] > 0.58:
            continue
        w.add(Object("flower", x, y, variant=rng.randrange(4), solid=False))
    for _ in range(190):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        if in_plot(x, y) or near_house(x, y):
            continue
        w.add(Object("weed", x, y, variant=rng.randrange(3), solid=False))

    # ------------------------------------------------------------------
    # 水生：芦苇与睡莲
    # ------------------------------------------------------------------
    for y in range(H):
        for x in range(W):
            if w.tile(x, y) != int(Tile.WATER):
                continue
            # 睡莲漂在开阔水面
            if rng.random() < 0.035 and w.object_at(x, y) is None:
                w.add(Object("lily", x, y, variant=rng.randrange(2),
                             solid=False))
    for y in range(H):
        for x in range(W):
            if w.tile(x, y) != int(Tile.GRASS):
                continue
            if w.object_at(x, y) is not None:
                continue
            near_water = False
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if w.tile(x + dx, y + dy) == int(Tile.WATER):
                    near_water = True
            if near_water and rng.random() < 0.16:
                w.add(Object("reed", x, y, variant=rng.randrange(2),
                             solid=False))

    # ------------------------------------------------------------------
    # 人类的痕迹：农舍 + 出货箱 + 一小段土路（仅此而已）
    # ------------------------------------------------------------------
    w.add(Object("house", HOUSE_X, HOUSE_Y, variant=0, solid=False,
                 data={"label": "穗谷农舍", "sub": "Home"}))
    w.building_doors[(HOUSE_X, HOUSE_Y + 2)] = "farm_house"
    w.add(Object("bin", HOUSE_X + 3, HOUSE_Y + 1, solid=False))

    # 从农舍到田地的土路：随地形起伏，不是笔直的方格路
    path_pts = [(HOUSE_X + 4, HOUSE_Y + 2), (HOUSE_X + 9, HOUSE_Y + 6),
                (PLOT_X0 - 6, PLOT_Y0 - 2), (PLOT_X0 - 1, PLOT_Y0 - 1),
                (PLOT_X0, PLOT_Y0), (PLOT_X1, PLOT_Y0 - 1),
                (PLOT_X1 + 4, PLOT_Y0 + 2), (PLOT_X1 + 9, PLOT_Y0 + 6)]
    for i in range(len(path_pts) - 1):
        x0, y0 = path_pts[i]
        x1, y1 = path_pts[i + 1]
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        for s in range(steps + 1):
            t = s / steps
            wob = math.sin(t * math.pi * 2.0 + i) * 1.4
            x = int(round(x0 + (x1 - x0) * t + wob))
            y = int(round(y0 + (y1 - y0) * t))
            for ox, oy in ((0, 0), (1, 0), (0, 1), (1, 1)):
                if w.tile(x + ox, y + oy) == int(Tile.GRASS):
                    w.set_tile(x + ox, y + oy, int(Tile.PATH))

    # 田地（12x8）
    for ty in range(PLOT_Y0, PLOT_Y1):
        for tx in range(PLOT_X0, PLOT_X1):
            w.plots[(tx, ty)] = FarmPlot(tx, ty)

    # 传送：东侧通往小镇
    w.warp[(W - 3, 40)] = "town"
    w.spawn = (HOUSE_X + 2, HOUSE_Y + 3)
    return w


def gen_town(seed: int = 2) -> World:
    """小镇：商店、工匠铺、民居、集市广场、码头。

    小镇四周是林地与河岸，城镇本身只占中间一小块。
    """
    rng = random.Random(seed)
    md = MapDef("town", "穗谷镇", "Sprout Town", 96, 72, "town",
                music="bgm_town_day")
    w = World(md)
    W, H = w.w, w.h
    for y in range(H):
        for x in range(W):
            w.tiles[y][x] = int(Tile.GRASS)

    # 十字主路
    _rect_fill(w, 0, 33, W, 37, Tile.PATH)
    _rect_fill(w, 46, 0, 50, H, Tile.PATH)
    # 支路
    _rect_fill(w, 0, 20, 14, 33, Tile.PATH)
    _rect_fill(w, 74, 20, 78, 33, Tile.PATH)

    # 广场（石板铺装）——边缘做不规则过渡，避免生硬的矩形
    rng_p = random.Random(991)
    for y in range(24, 46):
        for x in range(34, 58):
            dx = (x - 46) / 12.0
            dy = (y - 35) / 11.0
            d = math.hypot(dx, dy)
            if d > 1.25:
                continue
            edge = d > 0.72
            if edge and rng_p.random() < (d - 0.72) / 0.53 * 0.85:
                continue          # 边缘留出草地斑块
            w.set_tile(x, y, int(Tile.STONE))

    # 河流（底部）+ 桥
    for y in range(60, H):
        for x in range(W):
            w.set_tile(x, y, int(Tile.WATER))
    _rect_fill(w, 45, 60, 51, 64, Tile.PATH)
    for bx in range(46, 51):
        w.add(Object("fence", bx, 61, solid=False))

    # 建筑
    w.add(Object("shop", 14, 14, variant=0, solid=False,
                 data={"label": "谷仓杂货铺", "sub": "General Store",
                       "shop": "general"}))
    w.building_doors[(14, 15)] = "store"
    w.add(Object("house", 72, 12, variant=1, solid=False,
                 data={"label": "老栓工坊", "sub": "Workshop"}))
    w.building_doors[(72, 13)] = "workshop"
    w.add(Object("house", 82, 26, variant=2, solid=False,
                 data={"label": "洛的小屋", "sub": "Luo's Cottage"}))
    w.building_doors[(82, 27)] = "cottage"
    w.add(Object("house", 20, 48, variant=0, solid=False,
                 data={"label": "茶屋", "sub": "Tea House"}))
    w.building_doors[(20, 49)] = "teahouse"
    # 农舍（穗谷农舍就在镇上）
    w.add(Object("house", 34, 10, variant=3, solid=False,
                 data={"label": "穗谷农舍", "sub": "Farm House"}))
    w.building_doors[(34, 11)] = "farm_house"
    # 磨坊 / 仓房 / 钟楼
    w.add(Object("house", 10, 40, variant=1, solid=False,
                 data={"label": "谷仓", "sub": "Granary"}))
    w.add(Object("house", 84, 46, variant=2, solid=False,
                 data={"label": "钟楼", "sub": "Clocktower"}))
    w.add(Object("house", 60, 14, variant=0, solid=False,
                 data={"label": "面包房", "sub": "Bakery"}))
    w.add(Object("house", 26, 18, variant=2, solid=False,
                 data={"label": "驿站", "sub": "Inn"}))

    # 广场市集摊位（用木箱表示），沿广场北侧一字排开
    for mx_ in (40, 43, 46, 49, 52):
        w.add(Object("chest", mx_, 29, solid=False,
                     data={"label": "市集摊位", "sub": "Market Stall"}))

    # 告示牌
    for sx_, sy_, txt in [(46, 26, "集市公告"), (46, 44, "穗谷镇"),
                          (16, 35, "杂货铺"), (78, 35, "工坊")]:
        w.add(Object("sign", sx_, sy_, solid=False, data={"text": txt}))

    # ------------------------------------------------------------------
    # 城镇外围的自然环境：林地、灌木、野花、草丛
    # ------------------------------------------------------------------
    forest = _noise2d(W, H, seed + 71, 10)
    for y in range(H):
        for x in range(W):
            t = w.tile(x, y)
            if t not in (int(Tile.GRASS), int(Tile.DIRT)):
                continue
            # 广场与主路范围内不长树
            if 32 <= x <= 60 and 22 <= y <= 48:
                continue
            if w.tile(x, y) == int(Tile.PATH):
                continue
            d = forest[y][x]
            if d > 0.72 and rng.random() < (d - 0.72) * 2.4:
                kind = "pine" if d > 0.86 and rng.random() < 0.4 else "tree"
                w.add(Object(kind, x, y, variant=rng.randrange(3), hp=3))
            elif d > 0.55 and rng.random() < 0.06:
                w.add(Object("bush", x, y, variant=rng.randrange(2),
                             solid=False, data={"berry": rng.random() < 0.35}))

    for _ in range(120):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        if 32 <= x <= 60 and 22 <= y <= 48:
            continue
        w.add(Object("flower", x, y, variant=rng.randrange(4), solid=False))
    for _ in range(150):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        w.add(Object("weed", x, y, variant=rng.randrange(3), solid=False))
    for _ in range(46):
        x, y = rng.randrange(w.w), rng.randrange(w.h)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        if 32 <= x <= 60 and 22 <= y <= 48:
            continue
        w.add(Object("fern", x, y, variant=rng.randrange(2), solid=False))
    # 河岸芦苇
    for y in range(56, H):
        for x in range(W):
            if w.tile(x, y) != int(Tile.GRASS):
                continue
            if w.object_at(x, y) is not None:
                continue
            if w.tile(x, y + 1) == int(Tile.WATER) and rng.random() < 0.3:
                w.add(Object("reed", x, y, variant=rng.randrange(2),
                             solid=False))

    # 路灯：沿主路两侧
    for lx, ly in [(40, 31), (51, 31), (41, 38), (50, 38), (46, 12),
                   (46, 50), (38, 34), (54, 34), (38, 38), (54, 38),
                   (46, 20), (46, 44), (43, 35), (49, 35)]:
        w.add(Object("lamp", lx, ly, solid=False))

    # 广场花坛：只在四角做短围栏，避免围成"牢房"
    for fx in range(36, 42):
        w.add(Object("fence", fx, 25, solid=False))
        w.add(Object("fence", fx, 44, solid=False))
    for fy in range(25, 31):
        w.add(Object("fence", 35, fy, solid=False))
        w.add(Object("fence", 57, fy, solid=False))

    # 篝火（广场东侧，避免被站在中心的玩家遮挡）
    w.add(Object("campfire", 52, 32, solid=False))

    # 传送
    w.warp[(46, 3)] = "farm"
    w.warp[(46, 68)] = "wild"
    w.spawn = (46, 16)
    return w


def gen_wild(seed: int = 3) -> World:
    """荒野：密林、溪流、矿石与采集点，通往矿洞。"""
    rng = random.Random(seed)
    md = MapDef("wild", "穗谷荒野", "The Wilds", 92, 72, "wild",
                music="bgm_spring_day")
    w = World(md)
    W, H = w.w, w.h
    for y in range(H):
        for x in range(W):
            w.tiles[y][x] = int(Tile.GRASS)

    # 蜿蜒溪流（自西北流向东南）
    for y in range(H):
        cx = 16 + int(math.sin(y * 0.085) * 7) + int(y * 0.12)
        for dx in range(0, 3):
            w.set_tile(cx + dx, y, int(Tile.WATER))
        if rng.random() < 0.4:
            w.set_tile(cx - 1, y, int(Tile.SAND))
        if rng.random() < 0.4:
            w.set_tile(cx + 3, y, int(Tile.SAND))

    # 林密度场：整张图都是密林，只有溪流两岸与中部一小片空地
    forest = _noise2d(W, H, seed + 81, 9)

    def wild_clearing(x: int, y: int) -> bool:
        # 矿洞口与南侧回镇的路要留出空地
        if 40 <= x <= 52 and 4 <= y <= 14:
            return True
        if abs(x - 46) <= 3 and y >= 60:
            return True
        return False

    for y in range(H):
        for x in range(W):
            if w.tile(x, y) != int(Tile.GRASS):
                continue
            if wild_clearing(x, y):
                continue
            d = forest[y][x]
            if d > 0.68 and rng.random() < (d - 0.68) * 2.6:
                kind = "pine" if d > 0.86 and rng.random() < 0.4 else "tree"
                w.add(Object(kind, x, y, variant=rng.randrange(3), hp=3))
            elif d > 0.50 and rng.random() < 0.06:
                w.add(Object("bush", x, y, variant=rng.randrange(2), solid=False,
                             data={"berry": rng.random() < 0.5}))

    # 林下细节
    trees = [o for o in w.objects if o.kind in ("tree", "pine")]
    for o in trees:
        if rng.random() < 0.05:
            w.remove(o)
            w.add(Object("stump", o.x, o.y, solid=False))
    for _ in range(int(len(trees) * 0.20)):
        x, y = rng.randrange(W), rng.randrange(H)
        if w.tile(x, y) == int(Tile.GRASS) and w.object_at(x, y) is None:
            w.add(Object("log", x, y, variant=rng.randrange(2), solid=False))
    for _ in range(int(len(trees) * 0.28)):
        x, y = rng.randrange(W), rng.randrange(H)
        if w.tile(x, y) == int(Tile.GRASS) and w.object_at(x, y) is None:
            w.add(Object("mushroom", x, y, variant=rng.randrange(2), solid=False))
    for _ in range(int(len(trees) * 0.5)):
        x, y = rng.randrange(W), rng.randrange(H)
        if w.tile(x, y) == int(Tile.GRASS) and w.object_at(x, y) is None:
            w.add(Object("fern", x, y, variant=rng.randrange(2), solid=False))
    for _ in range(90):
        x, y = rng.randrange(W), rng.randrange(H)
        if w.tile(x, y) == int(Tile.GRASS) and w.object_at(x, y) is None:
            w.add(Object("weed", x, y, variant=rng.randrange(3), solid=False))

    # 岩石：越靠右下越稀有
    for _ in range(70):
        x, y = rng.randrange(2, W - 2), rng.randrange(2, H - 2)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        depth = (x + y) / float(W + H)
        idx = min(len(ORE_POOL) - 1, int(depth * len(ORE_POOL) * 1.4))
        kind = ORE_POOL[idx] if rng.random() < 0.62 else "rock"
        w.add(Object(kind, x, y, variant=0, hp=3))

    # 巨石群
    for _ in range(26):
        x, y = rng.randrange(2, W - 2), rng.randrange(2, H - 2)
        if w.tile(x, y) != int(Tile.GRASS) or w.object_at(x, y) is not None:
            continue
        w.add(Object("boulder", x, y, variant=rng.randrange(2), hp=5))

    # 矿洞入口
    w.add(Object("sign", 46, 10, solid=False, data={"text": "山洞口"}))
    w.warp[(46, 8)] = "mine"
    w.warp[(46, 68)] = "town"
    w.spawn = (46, 12)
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
    ore_pool = ORE_POOL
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
