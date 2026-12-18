#!/usr/bin/env python3
"""
穗谷镇 · 应用图标生成器
=======================
用代码绘制一枚 32×32 的像素风幼苗图标，再放大成多尺寸 ICO，
供 PyInstaller 打包进 EXE 使用（不依赖任何外部素材）。

用法：
    python -m tools.make_icon [输出路径.ico]
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame

from sprout.config import PALETTE

LOGICAL = 32          # 逻辑像素尺寸
SCALE = 8             # 放大倍数
OUT_SIZE = LOGICAL * SCALE

P = PALETTE


def _mix(c1, c2, t: float):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


def draw_icon() -> pygame.Surface:
    """绘制 32×32 逻辑像素的图标，返回未放大的表面。"""
    surf = pygame.Surface((LOGICAL, LOGICAL))
    surf.fill(P["paper_warm"])

    # --- 天空：自上而下由暖纸色渐变到淡沙色 ---
    top, bottom = P["sky"], P["sand"]
    for y in range(LOGICAL):
        t = y / float(LOGICAL - 1)
        pygame.draw.line(surf, _mix(top, bottom, t), (0, y), (LOGICAL, y))

    # --- 右上角的小太阳（琥珀色点缀）---
    sun = P["amber"]
    pygame.draw.circle(surf, sun, (25, 6), 3)
    pygame.draw.circle(surf, _mix(sun, P["paper_warm"], 0.45), (25, 6), 4, 1)

    # --- 远山剪影（压暗一档的叶绿）---
    hill = P["grass_dark"]
    pygame.draw.rect(surf, hill, (0, 17, LOGICAL, 3))
    pygame.draw.rect(surf, hill, (2, 15, 6, 2))
    pygame.draw.rect(surf, hill, (22, 14, 8, 3))

    # --- 土丘 ---
    soil = P["soil"]
    pygame.draw.ellipse(surf, soil, (4, 20, 24, 11))
    pygame.draw.ellipse(surf, P["soil_dark"], (6, 24, 20, 7))
    pygame.draw.rect(surf, P["soil_wet"], (8, 28, 16, 3))

    # --- 草叶 ---
    grass = P["grass"]
    for gx in (7, 10, 22, 25):
        pygame.draw.line(surf, grass, (gx, 26), (gx - 1, 22), 1)
        pygame.draw.line(surf, grass, (gx, 26), (gx + 1, 23), 1)

    # --- 幼苗：茎 + 两片子叶 ---
    stem = P["leaf_dark"]
    ink = P["ink"]
    soft = P["ink_soft"]
    # 茎
    pygame.draw.rect(surf, stem, (15, 11, 2, 10))

    leaf = P["leaf"]
    leaf_pale = P["leaf_pale"]

    def outlined_ellipse(rect, color, grow=1):
        pygame.draw.ellipse(surf, soft,
                             (rect[0] - grow, rect[1] - grow,
                              rect[2] + grow * 2, rect[3] + grow * 2))
        pygame.draw.ellipse(surf, color, rect)

    # 左叶（低、宽）
    outlined_ellipse((6, 13, 9, 5), leaf)
    pygame.draw.ellipse(surf, leaf_pale, (7, 14, 5, 2))
    # 右叶（高）
    outlined_ellipse((17, 8, 9, 6), leaf)
    pygame.draw.ellipse(surf, leaf_pale, (18, 9, 6, 3))
    # 叶脉
    pygame.draw.line(surf, P["leaf_dark"], (16, 15), (9, 16), 1)
    pygame.draw.line(surf, P["leaf_dark"], (17, 12), (24, 11), 1)

    # --- 顶芽（居中偏上）---
    outlined_ellipse((13, 5, 6, 6), leaf_pale)
    pygame.draw.ellipse(surf, leaf, (14, 6, 4, 4))
    pygame.draw.rect(surf, stem, (15, 10, 2, 3))

    # --- 一像素墨线描边：给图标一点手绘感 ---
    pygame.draw.rect(surf, ink, (0, 0, LOGICAL, 1), 1)
    pygame.draw.rect(surf, ink, (0, LOGICAL - 1, LOGICAL, 1), 1)
    pygame.draw.rect(surf, ink, (0, 0, 1, LOGICAL), 1)
    pygame.draw.rect(surf, ink, (LOGICAL - 1, 0, 1, LOGICAL), 1)

    return surf


def main() -> None:
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "build", "sprout_valley.ico")

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)

    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((16, 16))

    small = draw_icon()
    big = pygame.transform.scale(small, (OUT_SIZE, OUT_SIZE))

    # 预览 PNG（放在 build/ 下）
    png = os.path.splitext(out)[0] + ".png"
    pygame.image.save(big, png)

    # 随游戏打包的窗口图标（源码模式与 EXE 都要用）
    pkg_icon = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "sprout", "assets", "icon.png")
    os.makedirs(os.path.dirname(pkg_icon), exist_ok=True)
    pygame.image.save(big, pkg_icon)

    # 交给 Pillow 写出多尺寸 ICO
    from PIL import Image
    img = Image.frombytes("RGBA", big.get_size(),
                           pygame.image.tostring(big, "RGBA"))
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
             (128, 128), (256, 256)]
    img.save(out, format="ICO", sizes=sizes)

    # 随仓库一起提交的 ICO（打包脚本直接引用它）
    pkg_ico = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "sprout", "assets", "icon.ico")
    img.save(pkg_ico, format="ICO", sizes=sizes)

    print(f"图标已生成: {out}")
    print(f"预览 PNG  : {png}")
    print(f"窗口图标  : {pkg_icon}")
    print(f"仓库 ICO  : {pkg_ico}")
    print(f"尺寸      : {OUT_SIZE}×{OUT_SIZE}")


if __name__ == "__main__":
    main()
