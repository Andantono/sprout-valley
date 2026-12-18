#!/usr/bin/env python3
"""
穗谷镇 · 一键打包 EXE
=====================
把游戏打包成单文件 Windows 可执行程序（双击即玩，无需装 Python）。

用法：
    python tools/build_exe.py            # 打包 + 自检 + 部署到桌面
    python tools/build_exe.py --no-deploy   # 只打包，不复制到桌面

产物：
    dist/穗谷镇.exe          单文件可执行程序
    ~/.sprout_valley/verify_report.json   打包后的内部自检报告
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE_NAME = "穗谷镇.exe"
DIST = os.path.join(ROOT, "dist")
DESKTOP_NAME = "穗谷镇 Sprout Valley.exe"


def run(cmd: list, **kw) -> int:
    print("  $", " ".join(cmd))
    return subprocess.call(cmd, **kw)


def main() -> int:
    print("=" * 54)
    print("  穗谷镇 · 打包 EXE")
    print("=" * 54)

    # --- 1. 依赖检查 ---
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("\n[1/5] 安装 PyInstaller（使用清华镜像）...")
        code = run([sys.executable, "-m", "pip", "install", "pyinstaller",
                    "-i", "https://pypi.tuna.tsinghua.edu.cn/simple",
                    "--timeout", "120", "--retries", "5"])
        if code != 0:
            print("!! PyInstaller 安装失败")
            return 1
    else:
        print("\n[1/5] PyInstaller 已就绪")

    # --- 2. 生成图标 ---
    print("\n[2/5] 生成应用图标...")
    if run([sys.executable, "-m", "tools.make_icon"], cwd=ROOT) != 0:
        print("!! 图标生成失败")
        return 1

    # --- 3. 打包 ---
    print("\n[3/5] 打包中（首次可能需要一两分钟）...")
    code = run([sys.executable, "-m", "PyInstaller", "--noconfirm",
                "--clean", "sprout_valley.spec"], cwd=ROOT)
    if code != 0:
        print("!! 打包失败")
        return 1

    exe = os.path.join(DIST, EXE_NAME)
    if not os.path.exists(exe):
        print(f"!! 未找到产物 {exe}")
        return 1
    size_mb = os.path.getsize(exe) / 1024 / 1024
    print(f"\n  产物: {exe}  ({size_mb:.1f} MB)")

    # --- 4. 在 EXE 内部跑一遍自检 ---
    print("\n[4/5] 在 EXE 内部运行打包自检...")
    report = os.path.join(os.path.expanduser("~"), ".sprout_valley",
                          "verify_report.json")
    os.makedirs(os.path.dirname(report), exist_ok=True)
    if os.path.exists(report):
        os.remove(report)
    run([exe, "--verify", report])
    if os.path.exists(report):
        import json
        with open(report, encoding="utf-8") as fp:
            data = json.load(fp)
        for name, item in data.get("checks", {}).items():
            mark = "OK  " if item.get("ok") else "FAIL"
            print(f"    [{mark}] {name}")
        if not data.get("passed"):
            print("!! 自检未通过，请检查上面的报告")
            return 1
    else:
        print("!! 自检没有产出报告")
        return 1

    # --- 5. 部署到桌面 ---
    if "--no-deploy" in sys.argv:
        print("\n[5/5] 跳过桌面部署（--no-deploy）")
        return 0

    print("\n[5/5] 部署到桌面...")
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(desktop):
        print(f"    找不到桌面目录 {desktop}，跳过")
        return 0
    target = os.path.join(desktop, DESKTOP_NAME)
    try:
        shutil.copy2(exe, target)
        print(f"    已复制到 {target}")
    except Exception as exc:
        print(f"    复制失败：{exc}")
        return 1

    print("\n" + "=" * 54)
    print("  打包完成！双击桌面上的「穗谷镇 Sprout Valley.exe」即可游玩")
    print("=" * 54)
    return 0


if __name__ == "__main__":
    sys.exit(main())
