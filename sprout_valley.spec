# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller 打包配置 · 穗谷镇 / Sprout Valley
============================================
产出：单文件 Windows 可执行程序（双击即玩，不需要安装 Python）。

构建：
    python -m tools.make_icon        # 生成图标（已提交，通常无需重跑）
    pyinstaller --noconfirm --clean sprout_valley.spec

或用封装脚本：
    python tools/build_exe.py
"""

import os

ROOT = os.path.abspath(os.getcwd())

# 打包进 EXE 的资源：音频 + 图标（sprites 由 art.py 运行时生成，无需打包）
datas = [
    (os.path.join(ROOT, "sprout", "assets", "audio"),
     os.path.join("sprout", "assets", "audio")),
    (os.path.join(ROOT, "sprout", "assets", "icon.png"),
     os.path.join("sprout", "assets", "icon.png")),
    (os.path.join(ROOT, "sprout", "assets", "icon.ico"),
     os.path.join("sprout", "assets", "icon.ico")),
]

# 这些库跟游戏运行无关，排掉可以显著减小体积
excludes = [
    "tkinter", "unittest", "test", "pydoc", "doctest",
    "distutils", "setuptools", "pip", "wheel",
    "PIL", "numpy", "pandas", "matplotlib", "scipy",
    "IPython", "notebook", "pytest", "email", "http",
    "xmlrpc", "pdb", "lib2to3", "sqlite3", "venv",
]

a = Analysis(
    ['main.py'],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=[
        'sprout',
        'sprout.art',
        'sprout.audio_gen',
        'sprout.codex',
        'sprout.combat',
        'sprout.config',
        'sprout.entities',
        'sprout.equipment',
        'sprout.game',
        'sprout.lighting',
        'sprout.minimap',
        'sprout.prefs',
        'sprout.quests',
        'sprout.schedule',
        'sprout.seasons',
        'sprout.settings',
        'sprout.systems',
        'sprout.ui',
        'sprout.verify',
        'sprout.weather',
        'sprout.world',
        # pygame 的音频后端
        'pygame.mixer',
        'pygame.font',
        'pygame.image',
        'pygame.draw',
        'pygame.transform',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='穗谷镇',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,                # 无控制台窗口（双击即出游戏画面）
    disable_windowed_traceback=False,   # 致命错误时仍弹出 PyInstaller 的提示框
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(ROOT, "sprout", "assets", "icon.ico"),
    version=os.path.join(ROOT, "version_info.txt"),
)
