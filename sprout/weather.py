"""
Sprout Valley · 天气效果
========================
六种天气各有独立表现：

  晴   —— 阳光尘埃在光柱里缓缓浮动
  多云 —— 云影缓缓掠过地面，光斑随之移动
  雨   —— 远近两层雨幕（视差）+ 地面水花涟漪
  暴雨 —— 密集雨幕 + 狂风斜吹 + 闪电（伴雷声）
  雪   —— 两层雪花（大小/速度不同）+ 风偏
  大风 —— 飞沙走石 + 阵风线

性能约定：
  * 雨幕用无缝滚动纹理，2 次 blit 覆盖全屏
  * 雪花 / 尘埃 / 落叶用小精灵 blit，代价与数量线性相关
  * 云影用预渲染的灰色羽化贴图 + RGB_MULT，只影响地面
"""

from __future__ import annotations

import math
import random
from typing import Callable, Dict, List, Optional, Tuple

import pygame

from .config import TILE


# --------------------------------------------------------------------------
# 预渲染素材
# --------------------------------------------------------------------------
_PUFF: Optional[pygame.Surface] = None


def puff_texture() -> pygame.Surface:
    """云影 / 雾气的羽化贴图（RGBA）。

    中心不透明（云最浓），向外逐渐透明（云边缘散开）。
    用普通 alpha 混合叠加即可得到柔和的移动阴影。
    """
    global _PUFF
    if _PUFF is not None:
        return _PUFF
    size = 192
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    s.fill((0, 0, 0, 0))
    steps = 26
    for i in range(steps, 0, -1):
        t = i / steps
        rx = size / 2 * t
        ry = size / 2 * t * 0.58
        # 越靠中心越不透明
        a = int(150 * (1.0 - t) ** 1.4)
        if a <= 0:
            continue
        pygame.draw.ellipse(
            s, (26, 32, 56, a),
            pygame.Rect(int(size / 2 - rx), int(size / 2 - ry),
                        int(rx * 2), int(ry * 2)))
    _PUFF = s
    return s


