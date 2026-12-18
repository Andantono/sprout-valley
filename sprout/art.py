"""
Sprout Valley · 程序化像素美术生成器
=================================
不依赖任何外部素材，所有贴图由代码绘制并缓存为 PNG。

设计原则（极简高级感）：
  * 有限色板 + 墨线描边
  * 大色块、少渐变，靠明暗两档区分体积
  * 每个精灵都带 1px 深色描边，风格统一
"""

from __future__ import annotations

import math
import os
import random
from typing import Dict, List, Optional, Sequence, Tuple

import pygame

from .config import (
    AUDIO_DIR,
    CROPS,
    PALETTE,
    SPRITE_DIR,
    TILE,
    mix,
    shade,
)

Color = Tuple[int, int, int]


# --------------------------------------------------------------------------
# 底层绘制工具
# --------------------------------------------------------------------------
def new_surface(w: int, h: int) -> pygame.Surface:
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill((0, 0, 0, 0))
    return s


def px(surf: pygame.Surface, x: int, y: int, c: Color, a: int = 255) -> None:
    if 0 <= x < surf.get_width() and 0 <= y < surf.get_height():
        surf.set_at((x, y), (c[0], c[1], c[2], a))


def rect(surf: pygame.Surface, x: int, y: int, w: int, h: int, c: Color) -> None:
    pygame.draw.rect(surf, c, (x, y, w, h))


def ellipse(surf: pygame.Surface, cx: float, cy: float, rx: float, ry: float, c: Color) -> None:
    if rx <= 0 or ry <= 0:
        return
    pygame.draw.ellipse(surf, c, pygame.Rect(int(cx - rx), int(cy - ry),
                                             int(rx * 2), int(ry * 2)))


def outline(surf: pygame.Surface, c: Color = PALETTE["ink"]) -> None:
    """给不透明区域加 1px 描边（基于 alpha 边缘检测）。

    使用 get_at 而非 surfarray，避免对 numpy 的硬依赖。
    """
    w, h = surf.get_size()
    edge = pygame.Surface((w, h), pygame.SRCALPHA)
    get_at = surf.get_at
    e_set = edge.set_at
    for y in range(h):
        for x in range(w):
            if get_at((x, y)).a == 0:
                continue
            nb = 0
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if nx < 0 or ny < 0 or nx >= w or ny >= h or get_at((nx, ny)).a == 0:
                    nb = 1
                    break
            if nb:
                e_set((x, y), (c[0], c[1], c[2], 255))
    surf.blit(edge, (0, 0))


def dither(surf: pygame.Surface, x: int, y: int, w: int, h: int,
           c: Color, pattern: int = 0) -> None:
    """抖动填充，用稀疏像素点表现材质。"""
    for yy in range(y, y + h):
        for xx in range(x, x + w):
            if (xx + yy * 2 + pattern) % 4 == 0:
                px(surf, xx, yy, c)


# --------------------------------------------------------------------------
# 地表瓦片
# --------------------------------------------------------------------------
def tile_grass(seed: int, season_tint: Color = (255, 255, 255)) -> pygame.Surface:
    rng = random.Random(seed)
    s = new_surface(TILE, TILE)
    base = PALETTE["grass"]
    rect(s, 0, 0, TILE, TILE, base)
    # 草丛细节
    for _ in range(9):
        x = rng.randrange(TILE)
        y = rng.randrange(TILE)
        px(s, x, y, shade(base, 0.86))
        if rng.random() < 0.4:
            px(s, x, y + 1, shade(base, 0.86))
    for _ in range(5):
        x = rng.randrange(TILE)
        y = rng.randrange(TILE)
        px(s, x, y, PALETTE["leaf_pale"])
    # 顶部受光高光
    for x in range(TILE):
        if rng.random() < 0.5:
            px(s, x, 0, shade(base, 1.08))
    # 季节色调
    overlay = pygame.Surface((TILE, TILE), pygame.SRCALPHA)
    overlay.fill((*season_tint, 34))
    s.blit(overlay, (0, 0))
    return s


def tile_dirt() -> pygame.Surface:
    rng = random.Random(77)
    s = new_surface(TILE, TILE)
    base = PALETTE["soil"]
    rect(s, 0, 0, TILE, TILE, base)
    for _ in range(16):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        px(s, x, y, shade(base, 0.84))
    for _ in range(8):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        px(s, x, y, shade(base, 1.12))
    return s


def tile_path() -> pygame.Surface:
    rng = random.Random(1234)
    s = new_surface(TILE, TILE)
    base = PALETTE["sand"]
    rect(s, 0, 0, TILE, TILE, base)
    for _ in range(10):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        r = rng.choice([1, 1, 2])
        ellipse(s, x, y, r, r, shade(base, 0.9))
    for _ in range(4):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        px(s, x, y, shade(base, 1.1))
    return s


def _tile_noise(seed: int, cells: int = 4) -> List[List[float]]:
    """生成环绕值噪声网格（网格首尾相接，可无缝平铺）。"""
    rng = random.Random(seed)
    return [[rng.random() for _ in range(cells)] for _ in range(cells)]


def _smooth_noise(grid: List[List[float]], x: float, y: float) -> float:
    """双线性插值 + smoothstep。

    x / y 为连续坐标（不必在 [0,1) 内）：网格按取模索引，
    因此可以采样任意大范围而不断缝，同时保持周期连续。
    """
    n = len(grid)
    fx, fy = x * n, y * n
    x0, y0 = int(fx) % n, int(fy) % n
    x1, y1 = (x0 + 1) % n, (y0 + 1) % n
    tx, ty = fx - int(fx), fy - int(fy)
    tx = tx * tx * (3 - 2 * tx)
    ty = ty * ty * (3 - 2 * ty)
    v00 = grid[y0][x0]
    v10 = grid[y0][x1]
    v01 = grid[y1][x0]
    v11 = grid[y1][x1]
    return (v00 * (1 - tx) * (1 - ty) + v10 * tx * (1 - ty)
            + v01 * (1 - tx) * ty + v11 * tx * ty)


class _ColorTable:
    """二维颜色表（按像素索引），用于加速水面生成。"""

    __slots__ = ("width", "height", "rows")

    def __init__(self, width: int, height: int, rows: List[List]) -> None:
        self.width = width
        self.height = height
        self.rows = rows


# 噪声网格（固定种子，保证每次运行一致）
_WATER_NOISE_A = _tile_noise(20260311, 48)
_WATER_NOISE_B = _tile_noise(77123, 96)

# 一个瓦片跨越多少噪声格（越小 → 纹理越大越舒缓）
WAVE_SCALE = 0.22


def _water_color(val: float):
    """把噪声值映射为水色（None 表示保持底色）。"""
    base = PALETTE["water"]
    if val > 0.72:
        return mix(base, PALETTE["water_pale"], 0.55)
    if val > 0.60:
        return mix(base, PALETTE["water_pale"], 0.28)
    if val < 0.26:
        return mix(base, PALETTE["water_deep"], 0.45)
    if val < 0.38:
        return mix(base, PALETTE["water_deep"], 0.22)
    return None


def water_surface_at(tx: int, ty: int) -> pygame.Surface:
    """按世界坐标生成水瓦片（**静态**，生成后永久缓存）。

    * 纹理由整张地图尺度的噪声决定 → 整片水域连续、无重复花纹、无接缝
    * 每块瓦片只计算一次 → 运行时零开销
    * 水的动势由叠加的移动高光表现（见 make_glint）
    """
    s = new_surface(TILE, TILE)
    base = PALETTE["water"]
    rect(s, 0, 0, TILE, TILE, base)

    px0 = tx * TILE
    py0 = ty * TILE
    for y in range(TILE):
        v = (py0 + y) / TILE * WAVE_SCALE
        for x in range(TILE):
            u = (px0 + x) / TILE * WAVE_SCALE
            a = _smooth_noise(_WATER_NOISE_A, u, v)
            b = _smooth_noise(_WATER_NOISE_B, u * 2.0, v * 2.0)
            c = _water_color(a * 0.68 + b * 0.32)
            if c is not None:
                px(s, x, y, c)
    return s


def make_glint() -> pygame.Surface:
    """水面反光：柔和的十字/斜线高光。"""
    s = new_surface(7, 7)
    for r, a in ((2, 90), (1, 140)):
        pygame.draw.circle(s, (255, 252, 232, a), (3, 3), r)
    s.set_alpha(190)
    return s


def tile_water(frame: int) -> pygame.Surface:
    """单张水瓦片（通用版本，不含世界坐标）。"""
    return water_surface_at(0, 0)


