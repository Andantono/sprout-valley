#!/usr/bin/env python3
"""
穗谷镇 / Sprout Valley —— 启动入口
====================================
用法：
    python main.py                # 正常启动
    python main.py --headless     # 无窗口运行（自检）

打包成 EXE 后同样从这个文件入口：
    PyInstaller 会把 sprout 包与 assets 一起塞进可执行文件，
    运行时由 sprout.config.resource_dir() 定位解包后的资源目录。
"""

from __future__ import annotations

import os
import sys
import traceback

# 确保从任意目录启动都能正确导入
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

FROZEN = getattr(sys, "frozen", False)


def _log_dir() -> str:
    """崩溃日志目录：EXE 模式下放在用户目录，避免写程序目录被拒绝。"""
    if FROZEN:
        d = os.path.join(os.path.expanduser("~"), ".sprout_valley")
    else:
        d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.path.expanduser("~")
    return d


def _report_crash(exc: BaseException) -> None:
    """无控制台模式下把异常写进日志，并弹一个系统对话框告知用户。"""
    tb = traceback.format_exc()
    log_path = os.path.join(_log_dir(), "crash.log")
    try:
        with open(log_path, "w", encoding="utf-8") as fp:
            fp.write(tb)
    except Exception:
        log_path = "(无法写入日志)"

    sys.stderr.write(tb)

    if FROZEN:
        # 用 Windows 原生 MessageBox 弹窗，避免静默退出
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                None,
                f"穗谷镇遇到了一个错误：\n\n"
                f"{type(exc).__name__}: {exc}\n\n"
                f"详细信息已写入：\n{log_path}",
                "穗谷镇 · 启动失败",
                0x10)          # MB_ICONERROR
        except Exception:
            pass


def main() -> None:
    # 打包自检：在 EXE 内部跑一遍资源与渲染体检
    if "--verify" in sys.argv:
        from sprout.verify import run
        idx = sys.argv.index("--verify")
        out = (sys.argv[idx + 1] if len(sys.argv) > idx + 1
               else os.path.join(os.path.expanduser("~"), ".sprout_valley",
                                 "verify_report.json"))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        sys.exit(run(out))

    try:
        from sprout.game import main as game_main
    except Exception as exc:            # 导入阶段就失败（缺依赖等）
        _report_crash(exc)
        raise
    try:
        game_main()
    except SystemExit:
        raise
    except BaseException as exc:
        _report_crash(exc)
        raise


if __name__ == "__main__":
    main()
