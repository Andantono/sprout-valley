"""
Sprout Valley · UI 层
=====================
极简高级感 UI：
  * 中英混排衬线体（Noto Serif SC / 宋体 / Georgia）
  * 大量留白、细线条、克制的色板
  * 面板使用半透明纸色 + 1px 墨线描边 + 柔和投影
"""

from __future__ import annotations

import math
import os
from typing import Dict, List, Optional, Sequence, Tuple

import pygame

from .config import (
    BASE_H,
    BASE_W,
    CROPS,
    FONT_DIR,
    ITEMS,
    PALETTE,
    TILE,
    TITLE,
    TITLE_EN,
    mix,
    shade,
)

Color = Tuple[int, int, int]


# --------------------------------------------------------------------------
# 字体
# --------------------------------------------------------------------------
# 优先级：项目内 -> 系统衬线中文字体 -> 英文衬线
CJK_FONT_CANDIDATES = [
    os.path.join(FONT_DIR, "NotoSerifSC-VF.ttf"),
    "C:/Windows/Fonts/NotoSerifSC-VF.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/simfang.ttf",
    "C:/Windows/Fonts/simkai.ttf",
    "/System/Library/Fonts/Songti.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
]

LATIN_FONT_CANDIDATES = [
    "C:/Windows/Fonts/georgia.ttf",
    "C:/Windows/Fonts/times.ttf",
    "/System/Library/Fonts/Supplemental/Georgia.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
]


def _find_font(paths: Sequence[str]) -> Optional[str]:
    for p in paths:
        if p and os.path.exists(p):
            return p
    return None


class FontBook:
    """字体簿：按字号缓存字体对象。"""

    def __init__(self) -> None:
        self.cjk_path = _find_font(CJK_FONT_CANDIDATES)
        self.latin_path = _find_font(LATIN_FONT_CANDIDATES)
        self._cache: Dict[Tuple[str, int], pygame.font.Font] = {}

    def get(self, size: int, style: str = "cn") -> pygame.font.Font:
        key = (style, size)
        if key in self._cache:
            return self._cache[key]
        path = self.cjk_path if style == "cn" else self.latin_path
        if path is None:
            path = self.cjk_path or self.latin_path
        try:
            f = pygame.font.Font(path, size)
        except Exception:
            f = pygame.font.Font(None, size)
        f.set_bold(style == "bold")
        f.set_italic(style == "italic")
        self._cache[key] = f
        return f

    def cn(self, size: int) -> pygame.font.Font:
        return self.get(size, "cn")

    def en(self, size: int) -> pygame.font.Font:
        return self.get(size, "en")

    def bold(self, size: int) -> pygame.font.Font:
        return self.get(size, "bold")


FONTS = FontBook()


def is_cjk(ch: str) -> bool:
    """判断字符是否应由中文字体渲染。

    除了 CJK 汉字与全角标点，还包含那些拉丁衬线字体（Georgia / Times）
    往往缺失的符号——箭头、对勾、星号、书名号等，避免渲染成方框（tofu）。
    """
    o = ord(ch)
    if (0x3000 <= o <= 0x303F or 0x3400 <= o <= 0x4DBF
            or 0x4E00 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF
            or 0xFF00 <= o <= 0xFFEF):
        return True
    return ch in _EXTRA_CJK_GLYPHS


# 拉丁衬线字体缺失、但中文/符号字体具备的字形
_EXTRA_CJK_GLYPHS = set(
    "↑↓←→↔⇅"          # 箭头
    "✓✔✗✘"            # 对勾 / 叉
    "★☆●○◆◇■□▪▫"     # 星形与几何
    "「」『』【】〔〕"     # 角括号
    "《》〈〉"           # 书名号
    "—–…～～"          # 破折号与省略号
    "※⇒⟶"              # 其它符号
)