# --------------------------------------------------------------------------
# 天气效果
# --------------------------------------------------------------------------
class WeatherFX:
    """天气粒子与氛围层。

    分成两层渲染：
      * draw_ground —— 影响地面的部分（云影、水花），画在物件之前
      * draw_front  —— 飘在空中的部分（雨雪、落叶、尘埃），画在光照之前
    """

    def __init__(self) -> None:
        self.kind = "clear"
        self.parts: List[Dict] = []          # 雪花 / 尘埃 / 落叶
        self.streaks: List[Dict] = []        # 近景雨丝
        self.splashes: List[Dict] = []       # 地面水花（世界坐标）
        self.clouds: List[Dict] = []         # 云影（世界坐标）
        self._rain_tex: Optional[pygame.Surface] = None
        self._rain_off = 0.0
        self._rain_speed = 420.0
        self._splash_acc = 0.0
        self._cloud_acc = 0.0
        self.flash = 0.0                     # 闪电亮度 0..1
        self._bolt: List[Tuple[int, int]] = []
        self._bolt_life = 0.0
        self._next_bolt = 5.0
        self.on_thunder: Optional[Callable[[], None]] = None
        self.wind = 0.0                      # 风力 0..1
        self._gust = 0.0
        # 相机位置提示：云影等世界层效果需要据此换算世界坐标
        self.cam_x_hint = 0
        self.cam_y_hint = 0

    # ------------------------------------------------------------------
    # 初始化
    # ------------------------------------------------------------------
    def set(self, kind: str, view_w: int, view_h: int, n: int = 140) -> None:
        self.kind = kind
        self.parts.clear()
        self.streaks.clear()
        self.splashes.clear()
        self.clouds.clear()
        self._rain_tex = None
        self._rain_off = 0.0
        self._splash_acc = 0.0
        self._cloud_acc = 0.0
        self.flash = 0.0
        self._bolt.clear()
        self._bolt_life = 0.0
        self._next_bolt = random.uniform(3.0, 8.0)
        self.wind = 0.0
        self._gust = 0.0

        if kind in ("rain", "storm"):
            count = n * 2 if kind == "storm" else n
            self._rain_tex = self._make_rain_tex(view_w, view_h, count)
            self._rain_speed = 780.0 if kind == "storm" else 430.0
            self.wind = 0.75 if kind == "storm" else 0.28
            # 近景稀疏雨丝：长度、速度各不相同，产生景深
            near = 70 if kind == "storm" else 38
            for _ in range(near):
                self.streaks.append({
                    "x": random.uniform(-40, view_w + 40),
                    "y": random.uniform(-60, view_h),
                    "len": random.uniform(9, 22),
                    "v": random.uniform(520, 880),
                    "a": random.randint(50, 120),
                })
        elif kind == "snow":
            for _ in range(n):
                self.parts.append({
                    "x": random.uniform(0, view_w),
                    "y": random.uniform(-60, view_h),
                    "v": random.uniform(16, 46),
                    "phase": random.uniform(0, 6.28),
                    "amp": random.uniform(5, 17),
                    "size": 1 if random.random() < 0.7 else 2,
                    "drift": random.uniform(-10, 10),
                })
            self.wind = 0.4
        elif kind == "wind":
            for _ in range(30):
                self.parts.append({
                    "x": random.uniform(0, view_w),
                    "y": random.uniform(0, view_h),
                    "v": random.uniform(110, 250),
                    "phase": random.uniform(0, 6.28),
                    "amp": random.uniform(8, 24),
                    "size": random.choice((1, 1, 2)),
                    "drift": random.uniform(-28, -12),
                    "leaf": random.random() < 0.45,
                })
            # 阵风：横贯画面的长风痕
            for _ in range(11):
                self.streaks.append({
                    "x": random.uniform(-140, view_w),
                    "y": random.uniform(0, view_h),
                    "len": random.uniform(45, 130),
                    "v": random.uniform(260, 560),
                    "a": random.randint(30, 68),
                })
            self.wind = 1.0
        elif kind == "cloudy":
            self.wind = 0.2
        else:
            # 晴：光柱里的浮尘
            for _ in range(22):
                self.parts.append({
                    "x": random.uniform(0, view_w),
                    "y": random.uniform(0, view_h),
                    "v": random.uniform(4, 14),
                    "phase": random.uniform(0, 6.28),
                    "amp": random.uniform(4, 14),
                    "size": 1,
                    "drift": random.uniform(-6, 6),
                })

    @staticmethod
    def _make_rain_tex(w: int, h: int, count: int) -> pygame.Surface:
        """生成一张竖直方向无缝的雨幕纹理。

        每滴雨画两遍（本体 + 向下偏移一整圈），
        这样滚动时上下接缝处雨滴能自然衔接。
        """
        tex = pygame.Surface((w, h), pygame.SRCALPHA)
        for _ in range(count):
            x = random.uniform(0, w)
            y = random.uniform(0, h)
            ln = random.uniform(7, 17)
            alpha = random.randint(60, 125)
            col = (172, 200, 220, alpha)
            pygame.draw.line(tex, col, (x, y), (x - 3.2, y + ln), 1)
            # 跨越底边的那一份，保证接缝连续
            if y + ln > h:
                pygame.draw.line(tex, col, (x, y - h), (x - 3.2, y - h + ln), 1)
        return tex

    # ------------------------------------------------------------------
    # 更新
    # ------------------------------------------------------------------
    def update(self, dt: float, view_w: int, view_h: int,
               cam_x: int = 0, cam_y: int = 0,
               world_w: int = 0, world_h: int = 0) -> None:
        self.cam_x_hint = cam_x
        self.cam_y_hint = cam_y
        if self.kind == "clear":
            self._update_dust(dt, view_w, view_h)
            return

        if self.kind in ("rain", "storm"):
            speed = self._rain_speed
            self._rain_off = (self._rain_off + speed * dt) % max(1, view_h)
            self._update_streaks(dt, view_w, view_h)
            self._update_splashes(dt, view_w, view_h, cam_x, cam_y)
            self._update_bolt(dt, view_w, view_h)
            return

        if self.kind == "snow":
            self._update_snow(dt, view_w, view_h, cam_x, cam_y)
            return

        if self.kind == "wind":
            self._update_wind(dt, view_w, view_h)
            return

        if self.kind == "cloudy":
            self._update_clouds(dt, view_w, view_h, world_w, world_h)
            return

    def _update_dust(self, dt: float, view_w: int, view_h: int) -> None:
        for p in self.parts:
            p["phase"] += dt * 0.9
            p["y"] -= p["v"] * dt
            p["x"] += (p["drift"] + math.sin(p["phase"]) * p["amp"]) * dt
            if p["y"] < -10:
                p["y"] = view_h + 10
                p["x"] = random.uniform(0, view_w)

    def _update_streaks(self, dt: float, view_w: int, view_h: int) -> None:
        slant = 3.0 + self.wind * 9.0
        for s in self.streaks:
            s["y"] += s["v"] * dt
            s["x"] -= slant * s["v"] * dt * 0.06
            if s["y"] > view_h + 30:
                s["y"] = random.uniform(-70, -10)
                s["x"] = random.uniform(-40, view_w + 60)

    def _update_splashes(self, dt: float, view_w: int, view_h: int,
                         cam_x: int, cam_y: int) -> None:
        rate = 34.0 if self.kind == "storm" else 15.0
        self._splash_acc += rate * dt
        while self._splash_acc >= 1.0:
            self._splash_acc -= 1.0
            self.splashes.append({
                "x": cam_x + random.uniform(-40, view_w + 40),
                "y": cam_y + random.uniform(-20, view_h + 40),
                "t": 0.0,
                "life": random.uniform(0.32, 0.55),
            })
        for sp in self.splashes:
            sp["t"] += dt
        self.splashes = [sp for sp in self.splashes if sp["t"] < sp["life"]]

    def _update_snow(self, dt: float, view_w: int, view_h: int,
                     cam_x: int, cam_y: int) -> None:
        for p in self.parts:
            p["phase"] += dt * 1.3
            p["y"] += p["v"] * dt
            p["x"] += (p["drift"] * 0.4 + math.sin(p["phase"]) * p["amp"]) * dt
            if p["y"] > view_h + 12:
                p["y"] = random.uniform(-60, -10)
                p["x"] = random.uniform(-20, view_w + 20)

    def _update_wind(self, dt: float, view_w: int, view_h: int) -> None:
        self._gust = max(0.0, math.sin(self._gust + dt * 0.7) * 0.5 + 0.5)
        gust = 1.0 + self._gust * 1.6
        for p in self.parts:
            p["phase"] += dt * 2.4
            p["x"] += p["v"] * gust * dt
            p["y"] += (p["drift"] * 0.5 + math.sin(p["phase"]) * p["amp"]) * dt
            if p["x"] > view_w + 30:
                p["x"] = random.uniform(-40, -10)
                p["y"] = random.uniform(0, view_h)
        for s in self.streaks:
            s["x"] += s["v"] * gust * dt
            s["y"] += s["v"] * 0.05 * dt
            if s["x"] - s["len"] > view_w + 40:
                s["x"] = random.uniform(-200, -60)
                s["y"] = random.uniform(0, view_h)

    def _update_clouds(self, dt: float, view_w: int, view_h: int,
                       world_w: int, world_h: int) -> None:
        """云影在世界坐标里缓慢飘过，随镜头一起移动。"""
        self._cloud_acc += dt * (1.6 if self.kind == "cloudy" else 1.0)
        while self._cloud_acc >= 1.0:
            self._cloud_acc -= 1.0
            self.clouds.append({
                "x": self.cam_x_hint + random.uniform(-140, view_w + 140),
                "y": self.cam_y_hint + random.uniform(-40, view_h * 0.9),
                "r": random.uniform(90, 210),
                "v": random.uniform(4, 13),
                "a": random.randint(40, 82),
            })
        for c in self.clouds:
            c["x"] += c["v"] * dt
        self.clouds = [c for c in self.clouds
                       if c["x"] - c["r"] < self.cam_x_hint + view_w + 200]

    def _update_bolt(self, dt: float, view_w: int, view_h: int) -> None:
        if self.kind != "storm":
            return
        self.flash = max(0.0, self.flash - dt * 4.2)
        if self._bolt_life > 0.0:
            self._bolt_life -= dt
            return
        self._next_bolt -= dt
        if self._next_bolt <= 0.0:
            self._next_bolt = random.uniform(4.0, 11.0)
            self._bolt = self._make_bolt(view_w, view_h)
            self._bolt_life = 0.16
            self.flash = 1.0
            if self.on_thunder:
                self.on_thunder()

    @staticmethod
    def _make_bolt(view_w: int, view_h: int) -> List[Tuple[int, int]]:
        """生成一条从画面顶部劈下的折线闪电。"""
        x = random.randint(int(view_w * 0.15), int(view_w * 0.85))
        pts = [(x, 0)]
        y = 0
        while y < view_h * 0.62:
            y += random.randint(18, 44)
            x += random.randint(-16, 16)
            pts.append((max(4, min(view_w - 4, x)), min(view_h, y)))
        # 分叉
        for _ in range(random.randint(1, 2)):
            i = random.randint(1, max(1, len(pts) - 2))
            bx, by = pts[i]
            ex, ey = bx, by
            for _ in range(random.randint(2, 4)):
                ex += random.randint(-22, 22)
                ey += random.randint(10, 26)
                pts.append((max(4, min(view_w - 4, ex)), min(view_h, ey)))
            break
        return pts

    # ------------------------------------------------------------------
    # 渲染：地面层
    # ------------------------------------------------------------------
    def draw_ground(self, surf: pygame.Surface, cam_x: int, cam_y: int) -> None:
        """地面层：云影 + 雨点涟漪（画在物件之前）。"""
        self._draw_clouds(surf, cam_x, cam_y)
        self._draw_splashes(surf, cam_x, cam_y)

    def _draw_clouds(self, surf: pygame.Surface, cam_x: int, cam_y: int) -> None:
        """缓缓掠过的云影，让地面明暗流动。"""
        if not self.clouds:
            return
        puff = puff_texture()
        for c in self.clouds:
            cx = int(c["x"] - cam_x)
            cy = int(c["y"] - cam_y)
            r = int(c["r"])
            if cx + r < 0 or cx - r > surf.get_width():
                continue
            if cy + r < 0 or cy - r > surf.get_height():
                continue
            sub = pygame.transform.smoothscale(puff, (r * 2, int(r * 1.35)))
            sub.set_alpha(c["a"])
            surf.blit(sub, (cx - r, cy - int(r * 0.68)))

    def _draw_splashes(self, surf: pygame.Surface, cam_x: int, cam_y: int) -> None:
        """雨点落在地面上的涟漪。"""
        if not self.splashes:
            return
        for sp in self.splashes:
            t = sp["t"] / sp["life"]
            rx = int(2 + t * 9)
            a = int(120 * (1.0 - t))
            if a <= 0:
                continue
            x = int(sp["x"] - cam_x)
            y = int(sp["y"] - cam_y)
            if x < -12 or x > surf.get_width() + 12:
                continue
            if y < -12 or y > surf.get_height() + 12:
                continue
            pygame.draw.ellipse(surf, (198, 220, 236, a),
                               pygame.Rect(x - rx, y - rx // 2, rx * 2, rx))

    # ------------------------------------------------------------------
    # 渲染：前景层
    # ------------------------------------------------------------------
    def draw_front(self, surf: pygame.Surface, drop: Optional[pygame.Surface],
                   flake: Optional[pygame.Surface],
                   cam_x: int, cam_y: int) -> None:
        """飘在空中的部分：雨雪、落叶、尘埃、闪电。"""
        if self.kind in ("rain", "storm"):
            tex = self._rain_tex
            if tex is not None:
                w, h = tex.get_size()
                off = int(self._rain_off)
                surf.blit(tex, (0, off - h))
                surf.blit(tex, (0, off))
                if off + h < surf.get_height():
                    surf.blit(tex, (0, off + h))
            # 近景雨丝：速度更快、更亮、更长
            slant = 3.0 + self.wind * 9.0
            for s in self.streaks:
                x = int(s["x"] - cam_x * 0.25)
                y = int(s["y"] - cam_y * 0.25)
                if x < -30 or x > surf.get_width() + 30:
                    continue
                if y < -30 or y > surf.get_height() + 30:
                    continue
                col = (206, 226, 242, s["a"])
                pygame.draw.line(surf, col, (x, y),
                                 (x - slant * 0.6, y + s["len"]), 1)

        elif self.kind == "snow":
            for p in self.parts:
                x = int(p["x"] - cam_x * 0.2)
                y = int(p["y"] - cam_y * 0.2)
                if x < -10 or x > surf.get_width() + 10:
                    continue
                if y < -10 or y > surf.get_height() + 10:
                    continue
                if p["size"] > 1:
                    pygame.draw.circle(surf, (250, 252, 255), (x, y), 1)
                elif flake is not None:
                    surf.blit(flake, (x - 2, y - 2))
                else:
                    pygame.draw.circle(surf, (244, 248, 252), (x, y), 1)

        elif self.kind == "wind":
            for p in self.parts:
                x = int(p["x"] - cam_x * 0.35)
                y = int(p["y"] - cam_y * 0.35)
                if x < -12 or x > surf.get_width() + 12:
                    continue
                if y < -12 or y > surf.get_height() + 12:
                    continue
                if p.get("leaf"):
                    c = (176, 148, 96)
                    pygame.draw.line(surf, c, (x, y), (x - 5, y - 3), 1)
                    pygame.draw.line(surf, (204, 178, 120), (x - 5, y - 3),
                                     (x - 9, y + 1), 1)
                else:
                    pygame.draw.line(surf, (206, 196, 172, 110),
                                     (x, y), (x - 7, y - 2), 1)
            # 阵风：横贯画面的长风痕
            for s in self.streaks:
                x = int(s["x"] - cam_x * 0.35)
                y = int(s["y"] - cam_y * 0.35)
                if x < -160 or x > surf.get_width() + 20:
                    continue
                if y < -12 or y > surf.get_height() + 12:
                    continue
                ln = s["len"]
                pygame.draw.line(surf, (222, 214, 192, s["a"]),
                                 (x, y), (x - ln, y - ln * 0.16), 1)

        elif self.kind == "clear":
            for p in self.parts:
                x = int(p["x"] - cam_x * 0.1)
                y = int(p["y"] - cam_y * 0.1)
                if x < -6 or x > surf.get_width() + 6:
                    continue
                if y < -6 or y > surf.get_height() + 6:
                    continue
                a = 120 + int(70 * (0.5 + 0.5 * math.sin(p["phase"] * 1.3)))
                pygame.draw.circle(surf, (255, 246, 214, a), (x, y), 1)

    # ------------------------------------------------------------------
    # 渲染：闪电（最上层）
    # ------------------------------------------------------------------
    def draw_flash(self, surf: pygame.Surface, cam_x: int, cam_y: int) -> None:
        """闪电：全屏泛白 + 折线光柱。"""
        if self.flash > 0.01:
            veil = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
            veil.fill((226, 236, 255, int(120 * self.flash)))
            surf.blit(veil, (0, 0))
        if self._bolt and self._bolt_life > 0.0:
            a = int(255 * min(1.0, self._bolt_life / 0.16))
            pygame.draw.lines(surf, (255, 255, 255, a), False,
                              [(x - cam_x * 0.1, y - cam_y * 0.1)
                               for x, y in self._bolt], 2)

    # ------------------------------------------------------------------
    # 兼容旧接口
    # ------------------------------------------------------------------
    def draw(self, surf: pygame.Surface, drop: pygame.Surface,
             flake: pygame.Surface, cam_x: int, cam_y: int) -> None:
        """旧的单层接口（保留给外部调用）。"""
        self.draw_front(surf, drop, flake, cam_x, cam_y)