def tile_cave() -> pygame.Surface:
    """矿洞地面：深色岩层，带碎石与裂隙。"""
    rng = random.Random(9182)
    s = new_surface(TILE, TILE)
    base = (104, 98, 112)
    rect(s, 0, 0, TILE, TILE, base)
    # 岩层纹理
    for _ in range(14):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        px(s, x, y, shade(base, 1.14))
    for _ in range(10):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        px(s, x, y, shade(base, 0.84))
    # 裂隙
    for _ in range(2):
        x = rng.randrange(1, TILE - 1)
        y = rng.randrange(1, TILE - 4)
        for k in range(rng.randint(3, 6)):
            px(s, x, y + k, shade(base, 0.7))
            if rng.random() < 0.4:
                x += rng.choice((-1, 0, 1))
    # 小碎石
    for _ in range(3):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        px(s, x, y, shade(base, 1.3))
        px(s, x + 1, y, shade(base, 1.16))
    return s


def tile_cave_wall() -> pygame.Surface:
    """矿洞岩壁：粗糙的深色岩块。"""
    rng = random.Random(4481)
    s = new_surface(TILE, TILE)
    base = (74, 70, 86)
    rect(s, 0, 0, TILE, TILE, base)
    # 大块岩石分割
    for _ in range(6):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        w = rng.randint(3, 7)
        h = rng.randint(3, 6)
        c = shade(base, rng.uniform(0.86, 1.24))
        rect(s, x, y, w, h, c)
        rect(s, x, y, w, 1, shade(c, 1.16))
        rect(s, x, y + h - 1, w, 1, shade(c, 0.8))
    for _ in range(12):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        px(s, x, y, shade(base, 0.72))
    return s


def tile_stone() -> pygame.Surface:
    """石板地：暖灰色石块铺装，用于广场。"""
    rng = random.Random(555)
    s = new_surface(TILE, TILE)
    base = (176, 172, 166)
    rect(s, 0, 0, TILE, TILE, base)
    # 石块缝隙
    for y in (0, 8):
        rect(s, 0, y, TILE, 1, shade(base, 0.86))
    for x in (0, 8):
        rect(s, x, 0, 1, TILE, shade(base, 0.9))
    # 石块表面颗粒与高光
    for _ in range(10):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        px(s, x, y, shade(base, 1.09))
    for _ in range(6):
        x, y = rng.randrange(TILE), rng.randrange(TILE)
        px(s, x, y, shade(base, 0.93))
    # 每隔几块加一块暖色调石板，避免过于单调
    if rng.random() < 0.3:
        for x in range(TILE):
            for y in range(TILE):
                if (x + y) % 3 == 0:
                    px(s, x, y, mix(base, PALETTE["sand"], 0.18))
    return s


def tile_floor() -> pygame.Surface:
    """室内木地板（横向板条）。"""
    s = new_surface(TILE, TILE)
    base = PALETTE["wood"]
    rect(s, 0, 0, TILE, TILE, base)
    for y in range(0, TILE, 8):
        rect(s, 0, y, TILE, 1, shade(base, 0.72))
    for x in range(0, TILE, 8):
        rect(s, x, 0, 1, TILE, shade(base, 0.88))
    return s


def tile_farmland(dry: bool = True) -> pygame.Surface:
    s = new_surface(TILE, TILE)
    base = PALETTE["soil"] if dry else PALETTE["soil_wet"]
    rect(s, 0, 0, TILE, TILE, base)
    for y in range(2, TILE, 4):
        rect(s, 0, y, TILE, 2, shade(base, 0.82 if dry else 0.9))
    return s


def tile_wood_wall() -> pygame.Surface:
    s = new_surface(TILE, TILE)
    base = PALETTE["wood_dark"]
    rect(s, 0, 0, TILE, TILE, base)
    for x in range(0, TILE, 4):
        rect(s, x, 0, 1, TILE, shade(base, 0.86))
    rect(s, 0, 0, TILE, 1, shade(base, 1.2))
    return s


# --------------------------------------------------------------------------
# 角色
# --------------------------------------------------------------------------
CHAR_W, CHAR_H = 16, 24


def make_character_frames(pal: Dict[str, Color], facing: str,
                         n_frames: int = 4) -> List[pygame.Surface]:
    """
    生成一个角色的行走帧。
    facing: "down" | "up" | "side"
    极简风格：圆头 + 简单体块 + 四肢摆动。
    """
    hair = pal.get("hair", PALETTE["wood_dark"])
    skin = pal.get("skin", (238, 200, 172))
    top = pal.get("top", PALETTE["leaf"])
    bottom = pal.get("bottom", PALETTE["stone_dark"])
    ink = PALETTE["ink"]

    frames: List[pygame.Surface] = []
    for f in range(n_frames):
        s = new_surface(CHAR_W, CHAR_H)
        bob = 0 if f % 2 == 0 else 1          # 上下微弹
        leg = -1 if f % 2 == 0 else 1        # 腿部摆动
        arm = 1 if f % 2 == 0 else -1

        top_y = 9 + bob
        # 腿
        lx = 5 if facing != "side" else 6
        rx = 9 if facing != "side" else 7
        rect(s, lx, top_y + 8, 3, 5 + max(0, leg), bottom)
        rect(s, rx, top_y + 8, 3, 5 + max(0, -leg), bottom)
        # 鞋
        rect(s, lx, top_y + 12 + max(0, leg), 3, 2, ink)
        rect(s, rx, top_y + 12 + max(0, -leg), 3, 2, ink)

        # 躯干
        if facing == "side":
            rect(s, 5, top_y, 6, 9, top)
        else:
            rect(s, 4, top_y, 8, 9, top)
        rect(s, 4, top_y + 8, 8, 1, shade(top, 0.8))

        # 手臂
        if facing == "side":
            rect(s, 9, top_y + 1 + arm, 2, 6, top)
            px(s, 10, top_y + 7 + arm, skin)
        else:
            rect(s, 2, top_y + 1 + arm, 2, 6, top)
            rect(s, 12, top_y + 1 - arm, 2, 6, top)
            px(s, 2, top_y + 7 + arm, skin)
            px(s, 13, top_y + 7 - arm, skin)

        # 头
        hy = 2 + bob
        ellipse(s, 8, hy + 4, 5, 5, skin)
        # 头发
        if facing == "up":
            ellipse(s, 8, hy + 3, 5.4, 5, hair)
            rect(s, 3, hy + 2, 10, 4, hair)
        elif facing == "side":
            ellipse(s, 7, hy + 3, 5, 4.6, hair)
            rect(s, 4, hy + 1, 7, 5, hair)
        else:
            ellipse(s, 8, hy + 3, 5.4, 4.8, hair)
            rect(s, 3, hy + 1, 10, 4, hair)
            # 刘海
            rect(s, 4, hy + 5, 8, 2, hair)

        # 面部
        if facing == "down":
            px(s, 6, hy + 5, ink)
            px(s, 10, hy + 5, ink)
            px(s, 8, hy + 7, shade(skin, 0.82))
        elif facing == "side":
            px(s, 9, hy + 5, ink)

        outline(s)
        frames.append(s)
    return frames