def draw_mixed(dest: pygame.Surface, text: str, pos: Tuple[int, int],
               size: int = 16, color: Color = PALETTE["ink"],
               latin_color: Optional[Color] = None,
               align: str = "left") -> pygame.Rect:
    """
    中英混排渲染：中文用中文字体，西文用拉丁衬线字体，
    逐段切换并做基线对齐，形成"中英结合"的排版质感。
    """
    if latin_color is None:
        latin_color = color
    fnt_cn = FONTS.cn(size)
    fnt_en = FONTS.en(size)

    # 分段
    segs: List[Tuple[str, str]] = []
    cur = ""
    cur_is_cjk = None
    for ch in text:
        c = is_cjk(ch)
        if cur_is_cjk is None:
            cur_is_cjk = c
            cur = ch
        elif c == cur_is_cjk:
            cur += ch
        else:
            segs.append((cur, "cn" if cur_is_cjk else "en"))
            cur = ch
            cur_is_cjk = c
    if cur:
        segs.append((cur, "cn" if cur_is_cjk else "en"))

    # 计算总宽
    widths = []
    for s, kind in segs:
        f = fnt_cn if kind == "cn" else fnt_en
        widths.append(f.size(s)[0])
    total = sum(widths)

    x, y = pos
    if align == "center":
        x -= total // 2
    elif align == "right":
        x -= total

    # 基线对齐：不同字体高度不同，按 ascender 对齐
    h_cn = fnt_cn.get_ascent()
    h_en = fnt_en.get_ascent()
    for (s, kind), w in zip(segs, widths):
        f = fnt_cn if kind == "cn" else fnt_en
        c = color if kind == "cn" else latin_color
        base = h_cn if kind == "cn" else h_en
        surf = f.render(s, True, c)
        dest.blit(surf, (x, y + (h_cn - base)))
        x += w
    return pygame.Rect(pos[0], pos[1], total, fnt_cn.get_height())


def measure_mixed(text: str, size: int = 16) -> Tuple[int, int]:
    total = 0
    h = 0
    cur = ""
    cur_is_cjk = None
    segs: List[Tuple[str, str]] = []
    for ch in text:
        c = is_cjk(ch)
        if cur_is_cjk is None:
            cur_is_cjk, cur = c, ch
        elif c == cur_is_cjk:
            cur += ch
        else:
            segs.append((cur, "cn" if cur_is_cjk else "en"))
            cur, cur_is_cjk = ch, c
    if cur:
        segs.append((cur, "cn" if cur_is_cjk else "en"))
    for s, kind in segs:
        f = FONTS.cn(size) if kind == "cn" else FONTS.en(size)
        total += f.size(s)[0]
        h = max(h, f.get_height())
    return total, h


# --------------------------------------------------------------------------
# 面板与基础绘制
# --------------------------------------------------------------------------
def panel(surf: pygame.Surface, rect: pygame.Rect,
          fill: Color = PALETTE["paper"],
          alpha: int = 242,
          border: Color = PALETTE["ink"],
          border_alpha: int = 210,
          radius: int = 3,
          shadow: bool = True,
          accent: Optional[Color] = None) -> None:
    """极简面板：纸色底 + 细墨线 + 柔和阴影 + 顶部金色细线。"""
    if shadow:
        sh = pygame.Surface((rect.w + 8, rect.h + 8), pygame.SRCALPHA)
        pygame.draw.rect(sh, (24, 20, 28, 42), pygame.Rect(4, 4, rect.w, rect.h),
                         border_radius=radius)
        surf.blit(sh, (rect.x - 4, rect.y - 4))

    p = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    pygame.draw.rect(p, (*fill, alpha), pygame.Rect(0, 0, rect.w, rect.h),
                     border_radius=radius)
    surf.blit(p, rect.topleft)

    pygame.draw.rect(surf, (*border, border_alpha), rect, 1, border_radius=radius)
    if accent:
        pygame.draw.line(surf, accent,
                         (rect.x + 8, rect.y + 1), (rect.right - 8, rect.y + 1))


def divider(surf: pygame.Surface, x0: int, y: int, x1: int,
             color: Color = PALETTE["paper_dim"], alpha: int = 190) -> None:
    line = pygame.Surface((x1 - x0, 1), pygame.SRCALPHA)
    line.fill((*color, alpha))
    surf.blit(line, (x0, y))


def blend_panel(dest: pygame.Surface, src: pygame.Surface,
                rect: pygame.Rect, anim: "PanelAnim") -> None:
    """把面板内容按动画状态（缩放/位移/透明度）合成到主画面。

    做法：
      1. 把 src 按 anim.scale 缩放
      2. 按 anim.alpha 调整整体透明度
      3. 以 rect 为中心、加上 anim.offset 的上浮偏移合成
    """
    if anim is None or anim.t >= 1.0:
        dest.blit(src, rect.topleft)
        return

    sw, sh = src.get_size()
    scale = anim.scale
    nw = max(1, int(sw * scale))
    nh = max(1, int(sh * scale))
    scaled = pygame.transform.smoothscale(src, (nw, nh))

    a = anim.alpha
    if a < 255:
        scaled = scaled.copy()
        scaled.set_alpha(a)

    x = rect.x + (sw - nw) // 2
    y = rect.y + (sh - nh) // 2 - int(anim.offset)
    dest.blit(scaled, (x, y))


