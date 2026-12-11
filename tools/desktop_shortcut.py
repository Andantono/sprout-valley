"""
Sprout Valley · 桌面入口安装
=============================
在桌面创建可直接双击运行的启动器：

  穗谷镇 · 启动游戏.bat        → 运行游戏
  穗谷镇 · 打开项目文件夹.bat  → 用资源管理器打开源码目录
  穗谷镇 · 同步到 GitHub.bat   → 提交并推送本地改动

说明：Windows 的 .lnk 需要 COM / Shell API 创建，在部分受限环境中被安全策略
拦截。直接放置 .bat 启动器同样支持桌面双击，且零依赖、零拦截。

用法：python -m tools.desktop_shortcut
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPRITE = "穗谷镇"


def desktop_dir() -> str:
    user = os.path.expanduser("~")
    for cand in (os.path.join(user, "Desktop"),
                 os.path.join(user, "OneDrive", "Desktop"),
                 os.path.join(user, "OneDrive", "桌面")):
        if os.path.isdir(cand):
            return cand
    return os.path.join(user, "Desktop")


LAUNCH_GAME = """@echo off
chcp 65001 >nul
title 穗谷镇 · Sprout Valley
cd /d "{proj}"
call run_game.bat
"""

OPEN_FOLDER = """@echo off
chcp 65001 >nul
title 穗谷镇 · 项目文件夹
cd /d "{proj}"
echo   正在打开项目文件夹...
echo   在这里编辑代码后，双击桌面上的"同步到 GitHub"即可提交并推送。
echo.
start "" "{proj}"
echo   已打开。
timeout /t 2 >nul
"""

SYNC = """@echo off
chcp 65001 >nul
title 穗谷镇 · 同步到 GitHub
cd /d "{proj}"
echo.
echo   本地修改 -^> 提交 -^> 推送云端
echo.
call sync.bat
"""


def main() -> int:
    desk = desktop_dir()
    os.makedirs(desk, exist_ok=True)
    print(f"桌面目录: {desk}")

    items = [
        (f"{SPRITE} · 启动游戏.bat", LAUNCH_GAME),
        (f"{SPRITE} · 打开项目文件夹.bat", OPEN_FOLDER),
        (f"{SPRITE} · 同步到 GitHub.bat", SYNC),
    ]
    ok = 0
    for name, tmpl in items:
        path = os.path.join(desk, name)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(tmpl.format(proj=PROJECT))
            print(f"  [OK] {name}")
            ok += 1
        except Exception as e:
            print(f"  [FAIL] {name}: {e}")

    print(f"\n完成，成功创建 {ok}/{len(items)} 个桌面启动器。")
    print("双击即可运行；也可用右键菜单发送到桌面创建快捷方式。")
    return 0 if ok == len(items) else 1


if __name__ == "__main__":
    sys.exit(main())