# --------------------------------------------------------------------------
# 工具 / 道具图标
# --------------------------------------------------------------------------
def make_tool_icon(kind: str) -> pygame.Surface:
    s = new_surface(TILE, TILE)
    wood = PALETTE["wood"]
    metal = PALETTE["stone"]
    ink = PALETTE["ink"]
    if kind == "hoe":
        rect(s, 7, 3, 2, 10, wood)
        rect(s, 4, 2, 7, 2, metal)
        rect(s, 3, 3, 2, 3, metal)
    elif kind == "can":
        rect(s, 4, 5, 8, 7, PALETTE["water_pale"])
        rect(s, 9, 3, 5, 2, metal)
        rect(s, 4, 5, 8, 1, mix(PALETTE["water_pale"], PALETTE["ink"], 0.25))
        rect(s, 5, 12, 2, 2, metal)
    elif kind == "axe":
        rect(s, 7, 4, 2, 10, wood)
        rect(s, 9, 2, 4, 6, metal)
        rect(s, 12, 3, 2, 4, shade(metal, 0.8))
    elif kind == "pickaxe":
        rect(s, 7, 5, 2, 9, wood)
        rect(s, 3, 2, 10, 2, metal)
        rect(s, 3, 3, 2, 2, shade(metal, 0.8))
        rect(s, 11, 3, 2, 2, shade(metal, 0.8))
    elif kind == "sword":
        rect(s, 7, 1, 2, 11, PALETTE["water_pale"])
        rect(s, 5, 12, 6, 2, PALETTE["gold"])
        rect(s, 7, 14, 2, 2, PALETTE["wood_dark"])
    elif kind == "rod":
        rect(s, 4, 13, 10, 1, wood)
        px(s, 13, 8, PALETTE["ink"])
        px(s, 13, 9, PALETTE["water_pale"])
    elif kind == "scythe":
        rect(s, 7, 4, 2, 10, wood)
        for i in range(6):
            px(s, 9 + i // 2, 3 - i // 3, PALETTE["stone"])
    outline(s)
    return s


CROP_ART: Dict[str, List[pygame.Surface]] = {}


def make_crop_stage(crop: str, stage: int, total: int) -> pygame.Surface:
    """按阶段绘制作物幼苗 → 成熟。"""
    s = new_surface(TILE, TILE)
    grow = stage / max(1, total - 1)
    stem = PALETTE["leaf_dark"]
    leaf = PALETTE["leaf"]
    ink = PALETTE["ink"]
    h = int(2 + grow * 9)
    rect(s, 7, TILE - 1 - h, 2, h, stem)
    # 叶片数量随生长增加
    for i in range(1 + int(grow * 3)):
        y = TILE - 1 - h + i * 2
        if y < 2:
            continue
        side = -1 if i % 2 == 0 else 1
        rect(s, 7 + side * 2, y, 2, 2, leaf)
        rect(s, 7 + side * 3, y, 1, 2, leaf)
    # 成熟果实
    if grow > 0.75:
        fc = PALETTE["gold"] if crop in ("pumpkin", "corn", "starfruit") else PALETTE["rose"]
        if crop == "pumpkin":
            ellipse(s, 8, TILE - 5, 4, 4, fc)
            rect(s, 8, TILE - 9, 1, 2, stem)
        elif crop == "melon":
            ellipse(s, 8, TILE - 5, 4, 3, PALETTE["leaf_pale"])
        else:
            ellipse(s, 6, TILE - 6, 2, 2, fc)
            ellipse(s, 10, TILE - 7, 2, 2, fc)
    outline(s)
    return s


def make_seed_packet(crop: str) -> pygame.Surface:
    """种子包：牛皮纸袋 + 顶部彩色封条 + 中央作物剪影。"""
    s = new_surface(TILE, TILE)
    paper = PALETTE["paper_warm"]
    rect(s, 3, 2, 10, 13, paper)
    rect(s, 3, 2, 10, 3, mix(paper, PALETTE["wood_dark"], 0.35))  # 封条
    rect(s, 3, 12, 10, 3, mix(paper, PALETTE["wood_dark"], 0.22))  # 底折
    rect(s, 3, 2, 1, 13, mix(paper, PALETTE["ink"], 0.22))
    rect(s, 12, 2, 1, 13, mix(paper, PALETTE["ink"], 0.12))
    # 中央：作物专属配色的小图标
    cc = {
        "turnip": (226, 214, 226), "potato": (198, 158, 104),
        "cauliflower": (242, 238, 224), "kale": (96, 142, 92),
        "melon": (128, 178, 106), "pumpkin": (226, 142, 62),
        "corn": (238, 202, 96), "starfruit": (238, 214, 96),
        "pomegranate": (188, 74, 92),
    }.get(crop, PALETTE["leaf"])
    if crop == "pumpkin":
        ellipse(s, 8, 9, 4, 4, cc)
        rect(s, 7, 4, 2, 2, PALETTE["leaf_dark"])
    elif crop == "corn":
        ellipse(s, 8, 9, 2.5, 4, cc)
        rect(s, 8, 5, 1, 2, PALETTE["leaf_dark"])
    elif crop == "melon":
        ellipse(s, 8, 9, 4.5, 3.5, cc)
        for i in range(3):
            px(s, 6 + i * 2, 8, PALETTE["leaf_dark"])
    elif crop == "cauliflower":
        ellipse(s, 8, 8, 3.5, 3.5, cc)
        rect(s, 7, 11, 2, 3, PALETTE["leaf_dark"])
    else:
        ellipse(s, 8, 9, 3.5, 3.5, cc)
        px(s, 7, 5, PALETTE["leaf_dark"])
        px(s, 9, 6, PALETTE["leaf_dark"])
    outline(s)
    return s


def make_crop_icon(crop: str) -> pygame.Surface:
    """成熟作物的收获图标：轮廓分明、带高光与叶柄。"""
    s = new_surface(TILE, TILE)
    ink = PALETTE["ink"]
    cc = {
        "turnip": (232, 222, 234), "potato": (200, 160, 106),
        "cauliflower": (244, 240, 228), "kale": (104, 152, 96),
        "melon": (132, 182, 110), "pumpkin": (228, 146, 66),
        "corn": (240, 206, 100), "starfruit": (240, 218, 100),
        "pomegranate": (190, 78, 96),
    }.get(crop, PALETTE["leaf"])
    stem = PALETTE["leaf_dark"]

    if crop == "pumpkin":
        ellipse(s, 8, 9, 5, 4.5, cc)
        for dx in (-2, 2):
            pygame.draw.arc(s, shade(cc, 0.8), pygame.Rect(8 + dx * 2 - 1, 4, 2, 11),
                            0, math.pi, 1)
        rect(s, 7, 3, 2, 2, stem)
        px(s, 5, 7, shade(cc, 1.25))
    elif crop == "corn":
        ellipse(s, 8, 8, 2.5, 5, cc)
        for i in range(4):
            px(s, 6, 6 + i * 2, shade(cc, 0.75))
            px(s, 9, 7 + i * 2, shade(cc, 1.2))
        rect(s, 8, 3, 1, 2, stem)
    elif crop == "melon":
        ellipse(s, 8, 9, 5, 4, cc)
        for i in (-2, 0, 2):
            px(s, 8 + i, 6, stem)
            px(s, 8 + i, 12, stem)
        px(s, 6, 7, shade(cc, 1.3))
    elif crop == "cauliflower":
        ellipse(s, 8, 7, 4, 3.5, cc)
        ellipse(s, 5, 9, 2.5, 2, cc)
        ellipse(s, 11, 9, 2.5, 2, cc)
        rect(s, 6, 11, 4, 3, stem)
        px(s, 6, 6, (255, 255, 255))
    elif crop == "starfruit":
        pts = [(8, 3), (10, 7), (14, 8), (10, 9), (8, 14), (6, 9), (2, 8), (6, 7)]
        pygame.draw.polygon(s, cc, pts)
        pygame.draw.polygon(s, shade(cc, 1.22), [(8, 3), (10, 7), (8, 8), (6, 7)])
        px(s, 8, 8, shade(cc, 0.8))
    elif crop == "pomegranate":
        ellipse(s, 8, 9, 4.5, 4.5, cc)
        rect(s, 7, 3, 2, 2, stem)
        px(s, 6, 7, shade(cc, 1.3))
        px(s, 9, 10, shade(cc, 0.75))
    elif crop == "potato":
        ellipse(s, 8, 9, 5, 3.5, cc)
        px(s, 6, 8, shade(cc, 0.78))
        px(s, 10, 11, shade(cc, 0.78))
        px(s, 7, 7, shade(cc, 1.2))
    elif crop == "turnip":
        ellipse(s, 8, 10, 4, 3.5, cc)
        pygame.draw.polygon(s, cc, [(4, 9), (12, 9), (8, 15)])
        px(s, 8, 4, stem)
        px(s, 6, 5, stem)
        px(s, 10, 5, stem)
        px(s, 6, 11, shade(cc, 1.2))
    elif crop == "kale":
        ellipse(s, 8, 9, 5, 4, cc)
        for a in range(0, 360, 60):
            r = 3
            px(s, int(8 + r * math.cos(math.radians(a))),
               int(9 + r * math.sin(math.radians(a))), shade(cc, 0.75))
        px(s, 8, 3, stem)
    outline(s)
    return s


# --------------------------------------------------------------------------
# 装备图标
# --------------------------------------------------------------------------
# 每件装备按所属槽位画一个简化的剪影，配上等级色
GEAR_ICON_COLORS = {
    "straw_hat": ((214, 190, 128), "hat"),
    "wide_hat": ((196, 172, 116), "hat"),
    "miner_helm": ((168, 178, 190), "hat"),
    "linen_shirt": ((206, 196, 174), "shirt"),
    "hunter_coat": ((132, 118, 92), "shirt"),
    "cloth_pants": ((162, 150, 132), "pants"),
    "sturdy_boots": ((126, 100, 74), "boots"),
    "straw_sandals": ((196, 176, 132), "boots"),
    "rope_belt": ((198, 176, 128), "trinket"),
    "copper_ring": ((206, 126, 74), "trinket"),
    "iron_bracer": ((150, 148, 156), "trinket"),
    "gem_pendant": ((150, 116, 186), "trinket"),
}


def _draw_gear_icon(s: pygame.Surface, kind: str) -> None:
    """在 16×16 的图标表面上画一件装备。"""
    base, slot = GEAR_ICON_COLORS[kind]
    dark = shade(base, 0.72)
    light = shade(base, 1.22)
    if slot == "hat":
        # 帽檐 + 帽冠
        pygame.draw.polygon(s, base, [(8, 3), (12, 8), (4, 8)])
        rect(s, 2, 8, 12, 2, dark)
        px(s, 8, 4, light)
    elif slot == "shirt":
        # 衣身 + 两只袖子
        pygame.draw.polygon(s, base, [(5, 4), (11, 4), (12, 13), (4, 13)])
        pygame.draw.polygon(s, dark, [(2, 6), (5, 5), (5, 8), (2, 9)])
        pygame.draw.polygon(s, dark, [(11, 5), (14, 6), (14, 9), (11, 8)])
        rect(s, 4, 13, 8, 1, dark)
    elif slot == "pants":
        rect(s, 4, 3, 8, 4, base)
        rect(s, 4, 7, 3, 6, base)
        rect(s, 9, 7, 3, 6, base)
        rect(s, 4, 12, 3, 1, dark)
        rect(s, 9, 12, 3, 1, dark)
        rect(s, 4, 3, 8, 1, light)
    elif slot == "boots":
        # 靴筒 + 鞋底
        rect(s, 5, 4, 4, 6, base)
        pygame.draw.polygon(s, base, [(5, 10), (9, 10), (12, 12), (5, 12)])
        rect(s, 5, 12, 7, 1, dark)
        px(s, 6, 5, light)
    else:
        # 饰品：小坠子 + 环
        ellipse(s, 8, 6, 3, 3, base)
        ellipse(s, 7, 5, 1, 1, light)
        rect(s, 7, 9, 2, 3, dark)


def make_item_icon(kind: str, seed: int = 0) -> pygame.Surface:
    """通用物品图标：矿物 / 采集物 / 鱼 / 食物 / 建材 / 装备。"""
    s = new_surface(TILE, TILE)

    if kind == "coal":
        pts = [(4, 9), (7, 4), (12, 5), (14, 10), (10, 14), (5, 13)]
        pygame.draw.polygon(s, (52, 48, 56), pts)
        pygame.draw.polygon(s, (86, 82, 90), [(7, 4), (12, 5), (9, 9), (4, 9)])
        px(s, 11, 11, (34, 32, 38))
    elif kind in ("copper_ore", "iron_ore", "gold_ore"):
        base = {"copper_ore": (206, 126, 74), "iron_ore": (156, 138, 120),
                "gold_ore": (234, 192, 100)}[kind]
        pygame.draw.polygon(s, shade(base, 0.55),
                            [(3, 10), (6, 4), (11, 3), (14, 8), (13, 13), (6, 14)])
        for gx, gy, r in [(7, 6, 2), (10, 9, 2), (6, 11, 1)]:
            ellipse(s, gx, gy, r, r, base)
            px(s, int(gx) - 1, int(gy) - 1, shade(base, 1.3))
    elif kind in ("quartz", "amethyst", "topaz", "emerald", "diamond"):
        cc = {"quartz": (232, 236, 242), "amethyst": (156, 122, 192),
              "topaz": (232, 184, 96), "emerald": (100, 182, 128),
              "diamond": (204, 232, 244)}[kind]
        if kind == "diamond":
            pygame.draw.polygon(s, cc, [(8, 2), (13, 7), (8, 15), (3, 7)])
            pygame.draw.polygon(s, shade(cc, 1.18), [(8, 2), (13, 7), (8, 7)])
            pygame.draw.polygon(s, shade(cc, 0.75), [(3, 7), (8, 7), (8, 15)])
            px(s, 7, 5, (255, 255, 255))
        else:
            pygame.draw.polygon(s, cc, [(8, 2), (11, 6), (11, 13), (8, 15),
                                        (5, 13), (5, 6)])
            pygame.draw.polygon(s, shade(cc, 1.2), [(8, 2), (8, 15), (5, 13), (5, 6)])
            pygame.draw.polygon(s, shade(cc, 0.78), [(8, 2), (11, 6), (11, 13), (8, 15)])
    elif kind in ("anchovy", "bream", "carp", "catfish", "rainbow_trout",
                  "sturgeon", "legend"):
        body = {"anchovy": (196, 204, 210), "bream": (204, 192, 212),
                "carp": (206, 162, 110), "catfish": (124, 108, 96),
                "rainbow_trout": (132, 196, 202), "sturgeon": (150, 152, 136),
                "legend": (232, 202, 100)}[kind]
        ellipse(s, 9, 9, 5, 3.4, body)
        pygame.draw.polygon(s, shade(body, 0.72), [(4, 9), (1, 6), (1, 12)])
        pygame.draw.polygon(s, shade(body, 1.12), [(8, 6), (10, 3), (12, 6)])
        pygame.draw.polygon(s, shade(body, 0.85), [(8, 12), (10, 15), (11, 12)])
        px(s, 12, 8, (255, 255, 255))
        px(s, 12, 8, (30, 28, 34))
        for i in range(3):
            px(s, 7 + i * 2, 10, shade(body, 0.82))
    elif kind in ("bread", "salad", "coffee", "field_snack"):
        if kind == "bread":
            ellipse(s, 8, 9, 5, 4, (204, 154, 88))
            pygame.draw.polygon(s, shade((204, 154, 88), 1.15),
                                [(3, 8), (6, 3), (10, 3), (13, 8), (13, 11)])
            for i in range(3):
                rect(s, 5 + i * 2, 5, 1, 4, shade((204, 154, 88), 0.72))
        elif kind == "salad":
            ellipse(s, 8, 11, 5.5, 3.5, (250, 248, 244))
            ellipse(s, 6, 8, 3, 2.2, PALETTE["leaf"])
            ellipse(s, 10, 8, 3, 2.2, PALETTE["leaf_pale"])
            ellipse(s, 8, 6, 2, 1.6, PALETTE["leaf"])
            px(s, 9, 9, PALETTE["rose"])
            px(s, 6, 10, PALETTE["amber"])
        elif kind == "coffee":
            ellipse(s, 7, 9, 4.5, 4.5, (248, 246, 240))
            ellipse(s, 7, 9, 3, 3, (92, 64, 46))
            px(s, 6, 8, (140, 104, 78))
            pygame.draw.arc(s, (248, 246, 240), pygame.Rect(9, 6, 6, 7),
                            -1.2, 1.2, 2)
        else:
            pygame.draw.polygon(s, (204, 154, 88), [(2, 10), (8, 6), (14, 10)])
            rect(s, 3, 10, 10, 2, PALETTE["leaf"])
            rect(s, 3, 12, 10, 2, PALETTE["rose"])
            pygame.draw.polygon(s, shade((204, 154, 88), 1.1),
                                [(2, 10), (8, 6), (14, 10)])
    elif kind in ("chest", "furnace", "scarecrow", "sprinkler", "kitchen",
                  "preserves_jar"):
        if kind == "chest":
            rect(s, 1, 5, 14, 9, PALETTE["wood"])
            rect(s, 1, 5, 14, 3, shade(PALETTE["wood"], 1.2))
            rect(s, 1, 8, 14, 1, PALETTE["wood_dark"])
            rect(s, 6, 7, 4, 4, PALETTE["gold"])
            px(s, 8, 9, PALETTE["ink"])
        elif kind == "furnace":
            rect(s, 3, 2, 10, 12, PALETTE["stone_dark"])
            rect(s, 3, 2, 10, 2, shade(PALETTE["stone_dark"], 1.35))
            rect(s, 5, 7, 6, 6, (60, 44, 40))
            pygame.draw.polygon(s, PALETTE["amber"], [(8, 8), (10, 12), (6, 12)])
            pygame.draw.polygon(s, PALETTE["gold"], [(8, 10), (9, 12), (7, 12)])
            rect(s, 4, 3, 2, 2, PALETTE["stone"])
            rect(s, 10, 3, 2, 2, PALETTE["stone"])
        elif kind == "scarecrow":
            rect(s, 7, 5, 2, 10, PALETTE["wood"])
            rect(s, 2, 6, 12, 2, PALETTE["wood_dark"])
            ellipse(s, 8, 3, 4, 3.5, PALETTE["gold"])
            rect(s, 5, 1, 6, 2, PALETTE["gold"])
            rect(s, 6, 8, 4, 4, PALETTE["amber"])
            px(s, 6, 9, PALETTE["ink"])
            px(s, 9, 9, PALETTE["ink"])
        elif kind == "sprinkler":
            rect(s, 6, 8, 4, 7, PALETTE["stone"])
            rect(s, 6, 8, 4, 1, shade(PALETTE["stone"], 1.3))
            ellipse(s, 8, 6, 4.5, 2, PALETTE["water_pale"])
            for dx, dy in [(-5, -3), (5, -3), (-6, 0), (6, 0)]:
                px(s, 8 + dx, 6 + dy, PALETTE["water_pale"])
                px(s, 8 + dx, 5 + dy, PALETTE["water_pale"])
        elif kind == "kitchen":
            rect(s, 2, 4, 12, 10, PALETTE["paper"])
            rect(s, 2, 4, 12, 2, PALETTE["stone_dark"])
            rect(s, 3, 8, 10, 5, PALETTE["stone"])
            rect(s, 5, 9, 3, 3, PALETTE["ink_soft"])
            px(s, 10, 10, PALETTE["amber"])
        else:
            rect(s, 5, 5, 6, 9, PALETTE["water_pale"])
            rect(s, 4, 3, 8, 2, PALETTE["stone"])
            rect(s, 4, 3, 8, 1, shade(PALETTE["stone"], 1.3))
            ellipse(s, 8, 9, 2, 2, PALETTE["rose"])
            px(s, 6, 7, (255, 255, 255))
    elif kind == "wood":
        rect(s, 2, 9, 12, 3, PALETTE["wood"])
        rect(s, 2, 9, 12, 1, shade(PALETTE["wood"], 1.25))
        rect(s, 2, 4, 12, 3, PALETTE["wood"])
        rect(s, 2, 4, 12, 1, shade(PALETTE["wood"], 1.25))
        ellipse(s, 13, 10, 1.4, 1.4, shade(PALETTE["wood"], 0.7))
        ellipse(s, 13, 5, 1.4, 1.4, shade(PALETTE["wood"], 0.7))
    elif kind == "stone":
        ellipse(s, 7, 10, 4, 3, PALETTE["stone"])
        ellipse(s, 10, 6, 3, 2.5, shade(PALETTE["stone"], 1.12))
        px(s, 6, 10, shade(PALETTE["stone"], 0.8))
    elif kind == "sap":
        ellipse(s, 8, 9, 3.5, 4.5, (206, 168, 96))
        ellipse(s, 7, 7, 1.5, 2, (238, 208, 140))
        px(s, 8, 4, PALETTE["leaf_dark"])
    elif kind == "sapling":
        # 树苗：小苗 + 土堆
        ellipse(s, 8, 13, 5, 2, PALETTE["soil"])
        rect(s, 7, 6, 2, 7, PALETTE["leaf_dark"])
        ellipse(s, 4, 7, 3, 2, PALETTE["leaf"])
        ellipse(s, 11, 5, 3, 2.4, PALETTE["leaf"])
        px(s, 5, 6, PALETTE["leaf_pale"])
    elif kind == "fiber":
        # 纤维：一小束草绳
        for i in range(4):
            x = 4 + i * 2
            rect(s, x, 6 + (i % 2), 1, 8, (198, 176, 124))
        rect(s, 3, 9, 10, 2, PALETTE["wood_dark"])
        px(s, 5, 5, (222, 206, 160))
    elif kind in GEAR_ICON_COLORS:
        _draw_gear_icon(s, kind)
    else:
        spec = {
            "wild_horseyhair": ((122, 168, 96), "grass"),
            "spice_berry": ((196, 78, 92), "berry"),
            "grape": ((132, 88, 156), "berry"),
            "sweet_pea": ((232, 154, 196), "berry"),
            "common_mushroom": ((208, 178, 152), "mushroom"),
            "blackberry": ((84, 62, 100), "berry"),
            "hazelnut": ((176, 136, 88), "nut"),
            "leek": ((146, 192, 122), "leaf"),
            "dandelion": ((238, 202, 84), "flower"),
            "daffodil": ((240, 210, 96), "flower"),
            "chicory": ((132, 156, 212), "flower"),
            "lemon": ((238, 202, 88), "fruit"),
            "clementine": ((232, 142, 72), "fruit"),
        }.get(kind, (PALETTE["leaf"], "berry"))
        base, style = spec
        if style == "berry":
            ellipse(s, 8, 10, 3.5, 3.5, base)
            ellipse(s, 6, 7, 2.2, 2.2, base)
            ellipse(s, 10, 7, 2.2, 2.2, shade(base, 1.12))
            px(s, 6, 8, shade(base, 1.35))
            px(s, 8, 4, PALETTE["leaf_dark"])
        elif style == "flower":
            rect(s, 8, 8, 1, 6, PALETTE["leaf_dark"])
            px(s, 6, 11, PALETTE["leaf"])
            px(s, 10, 12, PALETTE["leaf"])
            for dx, dy in [(0, -3), (3, 0), (0, 3), (-3, 0), (2, -2), (-2, 2)]:
                px(s, 8 + dx, 6 + dy, base)
            px(s, 8, 6, PALETTE["gold"])
        elif style == "mushroom":
            rect(s, 7, 9, 3, 5, (232, 224, 208))
            ellipse(s, 8, 8, 5, 3.2, base)
            px(s, 6, 7, (248, 242, 232))
            px(s, 10, 8, shade(base, 0.82))
        elif style == "nut":
            ellipse(s, 8, 9, 3.6, 4, base)
            rect(s, 7, 4, 3, 2, PALETTE["wood_dark"])
            px(s, 6, 8, shade(base, 1.25))
        elif style == "leaf":
            for i in range(5):
                x = 4 + i * 2
                h = 5 + (i % 3) * 2
                rect(s, x, 14 - h, 2, h, base if i % 2 else shade(base, 0.85))
            rect(s, 7, 3, 1, 11, PALETTE["leaf_dark"])
        elif style == "fruit":
            ellipse(s, 8, 9, 4.2, 3.6, base)
            px(s, 6, 8, shade(base, 1.3))
            px(s, 8, 4, PALETTE["leaf_dark"])
            px(s, 10, 5, PALETTE["leaf"])
        else:
            for i in range(4):
                x = 5 + i * 2
                h = 4 + (i % 3) * 3
                rect(s, x, 13 - h, 1, h, base)
                px(s, x, 13 - h - 1, shade(base, 1.3))

    outline(s)
    return s


def make_tree(seed: int, kind: str = "oak") -> pygame.Surface:
    """返回带透明边缘的树（树干 + 树冠），2.5D 中按 Y 排序。"""
    rng = random.Random(seed)
    W, H = 40, 56
    s = new_surface(W, H)
    trunk = PALETTE["wood"]
    trunk_d = PALETTE["wood_dark"]

    if kind == "pine":
        leaf, leaf_d = PALETTE["leaf_dark"], shade(PALETTE["leaf_dark"], 0.78)
        for i, (w, y) in enumerate([(22, 14), (17, 24), (12, 34), (7, 44)]):
            pygame.draw.polygon(s, leaf, [(W // 2 - w // 2, y), (W // 2 + w // 2, y),
                                          (W // 2, y - 12)])
            pygame.draw.polygon(s, leaf_d, [(W // 2, y - 12), (W // 2 + w // 2, y),
                                            (W // 2, y)])
        rect(s, W // 2 - 2, 46, 4, 10, trunk)
    else:
        leaf, leaf_d = PALETTE["leaf"], PALETTE["leaf_dark"]
        rect(s, W // 2 - 3, 36, 6, 20, trunk)
        rect(s, W // 2 - 3, 36, 2, 20, shade(trunk, 1.15))
        rect(s, W // 2 - 6, 40, 12, 3, trunk_d)
        # 冠层：三团叠加
        ellipse(s, W // 2, 22, 15, 12, leaf)
        ellipse(s, W // 2 - 8, 28, 9, 7, leaf)
        ellipse(s, W // 2 + 8, 28, 9, 7, leaf)
        ellipse(s, W // 2, 16, 11, 9, leaf)
        # 阴影面
        ellipse(s, W // 2 + 6, 30, 7, 6, leaf_d)
        # 高光
        ellipse(s, W // 2 - 5, 16, 6, 4, PALETTE["leaf_pale"])
        # 果实
        if kind == "fruit":
            for _ in range(5):
                px(s, rng.randrange(8, 32), rng.randrange(12, 30), PALETTE["rose"])
    outline(s)
    return s


def make_rock(seed: int, ore: str = "") -> pygame.Surface:
    rng = random.Random(seed)
    s = new_surface(24, 20)
    base = PALETTE["stone"]
    pts = [(4, 18), (6, 7), (12, 2), (19, 8), (21, 18)]
    pygame.draw.polygon(s, base, pts)
    pygame.draw.polygon(s, shade(base, 0.78),
                        [(12, 2), (19, 8), (21, 18), (12, 18)])
    for _ in range(6):
        px(s, rng.randrange(5, 20), rng.randrange(6, 17), shade(base, 1.15))
    if ore:
        oc = {"coal": (58, 54, 60), "copper_ore": (196, 118, 72),
              "iron_ore": (146, 128, 112), "gold_ore": (226, 184, 96),
              "quartz": (226, 230, 236), "amethyst": (150, 116, 186),
              "topaz": (226, 178, 92), "emerald": (96, 176, 124),
              "diamond": (196, 226, 240)}.get(ore, PALETTE["gold"])
        for _ in range(4):
            px(s, rng.randrange(6, 19), rng.randrange(6, 16), oc)
            px(s, rng.randrange(6, 19), rng.randrange(6, 16), shade(oc, 1.2))
    outline(s)
    return s


def make_bush(seed: int, has_berry: bool = False) -> pygame.Surface:
    rng = random.Random(seed)
    s = new_surface(22, 18)
    leaf = PALETTE["leaf"]
    ellipse(s, 11, 12, 8, 6, leaf)
    ellipse(s, 6, 14, 5, 4, leaf)
    ellipse(s, 16, 14, 5, 4, leaf)
    ellipse(s, 9, 8, 5, 3, PALETTE["leaf_pale"])
    ellipse(s, 15, 12, 5, 4, PALETTE["leaf_dark"])
    if has_berry:
        for _ in range(4):
            px(s, rng.randrange(5, 17), rng.randrange(8, 16), PALETTE["rose"])
    outline(s)
    return s


def make_weed(seed: int) -> pygame.Surface:
    rng = random.Random(seed)
    s = new_surface(14, 14)
    c = PALETTE["leaf_dark"]
    for i in range(4):
        x = 4 + i * 2
        h = 4 + rng.randrange(4)
        rect(s, x, 13 - h, 1, h, c)
        px(s, x, 13 - h - 1, PALETTE["leaf_pale"])
    outline(s)
    return s


# --------------------------------------------------------------------------
# 自然地貌：树桩 / 树苗 / 野花 / 倒木 / 芦苇 / 蘑菇 / 睡莲 / 巨石 / 蕨
# --------------------------------------------------------------------------
def make_stump(seed: int) -> pygame.Surface:
    """被砍倒后留下的树桩（带年轮）。"""
    rng = random.Random(seed)
    s = new_surface(20, 14)
    wood = PALETTE["wood"]
    wood_d = PALETTE["wood_dark"]
    # 树桩主体（上宽下窄）
    pygame.draw.polygon(s, wood, [(3, 4), (16, 4), (14, 13), (5, 13)])
    pygame.draw.polygon(s, wood_d, [(10, 4), (16, 4), (14, 13), (10, 13)])
    # 顶部年轮
    ellipse(s, 9, 4, 6, 2, shade(wood, 1.18))
    ellipse(s, 9, 4, 4, 1, shade(wood, 1.32))
    ellipse(s, 9, 4, 2, 1, shade(wood, 1.45))
    # 树皮纹
    for _ in range(4):
        px(s, rng.randrange(5, 14), rng.randrange(6, 12), shade(wood_d, 0.85))
    outline(s)
    return s


def make_sapling(stage: int) -> pygame.Surface:
    """树苗：0 芽 / 1 小苗 / 2 幼树。"""
    s = new_surface(16, 22)
    stem = PALETTE["leaf_dark"]
    if stage <= 0:
        # 刚冒芽：一小段茎 + 两片子叶
        rect(s, 7, 16, 2, 5, stem)
        ellipse(s, 5, 15, 3, 2, PALETTE["leaf_pale"])
        ellipse(s, 10, 15, 3, 2, PALETTE["leaf_pale"])
        px(s, 7, 15, PALETTE["leaf"])
    elif stage == 1:
        # 小苗：更高的茎 + 一对小叶
        rect(s, 7, 10, 2, 11, stem)
        ellipse(s, 4, 10, 4, 2, PALETTE["leaf"])
        ellipse(s, 11, 8, 4, 3, PALETTE["leaf"])
        ellipse(s, 5, 9, 2, 1, PALETTE["leaf_pale"])
    else:
        # 幼树：小树干 + 三团树冠
        rect(s, 7, 12, 3, 9, PALETTE["wood"])
        rect(s, 7, 12, 1, 9, shade(PALETTE["wood"], 1.15))
        ellipse(s, 8, 7, 6, 5, PALETTE["leaf"])
        ellipse(s, 4, 10, 4, 3, PALETTE["leaf"])
        ellipse(s, 12, 10, 4, 3, PALETTE["leaf_dark"])
        ellipse(s, 6, 5, 3, 2, PALETTE["leaf_pale"])
    outline(s)
    return s


def make_flower(seed: int) -> pygame.Surface:
    """野花：细茎 + 花瓣，颜色随机。"""
    rng = random.Random(seed)
    s = new_surface(12, 14)
    colors = [PALETTE["rose"], PALETTE["gold"], PALETTE["violet"],
              (226, 226, 240), (238, 168, 196)]
    c = colors[rng.randrange(len(colors))]
    rect(s, 5, 8, 1, 5, PALETTE["leaf_dark"])
    # 花瓣
    for dx, dy in ((0, -2), (-2, 0), (2, 0), (0, 2)):
        ellipse(s, 5 + dx * 0.7, 7 + dy * 0.7, 1.6, 1.6, c)
    ellipse(s, 5, 7, 1.2, 1.2, PALETTE["gold"])
    # 一片叶子
    ellipse(s, 7, 10, 2, 1, PALETTE["leaf"])
    outline(s)
    return s


def make_log(seed: int) -> pygame.Surface:
    """倒木：横躺的树干，带年轮断面与苔藓。"""
    rng = random.Random(seed)
    s = new_surface(30, 14)
    wood = PALETTE["wood"]
    wood_d = PALETTE["wood_dark"]
    pygame.draw.polygon(s, wood, [(2, 4), (27, 3), (27, 10), (2, 11)])
    pygame.draw.polygon(s, wood_d, [(2, 8), (27, 7), (27, 10), (2, 11)])
    # 断面年轮
    ellipse(s, 3, 7, 2, 3, shade(wood, 1.2))
    ellipse(s, 3, 7, 1, 1, shade(wood, 1.4))
    # 苔藓
    for _ in range(6):
        px(s, rng.randrange(5, 26), rng.randrange(3, 6), PALETTE["leaf_dark"])
    outline(s)
    return s


def make_reed(seed: int) -> pygame.Surface:
    """水边芦苇。"""
    rng = random.Random(seed)
    s = new_surface(14, 24)
    for i in range(4):
        x = 3 + i * 2
        h = 10 + rng.randrange(8)
        rect(s, x, 22 - h, 1, h, PALETTE["leaf_dark"])
        px(s, x, 21 - h, PALETTE["leaf_pale"])
        # 芦花
        ellipse(s, x, 21 - h, 1, 2, PALETTE["paper_dim"])
    outline(s)
    return s


def make_mushroom(seed: int) -> pygame.Surface:
    """林下蘑菇：一大一小。"""
    rng = random.Random(seed)
    s = new_surface(16, 14)
    cap = PALETTE["rose"] if rng.random() < 0.5 else (198, 138, 96)
    stem = PALETTE["paper_warm"]
    rect(s, 7, 9, 2, 4, stem)
    ellipse(s, 8, 9, 4, 3, cap)
    ellipse(s, 6, 8, 1, 1, shade(cap, 1.3))
    # 小蘑菇
    rect(s, 12, 11, 1, 2, stem)
    ellipse(s, 12, 11, 2, 1.5, cap)
    outline(s)
    return s


def make_lily(seed: int) -> pygame.Surface:
    """睡莲：浮在水面上的一朵花与圆叶。"""
    rng = random.Random(seed)
    s = new_surface(16, 12)
    ellipse(s, 6, 7, 5, 3, PALETTE["leaf_dark"])
    ellipse(s, 12, 8, 3, 2, PALETTE["leaf"])
    # 花
    c = PALETTE["rose"] if rng.random() < 0.6 else PALETTE["gold"]
    for dx, dy in ((0, -1), (-2, 0), (2, 0), (0, 1)):
        ellipse(s, 8 + dx, 5 + dy, 1.5, 1.5, c)
    ellipse(s, 8, 5, 1, 1, PALETTE["gold"])
    outline(s)
    return s


def make_boulder(seed: int) -> pygame.Surface:
    """巨石：比普通石头大，带苔藓。"""
    rng = random.Random(seed)
    s = new_surface(38, 30)
    base = shade(PALETTE["stone"], 0.92)
    pygame.draw.polygon(s, base, [(3, 28), (6, 12), (16, 3), (29, 8),
                                  (35, 20), (33, 28)])
    pygame.draw.polygon(s, shade(base, 0.76),
                        [(16, 3), (29, 8), (35, 20), (33, 28), (20, 28)])
    for _ in range(9):
        px(s, rng.randrange(6, 33), rng.randrange(6, 27), shade(base, 1.14))
    # 苔藓
    for _ in range(7):
        px(s, rng.randrange(5, 30), rng.randrange(5, 14), PALETTE["leaf_dark"])
    outline(s)
    return s


def make_fern(seed: int) -> pygame.Surface:
    """蕨类：低矮的羽状叶丛。"""
    rng = random.Random(seed)
    s = new_surface(18, 14)
    for i in range(5):
        x = 3 + i * 3
        h = 6 + rng.randrange(5)
        rect(s, x, 13 - h, 1, h, PALETTE["leaf_dark"])
        for k in range(0, h, 2):
            px(s, x - 1, 13 - h + k, PALETTE["leaf"])
            px(s, x + 1, 13 - h + k + 1, PALETTE["leaf"])
    outline(s)
    return s


def make_building(w: int, h: int, roof: Color, wall: Color,
                  win: bool = True) -> pygame.Surface:
    """建筑：屋顶 + 墙 + 门窗，用于 2.5D 场景。"""
    s = new_surface(w, h)
    roof_h = h // 2
    # 屋顶
    pygame.draw.polygon(s, roof, [(0, roof_h), (w // 2, 0), (w, roof_h)])
    pygame.draw.polygon(s, shade(roof, 0.82),
                        [(w // 2, 0), (w, roof_h), (w // 2, roof_h)])
    # 墙
    rect(s, 0, roof_h, w, h - roof_h, wall)
    rect(s, 0, roof_h, w, 1, shade(wall, 0.8))
    # 门
    dw = max(8, w // 6)
    rect(s, w // 2 - dw // 2, h - 18, dw, 18, PALETTE["wood_dark"])
    px(s, w // 2 + dw // 2 - 2, h - 8, PALETTE["gold"])
    # 窗
    if win:
        ww = max(8, w // 8)
        for wx in (w // 4 - ww // 2, 3 * w // 4 - ww // 2):
            rect(s, wx, roof_h + 6, ww, ww, PALETTE["water_pale"])
            rect(s, wx, roof_h + 6, ww, 1, PALETTE["ink"])
            rect(s, wx, roof_h + 6, 1, ww, PALETTE["ink"])
    outline(s)
    return s


def make_fence() -> pygame.Surface:
    """木栅栏：竖柱 + 两道横栏。"""
    s = new_surface(TILE, TILE)
    wood = PALETTE["wood"]
    wood_d = PALETTE["wood_dark"]
    # 两根横栏
    rect(s, 0, 7, TILE, 2, wood)
    rect(s, 0, 11, TILE, 2, wood)
    # 横栏高光
    rect(s, 0, 7, TILE, 1, shade(wood, 1.22))
    rect(s, 0, 11, TILE, 1, shade(wood, 1.22))
    # 竖柱
    rect(s, 4, 3, 3, 13, wood_d)
    rect(s, 4, 3, 1, 13, shade(wood_d, 1.25))
    rect(s, 4, 2, 3, 2, shade(wood_d, 1.1))
    outline(s)
    return s


def make_chest(open_: bool = False) -> pygame.Surface:
    s = new_surface(TILE, TILE)
    rect(s, 1, 5, 14, 9, PALETTE["wood"])
    rect(s, 1, 5, 14, 2, shade(PALETTE["wood"], 1.2) if not open_ else PALETTE["wood_dark"])
    rect(s, 6, 7, 4, 4, PALETTE["gold"])
    if open_:
        rect(s, 1, 2, 14, 3, PALETTE["wood_dark"])
        rect(s, 2, 4, 12, 2, PALETTE["ink"])
    outline(s)
    return s


def make_shipping_bin() -> pygame.Surface:
    s = new_surface(24, 22)
    rect(s, 1, 6, 22, 14, PALETTE["wood"])
    rect(s, 1, 6, 22, 2, PALETTE["wood_dark"])
    rect(s, 0, 2, 24, 5, PALETTE["wood_dark"])
    rect(s, 9, 9, 6, 8, PALETTE["ink_soft"])
    px(s, 12, 13, PALETTE["gold"])
    outline(s)
    return s


def make_sign() -> pygame.Surface:
    s = new_surface(18, 20)
    rect(s, 8, 10, 3, 10, PALETTE["wood_dark"])
    rect(s, 1, 2, 16, 10, PALETTE["wood"])
    rect(s, 1, 2, 16, 1, shade(PALETTE["wood"], 1.2))
    for i in range(3):
        rect(s, 3, 5 + i * 3, 12, 1, PALETTE["ink_soft"])
    outline(s)
    return s


def make_bed() -> pygame.Surface:
    """木床：床架 + 床垫 + 枕头 + 被褥。"""
    s = new_surface(32, 28)
    wood = PALETTE["wood"]
    wood_d = PALETTE["wood_dark"]
    # 床腿
    rect(s, 2, 20, 3, 7, wood_d)
    rect(s, 27, 20, 3, 7, wood_d)
    # 床头板
    rect(s, 1, 2, 4, 22, wood)
    rect(s, 1, 2, 4, 1, shade(wood, 1.25))
    # 床板
    rect(s, 4, 16, 26, 6, wood)
    # 床垫
    rect(s, 5, 12, 24, 5, PALETTE["paper"])
    # 被褥
    rect(s, 10, 11, 19, 6, PALETTE["leaf"])
    rect(s, 10, 11, 19, 1, PALETTE["leaf_pale"])
    for x in range(12, 29, 4):
        rect(s, x, 12, 1, 5, shade(PALETTE["leaf"], 0.86))
    # 枕头
    rect(s, 5, 11, 5, 4, PALETTE["paper_warm"])
    rect(s, 5, 11, 5, 1, shade(PALETTE["paper_warm"], 1.1))
    outline(s)
    return s
def make_lamp() -> pygame.Surface:
    """路灯：细杆 + 暖色灯罩。"""
    s = new_surface(12, 26)
    rect(s, 5, 8, 2, 18, PALETTE["stone_dark"])
    ellipse(s, 6, 6, 4, 4, PALETTE["amber"])
    ellipse(s, 6, 6, 2, 2, (250, 226, 160))
    outline(s)
    return s


def make_campfire(lit: bool = True) -> pygame.Surface:
    s = new_surface(18, 20)
    ellipse(s, 9, 16, 8, 3, PALETTE["stone_dark"])
    for a in (-30, 0, 30):
        rect(s, 8, 8, 2, 8, PALETTE["wood"])
    if lit:
        pygame.draw.polygon(s, PALETTE["amber"], [(9, 2), (13, 12), (5, 12)])
        pygame.draw.polygon(s, PALETTE["gold"], [(9, 6), (11, 12), (7, 12)])
    outline(s)
    return s


# --------------------------------------------------------------------------
# 特效
# --------------------------------------------------------------------------
def make_sparkle() -> pygame.Surface:
    s = new_surface(8, 8)
    pygame.draw.polygon(s, (255, 248, 210), [(4, 0), (5, 3), (8, 4), (5, 5), (4, 8),
                                             (3, 5), (0, 4), (3, 3)])
    return s


# --------------------------------------------------------------------------
# 落地阴影
# --------------------------------------------------------------------------
# 阴影是静态的，可以直接烘焙进地面大图 —— 每帧少画一次 blit。
# 地图上上千个树丛时，这一项能省下可观的帧时间。
_SHADOW_CACHE: Dict[int, pygame.Surface] = {}


def ground_shadow(width: int) -> pygame.Surface:
    """按宽度缓存的落地阴影（椭圆，柔边）。"""
    key = max(10, width // 2)
    sh = _SHADOW_CACHE.get(key)
    if sh is None:
        w = key
        sh = pygame.Surface((w, 7), pygame.SRCALPHA)
        # 柔边椭圆：分两层叠加，中间实、边缘淡
        pygame.draw.ellipse(sh, (18, 16, 26, 42),
                            pygame.Rect(0, 1, w, 5))
        pygame.draw.ellipse(sh, (18, 16, 26, 34),
                            pygame.Rect(2, 2, max(1, w - 4), 3))
        _SHADOW_CACHE[key] = sh
    return sh


# 会产生落地阴影的物件种类
SHADOW_KINDS = {"tree", "fruit_tree", "pine", "house", "shop", "bush",
                "boulder", "stump", "sapling", "log"}


def make_raindrop() -> pygame.Surface:
    s = new_surface(2, 8)
    rect(s, 0, 0, 1, 8, (176, 200, 218))
    return s


def make_snowflake() -> pygame.Surface:
    s = new_surface(5, 5)
    rect(s, 2, 0, 1, 5, (244, 248, 252))
    rect(s, 0, 2, 5, 1, (244, 248, 252))
    return s


def make_particle() -> pygame.Surface:
    s = new_surface(3, 3)
    rect(s, 1, 0, 1, 3, (250, 246, 232))
    rect(s, 0, 1, 3, 1, (250, 246, 232))
    return s


def make_heart() -> pygame.Surface:
    s = new_surface(9, 8)
    ellipse(s, 3, 3, 3, 3, PALETTE["rose"])
    ellipse(s, 6, 3, 3, 3, PALETTE["rose"])
    pygame.draw.polygon(s, PALETTE["rose"], [(0, 4), (9, 4), (4, 8)])
    return s


def make_coin() -> pygame.Surface:
    s = new_surface(9, 9)
    ellipse(s, 4, 4, 4, 4, PALETTE["gold"])
    ellipse(s, 4, 4, 2.6, 2.6, shade(PALETTE["gold"], 1.2))
    return s


def make_energy_icon() -> pygame.Surface:
    s = new_surface(9, 9)
    pygame.draw.polygon(s, PALETTE["leaf"], [(5, 0), (1, 5), (4, 5), (3, 9), (8, 4), (5, 4)])
    return s


# --------------------------------------------------------------------------
# 缓存管理
# --------------------------------------------------------------------------
class AssetCache:
    """生成并缓存所有精灵图。"""

    def __init__(self) -> None:
        self.tiles: Dict[str, List[pygame.Surface]] = {}
        self.chars: Dict[str, Dict[str, List[pygame.Surface]]] = {}
        self.icons: Dict[str, pygame.Surface] = {}
        self.props: Dict[str, List[pygame.Surface]] = {}
        self.misc: Dict[str, pygame.Surface] = {}
        self._built = False

    def build(self) -> None:
        if self._built:
            return
        self._build_tiles()
        self._build_crops()
        self._build_icons()
        self._build_props()
        self._build_misc()
        self._built = True

    # -- tiles --
    def _build_tiles(self) -> None:
        from .config import SEASON_TINT
        for si, season in enumerate(("spring", "summer", "autumn", "winter")):
            tint = SEASON_TINT[season]
            variants = [tile_grass(1000 + i, tint) for i in range(4)]
            self.tiles[f"grass_{season}"] = variants
        self.tiles["dirt"] = [tile_dirt()]
        self.tiles["path"] = [tile_path()]
        self.tiles["water"] = [tile_water(i) for i in range(4)]
        self.tiles["stone"] = [tile_stone()]
        self.tiles["floor"] = [tile_floor()]
        self.tiles["wall"] = [tile_wood_wall()]
        self.tiles["farmland_dry"] = [tile_farmland(True)]
        self.tiles["farmland_wet"] = [tile_farmland(False)]
        self.tiles["sand"] = [tile_path()]
        self.tiles["cave"] = [tile_cave()]
        self.tiles["cave_wall"] = [tile_cave_wall()]

    # -- crops --
    def _build_crops(self) -> None:
        from .config import CROPS
        for key, cd in CROPS.items():
            CROP_ART[key] = [make_crop_stage(key, i, cd.stages)
                             for i in range(cd.stages)]
        self.tiles["crops"] = []

    # -- icons --
    def _build_icons(self) -> None:
        from .config import ITEMS, SEED_OF
        for key in ITEMS:
            if key in ("hoe", "can", "axe", "pickaxe", "sword", "rod", "scythe"):
                self.icons[key] = make_tool_icon(key)
            elif key.endswith("_seed"):
                base = key[:-5]
                self.icons[key] = make_seed_packet(base)
            elif key in CROPS:
                # 成熟作物有专属收获图标
                self.icons[key] = make_crop_icon(key)
            else:
                self.icons[key] = make_item_icon(key)
        self.icons["gold_coin"] = make_coin()

    # -- props --
    def _build_props(self) -> None:
        self.props["tree"] = [make_tree(1), make_tree(2), make_tree(3)]
        self.props["pine"] = [make_tree(4, "pine"), make_tree(5, "pine")]
        self.props["fruit_tree"] = [make_tree(6, "fruit")]
        self.props["rock"] = [make_rock(10), make_rock(11)]
        self.props["rock_coal"] = [make_rock(12, "coal")]
        self.props["rock_copper"] = [make_rock(13, "copper_ore")]
        self.props["rock_iron"] = [make_rock(14, "iron_ore")]
        self.props["rock_gold"] = [make_rock(15, "gold_ore")]
        self.props["rock_quartz"] = [make_rock(16, "quartz")]
        self.props["rock_amethyst"] = [make_rock(17, "amethyst")]
        self.props["rock_topaz"] = [make_rock(18, "topaz")]
        self.props["rock_emerald"] = [make_rock(19, "emerald")]
        self.props["rock_diamond"] = [make_rock(20, "diamond")]
        self.props["bush"] = [make_bush(30), make_bush(31)]
        self.props["bush_berry"] = [make_bush(32, True)]
        self.props["weed"] = [make_weed(40), make_weed(41), make_weed(42)]
        # -- 自然地貌 --
        self.props["stump"] = [make_stump(50)]
        self.props["sapling"] = [make_sapling(0), make_sapling(1),
                                 make_sapling(2)]
        self.props["flower"] = [make_flower(51), make_flower(52),
                                make_flower(53), make_flower(54)]
        self.props["log"] = [make_log(55), make_log(56)]
        self.props["reed"] = [make_reed(57), make_reed(58)]
        self.props["mushroom"] = [make_mushroom(59), make_mushroom(60)]
        self.props["lily"] = [make_lily(61), make_lily(62)]
        self.props["boulder"] = [make_boulder(63), make_boulder(64)]
        self.props["fern"] = [make_fern(65), make_fern(66)]
        self.props["fence"] = [make_fence()]
        self.props["chest"] = [make_chest(False), make_chest(True)]
        self.props["bin"] = [make_shipping_bin()]
        self.props["sign"] = [make_sign()]
        self.props["lamp"] = [make_lamp()]
        self.props["bed"] = [make_bed()]
        self.props["campfire"] = [make_campfire(True), make_campfire(True)]
        self.props["house"] = [
            make_building(64, 56, PALETTE["rose"], PALETTE["paper_warm"]),
            make_building(48, 44, PALETTE["violet"], PALETTE["paper"]),
            make_building(56, 48, PALETTE["amber"], PALETTE["paper_warm"]),
        ]
        self.props["shop"] = [
            make_building(72, 56, PALETTE["amber"], PALETTE["paper"]),
        ]

    # -- misc --
    def _build_misc(self) -> None:
        self.misc["sparkle"] = make_sparkle()
        self.misc["raindrop"] = make_raindrop()
        self.misc["snowflake"] = make_snowflake()
        self.misc["particle"] = make_particle()
        self.misc["heart"] = make_heart()
        self.misc["coin"] = make_coin()
        self.misc["energy"] = make_energy_icon()
        self.misc["glint"] = make_glint()

    def get(self, kind: str, idx: int = 0) -> pygame.Surface:
        lst = self.props.get(kind) or self.tiles.get(kind) or []
        if not lst:
            return new_surface(TILE, TILE)
        return lst[idx % len(lst)]


CACHE = AssetCache()


def save_all_to_disk() -> None:
    """把生成的精灵导出为 PNG，便于检视与二次加工。"""
    if not pygame.get_init():
        pygame.init()
    pygame.display.set_mode((1, 1))
    CACHE.build()
    for name, lst in list(CACHE.tiles.items()) + list(CACHE.props.items()):
        if not lst:
            continue
        for i, surf in enumerate(lst):
            path = os.path.join(SPRITE_DIR, f"{name}_{i}.png")
            try:
                pygame.image.save(surf, path)
            except Exception:
                pass
    for name, surf in CACHE.icons.items():
        try:
            pygame.image.save(surf, os.path.join(SPRITE_DIR, f"icon_{name}.png"))
        except Exception:
            pass
    for name, surf in CACHE.misc.items():
        try:
            pygame.image.save(surf, os.path.join(SPRITE_DIR, f"misc_{name}.png"))
        except Exception:
            pass