def rule_title(surf: pygame.Surface, x: int, y: int, cn: str, en: str,
                size: int = 20) -> int:
    """小节标题：中文大字 + 英文小字 + 细线。返回底部 y。"""
    draw_mixed(surf, cn, (x, y), size, PALETTE["ink"])
    w = measure_mixed(cn, size)[0]
    draw_mixed(surf, en.upper(), (x + w + 10, y + size - 11), max(11, size - 8),
               PALETTE["ink_soft"], PALETTE["gold"])
    return y + size + 6


def shadow_text(surf: pygame.Surface, text: str, pos: Tuple[int, int],
                size: int = 16, color: Color = PALETTE["ink"],
                align: str = "left") -> pygame.Rect:
    """带极淡阴影的文字，保证在任何底色上可读。"""
    r = draw_mixed(surf, text, (pos[0] + 1, pos[1] + 1), size,
                   PALETTE["paper"], align=align)
    r = draw_mixed(surf, text, pos, size, color, align=align)
    return r


class AnimatedValue:
    """带平滑过渡的数值（用于 HUD 数值、进度条等）。"""

    def __init__(self, value: float, speed: float = 8.0) -> None:
        self.value = float(value)
        self.target = float(value)
        self.speed = speed

    def set(self, target: float) -> None:
        self.target = float(target)

    def update(self, dt: float) -> None:
        if abs(self.value - self.target) < 0.01:
            self.value = self.target
            return
        self.value += (self.target - self.value) * min(1.0, self.speed * dt)

    @property
    def done(self) -> bool:
        return abs(self.value - self.target) < 0.01


class PanelAnim:
    """面板打开动画：轻微缩放 + 上浮 + 淡入。

    面板本体绘制完成后，再用它叠加一层遮罩来制造"浮现"感；
    同时提供 alpha / scale / offset 供调用方使用。
    """

    def __init__(self, dur: float = 0.18) -> None:
        self.t = 1.0            # 0 → 1 的动画进度
        self.dur = dur
        self.offset = 0.0

    def open(self) -> None:
        self.t = 0.0

    def update(self, dt: float) -> None:
        if self.t < 1.0:
            self.t = min(1.0, self.t + dt / max(0.001, self.dur))
        self.offset = (1.0 - self.t) * 10

    @property
    def alpha(self) -> int:
        return int(255 * min(1.0, self.t * 1.6))

    @property
    def scale(self) -> float:
        # 轻微回弹：先到 1.04 再回到 1.0
        if self.t >= 1.0:
            return 1.0
        e = self.t
        return 0.965 + 0.075 * e - 0.04 * e * e

    @property
    def active(self) -> bool:
        return self.t < 1.0


