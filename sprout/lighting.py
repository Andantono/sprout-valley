"""
Sprout Valley · 光照引擎
========================
2.5D 场景的动态光照。把灯当作点光源，向四周投射光线，
遇到遮挡物（墙、建筑、树）就形成阴影。

实现要点
--------
1. **遮挡网格**：把地图压缩成 8×8 像素的遮挡格，墙 / 建筑 / 树占位。
   网格只在换地图或场景物件数量变化时重建。
2. **光线投射**：每个光源按扇区角度发射射线，用 DDA 逐格前进，
   记录该方向能照到的距离，组成可见性多边形（visibility polygon）。
   相邻两个方向取较小值，避免阴影边缘漏光。
3. **光池缓存**：静态光源（路灯、篝火、窗光）只算一次并缓存，
   每帧只做一次加法混合；玩家提灯每帧重算。

渲染顺序（见 game.render_world）：
    地面 → 天气地面层 → 物件 → 环境色(乘) → 光池(加) → 暗角 → 天气前景
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

import pygame

from .config import TILE
from .world import Tile, World

# 遮挡网格的格边长（像素）
CELL = 8

# 光池峰值亮度系数：光池是加法混合，多灯重叠时需要留出余量，
# 否则会直接过曝成一片死白。
PEAK = 0.62

Color = Tuple[int, int, int]


# --------------------------------------------------------------------------
# 昼夜分级（乘法系数）
# --------------------------------------------------------------------------
# 数值越小越暗；越偏蓝，夜色越冷。白天为 (255,255,255) 即不改变画面。
GRADE_KEYS: List[Tuple[int, Color]] = [
    (0,          (74, 86, 140)),
    (5 * 60,     (78, 90, 144)),
    (6 * 60,     (140, 132, 158)),
    (7 * 60,     (222, 210, 204)),
    (8 * 60,     (250, 246, 238)),
    (10 * 60,    (255, 255, 255)),
    (16 * 60,    (255, 255, 255)),
    (17.5 * 60,  (255, 248, 234)),
    (18.5 * 60,  (252, 222, 194)),
    (19.5 * 60,  (230, 186, 168)),
    (20.5 * 60,  (166, 150, 182)),
    (21.5 * 60,  (98, 102, 154)),
    (22.5 * 60,  (78, 90, 144)),
    (24 * 60,    (74, 86, 140)),
]

# 天气对画面的整体压暗（乘法）
WEATHER_GRADE: Dict[str, Color] = {
    "clear":  (255, 255, 255),
    "cloudy": (214, 217, 226),
    "rain":   (176, 188, 212),
    "storm":  (138, 152, 188),
    "snow":   (216, 224, 242),
    "wind":   (238, 236, 228),
}

# 场景类别对应的固定环境色（室内 / 矿洞不受昼夜影响）
SCENE_GRADE: Dict[str, Color] = {
    "mine":     (58, 64, 100),
    "interior": (186, 170, 148),
}


def grade_at(minute: float) -> Color:
    """按分钟插值出昼夜分级色（乘法系数）。"""
    m = minute % 1440
    if m >= GRADE_KEYS[-1][0]:
        return GRADE_KEYS[-1][1]
    for i in range(len(GRADE_KEYS) - 1):
        t0, c0 = GRADE_KEYS[i]
        t1, c1 = GRADE_KEYS[i + 1]
        if t0 <= m <= t1:
            tt = (m - t0) / max(1, t1 - t0)
            return (
                int(c0[0] + (c1[0] - c0[0]) * tt),
                int(c0[1] + (c1[1] - c0[1]) * tt),
                int(c0[2] + (c1[2] - c0[2]) * tt),
            )
    return GRADE_KEYS[-1][1]


def apply_weather_grade(grade: Color, weather: str) -> Color:
    """把天气压暗系数乘进昼夜分级。"""
    w = WEATHER_GRADE.get(weather)
    if not w:
        return grade
    return (
        grade[0] * w[0] // 255,
        grade[1] * w[1] // 255,
        grade[2] * w[2] // 255,
    )


def darkness_of(grade: Color) -> float:
    """由分级色推出「夜色浓度」0..1（用于灯光淡入淡出）。

    只依据**昼夜**分级，不含天气 —— 否则雨天正午也会点灯。
    """
    return max(0.0, min(1.0, 1.0 - min(grade) / 255.0))


def time_darkness(minute: float) -> float:
    """纯按昼夜时间推出的夜色浓度（忽略天气）。"""
    return darkness_of(grade_at(minute))


# --------------------------------------------------------------------------
# 光源
# --------------------------------------------------------------------------
@dataclass
class Light:
    """一个点光源。"""
    x: float
    y: float
    radius: int
    color: Color = (255, 214, 150)
    strength: float = 1.0
    flicker: float = 0.0        # 0 = 稳定，1 = 火焰跳动
    dynamic: bool = False       # 跟随玩家（每帧重算）
    key: str = ""


# --------------------------------------------------------------------------
# 环境色（乘法）与暗角
# --------------------------------------------------------------------------
class Ambient:
    """环境色乘法层（昼夜分级 + 暗角合并成一次全屏乘法）。

    * 环境色把画面整体压暗并偏色（乘法混合，保留色相饱和度）
    * 暗角是一张预渲染的灰度梯度，直接乘进环境色里
    * 分级色量化后缓存 —— 一天只重建几次，每帧只有一次全屏 blit
    """

    def __init__(self, w: int, h: int) -> None:
        self.w = w
        self.h = h
        self._surf = pygame.Surface((w, h))
        self._vig: Optional[pygame.Surface] = None
        self._key: Optional[Tuple[int, int, int]] = None

    # -- 暗角梯度 --
    def _vignette_mask(self) -> pygame.Surface:
        """中心白、边缘灰的暗角梯度（乘法用）。"""
        if self._vig is not None:
            return self._vig
        sw, sh = 72, 40
        small = pygame.Surface((sw, sh))
        cx, cy = (sw - 1) / 2.0, (sh - 1) / 2.0
        maxd = math.hypot(cx, cy)
        small.fill((255, 255, 255))
        for y in range(sh):
            for x in range(sw):
                d = math.hypot(x - cx, y - cy) / maxd
                f = max(0.0, 1.0 - 0.42 * max(0.0, (d - 0.40) / 0.60) ** 1.8)
                v = int(255 * f)
                small.set_at((x, y), (v, v, v))
        self._vig = pygame.transform.smoothscale(small, (self.w, self.h))
        return self._vig

    # -- 应用 --
    def apply(self, surf: pygame.Surface, color: Color) -> None:
        """把整幅画面乘上（环境色 × 暗角）。"""
        if min(color) >= 252:
            return                      # 接近白天，无需处理
        q = (color[0] // 4 * 4, color[1] // 4 * 4, color[2] // 4 * 4)
        if q != self._key:
            self._surf.fill((q[0], q[1], q[2], 255))
            self._surf.blit(self._vignette_mask(), (0, 0),
                            special_flags=pygame.BLEND_RGB_MULT)
            self._key = q
        surf.blit(self._surf, (0, 0), special_flags=pygame.BLEND_RGB_MULT)


# --------------------------------------------------------------------------
# 光照引擎
# --------------------------------------------------------------------------
class LightEngine:
    """光线追踪光照引擎。"""

    # 光源强度的量化档数（用于缓存不同亮度的光池）
    LEVELS = 8

    def __init__(self) -> None:
        self.occluders: Set[Tuple[int, int]] = set()
        self._world_key = ""
        self._obj_count = -1
        self._pools: Dict[str, Tuple[int, pygame.Surface]] = {}
        self._grad_cache: Dict[Tuple[int, Color], pygame.Surface] = {}
        self._scratch: Optional[pygame.Surface] = None
        self._accum: Optional[pygame.Surface] = None
        self._dyn_pool: Optional[pygame.Surface] = None
        self._dyn_key = ""
        self._dyn_off = (0.0, 0.0)
        self.debug = False          # 打开后画出射线，方便检查
        self._debug_lines: List[Tuple[float, float, float, float]] = []

    # ------------------------------------------------------------------
    # 遮挡网格
    # ------------------------------------------------------------------
    def set_world(self, world: World, world_key: str = "") -> None:
        """切换地图：重建遮挡网格并清空光池缓存。"""
        self._world_key = world_key
        self._obj_count = len(world.objects)
        self.occluders = build_occluders(world)
        self._pools.clear()
        self._dyn_pool = None
        self._dyn_key = ""

    def refresh(self, world: World) -> None:
        """场景物件变化后（砍树、挖矿）重建遮挡网格。"""
        if len(world.objects) == self._obj_count:
            return
        self._obj_count = len(world.objects)
        self.occluders = build_occluders(world)
        self._pools.clear()
        self._dyn_pool = None
        self._dyn_key = ""

    # ------------------------------------------------------------------
    # 光源收集
    # ------------------------------------------------------------------
    def collect(self, world: World, player, darkness: float) -> List[Light]:
        """按场景收集光源。"""
        lights: List[Light] = []
        kind = world.md.kind
        outdoor = kind not in ("mine", "interior")

        for o in world.objects:
            if o.kind == "lamp":
                # 室内 / 矿洞的灯常亮；室外的路灯入夜才亮
                if outdoor:
                    if darkness <= 0.10:
                        continue
                lights.append(Light(
                    x=o.x * TILE + TILE // 2,
                    y=o.y * TILE + TILE - 18,
                    radius=118,
                    color=(255, 214, 148),
                    key=f"lamp:{o.x}:{o.y}",
                ))
            elif o.kind == "campfire":
                lights.append(Light(
                    x=o.x * TILE + TILE // 2,
                    y=o.y * TILE + TILE - 12,
                    radius=104,
                    color=(255, 152, 70),
                    flicker=1.0,
                    key=f"fire:{o.x}:{o.y}",
                ))
            elif o.kind in ("house", "shop") and outdoor and darkness > 0.22:
                # 窗口透出的暖光，落在门前地面上
                lights.append(Light(
                    x=o.x * TILE + TILE // 2,
                    y=o.y * TILE + TILE + 12,
                    radius=80,
                    color=(255, 204, 138),
                    strength=0.5,
                    key=f"win:{o.kind}:{o.x}:{o.y}",
                ))

        # 玩家提灯：室外入夜后、矿洞与室内常亮
        if kind == "mine" or kind == "interior" or darkness > 0.18:
            lights.append(Light(
                x=player.x,
                y=player.y - 8,
                radius=128 if kind != "mine" else 116,
                color=(255, 224, 168),
                strength=0.82,
                flicker=0.3,
                dynamic=True,
                key="player",
            ))
        return lights

    # ------------------------------------------------------------------
    # 光线投射
    # ------------------------------------------------------------------
    def _march(self, ox: float, oy: float, dx: float, dy: float,
               limit: float) -> float:
        """沿 (dx, dy) 方向步进遮挡网格，返回被挡住前的距离。"""
        if dx == 0.0 and dy == 0.0:
            return limit
        cx = int(math.floor(ox / CELL))
        cy = int(math.floor(oy / CELL))
        ocx, ocy = cx, cy
        inf = float("inf")
        if dx > 0.0:
            stepx = 1
            tdelta = CELL / dx
            tmax = ((cx + 1) * CELL - ox) / dx
        elif dx < 0.0:
            stepx = -1
            tdelta = -CELL / dx
            tmax = (cx * CELL - ox) / dx
        else:
            stepx = 0
            tdelta = inf
            tmax = inf
        if dy > 0.0:
            stepy = 1
            tdelta_y = CELL / dy
            tmax_y = ((cy + 1) * CELL - oy) / dy
        elif dy < 0.0:
            stepy = -1
            tdelta_y = -CELL / dy
            tmax_y = (cy * CELL - oy) / dy
        else:
            stepy = 0
            tdelta_y = inf
            tmax_y = inf

        occ = self.occluders
        t = 0.0
        while t < limit:
            if tmax < tmax_y:
                t = tmax
                tmax += tdelta
                cx += stepx
            else:
                t = tmax_y
                tmax_y += tdelta_y
                cy += stepy
            if t >= limit:
                break
            if cx == ocx and cy == ocy:
                continue          # 起点所在格不算遮挡
            if (cx, cy) in occ:
                return t
        return limit

    def _visibility(self, light: Light, sectors: int) -> List[Tuple[float, float]]:
        """发射射线，得到可见性多边形的顶点（极坐标：角度, 距离）。"""
        r = float(light.radius)
        pts: List[Tuple[float, float]] = []
        step = 2.0 * math.pi / sectors
        for i in range(sectors):
            a = i * step
            dx, dy = math.cos(a), math.sin(a)
            d = self._march(light.x, light.y, dx, dy, r)
            pts.append((a, d))
        return pts

    # ------------------------------------------------------------------
    # 光池
    # ------------------------------------------------------------------
    def _gradient(self, radius: int, color: Color) -> pygame.Surface:
        """预渲染的径向衰减贴图（RGB = 颜色 × 亮度）。

        峰值刻意低于满亮度（PEAK）：光池是加法混合，多盏灯重叠时
        才不会直接过曝成一片死白。
        """
        key = (radius, color)
        g = self._grad_cache.get(key)
        if g is not None:
            return g
        # 先在 1/4 分辨率画同心圆再放大 —— 得到平滑无色阶的衰减
        small_r = max(8, radius // 4)
        small = pygame.Surface((small_r * 2 + 1, small_r * 2 + 1))
        small.fill((0, 0, 0, 255))
        steps = 40
        for i in range(steps, 0, -1):
            t = i / steps
            rr = int(small_r * t)
            if rr < 1:
                continue
            k = (1.0 - t) ** 1.7 * PEAK
            col = (int(color[0] * k), int(color[1] * k), int(color[2] * k), 255)
            pygame.draw.circle(small, col, (small_r, small_r), rr)
        g = pygame.transform.smoothscale(small, (radius * 2 + 1, radius * 2 + 1))
        self._grad_cache[key] = g
        return g

    def _scratch_surface(self, size: int) -> pygame.Surface:
        """复用的临时遮罩缓冲（只增不减，避免频繁重建）。"""
        s = self._scratch
        if s is None or s.get_width() < size:
            s = pygame.Surface((size, size))
            self._scratch = s
        return s

    def build_pool(self, light: Light, sectors: int = 48) -> pygame.Surface:
        """构建一盏灯的光池贴图：径向衰减 × 可见性多边形。"""
        r = light.radius
        size = r * 2 + 1
        mask = self._scratch_surface(size)
        # 只清理本次用到的区域
        mask.fill((0, 0, 0, 255), pygame.Rect(0, 0, size, size))

        raw = self._visibility(light, sectors)
        # 相邻两方向取较小值：保证阴影边缘不漏光。
        # 注意：多边形**不能**把圆心也当作顶点 —— pygame.draw.polygon
        # 在这种「扇形」顶点序列下会沿边留下一条细缝（伪影）。
        poly: List[Tuple[float, float]] = []
        for i in range(sectors):
            a, d = raw[i]
            d2 = raw[(i + 1) % sectors][1]
            rr = min(d, d2)
            poly.append((r + math.cos(a) * rr, r + math.sin(a) * rr))
        pygame.draw.polygon(mask, (255, 255, 255, 255), poly)

        if self.debug:
            for i in range(sectors):
                a, d = raw[i]
                self._debug_lines.append((
                    light.x, light.y,
                    light.x + math.cos(a) * d, light.y + math.sin(a) * d,
                ))

        pool = self._gradient(r, light.color).copy()
        pool.blit(mask, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        return pool

    def pool_for(self, light: Light, level: int) -> pygame.Surface:
        """取（并缓存）静态光源的光池；level 是强度档位。"""
        cached = self._pools.get(light.key)
        if cached is not None and cached[0] == level:
            return cached[1]
        probe = Light(light.x, light.y, light.radius, light.color)
        pool = self.build_pool(probe, sectors=56)
        k = level / float(self.LEVELS) * light.strength
        if k < 0.999:
            pool.fill((int(255 * k), int(255 * k), int(255 * k), 255),
                      special_flags=pygame.BLEND_RGB_MULT)
        self._pools[light.key] = (level, pool)
        return pool

    # ------------------------------------------------------------------
    # 渲染
    # ------------------------------------------------------------------
    def draw(self, surf: pygame.Surface, lights: Sequence[Light],
             cam_x: int, cam_y: int, frame: int) -> None:
        """把所有光池叠到画面上。

        光池之间用 **饱和叠加**（RGB_MAX）合成，而不是直接相加 ——
        这样多盏灯重叠时不会累加成一片死白，最后再整体加到画面上。
        """
        self._debug_lines.clear()
        if not lights:
            return

        # 累积缓冲：黑底，用 RGB_MAX 叠加各光池
        w, h = surf.get_size()
        acc = self._accum
        if acc is None or acc.get_size() != (w, h):
            acc = pygame.Surface((w, h))
            self._accum = acc
        acc.fill((0, 0, 0, 255))

        for light in lights:
            if light.strength <= 0.02:
                continue
            r = light.radius
            if light.dynamic:
                pool = self._dynamic_pool(light)
                # 光池按 8 像素量化的位置构建，绘制时对齐到实际位置
                ox, oy = light.x + self._dyn_off[0], light.y + self._dyn_off[1]
            else:
                ox, oy = light.x, light.y
                level = self.LEVELS
                if light.flicker > 0.0:
                    # 火焰跳动：在若干亮度档之间切换（缓存命中时零开销）
                    w1 = 0.5 + 0.5 * math.sin(frame * 0.42 + light.x * 0.13)
                    w2 = 0.5 + 0.5 * math.sin(frame * 0.17 + light.x * 0.31)
                    k = 1.0 - light.flicker * 0.18 * (w1 * 0.6 + w2 * 0.4)
                    level = max(5, min(self.LEVELS,
                                       int(round(k * self.LEVELS))))
                pool = self.pool_for(light, level)

            px = int(ox - r - cam_x)
            py = int(oy - r - cam_y)
            if px >= w or py >= h \
                    or px + pool.get_width() <= 0 or py + pool.get_height() <= 0:
                continue
            acc.blit(pool, (px, py), special_flags=pygame.BLEND_RGB_MAX)

        # 一次性把累积光照加到画面上
        surf.blit(acc, (0, 0), special_flags=pygame.BLEND_RGB_ADD)

        if self.debug and self._debug_lines:
            for x0, y0, x1, y1 in self._debug_lines:
                pygame.draw.line(surf, (120, 255, 160),
                                 (int(x0 - cam_x), int(y0 - cam_y)),
                                 (int(x1 - cam_x), int(y1 - cam_y)), 1)

    # ------------------------------------------------------------------
    # 动态光源（玩家提灯）
    # ------------------------------------------------------------------
    def _dynamic_pool(self, light: Light) -> pygame.Surface:
        """玩家提灯的光池：按 8 像素格缓存位置，避免每帧重算射线。

        玩家移动速度约 60px/s，8 像素一格意味着最多每 7 帧重算一次，
        视觉上完全看不出差别，但省掉了每帧 40 条射线的开销。
        """
        qx = int(round(light.x / CELL)) * CELL
        qy = int(round(light.y / CELL)) * CELL
        key = f"{self._world_key}:{qx}:{qy}:{light.radius}"
        if self._dyn_pool is None or self._dyn_key != key:
            probe = Light(light.x, light.y, light.radius, light.color)
            probe.x, probe.y = qx, qy
            self._dyn_pool = self.build_pool(probe, sectors=32)
            if light.strength < 0.999:
                k = light.strength
                self._dyn_pool.fill((int(255 * k), int(255 * k), int(255 * k), 255),
                                    special_flags=pygame.BLEND_RGB_MULT)
            self._dyn_key = key
            # 光池按量化位置构建，绘制时按实际位置对齐
            self._dyn_off = (qx - light.x, qy - light.y)
        return self._dyn_pool


# --------------------------------------------------------------------------
# 遮挡网格构建
# --------------------------------------------------------------------------
def build_occluders(world: World) -> Set[Tuple[int, int]]:
    """把地图压成遮挡格集合。

    * 墙 / 洞壁 —— 完全挡光
    * 房屋 / 商店 —— 按占地宽度挡光
    * 树 —— 按树根所在的一格挡光，形成细长的树影
    """
    occ: Set[Tuple[int, int]] = set()
    for ty, row in enumerate(world.tiles):
        for tx, t in enumerate(row):
            if t == int(Tile.WALL) or t == int(Tile.CAVE_WALL):
                for dy in (0, 1):
                    for dx in (0, 1):
                        occ.add((tx * 2 + dx, ty * 2 + dy))

    for o in world.objects:
        if o.kind in ("house", "shop"):
            hw = 2 if o.kind == "shop" else 1
            for tx in range(o.x - hw, o.x + hw + 1):
                for ty in range(o.y - 3, o.y + 1):
                    for dy in (0, 1):
                        for dx in (0, 1):
                            occ.add((tx * 2 + dx, ty * 2 + dy))
        elif o.kind in ("tree", "fruit_tree", "pine"):
            for dy in (0, 1):
                for dx in (0, 1):
                    occ.add((o.x * 2 + dx, o.y * 2 + dy))
    return occ