# --------------------------------------------------------------------------
# HUD
# --------------------------------------------------------------------------
class HUD:
    """抬头显示：时钟/日期、天气、金币、体力、生命、快捷栏。"""

    def __init__(self, icons: Dict[str, pygame.Surface]) -> None:
        self.icons = icons
        self.pulse = 0.0
        # 平滑数值
        self._gold = AnimatedValue(0, 7.0)
        self._energy = AnimatedValue(100, 9.0)
        self._hp = AnimatedValue(100, 9.0)
        self._notif_alpha = AnimatedValue(0, 12.0)
        self._notif_slide = 0.0
        self._hotbar_pop = [0.0] * 10
        self._last_selected = 0

    def update(self, dt: float, player=None) -> None:
        """推进动画状态。player 存在时同步目标值。"""
        self.pulse += dt
        if player is not None:
            self._gold.set(player.gold)
            self._energy.set(player.energy)
            self._hp.set(player.hp)
        self._gold.update(dt)
        self._energy.update(dt)
        self._hp.update(dt)
        self._notif_alpha.update(dt)
        for i in range(len(self._hotbar_pop)):
            if self._hotbar_pop[i] > 0:
                self._hotbar_pop[i] = max(0.0, self._hotbar_pop[i] - dt * 4.5)

    def pop_hotbar(self, index: int) -> None:
        """快捷栏切换时弹出一次。"""
        if 0 <= index < len(self._hotbar_pop):
            self._hotbar_pop[index] = 1.0

    def draw(self, surf: pygame.Surface, player, clock, wx: pygame.Surface,
             view_w: int, view_h: int, notification: str = "",
             notif_t: float = 0.0) -> None:
        # 同步动画目标值
        self._gold.set(player.gold)
        self._energy.set(player.energy)
        self._hp.set(player.hp)
        if player.selected != self._last_selected:
            self.pop_hotbar(player.selected)
            self._last_selected = player.selected

        # ---- 左上：日期与时钟 ----
        p = pygame.Rect(16, 14, 250, 62)
        panel(surf, p, PALETTE["paper"], 214, PALETTE["ink"], 120,
              accent=PALETTE["gold"])
        draw_mixed(surf, clock.date_text, (p.x + 14, p.y + 10), 15,
                   PALETTE["ink"])
        draw_mixed(surf, clock.date_en, (p.x + 40, p.y + 30), 11,
                   PALETTE["ink_soft"], PALETTE["gold"])
        # 季节徽记（圆形色章 + 汉字）——放在日期行左侧
        season_cn = {"spring": "春", "summer": "夏",
                     "autumn": "秋", "winter": "冬"}.get(clock.season, "")
        season_col = {"spring": (150, 186, 130), "summer": (222, 176, 96),
                      "autumn": (206, 132, 84), "winter": (150, 168, 200)}.get(
                          clock.season, PALETTE["gold"])
        badge = pygame.Rect(p.x + 12, p.y + 30, 20, 20)
        pygame.draw.circle(surf, season_col, badge.center, 10)
        pygame.draw.circle(surf, PALETTE["ink"], badge.center, 10, 1)
        draw_mixed(surf, season_cn, (badge.centerx, badge.y + 3), 12,
                   (252, 250, 246), align="center")
        draw_mixed(surf, clock.clock_text, (p.right - 14, p.y + 8), 22,
                   PALETTE["ink"], align="right")
        # 天气
        wname = {"clear": "晴 Clear", "cloudy": "多云 Cloudy", "rain": "雨 Rain",
                 "storm": "暴雨 Storm", "snow": "雪 Snow", "wind": "大风 Wind"}
        draw_mixed(surf, wname.get(clock.weather, ""), (p.right - 14, p.y + 38),
                   12, PALETTE["ink_soft"], align="right")

        # ---- 右上：金币（数字平滑滚动）----
        gp = pygame.Rect(view_w - 140, 14, 124, 34)
        panel(surf, gp, PALETTE["paper"], 214, PALETTE["ink"], 120)
        if "gold_coin" in self.icons:
            # 金币轻微跳动，暗示数值变化
            bob = int(abs((self._gold.value - self._gold.target)) * 0.6)
            surf.blit(self.icons["gold_coin"], (gp.x + 9, gp.y + 11 - bob))
        draw_mixed(surf, f"{int(round(self._gold.value)):,}",
                   (gp.right - 12, gp.y + 9), 17, PALETTE["ink"], align="right")

        # ---- 右下：体力 / 生命 ----
        # 布局：图标 | 进度条 | 数值（三段横向，互不重叠）
        stats = pygame.Rect(view_w - 148, view_h - 70, 132, 56)
        panel(surf, stats, PALETTE["paper"], 214, PALETTE["ink"], 120)
        icon_x = stats.x + 8
        bar_x = stats.x + 26
        bar_w = 52
        num_x = stats.right - 10

        # 体力行
        e_ratio = max(0.0, min(1.0, self._energy.value / max(1, player.max_energy)))
        low = e_ratio <= 0.25
        if "energy" in self.icons:
            surf.blit(self.icons["energy"], (icon_x, stats.y + 8))
        # 低体力时条闪烁
        flash = (math.sin(self.pulse * 7) * 0.5 + 0.5) if low else 0.0
        ec = PALETTE["leaf"] if e_ratio > 0.3 else PALETTE["rose"]
        if flash > 0:
            ec = mix(ec, (255, 236, 200), flash * 0.55)
        pygame.draw.rect(surf, PALETTE["paper_dim"], (bar_x, stats.y + 11, bar_w, 8))
        pygame.draw.rect(surf, ec, (bar_x, stats.y + 11, int(bar_w * e_ratio), 8))
        pygame.draw.rect(surf, PALETTE["ink"], (bar_x, stats.y + 11, bar_w, 8), 1)
        draw_mixed(surf, f"{int(round(self._energy.value))}",
                   (num_x, stats.y + 10), 11, PALETTE["ink_soft"], align="right")

        # 生命行
        h_ratio = max(0.0, min(1.0, self._hp.value / max(1, player.max_hp)))
        hurt = h_ratio <= 0.35
        if "heart" in self.icons:
            surf.blit(self.icons["heart"], (icon_x, stats.y + 30))
        hc = PALETTE["rose"]
        if hurt:
            hc = mix(hc, (255, 240, 240),
                     (math.sin(self.pulse * 6) * 0.5 + 0.5) * 0.5)
        pygame.draw.rect(surf, PALETTE["paper_dim"], (bar_x, stats.y + 33, bar_w, 8))
        pygame.draw.rect(surf, hc, (bar_x, stats.y + 33, int(bar_w * h_ratio), 8))
        pygame.draw.rect(surf, PALETTE["ink"], (bar_x, stats.y + 33, bar_w, 8), 1)
        draw_mixed(surf, f"{int(round(self._hp.value))}",
                   (num_x, stats.y + 32), 11, PALETTE["ink_soft"], align="right")

        # ---- 底部：快捷栏 ----
        self.draw_hotbar(surf, player, view_w, view_h)

        # ---- 通知（淡入 + 上浮 + 淡出）----
        if notification and notif_t > 0:
            self._notif_alpha.set(1.0)
        else:
            self._notif_alpha.set(0.0)
        alpha = int(255 * self._notif_alpha.value)
        if alpha > 4:
            tw, th = measure_mixed(notification, 15)
            # 淡入时轻微上浮
            slide = int((1.0 - self._notif_alpha.value) * 8)
            nb = pygame.Rect(view_w // 2 - tw // 2 - 18,
                             view_h - 116 + slide, tw + 36, th + 16)
            p2 = pygame.Surface((nb.w, nb.h), pygame.SRCALPHA)
            pygame.draw.rect(p2, (245, 241, 233, min(238, alpha)),
                             pygame.Rect(0, 0, nb.w, nb.h), border_radius=3)
            surf.blit(p2, nb.topleft)
            pygame.draw.rect(surf, (*PALETTE["ink"], min(200, alpha)), nb, 1,
                             border_radius=3)
            draw_mixed(surf, notification, (nb.centerx, nb.y + 8), 15,
                       (*PALETTE["ink"], alpha), align="center")

    def draw_hotbar(self, surf: pygame.Surface, player, view_w: int,
                    view_h: int) -> None:
        n = len(player.hotbar)
        slot = 32
        gap = 4
        total = n * slot + (n - 1) * gap
        x0 = view_w // 2 - total // 2
        y0 = view_h - 44
        for i in range(n):
            r = pygame.Rect(x0 + i * (slot + gap), y0, slot, slot)
            sel = (i == player.selected)
            # 选中格放大回弹动画
            pop = self._hotbar_pop[i] if i < len(self._hotbar_pop) else 0.0
            if pop > 0:
                scale = 1.0 + 0.22 * pop
                w2 = int(slot * scale)
                h2 = int(slot * scale)
                r = pygame.Rect(r.centerx - w2 // 2, r.centery - h2 // 2, w2, h2)
            # 选中格的柔和光晕（画在格子下方）
            if sel:
                gl = pygame.Surface((slot + 10, slot + 10), pygame.SRCALPHA)
                pygame.draw.rect(gl, (*PALETTE["gold"], 42),
                                 pygame.Rect(0, 0, gl.get_width(), gl.get_height()),
                                 border_radius=5)
                surf.blit(gl, (r.centerx - gl.get_width() // 2,
                               r.centery - gl.get_height() // 2))
            panel(surf, r, PALETTE["paper"], 226 if not sel else 246,
                  PALETTE["ink"], 200 if sel else 110, radius=2, shadow=False)
            if sel:
                pygame.draw.rect(surf, PALETTE["gold"], r, 1, border_radius=2)
            key = player.hotbar[i]
            if key:
                icon = self.icons.get(key)
                if icon:
                    surf.blit(icon, (r.centerx - icon.get_width() // 2,
                                     r.centery - icon.get_height() // 2))
            else:
                draw_mixed(surf, str(i + 1), (r.centerx, r.y + 8), 11,
                           PALETTE["paper_dim"], align="center")
            # 快捷键数字角标（左上角，不压住图标）
            draw_mixed(surf, str(i + 1), (r.x + 3, r.y + 2), 9,
                       PALETTE["ink_soft"], align="left")

        # ---- 快捷栏左侧：已装备一览 ----
        self.draw_gear_strip(surf, player, view_w, view_h)

    def draw_gear_strip(self, surf: pygame.Surface, player,
                        view_w: int, view_h: int) -> None:
        """快捷栏左侧的装备小条：显示当前穿戴与属性加成。"""
        eq = getattr(player, "equipment", None)
        if not eq:
            return
        from .equipment import GEAR, SLOTS
        items = [(slot, eq[slot]) for slot in SLOTS if slot in eq]
        if not items:
            return
        slot = 26
        gap = 3
        x0 = view_w // 2 - (10 * 32 + 9 * 4) // 2 - len(items) * (slot + gap) - 10
        y0 = view_h - 38
        for i, (_sl, key) in enumerate(items):
            r = pygame.Rect(x0 + i * (slot + gap), y0, slot, slot)
            panel(surf, r, PALETTE["paper"], 210, PALETTE["ink"], 110,
                  radius=2, shadow=False)
            icon = self.icons.get(key)
            if icon:
                surf.blit(icon, (r.centerx - icon.get_width() // 2,
                                 r.centery - icon.get_height() // 2))
        # 属性加成摘要
        st = getattr(player, "gear_stats", None)
        if st:
            bits = []
            if st.get("move"):
                bits.append(f"移 {st['move']}%")
            if st.get("energy"):
                bits.append(f"力 {st['energy']}")
            if st.get("hp"):
                bits.append(f"血 {st['hp']}")
            if st.get("power"):
                bits.append(f"工 {st['power']}")
            if st.get("atk"):
                bits.append(f"攻 {st['atk']}")
            if st.get("fish"):
                bits.append(f"钓 {st['fish']}%")
            if bits:
                draw_mixed(surf, " ".join(bits),
                           (x0 - 6, y0 + slot // 2), 10,
                           PALETTE["ink_soft"], PALETTE["gold"], align="right")


# --------------------------------------------------------------------------
# 物品栏 / 容器界面
# --------------------------------------------------------------------------
class ContainerUI:
    """通用网格容器界面（背包、箱子、商店）。"""

    CELL = 30
    GAP = 3

    def __init__(self, icons: Dict[str, pygame.Surface]) -> None:
        self.icons = icons
        self.hover = -1
        self.mouse = (0, 0)

    def grid_rect(self, x: int, y: int, cols: int, rows: int) -> pygame.Rect:
        w = cols * self.CELL + (cols - 1) * self.GAP
        h = rows * self.CELL + (rows - 1) * self.GAP
        return pygame.Rect(x, y, w, h)

    def cell_rect(self, x: int, y: int, idx: int) -> pygame.Rect:
        cols = 10
        cx = idx % cols
        cy = idx // cols
        return pygame.Rect(x + cx * (self.CELL + self.GAP),
                           y + cy * (self.CELL + self.GAP),
                           self.CELL, self.CELL)

    def draw_grid(self, surf: pygame.Surface, rect: pygame.Rect,
                  slots: List[Optional[str]], counts: Dict[str, int],
                  cols: int = 10) -> int:
        for i, key in enumerate(slots):
            r = self.cell_rect(rect.x, rect.y, i)
            if r.right > rect.right or r.bottom > rect.bottom:
                break
            panel(surf, r, PALETTE["paper_warm"], 200, PALETTE["ink"], 70,
                  radius=2, shadow=False)
            if key:
                icon = self.icons.get(key)
                if icon:
                    surf.blit(icon, (r.centerx - icon.get_width() // 2,
                                     r.centery - icon.get_height() // 2 - 1))
                n = counts.get(key, 0)
                if n > 1:
                    draw_mixed(surf, str(n), (r.right - 3, r.bottom - 12), 11,
                               PALETTE["paper"], align="right")
                    draw_mixed(surf, str(n), (r.right - 4, r.bottom - 13), 11,
                               PALETTE["ink"], align="right")
        return len(slots)

    def draw_tooltip(self, surf: pygame.Surface, key: Optional[str],
                     counts: Dict[str, int], mx: int, my: int) -> None:
        if not key:
            return
        item = ITEMS.get(key)
        if not item:
            return
        lines_cn = [item.name_cn]
        lines_en = [item.name_en]
        if item.desc_cn:
            lines_cn.append(item.desc_cn)
        if item.category == "crop":
            cd = CROPS.get(key)
            if cd:
                lines_cn.append(f"生长 {sum(cd.days)} 天")
                lines_en.append(f"Grows in {sum(cd.days)} days")
        if item.category == "seed":
            base = key[:-5]
            cd = CROPS.get(base)
            if cd:
                lines_cn.append(f"收获 {cd.harvest}")
                lines_en.append(f"Harvest: {cd.harvest}")
        if item.sell:
            lines_cn.append(f"售价 {item.sell}G")
            lines_en.append(f"Sells for {item.sell}G")
        if item.energy:
            lines_cn.append(f"体力 +{item.energy}")
            lines_en.append(f"Energy +{item.energy}")
        if item.health:
            lines_cn.append(f"生命 +{item.health}")
            lines_en.append(f"Health +{item.health}")
        if item.season:
            lines_cn.append("季节 " + "/".join(item.season))
            lines_en.append("Seasons " + "/".join(item.season))

        w = max(measure_mixed(l, 13)[0] for l in lines_cn + lines_en) + 24
        h = 18 + len(lines_cn) * 18 + len(lines_en) * 15 + 8
        x = min(mx + 14, BASE_W - w - 10)
        y = min(my + 14, BASE_H - h - 10)
        r = pygame.Rect(x, y, w, h)
        panel(surf, r, PALETTE["paper"], 244, PALETTE["ink"], 200)
        yy = y + 8
        for l in lines_cn:
            draw_mixed(surf, l, (x + 12, yy), 13, PALETTE["ink"])
            yy += 18
        for l in lines_en:
            draw_mixed(surf, l, (x + 12, yy), 11, PALETTE["ink_soft"], PALETTE["gold"])
            yy += 15


# --------------------------------------------------------------------------
# 标题画面
# --------------------------------------------------------------------------
def draw_title(surf: pygame.Surface, t: float) -> None:
    """标题画面：极简、留白、大字排版。"""
    # 背景渐变
    for y in range(BASE_H):
        t01 = y / BASE_H
        c = mix(PALETTE["sky"], PALETTE["paper_warm"], t01 ** 0.8)
        pygame.draw.line(surf, c, (0, y), (BASE_W, y))

    # 远景山
    for layer, (alpha, col, base) in enumerate([
        (60, mix(PALETTE["leaf_pale"], PALETTE["sky"], 0.55), BASE_H - 96),
        (100, mix(PALETTE["leaf"], PALETTE["sky"], 0.35), BASE_H - 56),
    ]):
        pts = []
        for x in range(0, BASE_W + 16, 16):
            h = int(28 * (1 + math.sin(x * 0.013 + layer * 2.1)))
            pts.append((x, base - h))
        pts += [(BASE_W, BASE_H), (0, BASE_H)]
        s = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
        pygame.draw.polygon(s, (*col, alpha), pts)
        surf.blit(s, (0, 0))

    # 草地
    gr = pygame.Surface((BASE_W, 90), pygame.SRCALPHA)
    pygame.draw.rect(gr, (*PALETTE["grass"], 235), pygame.Rect(0, 0, BASE_W, 90))
    pygame.draw.rect(gr, (*shade(PALETTE["grass"], 0.85), 235),
                     pygame.Rect(0, 84, BASE_W, 6))
    surf.blit(gr, (0, BASE_H - 90))

    # 飘动的云
    for i, (cx, cy, cs) in enumerate([(150, 80, 1.0), (420, 56, 0.8),
                                      (700, 100, 1.2), (860, 66, 0.7)]):
        ox = int(math.sin(t * 0.25 + i) * 26)
        for dx, dy, r in [(-14, 0, 13), (0, -6, 17), (14, 0, 12)]:
            pygame.draw.circle(surf, (252, 250, 246),
                               (int(cx + ox + dx * cs), int(cy + dy * cs)),
                               int(r * cs))

    # 主标题
    bob = math.sin(t * 1.2) * 3
    title_cn = FONTS.cn(64)
    ts = title_cn.render(TITLE, True, PALETTE["ink"])
    surf.blit(ts, (BASE_W // 2 - ts.get_width() // 2, 138 + bob))
    # 英文副标题
    en = FONTS.en(20)
    es = en.render(TITLE_EN, True, PALETTE["gold"])
    surf.blit(es, (BASE_W // 2 - es.get_width() // 2, 214 + bob))
    # 分隔线
    pygame.draw.line(surf, PALETTE["ink_soft"], (BASE_W // 2 - 90, 248 + bob),
                     (BASE_W // 2 + 90, 248 + bob), 1)
    draw_mixed(surf, "像素田园 · 慢生活沙盒", (BASE_W // 2, 258 + bob), 14,
               PALETTE["ink_soft"], align="center")
    draw_mixed(surf, "A Pixel Pastoral Sandbox", (BASE_W // 2, 280 + bob), 12,
               PALETTE["ink_soft"], PALETTE["gold"], align="center")


# --------------------------------------------------------------------------
# 菜单按钮
# --------------------------------------------------------------------------
class Menu:
    """垂直菜单：选中项平滑过渡 + 鼠标悬停高亮 + 滑动指示条。"""

    def __init__(self, items: List[Tuple[str, str, str]]) -> None:
        # (中文, 英文, 动作)
        self.items = items
        self.index = 0
        self.hover = -1
        self.rect = pygame.Rect(0, 0, 0, 0)
        # 动画
        self._marker_y = 0.0       # 指示条当前位置（像素）
        self._marker_init = False
        self._hl = [0.0] * len(items)   # 每项的悬停/选中高亮强度
        self._t = 0.0

    def layout(self, cx: int, cy: int, w: int = 260, gap: int = 44) -> None:
        h = len(self.items) * gap
        self.rect = pygame.Rect(cx - w // 2, cy - h // 2, w, h)

    def update(self, dt: float) -> None:
        """推进高亮动画。"""
        self._t += dt
        for i in range(len(self.items)):
            target = 1.0 if (i == self.index or i == self.hover) else 0.0
            self._hl[i] += (target - self._hl[i]) * min(1.0, dt * 14)
        # 指示条滑动
        target_y = self.rect.y + self.index * 44
        if not self._marker_init:
            self._marker_y = target_y
            self._marker_init = True
        else:
            self._marker_y += (target_y - self._marker_y) * min(1.0, dt * 18)

    def update_hover(self, mouse: Tuple[int, int]) -> None:
        """根据鼠标位置更新悬停项。"""
        self.hover = -1
        for i in range(len(self.items)):
            r = pygame.Rect(self.rect.x, self.rect.y + i * 44,
                            self.rect.w, 38)
            if r.collidepoint(mouse):
                self.hover = i
                return

    def draw(self, surf: pygame.Surface, t: float) -> None:
        # 整块菜单的半透明底板，保证在任何背景上都有足够对比度
        board = pygame.Surface((self.rect.w + 24, self.rect.h + 16),
                               pygame.SRCALPHA)
        pygame.draw.rect(board, (246, 242, 234, 150),
                         pygame.Rect(0, 0, board.get_width(), board.get_height()),
                         border_radius=6)
        surf.blit(board, (self.rect.x - 12, self.rect.y - 8))

        # 滑动指示条
        if self._marker_init:
            mr = pygame.Rect(self.rect.x, int(self._marker_y),
                             self.rect.w, 38)
            glow = pygame.Surface((mr.w + 12, mr.h + 12), pygame.SRCALPHA)
            pygame.draw.rect(glow, (*PALETTE["gold"], 34),
                             pygame.Rect(0, 0, glow.get_width(), glow.get_height()),
                             border_radius=5)
            surf.blit(glow, (mr.x - 6, mr.y - 6))

        for i, (cn, en, _) in enumerate(self.items):
            y = self.rect.y + i * 44
            r = pygame.Rect(self.rect.x, y, self.rect.w, 38)
            sel = (i == self.index)
            hl = self._hl[i] if i < len(self._hl) else 0.0

            if hl > 0.02:
                # 悬停/选中背景（强度随动画过渡）
                panel(surf, r, PALETTE["paper"], int(236 * hl),
                      PALETTE["ink"], int(190 * hl), radius=2, shadow=False)
            if sel:
                pygame.draw.rect(surf, PALETTE["gold"], r, 1, border_radius=2)
                # 左侧标记
                pygame.draw.rect(surf, PALETTE["gold"],
                                 (r.x + 6, r.y + 10, 3, 18))

            # 文字：选中时轻微右移并变亮
            dx = int(4 * hl)
            text_col = PALETTE["ink"] if hl > 0.5 else PALETTE["ink_soft"]
            draw_mixed(surf, cn, (r.centerx + dx, r.y + 5), 17, text_col,
                       align="center")
            draw_mixed(surf, en.upper(), (r.centerx + dx, r.y + 23), 10,
                       PALETTE["ink_soft"], PALETTE["gold"], align="center")

    def move(self, d: int) -> None:
        self.index = (self.index + d) % len(self.items)

    def activate(self) -> str:
        return self.items[self.index][2]
