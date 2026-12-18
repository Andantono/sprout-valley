"""
Sprout Valley · 主游戏
======================
游戏主循环、状态机、场景渲染、输入处理。
"""

from __future__ import annotations

import math
import os
import random
import sys
import time
from typing import Dict, List, Optional, Tuple

import pygame

from . import art, config, ui
from .config import (
    AUDIO_DIR,
    BASE_H,
    BASE_W,
    CROPS,
    DAY_END_MIN,
    FPS,
    ITEMS,
    NPC_DEFS,
    PALETTE,
    SAVE_DIR,
    SCALE,
    SEASONS,
    SEASON_TINT,
    TILE,
    TITLE,
    TITLE_EN,
    TOOLS,
    WEATHER_CN,
    mix,
    shade,
)
from .art import CACHE, CROP_ART, ground_shadow
from .entities import NPC, Player, Slime, make_slime_frames
from .systems import (
    ActionResult,
    Clock,
    Fishing,
    Interaction,
    Shop,
    Social,
    advance_day,
    forage_object,
    harvest_plot,
    has_save,
    load_game,
    save_game,
    ship_items,
)
from .quests import (
    ACHIEVEMENTS,
    Achievements,
    Festival,
    FESTIVALS,
    QuestLog,
    QUEST_BY_KEY,
    festival_gift,
    festival_on,
)
from .schedule import Crafting, RECIPES, Scheduler
from .codex import Collection
from .settings import CONTROLS, SETTINGS, SettingsState
from .combat import CombatSystem, SLIME_AI
from .input import InputManager
from .lighting import (
    SCENE_GRADE,
    Ambient,
    LightEngine,
    apply_weather_grade,
    darkness_of,
    grade_at,
    time_darkness,
)
from .minimap import Minimap
from .prefs import load_config, save_config
from .weather import WeatherFX
from .ui import (
    ContainerUI,
    HUD,
    Menu,
    divider,
    draw_mixed,
    measure_mixed,
    panel,
    rule_title,
)
from .world import Object, Tile, World, build_worlds


# --------------------------------------------------------------------------
# 音频管理
# --------------------------------------------------------------------------
class Audio:
    """音频管理：背景音乐切换 + 音效播放。"""

    def __init__(self) -> None:
        self.enabled = True
        self.music_volume = 0.55
        self.sfx_volume = 0.6
        self.sounds: Dict[str, pygame.mixer.Sound] = {}
        self.current_bgm = ""
        self.music_ready = False

    def init(self) -> None:
        try:
            pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
        except Exception:
            self.enabled = False
            return
        from .config import AUDIO_DIR as _AUDIO_DIR
        for fn in os.listdir(_AUDIO_DIR):
            if not fn.endswith(".wav"):
                continue
            key = fn[4:-4]
            try:
                snd = pygame.mixer.Sound(os.path.join(_AUDIO_DIR, fn))
                snd.set_volume(self.sfx_volume)
                self.sounds[key] = snd
            except Exception:
                pass
        self.music_ready = True

    def play(self, name: str) -> None:
        if not self.enabled:
            return
        snd = self.sounds.get(name)
        if snd:
            snd.set_volume(self.sfx_volume)
            try:
                snd.play()
            except Exception:
                pass

    def play_music(self, name: str) -> None:
        if not self.enabled or not self.music_ready:
            return
        if name == self.current_bgm:
            return
        self.current_bgm = name
        try:
            pygame.mixer.music.load(
                os.path.join(AUDIO_DIR, f"bgm_{name}.wav"))
            pygame.mixer.music.set_volume(self.music_volume)
            pygame.mixer.music.play(loops=-1, fade_ms=900)
        except Exception:
            pass

    def stop_music(self) -> None:
        if self.enabled and self.music_ready:
            try:
                pygame.mixer.music.fadeout(600)
            except Exception:
                pass
        self.current_bgm = ""

    def fade_music(self, v: float) -> None:
        self.music_volume = max(0.0, min(1.0, v))
        if self.enabled and self.music_ready:
            try:
                pygame.mixer.music.set_volume(self.music_volume)
            except Exception:
                pass


# --------------------------------------------------------------------------
# 粒子与特效
# --------------------------------------------------------------------------
class Particles:
    def __init__(self) -> None:
        self.items: List[Dict] = []
        self.texts: List[Dict] = []

    def burst(self, x: float, y: float, kind: str, color) -> None:
        specs = {
            "dust": (6, 40, 0.6, (198, 178, 140)),
            "chips": (8, 70, 0.7, (150, 140, 130)),
            "water": (7, 45, 0.5, (150, 200, 224)),
            "sparkle": (10, 55, 0.9, (250, 232, 170)),
            "hit": (9, 90, 0.5, (214, 110, 104)),
        }
        n, spd, life, col = specs.get(kind, specs["dust"])
        for _ in range(n):
            self.items.append({
                "x": x, "y": y,
                "vx": random.uniform(-spd, spd),
                "vy": random.uniform(-spd * 0.9, -spd * 0.25),
                "life": life * random.uniform(0.7, 1.3),
                "max": life,
                "color": col if color is None else color,
                "size": 2,
            })

    def float_text(self, x: float, y: float, text: str, color) -> None:
        self.texts.append({"x": x, "y": y, "text": text, "life": 1.4,
                           "max": 1.4, "color": color})

    def update(self, dt: float) -> None:
        for p in list(self.items):
            p["life"] -= dt
            p["x"] += p["vx"] * dt
            p["y"] += p["vy"] * dt
            p["vy"] += 240 * dt
            if p["life"] <= 0:
                self.items.remove(p)
        for t in list(self.texts):
            t["life"] -= dt
            t["y"] -= 26 * dt
            if t["life"] <= 0:
                self.texts.remove(t)

    def draw(self, surf: pygame.Surface, cam_x: int, cam_y: int) -> None:
        for p in self.items:
            # life 可能因浮点误差略大于 max，alpha 必须夹在 0..255
            a = int(255 * max(0.0, min(1.0, p["life"] / p["max"])))
            if a <= 0:
                continue
            col = p["color"]
            rgba = (col[0], col[1], col[2], a) if len(col) == 3 else \
                (col[0], col[1], col[2], a)
            s = pygame.Surface((p["size"], p["size"]), pygame.SRCALPHA)
            s.fill(rgba)
            surf.blit(s, (int(p["x"] - cam_x), int(p["y"] - cam_y)))
        for t in self.texts:
            a = int(255 * max(0.0, min(1.0, t["life"] / t["max"])))
            if a <= 0:
                continue
            draw_mixed(surf, t["text"], (int(t["x"] - cam_x), int(t["y"] - cam_y)),
                       13, t["color"], align="center")


# --------------------------------------------------------------------------
# 游戏状态机
# --------------------------------------------------------------------------
# 需要弹窗动画的界面
PANEL_SCENES = ("inventory", "shop", "quests", "craft", "codex", "settings")


# 图鉴分类页：(中文名, 英文名, 内部类别 key)
CODEX_PAGES = [
    ("作物", "Crops", "crop"),
    ("矿物", "Ores", "mineral"),
    ("鱼类", "Fish", "fish"),
    ("采集", "Forage", "forage"),
    ("料理", "Food", "food"),
    ("工具", "Tools", "tool"),
    ("村民", "Villagers", "npc"),
]


class Scene:
    TITLE = "title"
    PLAY = "play"
    INVENTORY = "inventory"
    DIALOG = "dialog"
    SHOP = "shop"
    SLEEP = "sleep"
    DAY_END = "day_end"
    PAUSED = "paused"
    MINIMAP = "minimap"
    QUESTS = "quests"
    CRAFT = "craft"
    CODEX = "codex"
    SETTINGS = "settings"


# 移动手感：速度平滑的时间常数（秒）。
# 越小越跟手，越大越有惯性。MOVE_TAU=0.075 ≈ 63% 速度在 75ms 内达到。
MOVE_TAU = 0.075
RUN_MULT = 1.55


# 物件种类 -> 美术资源键（查表代替长串 if/elif，热路径上快得多）
_PROP_BY_KIND: Dict[str, str] = {
    "tree": "tree", "fruit_tree": "fruit_tree", "pine": "pine",
    "bush": "bush", "weed": "weed", "fence": "fence", "chest": "chest",
    "bin": "bin", "sign": "sign", "lamp": "lamp", "bed": "bed",
    "campfire": "campfire", "house": "house", "shop": "shop",
    "stump": "stump", "sapling": "sapling", "flower": "flower",
    "log": "log", "reed": "reed", "mushroom": "mushroom",
    "lily": "lily", "boulder": "boulder", "fern": "fern",
}


class Game:
    def __init__(self, headless: bool = False) -> None:
        pygame.init()
        self.headless = headless
        flags = 0
        if headless:
            os.environ["SDL_VIDEODRIVER"] = "dummy"

        # --- 自适应窗口尺寸 ---
        # 内部画布与窗口 1:1 像素对应：文字原生渲染，锐利且省去整屏重采样。
        desktop_w, desktop_h = self._desktop_size()
        # 竖屏或极端比例时退回 16:9
        if desktop_w / max(1, desktop_h) < 1.2:
            desktop_h = int(desktop_w * 9 / 16)
        config.set_resolution(desktop_w, desktop_h)
        # 让本模块与 ui 模块引用到新的尺寸
        game_mod = sys.modules[__name__]
        ui_mod = sys.modules["sprout.ui"]
        game_mod.BASE_W = config.BASE_W
        game_mod.BASE_H = config.BASE_H
        ui_mod.BASE_W = config.BASE_W
        ui_mod.BASE_H = config.BASE_H

        self.scale = 1
        self.fullscreen = False
        # 统一输入层：键盘事件 + SDL 快照双通道，手柄可选
        self.input = InputManager()
        self.screen = pygame.display.set_mode((config.BASE_W, config.BASE_H),
                                              pygame.RESIZABLE)
        pygame.display.set_caption(f"{TITLE} · {TITLE_EN}")
        # 窗口 / 任务栏图标（打包后从包内读取）
        try:
            icon_path = os.path.join(config.ASSET_DIR, "icon.png")
            if os.path.exists(icon_path):
                pygame.display.set_icon(pygame.image.load(icon_path))
        except Exception:
            pass
        self.canvas = pygame.Surface((config.BASE_W, config.BASE_H)).convert()
        self.clock = pygame.time.Clock()

        # 资源
        CACHE.build()
        self.audio = Audio()
        if not headless:
            self.audio.init()
        # 字体
        ui.FONTS.cn(16)

        # 世界
        self.worlds: Dict[str, World] = build_worlds()
        self.world_key = "farm"
        self.world = self.worlds["farm"]

        # 实体
        self.player = Player(self.world.spawn[0] * TILE + 8,
                             self.world.spawn[1] * TILE + 8)
        self.npcs: List[NPC] = []
        for d in NPC_DEFS:
            self.npcs.append(NPC(d, d.home[0] * TILE + 8, d.home[1] * TILE + 8))
        self.slimes: List[Slime] = []

        # 角色帧
        self.char_frames: Dict[str, Dict[str, List[pygame.Surface]]] = {}
        self._build_char_frames()

        # 系统
        self.clock_sys = Clock()
        self.weather_fx = WeatherFX()
        # 闪电时触发雷声
        self.weather_fx.on_thunder = lambda: self.audio.play("thunder")
        self.fishing = Fishing()
        self.social = Social()
        self.shop = Shop()
        self.particles = Particles()
        self.rng = random.Random()

        # 状态
        self.scene = Scene.TITLE
        self.prev_scene = Scene.TITLE
        self.cam_x = 0
        self.cam_y = 0
        self.frame = 0
        self.time_acc = 0.0
        self.notif = ""
        self.notif_t = 0.0
        self.running = True
        self.fade_alpha = 0
        self.fade_dir = 0
        self.fade_cb = None
        self.sleep_phase = 0.0
        self.title_t = 0.0
        self.menu = Menu([
            ("开始新游戏", "New Game", "new"),
            ("继续游戏", "Continue", "continue"),
            ("设置", "Settings", "settings"),
            ("退出", "Quit", "quit"),
        ])
        self.pause_menu = Menu([
            ("继续游戏", "Resume", "resume"),
            ("保存进度", "Save", "save"),
            ("设置", "Settings", "settings"),
            ("返回标题", "Title Screen", "title"),
            ("退出游戏", "Quit Game", "quit"),
        ])
        self.container = ContainerUI(CACHE.icons)
        self.hud = HUD(CACHE.misc)
        self.shop_sel = 0
        self.shop_mode = "buy"
        self.shop_scroll = 0
        # 商店类型与库存（open_shop 会重新填充，这里给默认值防止未初始化）
        self.shop_kind = "general"
        self.shop_stock: List[str] = []
        self.selected_map = "farm"
        self.settings_idx = 0
        self.settings = {"music": 0.55, "sfx": 0.6, "scale": SCALE}
        self.day_end_report: Dict = {}
        self.paused = False
        self.tool_hold_t = 0.0
        # 任务与成就
        self.quests = QuestLog()
        self.achievements = Achievements()
        self.festival: Optional[Festival] = None
        self.scheduler = Scheduler(self.world)
        self.crafting = Crafting()
        self.craft_sel = 0
        self.craft_station = ""
        self.collection = Collection()
        self.codex_page = 0
        self.combat = CombatSystem()
        self.minimap = Minimap()
        self.settings_state = SettingsState()
        self.panel_anim = ui.PanelAnim(0.18)
        # 弹窗画面缓存（动画结束后复用，避免每帧重绘）
        self._panel_buf = None
        self._panel_buf_scene = ""
        # 光照引擎：射线投射 + 可见性多边形
        self.light_engine = LightEngine()
        self.ambient = Ambient(BASE_W, BASE_H)
        # 天气环境音状态
        self._weather_snd = ""
        self._weather_snd_t = 0.0
        self.settings_return = Scene.TITLE
        self.save_slot = 0
        # 读取上次保存的偏好
        _cfg = load_config()
        for _k, _v in _cfg.items():
            if _k in self.settings_state.values:
                self.settings_state.values[_k] = _v
        self.save_slot = int(self.settings_state.values.get("slot", 0))
        self.settings_state.values["scale"] = self.scale
        # 把持久化的音量应用到音频系统
        self.audio.music_volume = float(self.settings_state.values.get("music", 0.55))
        self.audio.sfx_volume = float(self.settings_state.values.get("sfx", 0.6))
        for snd in self.audio.sounds.values():
            snd.set_volume(self.audio.sfx_volume)
        self.summon_slimes()

    # ------------------------------------------------------------------
    # 初始化
    # ------------------------------------------------------------------
    @staticmethod
    def _desktop_size() -> Tuple[int, int]:
        """获取桌面分辨率（多显示器时取最大的一块）。"""
        try:
            sizes = pygame.display.get_desktop_sizes()
            if sizes:
                return max(sizes, key=lambda s: s[0] * s[1])
        except Exception:
            pass
        try:
            info = pygame.display.Info()
            if info.current_w and info.current_h:
                return info.current_w, info.current_h
        except Exception:
            pass
        return 1920, 1080

    @staticmethod
    def _pick_scale(desktop_w: int, desktop_h: int) -> int:
        """选择整数缩放倍率：优先填满屏幕但不超过桌面分辨率。"""
        best = 1
        for s in (1, 2, 3, 4):
            if BASE_W * s <= desktop_w and BASE_H * s <= desktop_h:
                best = s
        return best

    def toggle_fullscreen(self) -> None:
        """在窗口与全屏之间切换。"""
        self.fullscreen = not self.fullscreen
        dw, dh = self._desktop_size()
        if self.fullscreen:
            self.screen = pygame.display.set_mode((dw, dh), pygame.FULLSCREEN)
        else:
            self.screen = pygame.display.set_mode((dw, dh), pygame.RESIZABLE)
        self.audio.play("click")

    def _build_char_frames(self) -> None:
        for p in [self.player] + self.npcs:
            frames = {}
            for facing in ("down", "up", "side"):
                frames[facing] = art.make_character_frames(p.palette, facing, 4)
            self.char_frames[p.name_en if hasattr(p, "name_en") else "You"] = frames
        self.player_frames = {
            f: art.make_character_frames(self.player.palette, f, 4)
            for f in ("down", "up", "side")
        }
        self.npc_frames: Dict[str, Dict[str, List[pygame.Surface]]] = {}
        for n in self.npcs:
            self.npc_frames[n.key] = {
                f: art.make_character_frames(n.palette, f, 4)
                for f in ("down", "up", "side")
            }
        self.slime_frames = {
            1: make_slime_frames((126, 168, 148)),
            2: make_slime_frames((152, 140, 186)),
            3: make_slime_frames((196, 128, 108)),
        }

    def summon_slimes(self) -> None:
        self.slimes.clear()
        if self.world.md.kind != "mine":
            return
        for _ in range(7 + self.world.md.w // 25):
            x = random.uniform(TILE, self.world.w * TILE - TILE)
            y = random.uniform(TILE, self.world.h * TILE - TILE)
            s = Slime(x, y, tier=random.choice([1, 1, 1, 2, 2, 3]))
            self.slimes.append(s)

    # ------------------------------------------------------------------
    # 提示
    # ------------------------------------------------------------------
    def map_defs(self) -> Dict[str, object]:
        """返回 {key: MapDef}，供小地图与场景切换使用。"""
        return {k: w.md for k, w in self.worlds.items()}

    def set_scene(self, scene: str) -> None:
        """切换场景（弹窗类界面会触发打开动画）。"""
        self.scene = scene
        if scene in PANEL_SCENES:
            self.panel_anim.open()

    def notify(self, text: str, dur: float = 2.4) -> None:
        self.notif = text
        self.notif_t = dur

    # ------------------------------------------------------------------
    # 场景切换
    # ------------------------------------------------------------------
    def goto(self, key: str, at: Optional[Tuple[int, int]] = None) -> None:
        """切换地图。at 指定目标地图中的瓦片坐标（用于从室内走回室外）。"""
        if key not in self.worlds:
            return
        self.world_key = key
        self.world = self.worlds[key]
        if at is None:
            wx, wy = self.world.spawn
        else:
            wx, wy = at
        self.player.x = wx * TILE + TILE // 2
        self.player.y = wy * TILE + TILE // 2
        self.summon_slimes()
        self.weather_fx.set(self.clock_sys.weather, BASE_W, BASE_H)
        # 换地图后重建遮挡网格与光池
        self.light_engine.set_world(self.world, key)

    def exit_interior(self) -> None:
        """从室内场景走出，回到进入时的地图位置。"""
        w = self.world
        if w.return_to and w.return_to in self.worlds:
            self.goto(w.return_to, at=w.return_pos)
            self.notify("回到了外面 · Back Outside", 1.6)
        else:
            self.goto("farm")

    # ------------------------------------------------------------------
    # 事件
    # ------------------------------------------------------------------
    def handle_events(self) -> None:
        mouse_moved = False
        # 先刷新输入层：清空瞬时状态、读 SDL 快照、计算长按重复
        self.input.begin_frame()
        for ev in pygame.event.get():
            # 所有事件先交给输入层（它同时维护键盘 / 鼠标 / 手柄状态）
            self.input.handle_event(ev)
            if ev.type == pygame.QUIT:
                self.running = False
            elif ev.type == pygame.KEYDOWN:
                self.on_key(ev.key)
            elif ev.type == pygame.MOUSEBUTTONDOWN:
                self.on_click(ev.pos)
            elif ev.type == pygame.MOUSEMOTION:
                mouse_moved = True
            elif ev.type == pygame.VIDEORESIZE:
                # 窗口被拖拽缩放：重建画布
                self.canvas = pygame.Surface((BASE_W, BASE_H)).convert()
                self._panel_buf = None
            elif ev.type == pygame.WINDOWFOCUSLOST:
                # 失焦：清掉移动惯性，避免角色在后台继续漂
                self.player.vx = 0.0
                self.player.vy = 0.0
                self.tool_hold_t = 0.0
        # 长按重复：菜单里按住方向键可以连续滚动
        for key in self.input.repeats:
            if key in self._nav_keys():
                self.on_key(key)
        # 鼠标移动会改变背包的悬停提示，弹窗缓存失效
        if mouse_moved:
            self._panel_buf = None

    @staticmethod
    def _nav_keys() -> Tuple[int, ...]:
        """可以长按重复的导航键。"""
        return (pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT,
                pygame.K_w, pygame.K_s, pygame.K_a, pygame.K_d)

    def on_key(self, key: int) -> None:
        # 任何按键都会改变弹窗内容（选中态 / 进度），缓存失效
        self._panel_buf = None
        # 全局快捷键
        if key == pygame.K_F11:
            self.toggle_fullscreen()
            return

        if self.scene == Scene.TITLE:
            if key in (pygame.K_UP, pygame.K_w):
                self.menu.move(-1)
            elif key in (pygame.K_DOWN, pygame.K_s):
                self.menu.move(1)
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self.activate_menu(self.menu.activate())
            elif key == pygame.K_ESCAPE:
                # 标题界面按 Esc 直接退出（菜单里也有「退出」项）
                self.running = False
            return

        if self.scene == Scene.PAUSED:
            if key in (pygame.K_UP, pygame.K_w):
                self.pause_menu.move(-1)
            elif key in (pygame.K_DOWN, pygame.K_s):
                self.pause_menu.move(1)
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self.activate_menu(self.pause_menu.activate())
            elif key == pygame.K_ESCAPE:
                self.scene = Scene.PLAY
            return

        if self.scene == Scene.DIALOG:
            self.on_dialog_key(key)
            return
        if self.scene == Scene.QUESTS:
            if key in (pygame.K_ESCAPE, pygame.K_q):
                self.scene = Scene.PLAY
            return

        if self.scene == Scene.CRAFT:
            if key == pygame.K_ESCAPE:
                self.scene = Scene.PLAY
            elif key in (pygame.K_UP, pygame.K_w):
                self.craft_sel = max(0, self.craft_sel - 1)
            elif key in (pygame.K_DOWN, pygame.K_s):
                self.craft_sel = min(len(RECIPES) - 1, self.craft_sel + 1)
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self.craft_selected()
            return

        if self.scene == Scene.CODEX:
            if key in (pygame.K_ESCAPE, pygame.K_c):
                self.scene = Scene.PLAY
            elif key in (pygame.K_LEFT, pygame.K_a):
                self.codex_page = max(0, self.codex_page - 1)
            elif key in (pygame.K_RIGHT, pygame.K_d):
                self.codex_page = min(len(CODEX_PAGES) - 1, self.codex_page + 1)
            return

        if self.scene == Scene.DAY_END:
            if key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_ESCAPE):
                self.player.money_earned_today = 0
                self.scene = Scene.PLAY
            return

        if self.scene == Scene.SETTINGS:
            if key == pygame.K_ESCAPE:
                self.settings_state.show_controls = False
                self.scene = self.settings_return
            elif key in (pygame.K_UP, pygame.K_w):
                self.settings_state.move(-1)
            elif key in (pygame.K_DOWN, pygame.K_s):
                self.settings_state.move(1)
            elif key in (pygame.K_LEFT, pygame.K_a):
                self.apply_setting(-1)
            elif key in (pygame.K_RIGHT, pygame.K_d):
                self.apply_setting(1)
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                cur = self.settings_state.current()
                if cur.kind == "action":
                    self.settings_state.show_controls = True
                else:
                    self.apply_setting(1)
            return

        if self.scene == Scene.INVENTORY:
            if key in (pygame.K_ESCAPE, pygame.K_i, pygame.K_TAB):
                self.scene = Scene.PLAY
            return

        if self.scene == Scene.SHOP:
            if key == pygame.K_ESCAPE:
                self.scene = Scene.PLAY
            elif key in (pygame.K_UP, pygame.K_w):
                self.shop_sel = max(0, self.shop_sel - 1)
                self._sync_shop_scroll()
            elif key in (pygame.K_DOWN, pygame.K_s):
                self.shop_sel += 1
                self._sync_shop_scroll()
            elif key == pygame.K_PAGEUP:
                self.shop_scroll = max(0, self.shop_scroll - 28 * 5)
            elif key == pygame.K_PAGEDOWN:
                self.shop_scroll += 28 * 5
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self.shop_buy()
            elif key == pygame.K_TAB:
                self.shop_mode = "sell" if self.shop_mode == "buy" else "buy"
                self.shop_sel = 0
                self.shop_scroll = 0
            return

        if self.scene == Scene.PLAY:
            if key == pygame.K_ESCAPE:
                self.scene = Scene.PAUSED
            elif key in (pygame.K_i, pygame.K_TAB):
                self.set_scene(Scene.INVENTORY)
            elif key == pygame.K_q:
                self.open_quests_panel()
            elif key == pygame.K_c:
                self.set_scene(Scene.CODEX)
                self.codex_page = 0
            elif key == pygame.K_m:
                self.minimap.show = not self.minimap.show
                self.audio.play("click")
            elif key == pygame.K_k:
                self.set_scene(Scene.CRAFT)
                self.craft_sel = 0
            elif key == pygame.K_e:
                self.interact()
            elif key == pygame.K_SPACE:
                self.handle_space()
            elif key == pygame.K_1 or key == pygame.K_KP1:
                self.player.equip_hotbar(0)
            elif key == pygame.K_2 or key == pygame.K_KP2:
                self.player.equip_hotbar(1)
            elif key == pygame.K_3 or key == pygame.K_KP3:
                self.player.equip_hotbar(2)
            elif key == pygame.K_4 or key == pygame.K_KP4:
                self.player.equip_hotbar(3)
            elif key == pygame.K_5 or key == pygame.K_KP5:
                self.player.equip_hotbar(4)
            elif key == pygame.K_6 or key == pygame.K_KP6:
                self.player.equip_hotbar(5)
            elif key == pygame.K_7 or key == pygame.K_KP7:
                self.player.equip_hotbar(6)
            elif key == pygame.K_8 or key == pygame.K_KP8:
                self.player.equip_hotbar(7)
            elif key == pygame.K_9 or key == pygame.K_KP9:
                self.player.equip_hotbar(8)
            elif key == pygame.K_0 or key == pygame.K_KP0:
                self.player.equip_hotbar(9)

    def activate_menu(self, action: str) -> None:
        if action == "new":
            self.start_new_game()
        elif action == "continue":
            slot = self.save_slot
            ok, wk = load_game(
                self.player, self.clock_sys, self.worlds, slot=slot,
                quests=self.quests, achievements=self.achievements,
                collection=self.collection)
            if ok:
                # 恢复到存档时所在的地图与坐标（player.x/y 已由 load_game 恢复）
                self.world_key = wk if wk in self.worlds else "farm"
                self.world = self.worlds[self.world_key]
                # 若存档坐标不可站立，就近找一个可走格；实在找不到才回出生点
                if not self.world.walkable(self.player.tile_x,
                                           self.player.tile_y):
                    found = False
                    for radius in range(1, 12):
                        for dy in range(-radius, radius + 1):
                            for dx in range(-radius, radius + 1):
                                nx = self.player.tile_x + dx
                                ny = self.player.tile_y + dy
                                if self.world.walkable(nx, ny):
                                    self.player.x = nx * TILE + TILE // 2
                                    self.player.y = ny * TILE + TILE // 2
                                    found = True
                                    break
                            if found:
                                break
                        if found:
                            break
                    if not found:
                        wx, wy = self.world.spawn
                        self.player.x = wx * TILE + TILE // 2
                        self.player.y = wy * TILE + TILE // 2
                self.scene = Scene.PLAY
                self.weather_fx.set(self.clock_sys.weather, BASE_W, BASE_H)
                self.notify(f"欢迎回来 · Welcome back（槽位 {slot + 1}）", 3.0)
            else:
                self.notify(f"槽位 {slot + 1} 没有存档 · Empty slot {slot + 1}",
                            2.6)
        elif action == "settings":
            self.settings_return = Scene.TITLE
            self.settings_state.index = 0
            self.set_scene(Scene.SETTINGS)
        elif action == "quit":
            self.running = False
        elif action == "resume":
            self.scene = Scene.PLAY
        elif action == "settings" and self.scene == Scene.PAUSED:
            self.settings_return = Scene.PAUSED
            self.settings_state.index = 0
            self.set_scene(Scene.SETTINGS)
        elif action == "save":
            save_game(self.player, self.clock_sys, self.worlds, slot=self.save_slot,
                          quests=self.quests, achievements=self.achievements,
                          collection=self.collection, world_key=self.world_key)
            self.notify("已保存 · Saved")
            self.scene = Scene.PLAY
        elif action == "title":
            self.scene = Scene.TITLE

    def start_new_game(self) -> None:
        self.worlds = build_worlds()
        self.world = self.worlds["farm"]
        self.player = Player(self.world.spawn[0] * TILE + 8,
                             self.world.spawn[1] * TILE + 8)
        self.player_frames = {
            f: art.make_character_frames(self.player.palette, f, 4)
            for f in ("down", "up", "side")
        }
        self.clock_sys = Clock()
        self.clock_sys.roll_weather(self.rng)
        self.clock_sys.weather = self.clock_sys.tomorrow_weather
        self.npcs = []
        for d in NPC_DEFS:
            self.npcs.append(NPC(d, d.home[0] * TILE + 8, d.home[1] * TILE + 8))
        self.scene = Scene.PLAY
        self.weather_fx.set(self.clock_sys.weather, BASE_W, BASE_H)
        # 重建地图后同步光照遮挡网格
        self.light_engine.set_world(self.world, "farm")
        self.notify("新的一天开始了 · A New Day")

    # ------------------------------------------------------------------
    # 交互
    # ------------------------------------------------------------------
    def talk_to_npc(self, npc) -> None:
        """与 NPC 交互：优先处理可交付任务，否则普通对话。"""
        from .systems import DialogueLine
        p = self.player
        npc.talked_today = True
        self.collection.note_npc(npc.key)
        self.social.npc_key = npc.key
        self.social.mode = "talk"

        # 1. 是否有该 NPC 的任务可交付
        for q in self.quests.available_npc_quests(npc.key):
            st = self.quests.states[q.key]
            # 刷新进度
            for k, need in q.target.items():
                st.progress[k] = min(need, p.count(k))
            if st.complete:
                self.social.lines = [DialogueLine(
                    npc.name_cn, npc.name_en,
                    f"你做到了！这是给你的谢礼。",
                    f"You did it! Here's your thanks.")]
                self.social.speaker = npc.name_cn
                self.social.speaker_en = npc.name_en
                self.social.portrait = npc.key
                self.social.char_idx = 0
                self.social.char_pos = 0
                self.social.char_timer = 0.0
                self.pending_quest = q.key
                self.scene = Scene.DIALOG
                self.audio.play("dialog")
                return

        # 2. 有任务在进行中：展示进度
        pending = self.quests.available_npc_quests(npc.key)
        if pending:
            q = pending[0]
            st = self.quests.states[q.key]
            prog = self.quests.progress_text(q.key)
            self.social.lines = [DialogueLine(
                npc.name_cn, npc.name_en,
                f"「{q.name_cn}」——还差一些：{prog}",
                f"\"{q.name_en}\" — still needed: {prog}")]
            self.social.speaker = npc.name_cn
            self.social.speaker_en = npc.name_en
            self.social.portrait = npc.key
            self.social.char_idx = 0
            self.social.char_pos = 0
            self.social.char_timer = 0.0
            self.scene = Scene.DIALOG
            self.audio.play("dialog")
            return

        # 3. 普通对话
        self.social.start(npc.key, p, self.clock_sys.day,
                          self.clock_sys.weather, self.clock_sys.phase)
        self.social.portrait = npc.key
        self.scene = Scene.DIALOG
        self.audio.play("dialog")

    def deliver_quest(self) -> None:
        """交付当前待完成任务。"""
        key = getattr(self, "pending_quest", None)
        if not key:
            return
        msg = self.quests.turn_in(key, self.player)
        self.pending_quest = None
        if msg:
            self.notify(msg, 3.2)
            self.audio.play("levelup")
            # 交付后刷新下一个任务的进度
            for q in self.quests.active():
                st = self.quests.states[q.key]
                for k, need in q.target.items():
                    st.progress[k] = min(need, self.player.count(k))

    def open_quests_panel(self) -> None:
        """打开任务日志。"""
        self.set_scene(Scene.QUESTS)

    def check_achievements(self) -> None:
        newly = self.achievements.check(self.player, self.clock_sys)
        for a in newly:
            self.notify(f"成就解锁：{a.name_cn} · {a.name_en}", 3.4)
            self.audio.play("chime")

    # ------------------------------------------------------------------
    # 交互
    # ------------------------------------------------------------------
    def on_dialog_key(self, key: int) -> None:
        """对话界面的按键处理，按子模式分流。"""
        soc = self.social

        # --- 选项模式 ---
        if soc.mode == "choice":
            n = len(self.DIALOG_CHOICES)
            if key in (pygame.K_UP, pygame.K_w):
                soc.choice_index = (soc.choice_index - 1) % n
            elif key in (pygame.K_DOWN, pygame.K_s):
                soc.choice_index = (soc.choice_index + 1) % n
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                self.do_dialog_choice(self.DIALOG_CHOICES[soc.choice_index][2])
            elif key == pygame.K_ESCAPE:
                soc.mode = "talk"
            return

        # --- 送礼模式 ---
        if soc.mode == "gift":
            cand = soc.gift_candidates
            if not cand:
                if key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_SPACE):
                    soc.mode = "talk"
                return
            if key in (pygame.K_UP, pygame.K_w):
                soc.gift_index = (soc.gift_index - 1) % len(cand)
            elif key in (pygame.K_DOWN, pygame.K_s):
                soc.gift_index = (soc.gift_index + 1) % len(cand)
            elif key in (pygame.K_RETURN, pygame.K_SPACE):
                key_item = cand[soc.gift_index]
                msg = soc.deliver_gift(key_item, self.player)
                if msg:
                    self.notify(msg, 2.4)
                    self.audio.play("coin")
            elif key == pygame.K_ESCAPE:
                soc.mode = "talk"
            return

        # --- 普通对话 ---
        if key in (pygame.K_RETURN, pygame.K_SPACE):
            # advance() 返回 True 表示整段对话已结束
            done = soc.advance()
            if done:
                # 整段结束 → 结算任务 / 打开选项
                if getattr(self, "pending_quest", None):
                    self.deliver_quest()
                    soc.mode = "choice"
                    soc.choice_index = 0
                else:
                    soc.open_choices()
        elif key == pygame.K_ESCAPE:
            if getattr(self, "pending_quest", None):
                self.deliver_quest()
            soc.lines = []
            soc.mode = "talk"

    def do_dialog_choice(self, action: str) -> None:
        """执行对话选项。"""
        soc = self.social
        p = self.player
        if action == "gift":
            soc.open_gift_menu(p)
            if not soc.gift_candidates:
                soc.mode = "talk"
                self.notify("背包里没有可以送的东西")
            return
        if action == "weather":
            wname = WEATHER_CN.get(self.clock_sys.weather, "")
            from .systems import DialogueLine
            soc.lines = [DialogueLine(
                soc.speaker, soc.speaker_en,
                f"今天是{wname}。{self.clock_sys.date_text}。",
                f"It's {wname}. {self.clock_sys.date_en}.")]
            soc.char_idx = 0
            soc.char_pos = 0
            soc.char_timer = 0.0
            soc.mode = "talk"
            return
        if action == "chat":
            # 再聊一句
            soc.start(soc.npc_key, p, self.clock_sys.day,
                      self.clock_sys.weather, self.clock_sys.phase)
            soc.mode = "talk"
            return
        # 告别
        soc.lines = []
        soc.mode = "talk"
    def facing_tile(self) -> Tuple[int, int]:
        p = self.player
        dx, dy = 0, 0
        if p.facing == "down":
            dy = 1
        elif p.facing == "up":
            dy = -1
        else:
            dx = 1 if getattr(p, "face_right", True) else -1
        return p.tile_x + dx, p.tile_y + dy

    def interact(self) -> None:
        p = self.player
        tx, ty = self.facing_tile()

        # 1. NPC 对话
        for n in self.npcs:
            if abs(n.tile_x - tx) <= 1 and abs(n.tile_y - ty) <= 1:
                self.talk_to_npc(n)
                return

        # 2. 建筑
        door = self.world.building_doors.get((tx, ty))
        if door:
            self.goto(door)
            return

        # 2b. 室内出口：走出房间
        if (self.world.md.kind == "interior" and tx == self.world.w // 2
                and ty == self.world.h - 1):
            self.exit_interior()
            return

        # 3. 出货箱
        obj = self.world.object_at(tx, ty)
        if obj and obj.kind == "bin":
            if p.basket:
                total, detail = ship_items(p)
                lines = [f"出货收入 {total}G"]
                for k, n, v in detail[:6]:
                    lines.append(f"{ITEMS[k].name_cn} x{n} → {v}G")
                en_lines = [f"Total {total}G"]
                for k, n, v in detail[:6]:
                    en_lines.append(f"{ITEMS[k].name_en} x{n} = {v}G")
                from .systems import DialogueLine
                self.social.lines = [DialogueLine(
                    "出货箱", "Shipping Bin", " ".join(lines), " ".join(en_lines))]
                self.social.speaker = "出货箱"
                self.social.speaker_en = "Shipping Bin"
                self.social.portrait = "bin"
                self.social.char_idx = 0
                self.social.char_pos = 0
                self.social.char_timer = 0.0
                self.scene = Scene.DIALOG
                self.audio.play("coin")
            else:
                self.notify("出货箱是空的 · Empty")
            return

        # 4. 商店
        if obj and obj.kind == "shop":
            self.open_shop("general")
            return

        # 5. 收获 / 采集
        plot = self.world.plot_at(tx, ty)
        if plot and plot.crop:
            res = harvest_plot(p, self.world, plot)
            if res.ok:
                self.collection.note_harvest(plot.crop or "")
                self.audio.play(res.sound or "harvest")
                self.particles.burst(p.x, p.y - 8, res.particles or "sparkle", None)
                self.notify(res.message)
                if res.float_text:
                    self.particles.float_text(p.x, p.y - 26, res.float_text,
                                             PALETTE["gold"])
            else:
                self.audio.play("error")
                self.notify(res.message)
            return
        if obj and obj.kind in ("bush", "weed"):
            res = forage_object(p, self.world, obj)
            if res.ok:
                self.audio.play(res.sound or "harvest")
                self.particles.burst(p.x, p.y - 8, res.particles or "sparkle", None)
                self.notify(res.message)
            else:
                self.audio.play("error")
                self.notify(res.message)
            return

        # 6. 箱子
        if obj and obj.kind == "chest":
            self.set_scene(Scene.INVENTORY)
            self.audio.play("open")
            return

        # 7. 睡觉
        if obj and obj.kind == "bed":
            self.begin_sleep()
            return

        # 8. 传送点
        target = self.world.warp.get((tx, ty))
        if target:
            self.goto(target)
            return

        self.notify("这里没有可以互动的东西")

    def handle_space(self) -> None:
        """空格：钓鱼 / 攻击 / 拉锯。"""
        p = self.player
        # 钓鱼中
        if self.fishing.state.active:
            s = self.fishing.state
            if s.phase == "bite":
                self.fishing.start_reel()
                self.audio.play("click")
            elif s.phase == "reel":
                self.fishing.reel_input(True)
            elif s.phase == "wait":
                self.fishing.end()
                self.notify("收起了钓竿")
            return
        # 攻击
        for s in self.slimes:
            if s.dead:
                continue
            if abs(s.tile_x - p.tile_x) <= 1 and abs(s.tile_y - p.tile_y) <= 1:
                # 有剑则伤害更高
                has_sword = "sword" in p.inventory
                dmg = (14 + p.level * 3) if has_sword else (8 + p.level * 2)
                dmg += p.attack_bonus()      # 装备的「攻击」属性
                drop = self.combat.damage_slime(s, dmg, p)
                self.audio.play("swing" if has_sword else "hit")
                self.particles.burst(s.x, s.y - 8, "hit", None)
                if drop:
                    self.notify(f"击杀了史莱姆！获得 {ITEMS[drop].name_cn}", 2.0)
                    self.audio.play("slime_die")
                return
        # 使用工具攻击/钓鱼
        if p.use_tool() == "rod":
            self.fishing.cast()
            self.audio.play("cast")
            self.notify("抛竿… Casting")

    def open_shop(self, kind: str) -> None:
        self.shop_kind = kind
        self.shop_sel = 0
        self.shop_mode = "buy"
        self.shop_scroll = 0
        self.shop_stock = self.shop.ensure_stock(kind, self.clock_sys.day, self.rng)
        self.set_scene(Scene.SHOP)
        self.audio.play("open")

    def _sync_shop_scroll(self) -> None:
        """确保选中项在可视区域内（列表滚动跟随）。"""
        items = (self.shop_stock if self.shop_mode == "buy"
                 else list(self.player.inventory.keys()))
        if not items:
            self.shop_scroll = 0
            return
        self.shop_sel = max(0, min(self.shop_sel, len(items) - 1))
        row = self.shop_sel
        if row < self.shop_scroll // 28:
            self.shop_scroll = row * 28
        elif row > self.shop_scroll // 28 + 10:
            self.shop_scroll = (row - 10) * 28
        self.shop_scroll = max(0, self.shop_scroll)

    def shop_buy(self) -> None:
        p = self.player
        if self.shop_mode == "buy":
            if self.shop_sel >= len(self.shop_stock):
                return
            key = self.shop_stock[self.shop_sel]
            price = Shop.price_of(key, self.shop_kind)
            if key in TOOLS:
                if key in p.inventory:
                    self.notify("已经拥有该工具")
                    self.audio.play("error")
                    return
            if p.gold < price:
                self.notify("金币不足")
                self.audio.play("error")
                return
            p.gold -= price
            p.add_item(key, 1)
            self.collection.note_item(key)
            if key in TOOLS:
                # 工具自动装入快捷栏
                for i, h in enumerate(p.hotbar):
                    if h is None:
                        p.hotbar[i] = key
                        p.equip_hotbar(i)
                        break
            self.audio.play("coin")
            self.notify(f"购买 {ITEMS[key].name_cn}")
        else:
            # 出售
            keys = list(p.inventory.keys())
            if self.shop_sel >= len(keys):
                return
            key = keys[self.shop_sel]
            item = ITEMS.get(key)
            if not item or not item.sell:
                self.notify("这件物品无法出售")
                self.audio.play("error")
                return
            p.remove_item(key, 1)
            p.gold += item.sell
            p.money_earned_today += item.sell
            p.money_earned_total += item.sell
            p.stats["sold"] += 1
            self.audio.play("coin")
            self.notify(f"卖出 {item.name_cn} +{item.sell}G")

    # ------------------------------------------------------------------
    # 更新
    # ------------------------------------------------------------------
    def update(self, dt: float) -> None:
        self.frame += 1
        self.title_t += dt
        self.notif_t = max(0.0, self.notif_t - dt)
        # HUD 动画推进（数值平滑、快捷栏回弹）——所有场景都要走
        self.hud.update(dt, self.player)
        # 弹窗打开动画
        self.panel_anim.update(dt)

        if self.fade_dir:
            # 约 1.1 秒完成一次淡入淡出
            self.fade_alpha += self.fade_dir * dt * 230
            if self.fade_alpha >= 255 and self.fade_dir > 0:
                self.fade_alpha = 255
                self.fade_dir = 0
                if self.fade_cb:
                    self.fade_cb()
                    self.fade_cb = None
            elif self.fade_alpha <= 0 and self.fade_dir < 0:
                self.fade_alpha = 0
                self.fade_dir = 0

        if self.scene == Scene.TITLE:
            self.menu.rect = pygame.Rect(BASE_W // 2 - 130, 296, 260, 176)
            self.menu.update(dt)
            self.menu.update_hover(self._screen_to_logic(pygame.mouse.get_pos()))
            return

        if self.scene == Scene.PLAY:
            self.update_play(dt)
        elif self.scene == Scene.DIALOG:
            self.social.update(dt)
        elif self.scene == Scene.SLEEP:
            self.sleep_phase += dt
        elif self.scene == Scene.INVENTORY:
            pass
        elif self.scene == Scene.SHOP:
            pass
        elif self.scene == Scene.PAUSED:
            # 暂停菜单的布局在 draw_pause 里设置，这里先按同样规则定位，
            # 否则动画计算会用到未初始化的矩形
            pr = pygame.Rect(BASE_W // 2 - 170, BASE_H // 2 - 168, 340, 336)
            self.pause_menu.rect = pygame.Rect(pr.x + 30, pr.y + 90,
                                              pr.w - 60, 220)
            self.pause_menu.update(dt)
            self.pause_menu.update_hover(
                self._screen_to_logic(pygame.mouse.get_pos()))

        self.particles.update(dt)
        self.combat.update(dt)

    def update_play(self, dt: float) -> None:
        p = self.player
        p.clock_season = self.clock_sys.season

        # --- 移动 ---
        # 方向来自统一输入层（键盘事件 + SDL 快照双通道 + 手柄摇杆）
        ax, ay = self.input.axis()
        target = p.speed
        if self.input.is_down("run"):
            target *= 1.55
        if self.fishing.state.active:
            target *= 1.35
        tx, ty = ax * target, ay * target

        # 指数平滑：起步干脆、停下不飘（帧率无关）
        k = 1.0 - math.exp(-dt / MOVE_TAU)
        p.vx += (tx - p.vx) * k
        p.vy += (ty - p.vy) * k
        # 速度太小时直接归零，避免无限小步导致抖动
        if abs(p.vx) < 0.6:
            p.vx = 0.0
        if abs(p.vy) < 0.6:
            p.vy = 0.0

        if ax:
            p.face_right = ax > 0
        moved = p.try_move(p.vx * dt, p.vy * dt, self.world)
        p.moving = moved
        p.anim.update(dt, moved, 4)

        if moved and self.frame % 12 == 0:
            self.audio.play("step")

        # --- 工具使用（按住 Ctrl / J 持续作用于面前格）---
        if self.input.is_down("tool"):
            self.tool_hold_t += dt
            if self.tool_hold_t >= 0.28:
                self.tool_hold_t = 0.0
                self.use_tool_at_facing()

        # --- 探索记录 ---
        pt = (p.tile_x, p.tile_y)
        self.minimap.mark_explored(self.world_key, pt[0], pt[1])
        for dx in range(-3, 4):
            for dy in range(-2, 3):
                self.minimap.mark_explored(self.world_key,
                                           pt[0] + dx, pt[1] + dy)

        # --- 相机 ---
        self.update_camera(dt)

        # --- 时间 ---
        if self.clock_sys.tick(dt):
            self.sleep_transition()
        self.update_music()

        # --- 天气 ---
        self.weather_fx.update(dt, BASE_W, BASE_H, int(self.cam_x),
                               int(self.cam_y), self.world.w * TILE,
                               self.world.h * TILE)

        # --- 遮挡网格：砍树/挖矿后物件数量变化，需要重建 ---
        self.light_engine.refresh(self.world)

        # --- 天气环境音 ---
        self.update_weather_audio(dt)

        # --- NPC（按日程移动）---
        if self.world.md.kind in ("farm", "town", "wild"):
            for n in self.npcs:
                n.anim.update(dt, n.moving, 4)
                tgt = self.scheduler.target_tile(
                    n.key, self.clock_sys.minute, (n.tile_x, n.tile_y))
                if tgt:
                    tx, ty = tgt
                    gx, gy = tx * TILE + TILE // 2, ty * TILE + TILE // 2
                    if abs(gx - n.x) > 4 or abs(gy - n.y) > 4:
                        # 朝目标行走
                        dx, dy = gx - n.x, gy - n.y
                        d = max(1.0, (dx * dx + dy * dy) ** 0.5)
                        n.moving = n.try_move(dx / d * n.speed * dt,
                                              dy / d * n.speed * dt, self.world)
                    else:
                        n.moving = False
                else:
                    n.wander(self.world, dt, self.rng)

        # --- 史莱姆 ---
        for s in list(self.slimes):
            if s.dead:
                self.slimes.remove(s)
                continue
            # 史莱姆 AI（idle → windup → charge → recover）
            prev_state = getattr(s, "ai_state", "idle")
            ev = self.combat.update_slime(s, p, self.world, dt)
            # 状态切换音效
            now_state = getattr(s, "ai_state", "idle")
            if now_state != prev_state:
                if now_state == "windup":
                    self.audio.play("windup")
                elif now_state == "charge":
                    self.audio.play("charge")
            if ev == "attack":
                ai = SLIME_AI.get(s.tier, SLIME_AI[1])
                if self.combat.damage_player(p, ai["damage"], s.x, s.y, self.world):
                    self.audio.play("hurt")
                    self.particles.burst(p.x, p.y - 8, "hit", None)
                    self.notify(f"被史莱姆撞到了！-{ai['damage']}", 1.4)
                    if p.hp <= 0:
                        p.hp = p.max_hp
                        p.energy = 0
                        p.x = self.world.spawn[0] * TILE + 8
                        p.y = self.world.spawn[1] * TILE + 8
                        self.goto("farm")
                        self.notify("体力耗尽，晕倒了…")

        # --- 钓鱼 ---
        ev = self.fishing.update(dt, p)
        if ev:
            if ev == "bite":
                self.notify("咬钩了！· Bite!", 1.5)
                self.audio.play("dialog")
            elif ev.startswith("caught:"):
                key = ev.split(":", 1)[1]
                p.add_item(key, 1)
                self.collection.note_caught(key)
                p.stats["caught"] += 1
                p.gain_exp(14)
                self.audio.play("harvest")
                self.particles.burst(p.x, p.y - 8, "sparkle", None)
                self.notify(f"钓到了 {ITEMS[key].name_cn}")
                self.fishing.end()
            elif ev == "escaped":
                self.audio.play("error")
                self.notify("鱼跑掉了…")
                self.fishing.end()

        # --- 交互键 ---
        # 注意：E 的交互已在 on_key() 里由 KEYDOWN 事件触发，
        # 这里不再重复做边沿检测，否则一次按键会触发两次交互。

        # --- 夜晚自动回家 ---
        if self.clock_sys.minute > 25 * 60:
            self.notify("太晚了，该回家了", 3.0)

    def use_tool_at_facing(self) -> None:
        tx, ty = self.facing_tile()
        tool = self.player.use_tool()
        res = Interaction.use_tool(self.player, self.world, tx, ty, tool)
        if res.ok:
            for k in self.player.inventory:
                self.collection.note_item(k)
            self.audio.play(res.sound or "click")
            if res.particles:
                self.particles.burst(tx * TILE + 8, ty * TILE + 4,
                                     res.particles, None)
            if res.float_text:
                self.particles.float_text(tx * TILE + 8, ty * TILE - 6,
                                          res.float_text, PALETTE["gold"])
            if res.message:
                self.notify(res.message, 1.6)
        else:
            if res.message:
                self.audio.play("error")
                self.notify(res.message, 1.4)

    def update_camera(self, dt: float) -> None:
        p = self.player
        map_w = self.world.w * TILE
        map_h = self.world.h * TILE
        tx = p.x - BASE_W // 2
        ty = p.y - BASE_H // 2
        if map_w <= BASE_W:
            # 地图比屏幕窄：整体居中，相机不再横向移动
            tx = (map_w - BASE_W) // 2
        else:
            tx = max(0, min(map_w - BASE_W, tx))
        if map_h <= BASE_H:
            ty = (map_h - BASE_H) // 2
        else:
            ty = max(0, min(map_h - BASE_H, ty))
        # 平滑跟随
        k = min(1.0, dt * 7.0)
        self.cam_x += (tx - self.cam_x) * k
        self.cam_y += (ty - self.cam_y) * k

    def update_music(self) -> None:
        c = self.clock_sys
        if self.world.md.kind == "mine":
            self.audio.play_music("mine")
            return
        if self.world.md.kind == "town" and c.phase in ("morning", "afternoon"):
            self.audio.play_music("town_day")
            return
        night = c.phase in ("night", "late_night", "dusk")
        suffix = "night" if night else "day"
        self.audio.play_music(f"{c.season}_{suffix}")

    def update_weather_audio(self, dt: float) -> None:
        """环境音：雨天沙沙、大风呼啸，间歇播放。"""
        if self.world.md.kind in ("mine", "interior"):
            self._weather_snd = ""
            self._weather_snd_t = 0.0
            return
        w = self.clock_sys.weather
        name = ""
        if w in ("rain", "storm"):
            name = "rain_loop"
        elif w == "wind":
            name = "wind"
        if name != self._weather_snd:
            self._weather_snd = name
            self._weather_snd_t = 0.0
        if not name:
            return
        self._weather_snd_t -= dt
        if self._weather_snd_t <= 0.0:
            self._weather_snd_t = random.uniform(4.5, 8.0)
            self.audio.play(name)

    def begin_sleep(self) -> None:
        """开始睡觉：先淡出画面，进入过场，再做结算。"""
        self.scene = Scene.SLEEP
        self.sleep_phase = 0.0
        self.fade_alpha = 0
        self.fade_dir = 1
        self.fade_cb = self._do_sleep
        self.audio.play("step")

    def _do_sleep(self) -> None:
        """淡出完成后执行真正的过夜结算。"""
        report = advance_day(self.worlds, self.player, self.clock_sys, self.rng)
        self.clock_sys.next_day()
        self.clock_sys.roll_weather(self.rng)
        self.weather_fx.set(self.clock_sys.weather, BASE_W, BASE_H)
        self.day_end_report = report
        self.audio.play("levelup")

        # 节日检测
        self.festival = festival_on(self.clock_sys)
        if self.festival:
            npc = festival_gift(self.festival, self.player)
            if npc:
                self.notify(f"{self.festival.name_cn}！收到 {npc.name_cn} 的礼物 +300G",
                            4.0)
            self.audio.play("levelup")

        # 成就检查
        self.check_achievements()

        self.scene = Scene.DAY_END
        # 结算面板显示完后淡入回游戏
        self.fade_alpha = 255
        self.fade_dir = -1
        self.fade_cb = None

    def sleep_transition(self) -> None:
        """过夜结算（时间耗尽时自动触发，无淡出过场）。"""
        self._do_sleep()

    # ------------------------------------------------------------------
    # 渲染
    # ------------------------------------------------------------------
    def render(self) -> None:
        s = self.canvas
        if self.scene == Scene.TITLE:
            ui.draw_title(s, self.title_t)
            self.menu.draw(s, self.title_t)
            hint = "W / ↑↓ 选择   Enter 确认 · Navigate & Confirm"
            draw_mixed(s, hint, (BASE_W // 2, BASE_H - 24), 12,
                       PALETTE["ink_soft"], PALETTE["gold"], align="center")
            # 存档槽位提示
            slot = self.save_slot
            exists = has_save(slot)
            info = (f"存档槽位 {slot + 1} · "
                    f"{'已有存档' if exists else '空槽位'}")
            draw_mixed(s, info, (BASE_W // 2, BASE_H - 44), 11,
                       PALETTE["ink_soft"], PALETTE["gold"], align="center")
            # 操作速查：让人一眼知道进游戏后怎么走
            tips = "WASD / 方向键 移动   E 交互   Shift 奔跑   Esc 暂停"
            draw_mixed(s, tips, (BASE_W // 2, BASE_H - 66), 11,
                       PALETTE["ink_soft"], PALETTE["gold"], align="center")
            self.blit_to_screen()
            return

        self.render_world(s)

        if self.scene in (Scene.PLAY, Scene.DIALOG, Scene.SLEEP):
            self.hud.draw(s, self.player, self.clock_sys, s, BASE_W, BASE_H,
                          self.notif, self.notif_t)

        if self.scene == Scene.DIALOG:
            self.draw_dialog(s)
        elif self.scene in PANEL_SCENES:
            # 弹窗类界面：渲染到离屏画布，再以动画（缩放/上浮/淡入）合成
            self._render_panel(s)
        elif self.scene == Scene.PAUSED:
            self.draw_pause(s)
        elif self.scene == Scene.QUESTS:
            self.draw_quests(s)
        elif self.scene == Scene.CRAFT:
            self.draw_craft(s)
        elif self.scene == Scene.CODEX:
            self.draw_codex(s)
        elif self.scene == Scene.SETTINGS:
            self.draw_settings(s)
        elif self.scene == Scene.DAY_END:
            self.draw_day_end(s)

        self.particles.draw(s, int(self.cam_x), int(self.cam_y))
        self.draw_damage_numbers(s)

        # 睡眠过场文字
        if self.scene == Scene.SLEEP:
            self.draw_sleep_overlay(s)

        # 全局淡入淡出遮罩
        if self.fade_alpha > 0:
            veil = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
            veil.fill((16, 14, 22, min(255, int(self.fade_alpha))))
            s.blit(veil, (0, 0))

        # 窗口失去键盘焦点时的提示（此时按键收不到，必须告诉玩家）
        if not self.input.focused:
            self.draw_focus_hint(s)

        self.blit_to_screen()

    def draw_focus_hint(self, s: pygame.Surface) -> None:
        """窗口失去焦点提示：告诉玩家为什么按了没反应。"""
        veil = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
        veil.fill((14, 12, 20, 96))
        s.blit(veil, (0, 0))
        w, h = 300, 54
        panel = pygame.Surface((w, h), pygame.SRCALPHA)
        panel.fill((245, 241, 233, 235))
        pygame.draw.rect(panel, PALETTE["ink"], panel.get_rect(), 1)
        s.blit(panel, ((BASE_W - w) // 2, (BASE_H - h) // 2))
        draw_mixed(s, "窗口失去焦点", (BASE_W // 2, BASE_H // 2 - 8), 15,
                   PALETTE["ink"], PALETTE["gold"], align="center")
        draw_mixed(s, "点击窗口即可恢复操作 · Click to focus",
                   (BASE_W // 2, BASE_H // 2 + 14), 11,
                   PALETTE["ink_soft"], PALETTE["gold"], align="center")

    # ------------------------------------------------------------------
    def _render_panel(self, s: pygame.Surface) -> None:
        """把弹窗类界面渲染到离屏画布，再以动画合成到主画面。

        弹窗打开期间世界静止，面板内容也只在玩家操作时变化，
        因此动画结束后缓存画面，避免每帧重绘上百个格子与边框。
        """
        anim = self.panel_anim
        # 暗化遮罩（随面板一起淡入）
        veil = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
        veil.fill((24, 20, 28, int(130 * anim.alpha / 255)))
        s.blit(veil, (0, 0))

        # 缓存命中：动画已结束且面板内容未变
        if (anim.t >= 1.0 and self._panel_buf is not None
                and self._panel_buf_scene == self.scene):
            s.blit(self._panel_buf, (0, 0))
            return

        # 离屏画布
        buf = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
        buf.fill((0, 0, 0, 0))
        if self.scene == Scene.INVENTORY:
            self.draw_inventory(buf)
        elif self.scene == Scene.SHOP:
            self.draw_shop(buf)
        elif self.scene == Scene.QUESTS:
            self.draw_quests(buf)
        elif self.scene == Scene.CRAFT:
            self.draw_craft(buf)
        elif self.scene == Scene.CODEX:
            self.draw_codex(buf)
        elif self.scene == Scene.SETTINGS:
            self.draw_settings(buf)

        # 动画合成（缩放 + 上浮 + 淡入）
        if anim.t >= 1.0:
            s.blit(buf, (0, 0))
            self._panel_buf = buf
            self._panel_buf_scene = self.scene
            return
        scale = anim.scale
        nw = max(1, int(BASE_W * scale))
        nh = max(1, int(BASE_H * scale))
        # 用最近邻缩放：文字在动画过程中也保持锐利，不被插值糊掉
        scaled = pygame.transform.scale(buf, (nw, nh))
        scaled.set_alpha(anim.alpha)
        s.blit(scaled, ((BASE_W - nw) // 2, (BASE_H - nh) // 2 - int(anim.offset)))

    def draw_damage_numbers(self, s: pygame.Surface) -> None:
        """飘出的伤害数字。"""
        for n in self.combat.damage_numbers:
            a = int(255 * min(1.0, n.life / n.max_life))
            size = 15 if n.crit else 13
            txt = n.text
            if n.crit:
                # 暴击加一个描边突出
                draw_mixed(s, txt, (n.x - self.cam_x + 1, n.y - self.cam_y + 1),
                           size, (60, 40, 40), align="center")
            draw_mixed(s, txt, (n.x - self.cam_x, n.y - self.cam_y),
                       size, (*n.color, a), align="center")

    def draw_sleep_overlay(self, s: pygame.Surface) -> None:
        """入睡过场：黑幕渐显，中央浮出「晚安」。"""
        t = min(1.0, self.sleep_phase / 1.1)
        # 文字在淡出中段最清晰
        vis = max(0.0, 1.0 - abs(t - 0.55) / 0.45)
        if vis > 0.02:
            a = int(255 * vis)
            draw_mixed(s, "晚安", (BASE_W // 2, BASE_H // 2 - 16), 30,
                       (*PALETTE["paper"], a), align="center")
            draw_mixed(s, "Good night", (BASE_W // 2, BASE_H // 2 + 20), 14,
                       (*PALETTE["gold"], a), align="center")
            draw_mixed(s, f"{self.clock_sys.date_text}",
                       (BASE_W // 2, BASE_H // 2 + 48), 12,
                       (*PALETTE["paper_dim"], a), align="center")

    def render_world(self, s: pygame.Surface) -> None:
        # 天空/地面（同时覆盖地图之外的区域）
        season = self.clock_sys.season
        tint = SEASON_TINT[season]
        base = mix(PALETTE["grass"], tint, 0.12)
        if self.world.md.kind == "mine":
            base = PALETTE["stone_dark"]
        elif self.world.md.kind == "interior":
            base = (58, 52, 46)
        s.fill(base)

        self.world.draw_ground(s, int(self.cam_x), int(self.cam_y), CACHE.tiles,
                               BASE_W, BASE_H, season, self.frame)
        self.world.draw_plots(s, int(self.cam_x), int(self.cam_y), CROP_ART,
                              BASE_W, BASE_H)

        cam_x, cam_y = int(self.cam_x), int(self.cam_y)
        outdoor = self.world.md.kind not in ("interior", "mine")

        # --- 天气地面层（雨点涟漪 / 云影），落在地面上 ---
        if outdoor:
            self.weather_fx.draw_ground(s, cam_x, cam_y)

        # --- 深度排序绘制（2.5D 关键）---
        # 只取视口内的物件：地图扩大到几千个物件后，
        # 全量排序会白白吃掉每帧的预算
        tx0 = (cam_x - 16) // TILE
        ty0 = (cam_y - 56) // TILE          # 树冠比地块高 56 像素
        tx1 = (cam_x + BASE_W + 16) // TILE
        ty1 = (cam_y + BASE_H + 16) // TILE
        drawables = []
        for o in self.world.objects:
            if not (tx0 <= o.x <= tx1 and ty0 <= o.y <= ty1):
                continue
            drawables.append((o.depth, "obj", o))
        for n in self.npcs:
            # 村民只出现在地面场景（农场 / 小镇 / 荒野）
            if self.world.md.kind in ("farm", "town", "wild"):
                drawables.append((n.depth, "npc", n))
        for sl in self.slimes:
            drawables.append((sl.depth, "slime", sl))
        drawables.append((self.player.depth, "player", self.player))
        drawables.sort(key=lambda t: t[0])

        for _, kind, ent in drawables:
            if kind == "obj":
                self.draw_object(s, ent, cam_x, cam_y)
            elif kind == "npc":
                from .entities import draw_entity
                draw_entity(s, ent, cam_x, cam_y, self.npc_frames.get(ent.key, {}))
            elif kind == "slime":
                from .entities import draw_entity
                fr = self.slime_frames.get(ent.tier, self.slime_frames[1])
                img = fr[int(ent.anim_t * 8) % len(fr)].copy()
                # 受击闪白
                flash = self.combat.flash_of(ent)
                if flash > 0:
                    img.fill((255, 240, 236, 0),
                             special_flags=pygame.BLEND_RGB_MAX)
                    ov = pygame.Surface(img.get_size(), pygame.SRCALPHA)
                    ov.fill((255, 250, 245, int(200 * min(1, flash / 0.18))))
                    img.blit(ov, (0, 0))
                sx = int(ent.x - cam_x)
                sy = int(ent.y - cam_y)
                sh = pygame.Surface((12, 5), pygame.SRCALPHA)
                pygame.draw.ellipse(sh, (20, 18, 24, 70), pygame.Rect(0, 0, 12, 5))
                s.blit(sh, (sx - 6, sy - 3))
                # 蓄力时闪烁提示
                state = getattr(ent, "ai_state", "idle")
                if state == "windup":
                    warn = pygame.Surface((16, 16), pygame.SRCALPHA)
                    pygame.draw.circle(warn, (226, 120, 110, 160),
                                       (8, 8), 7, 2)
                    s.blit(warn, (sx - 8, sy - 26))
                s.blit(img, (sx - img.get_width() // 2, sy - img.get_height() + 4))
            else:
                from .entities import draw_entity
                draw_entity(s, ent, cam_x, cam_y, self.player_frames)

        # --- 天气前景层（雨丝 / 雪花 / 落叶 / 尘埃）---
        # 放在光照之前，让夜色同样作用于这些粒子
        if outdoor:
            self.weather_fx.draw_front(s, CACHE.misc.get("raindrop"),
                                       CACHE.misc.get("snowflake"),
                                       cam_x, cam_y)

        # --- 光照：环境色(乘) + 光线追踪光池(加) + 暗角 ---
        self.draw_lighting(s)

        # --- 闪电：全屏泛白，叠在最上层 ---
        if outdoor:
            self.weather_fx.draw_flash(s, cam_x, cam_y)

        # --- 小地图 ---
        if self.scene == Scene.PLAY:
            self.minimap.render(s, self.world, self.world_key, self.player,
                                self.npcs, cam_x, cam_y, self.map_defs())

        # --- 钓鱼线 ---
        if self.fishing.state.active:
            bx = int(self.player.x - cam_x)
            by = int(self.player.y - cam_y)
            pygame.draw.line(s, (245, 241, 233), (bx + 6, by - 12), (bx + 26, by + 26), 1)
            pygame.draw.circle(s, PALETTE["rose"], (bx + 26, by + 26), 2)

    def draw_object(self, s: pygame.Surface, o: Object, cam_x: int, cam_y: int) -> None:
        # 查表取图（比长串 if/elif 快，物件多时差别很明显）
        key = _PROP_BY_KIND.get(o.kind)
        if key is None:
            if o.kind.startswith("rock"):
                key = o.kind
            else:
                return
        lst = CACHE.props.get(key)
        if not lst:
            return
        if o.kind == "bush":
            lst = CACHE.props.get("bush_berry" if o.data.get("berry") else "bush",
                                  lst)
        if o.kind == "sapling":
            img = lst[min(len(lst) - 1, o.growth // 2)]
        elif o.kind == "campfire":
            img = lst[int(self.frame / 12) % len(lst)]
        else:
            img = lst[o.variant % len(lst)]

        iw = img.get_width()
        ih = img.get_height()
        sx = o.x * TILE + TILE // 2 - iw // 2
        sy = o.y * TILE + TILE - ih
        # 落地阴影是静态的，已经烘焙进地面大图，这里只画本体
        s.blit(img, (sx - cam_x, sy - cam_y))

        # 交互提示
        if o.kind in ("bin", "shop", "house", "sign", "chest"):
            tx = self.player.tile_x
            ty = self.player.tile_y
            if abs(o.x - tx) <= 1 and abs(o.y - ty) <= 1:
                label = o.data.get("label", "")
                if o.kind == "bin":
                    label = "出货箱 Shipping"
                if o.kind == "sign":
                    label = o.data.get("text", "")
                if label:
                    bob = math.sin(self.frame * 0.09) * 2
                    w, _ = measure_mixed(label, 12)
                    bx = int(o.x * TILE + TILE // 2 - cam_x - w / 2)
                    by = int(sy - cam_y - 16 + bob)
                    r = pygame.Rect(bx - 6, by - 3, w + 12, 17)
                    p = pygame.Surface((r.w, r.h), pygame.SRCALPHA)
                    pygame.draw.rect(p, (245, 241, 233, 220),
                                     pygame.Rect(0, 0, r.w, r.h), border_radius=2)
                    s.blit(p, r.topleft)
                    pygame.draw.rect(s, (*PALETTE["ink"], 120), r, 1, border_radius=2)
                    draw_mixed(s, label, (r.centerx, r.y + 2), 12,
                               PALETTE["ink"], align="center")

    def draw_lighting(self, s: pygame.Surface) -> None:
        """昼夜光照：环境色乘法 + 光线追踪光池 + 暗角。

        * 环境色把整幅画面压暗并偏色（乘法混合，保留色相饱和度）
        * 光池由光线投射生成可见性多边形，障碍物后方是真实的阴影
        * 暗角只在夜间出现，进一步拉开对比
        """
        c = self.clock_sys
        kind = self.world.md.kind

        # --- 环境色 ---
        if kind == "mine":
            grade = SCENE_GRADE["mine"]
        elif kind == "interior":
            grade = SCENE_GRADE["interior"]
        else:
            grade = apply_weather_grade(grade_at(c.minute), c.weather)
        # 灯光只跟随昼夜，不跟随天气（雨天正午不该点灯）
        darkness = time_darkness(c.minute) if kind not in ("mine", "interior") \
            else 1.0
        # 环境色与暗角合并成一次全屏乘法
        self.ambient.apply(s, grade)

        # --- 光池（加法混合）---
        lights = self.light_engine.collect(self.world, self.player, darkness)
        self.light_engine.draw(s, lights, int(self.cam_x), int(self.cam_y),
                               self.frame)

    def _vignette_surface(self) -> pygame.Surface:
        """预渲染的夜间暗角（半透明，越靠边越暗）。"""
        return self.ambient._vignette_mask()

    def _ground_shadow(self, width: int) -> pygame.Surface:
        """按宽度缓存的落地阴影（椭圆，柔边）。

        静态阴影已经烘焙进地面大图，这里只保留给动态物件用。
        """
        return ground_shadow(width)

    def _draw_equipment(self, s: pygame.Surface, r: pygame.Rect,
                         pos: Tuple[int, int]) -> None:
        """背包下方的装备栏：五个槽位 + 当前属性加成。"""
        from .equipment import GEAR, SLOT_LABELS, SLOTS, stats_text
        ex, ey = pos
        draw_mixed(s, "装备 Equipment", (ex, ey - 18), 12,
                   PALETTE["ink_soft"], PALETTE["gold"])
        cw, gap = 40, 8
        for i, slot in enumerate(SLOTS):
            cr = pygame.Rect(ex + i * (cw + gap), ey, cw, cw)
            key = self.player.equipment.get(slot)
            filled = bool(key)
            panel(s, cr, PALETTE["paper_warm"] if filled else PALETTE["paper_dim"],
                  225, PALETTE["ink"], 170 if filled else 60, radius=2,
                  shadow=False)
            cn, en = SLOT_LABELS[slot]
            if key and key in GEAR:
                icon = CACHE.icons.get(key)
                if icon:
                    s.blit(icon, (cr.centerx - icon.get_width() // 2,
                                  cr.centery - icon.get_height() // 2))
            else:
                draw_mixed(s, cn[0], (cr.centerx, cr.centery - 6), 11,
                           PALETTE["ink_soft"], PALETTE["gold"], align="center")
                draw_mixed(s, en, (cr.centerx, cr.centery + 6), 8,
                           PALETTE["ink_soft"], PALETTE["gold"], align="center")
        # 属性加成汇总
        st = self.player.gear_stats
        txt = ("当前加成：" + stats_text(st)) if st else "当前加成：无"
        draw_mixed(s, txt, (r.right - 26, ey + 14), 11,
                   PALETTE["ink_soft"], PALETTE["gold"], align="right")

    def _equipment_slot_at(self, mx: int, my: int) -> str:
        """点击位置落在哪个装备槽上（返回槽位 key，没点到返回空串）。"""
        from .equipment import SLOTS
        r, _grid, (ex, ey), _hb, _rows, _cols, _total = self._inventory_layout()
        cw, gap = 40, 8
        for i, slot in enumerate(SLOTS):
            cr = pygame.Rect(ex + i * (cw + gap), ey, cw, cw)
            if cr.collidepoint(mx, my):
                return slot
        return ""

    def draw_dialog(self, s: pygame.Surface) -> None:
        """对话框：纸色面板 + 衬线中英混排 + 打字机效果。

        面板高度随子模式变化：普通对话最矮，带选项/送礼列表时增高，
        列表紧跟在对话文本下方。
        """
        soc = self.social
        # 计算列表区高度
        if soc.mode == "choice":
            list_h = 18 + len(self.DIALOG_CHOICES) * 20 + 6
        elif soc.mode == "gift":
            n = min(5, max(1, len(soc.gift_candidates)))
            list_h = 18 + n * 20 + 6
        else:
            list_h = 0

        body_h = 116 + list_h
        r = pygame.Rect(40, BASE_H - 40 - body_h, BASE_W - 80, body_h)
        panel(s, r, PALETTE["paper"], 246, PALETTE["ink"], 200,
              accent=PALETTE["gold"])

        name = soc.speaker
        name_en = soc.speaker_en
        draw_mixed(s, name, (r.x + 22, r.y + 14), 17, PALETTE["ink"])
        nw = measure_mixed(name, 17)[0]
        draw_mixed(s, name_en.upper(), (r.x + 26 + nw, r.y + 20), 11,
                   PALETTE["ink_soft"], PALETTE["gold"])
        pygame.draw.line(s, PALETTE["paper_dim"],
                         (r.x + 20, r.y + 44), (r.right - 20, r.y + 44), 1)

        line = soc.lines[0] if soc.lines else soc.last_line
        if line:
            if soc.lines:
                shown = line.text[:max(1, soc.char_pos + 1)]
            else:
                shown = line.text
            draw_mixed(s, shown, (r.x + 24, r.y + 56), 15, PALETTE["ink"])
            draw_mixed(s, line.text_en, (r.x + 24, r.y + 82), 11,
                       PALETTE["ink_soft"], PALETTE["gold"])

        # 继续提示
        if soc.finished and soc.mode == "talk":
            blink = (self.frame // 18) % 2 == 0
            if blink:
                draw_mixed(s, "Enter 继续", (r.right - 24, r.bottom - 24), 11,
                           PALETTE["ink_soft"], PALETTE["gold"], align="right")

        # 子列表
        if soc.mode == "choice":
            self.draw_dialog_choices(s, r, r.y + 108)
        elif soc.mode == "gift":
            self.draw_gift_list(s, r, r.y + 108)

    DIALOG_CHOICES = [
        ("聊聊", "Chat", "chat"),
        ("送礼物", "Give gift", "gift"),
        ("问天气", "Ask weather", "weather"),
        ("告别", "Farewell", "bye"),
    ]

    def draw_dialog_choices(self, s: pygame.Surface, r: pygame.Rect,
                            y: int) -> None:
        """对话中的选项列表。"""
        draw_mixed(s, "选择 · Choose", (r.x + 24, y), 11,
                   PALETTE["ink_soft"], PALETTE["gold"])
        y += 18
        for i, (cn, en, _act) in enumerate(self.DIALOG_CHOICES):
            cr = pygame.Rect(r.x + 24, y + i * 20, r.w - 48, 19)
            sel = (i == self.social.choice_index)
            if sel:
                pygame.draw.rect(s, PALETTE["paper_warm"], cr)
                pygame.draw.rect(s, PALETTE["gold"], cr, 1)
                pygame.draw.rect(s, PALETTE["gold"], (cr.x + 3, cr.y + 4, 2, 11))
            draw_mixed(s, cn, (cr.x + 14, cr.y + 1), 13, PALETTE["ink"])
            nw = measure_mixed(cn, 13)[0]
            draw_mixed(s, en, (cr.x + 20 + nw, cr.y + 4), 10,
                       PALETTE["ink_soft"], PALETTE["gold"])

    def draw_gift_list(self, s: pygame.Surface, r: pygame.Rect,
                       y: int) -> None:
        """送礼列表。"""
        draw_mixed(s, "选择要送出的物品 · Pick a gift", (r.x + 24, y), 11,
                   PALETTE["ink_soft"], PALETTE["gold"])
        y += 18
        cand = self.social.gift_candidates
        if not cand:
            draw_mixed(s, "背包里没有可以送的东西", (r.x + 32, y), 13,
                       PALETTE["ink_soft"])
            return
        # 最多显示 5 项，支持滚动
        per = 5
        start = 0
        if self.social.gift_index >= per:
            start = (self.social.gift_index // per) * per
        for i in range(start, min(len(cand), start + per)):
            key = cand[i]
            item = ITEMS.get(key)
            if not item:
                continue
            cr = pygame.Rect(r.x + 24, y + (i - start) * 20, r.w - 48, 19)
            sel = (i == self.social.gift_index)
            if sel:
                pygame.draw.rect(s, PALETTE["paper_warm"], cr)
                pygame.draw.rect(s, PALETTE["gold"], cr, 1)
            icon = CACHE.icons.get(key)
            if icon:
                s.blit(icon, (cr.x + 5, cr.y + 2))
            draw_mixed(s, item.name_cn, (cr.x + 22, cr.y + 1), 13, PALETTE["ink"])
            nw = measure_mixed(item.name_cn, 13)[0]
            n = self.player.inventory.get(key, 0)
            draw_mixed(s, f"×{n}", (cr.right - 10, cr.y + 1), 12,
                       PALETTE["ink_soft"], align="right")
            # 喜好标记
            defn = next((d for d in NPC_DEFS if d.key == self.social.npc_key), None)
            if defn:
                if key in defn.loves:
                    draw_mixed(s, "最爱", (cr.right - 44, cr.y + 2), 10,
                               PALETTE["rose"], PALETTE["gold"], align="right")
                elif key in defn.likes:
                    draw_mixed(s, "喜欢", (cr.right - 44, cr.y + 2), 10,
                               PALETTE["gold"], align="right")

    def _inventory_layout(self):
        """背包界面的统一布局（绘制与点击判定共用，避免错位）。

        返回 (面板矩形, 网格矩形, 装备槽起点, 快捷栏 y, 行数, 列数, 总格数)
        """
        inv_keys = list(self.player.inventory.keys())
        rows = max(3, min(6, ((len(inv_keys) + 9) // 10) or 1))
        cols = 10
        total = rows * cols
        w = 580
        grid_h = rows * self.container.CELL + (rows - 1) * self.container.GAP
        h = 96 + grid_h + 200          # 标题 + 网格 + 装备区 + 快捷栏 + 提示
        r = pygame.Rect(BASE_W // 2 - w // 2, max(20, BASE_H // 2 - h // 2), w, h)
        y = r.y + 18 + 25
        grid = self.container.grid_rect(r.x + 26, y + 12, cols, rows)
        grid_end = grid.y + grid_h
        eq_top = grid_end + 30          # 装备槽顶边
        hb_y = grid_end + 100           # 快捷栏顶边
        return r, grid, (r.x + 26, eq_top), hb_y, rows, cols, total

    def draw_inventory(self, s: pygame.Surface) -> None:
        """背包界面：背包网格 + 装备栏 + 快捷栏。"""
        r, grid, eq_pos, hb_y, rows, cols, total = self._inventory_layout()
        inv_keys = list(self.player.inventory.keys())
        slots: List[Optional[str]] = list(inv_keys)

        panel(s, r, PALETTE["paper"], 248, PALETTE["ink"], 210,
              accent=PALETTE["gold"])

        y = rule_title(s, r.x + 26, r.y + 18, "背包", "Inventory", 19)
        draw_mixed(s, f"{len(inv_keys)} 种物品 · {self.player.total_items()} 件",
                   (r.right - 26, r.y + 26), 12, PALETTE["ink_soft"], align="right")
        divider(s, r.x + 26, y, r.right - 26)

        self.container.draw_grid(s, grid, slots + [None] * (total - len(slots)),
                                 self.player.inventory, cols)

        # ---------------- 装备区 ----------------
        self._draw_equipment(s, r, eq_pos)

        # ---------------- 快捷栏 ----------------
        draw_mixed(s, "快捷栏 Hotbar", (r.x + 26, hb_y - 20), 12,
                   PALETTE["ink_soft"], PALETTE["gold"])
        for i, key in enumerate(self.player.hotbar):
            cr = pygame.Rect(r.x + 26 + i * 38, hb_y, 34, 34)
            sel = (i == self.player.selected)
            panel(s, cr, PALETTE["paper_warm"], 220, PALETTE["ink"],
                  180 if sel else 70, radius=2, shadow=False)
            if sel:
                pygame.draw.rect(s, PALETTE["gold"], cr, 1, border_radius=2)
            if key:
                icon = CACHE.icons.get(key)
                if icon:
                    s.blit(icon, (cr.centerx - icon.get_width() // 2,
                                  cr.centery - icon.get_height() // 2))

        # 提示
        draw_mixed(s, "ESC / I 关闭 · 数字键切换快捷栏 · 左键装备到快捷栏 · "
                      "点击装备栏可穿脱",
                   (r.centerx, r.bottom - 26), 11, PALETTE["ink_soft"],
                   PALETTE["gold"], align="center")

        # 悬停提示
        mx, my = self._screen_to_logic(pygame.mouse.get_pos())
        hover_key = None
        for i, k in enumerate(slots):
            cr = self.container.cell_rect(grid.x, grid.y, i)
            if cr.collidepoint(mx, my):
                hover_key = k
                break
        self.container.draw_tooltip(s, hover_key, self.player.inventory, mx, my)

    def draw_shop(self, s: pygame.Surface) -> None:
        # 库存未填充时（例如直接按键进入）自动补齐
        if not self.shop_stock:
            self.shop_stock = self.shop.ensure_stock(self.shop_kind,
                                                     self.clock_sys.day, self.rng)
        w, h = 620, 430
        r = pygame.Rect(BASE_W // 2 - w // 2, BASE_H // 2 - h // 2, w, h)
        panel(s, r, PALETTE["paper"], 248, PALETTE["ink"], 210,
              accent=PALETTE["gold"])

        title = "谷仓杂货铺" if self.shop_kind == "general" else "工坊商店"
        y = rule_title(s, r.x + 26, r.y + 18, title, "Shop", 19)
        draw_mixed(s, f"{self.player.gold:,} G", (r.right - 26, r.y + 22), 18,
                   PALETTE["ink"], align="right")
        divider(s, r.x + 26, y, r.right - 26)

        # 模式切换
        mode_y = y + 10
        for i, (cn, en) in enumerate([("购买", "Buy"), ("出售", "Sell")]):
            mr = pygame.Rect(r.x + 26 + i * 92, mode_y, 84, 24)
            sel = ((i == 0) == (self.shop_mode == "buy"))
            panel(s, mr, PALETTE["paper_warm"] if not sel else PALETTE["paper"],
                  240, PALETTE["ink"], 190 if sel else 80, radius=2, shadow=False)
            draw_mixed(s, f"{cn} {en}", (mr.centerx, mr.y + 4), 12,
                       PALETTE["ink"] if sel else PALETTE["ink_soft"],
                       align="center")

        list_y = mode_y + 36
        if self.shop_mode == "buy":
            items = self.shop_stock
        else:
            items = list(self.player.inventory.keys())

        # 列表可视区域与滚动
        list_h = 11 * 28
        max_scroll = max(0, len(items) * 28 - list_h)
        self.shop_scroll = max(0, min(self.shop_scroll, max_scroll))
        visible = items[max_scroll // 28: max_scroll // 28 + 11]

        for i, key in enumerate(visible):
            item = ITEMS.get(key)
            if not item:
                continue
            ir = pygame.Rect(r.x + 26, list_y + i * 28, w - 52, 26)
            sel = (i + max_scroll // 28 == self.shop_sel)
            if sel:
                panel(s, ir, PALETTE["paper_warm"], 255, PALETTE["ink"], 170,
                      radius=2, shadow=False)
                pygame.draw.rect(s, PALETTE["gold"], ir, 1, border_radius=2)
            icon = CACHE.icons.get(key)
            if icon:
                s.blit(icon, (ir.x + 4, ir.y + 5))
            draw_mixed(s, item.name_cn, (ir.x + 30, ir.y + 5), 13, PALETTE["ink"])
            nw = measure_mixed(item.name_cn, 13)[0]
            draw_mixed(s, item.name_en, (ir.x + 36 + nw, ir.y + 8), 10,
                       PALETTE["ink_soft"], PALETTE["gold"])
            if self.shop_mode == "buy":
                price = Shop.price_of(key, self.shop_kind)
                draw_mixed(s, f"{price}G", (ir.right - 12, ir.y + 6), 13,
                           PALETTE["ink"], align="right")
            else:
                n = self.player.inventory.get(key, 0)
                draw_mixed(s, f"×{n}  →  {item.sell}G", (ir.right - 12, ir.y + 6),
                           12, PALETTE["ink"], align="right")

        # 滚动条
        if max_scroll > 0:
            track_h = list_h
            bar_y = list_y
            knob_h = max(20, int(track_h * list_h / (len(items) * 28)))
            knob_y = bar_y + int((track_h - knob_h) *
                                 (self.shop_scroll / max(1, max_scroll)))
            pygame.draw.rect(s, PALETTE["paper_dim"],
                             (r.right - 20, bar_y, 3, track_h))
            pygame.draw.rect(s, PALETTE["gold"],
                             (r.right - 20, knob_y, 3, knob_h))

        draw_mixed(s, "↑↓ 选择   Enter 交易   Tab 切换买卖   ESC 离开",
                   (r.centerx, r.bottom - 30), 11, PALETTE["ink_soft"],
                   PALETTE["gold"], align="center")

    def draw_pause(self, s: pygame.Surface) -> None:
        r = pygame.Rect(BASE_W // 2 - 170, BASE_H // 2 - 168, 340, 336)
        panel(s, r, PALETTE["paper"], 246, PALETTE["ink"], 200,
              accent=PALETTE["gold"])
        draw_mixed(s, "暂停", (r.centerx, r.y + 22), 22, PALETTE["ink"],
                   align="center")
        draw_mixed(s, "PAUSED", (r.centerx, r.y + 52), 12,
                   PALETTE["ink_soft"], PALETTE["gold"], align="center")
        divider(s, r.x + 30, r.y + 76, r.right - 30)
        self.pause_menu.rect = pygame.Rect(r.x + 30, r.y + 90, r.w - 60, 220)
        self.pause_menu.draw(s, 0)
        draw_mixed(s, "ESC 返回游戏 · ESC to resume",
                   (r.centerx, r.bottom - 26), 11, PALETTE["ink_soft"],
                   PALETTE["gold"], align="center")

    def craft_selected(self) -> None:
        """制作当前选中的配方。"""
        if self.craft_sel < 0 or self.craft_sel >= len(RECIPES):
            return
        r = RECIPES[self.craft_sel]
        ok, why = self.crafting.craft(r, self.player, self.craft_station)
        if ok:
            self.audio.play("pickup")
            self.notify(why + f" · {r.name_en}", 2.0)
        else:
            self.audio.play("error")
            self.notify(why, 1.6)

    def draw_codex(self, s: pygame.Surface) -> None:
        """图鉴：分类展示收集进度。"""

        w, h = 660, 440
        r = pygame.Rect(BASE_W // 2 - w // 2, max(16, BASE_H // 2 - h // 2), w, h)
        panel(s, r, PALETTE["paper"], 248, PALETTE["ink"], 210,
              accent=PALETTE["gold"])

        cat_cn, cat_en, category = CODEX_PAGES[self.codex_page]
        y = rule_title(s, r.x + 26, r.y + 18, "图鉴", "Codex", 19)
        if category == "npc":
            got = len(self.collection.seen_npcs)
            total = len(NPC_DEFS)
        else:
            got, total = self.collection.progress(category)
        draw_mixed(s, f"{got}/{total} 已收集", (r.right - 26, r.y + 26), 12,
                   PALETTE["ink_soft"], PALETTE["gold"], align="right")
        divider(s, r.x + 26, y, r.right - 26)

        # 分类标签
        tabs_y = y + 10
        for i, (cn, en, _c) in enumerate(CODEX_PAGES):
            tr = pygame.Rect(r.x + 26 + i * 78, tabs_y, 72, 22)
            sel = (i == self.codex_page)
            panel(s, tr, PALETTE["paper"] if sel else PALETTE["paper_warm"],
                  240, PALETTE["ink"], 190 if sel else 80, radius=2, shadow=False)
            draw_mixed(s, cn, (tr.centerx, tr.y + 3), 12,
                       PALETTE["ink"] if sel else PALETTE["ink_soft"],
                       align="center")

        # 条目
        list_y = tabs_y + 34
        if category == "npc":
            entries = [(k, k in self.collection.seen_npcs) for k in
                       [d.key for d in NPC_DEFS]]
        else:
            entries = self.collection.category_list(category)

        cols = 2
        per_col = max(1, (len(entries) + cols - 1) // cols)
        for i, (key, has) in enumerate(entries):
            col = i // per_col
            row = i % per_col
            ex = r.x + 26 + col * (w - 60) // cols
            ey = list_y + row * 26
            if ey > r.bottom - 46:
                break
            item = ITEMS.get(key)
            if item:
                label = f"{item.name_cn} {item.name_en}"
            else:
                d = next((x for x in NPC_DEFS if x.key == key), None)
                label = f"{d.name_cn} {d.name_en}" if d else key
            if has:
                icon = CACHE.icons.get(key)
                if icon:
                    s.blit(icon, (ex, ey - 2))
                draw_mixed(s, label, (ex + 20, ey), 12, PALETTE["ink"])
            else:
                # 未获得：显示剪影与问号
                pygame.draw.circle(s, PALETTE["paper_dim"],
                                   (ex + 7, ey + 6), 6, 1)
                draw_mixed(s, "?", (ex + 4, ey - 1), 12,
                           PALETTE["paper_dim"], align="left")
                draw_mixed(s, "？？？", (ex + 20, ey), 12, PALETTE["paper_dim"])

        draw_mixed(s, "←→ 切换分类　C / ESC 关闭",
                   (r.centerx, r.bottom - 26), 11, PALETTE["ink_soft"],
                   PALETTE["gold"], align="center")

    def apply_setting(self, delta: int) -> None:
        """调整当前设置项并应用副作用。"""
        st = self.settings_state
        changed = st.adjust(delta, self.audio)
        if changed == "scale":
            new_scale = int(st.get("scale"))
            if new_scale != self.scale:
                self.scale = new_scale
                self.fullscreen = False
                dw, dh = self._desktop_size()
                self.screen = pygame.display.set_mode((dw, dh), pygame.RESIZABLE)
        elif changed == "fullscreen":
            want = bool(st.get("fullscreen"))
            if want != self.fullscreen:
                self.fullscreen = want
                dw, dh = self._desktop_size()
                flags = pygame.FULLSCREEN if want else pygame.RESIZABLE
                self.screen = pygame.display.set_mode((dw, dh), flags)
        elif changed == "slot":
            self.save_slot = int(st.get("slot"))
        elif changed == "controls":
            st.show_controls = True
        # 持久化偏好（滑块等无副作用的调整也要保存）
        save_config(dict(st.values))

    def draw_settings(self, s: pygame.Surface) -> None:
        """设置面板。"""

        w, h = 560, 400
        r = pygame.Rect(BASE_W // 2 - w // 2, BASE_H // 2 - h // 2, w, h)
        panel(s, r, PALETTE["paper"], 248, PALETTE["ink"], 210,
              accent=PALETTE["gold"])

        y = rule_title(s, r.x + 28, r.y + 20, "设置", "Settings", 20)
        divider(s, r.x + 28, y, r.right - 28)

        st = self.settings_state
        row_y = y + 16
        for i, setting in enumerate(SETTINGS):
            sel = (i == st.index)
            row = pygame.Rect(r.x + 28, row_y, w - 56, 34)
            if sel:
                panel(s, row, PALETTE["paper_warm"], 240, PALETTE["ink"], 170,
                      radius=2, shadow=False)
                pygame.draw.rect(s, PALETTE["gold"], row, 1, border_radius=2)
                pygame.draw.rect(s, PALETTE["gold"], (row.x + 6, row.y + 10, 3, 14))
            draw_mixed(s, setting.name_cn, (row.x + 16, row.y + 4), 14,
                       PALETTE["ink"] if sel else PALETTE["ink_soft"])
            nw = measure_mixed(setting.name_cn, 14)[0]
            draw_mixed(s, setting.name_en.upper(), (row.x + 22 + nw, row.y + 8),
                       10, PALETTE["ink_soft"], PALETTE["gold"])

            # 数值显示
            if setting.kind == "slider":
                bw = 120
                bx = row.right - bw - 60
                pygame.draw.rect(s, PALETTE["paper_dim"],
                                 (bx, row.y + 15, bw, 6))
                pygame.draw.rect(s, PALETTE["gold"],
                                 (bx, row.y + 15, int(bw * float(st.get(setting.key))), 6))
                pygame.draw.rect(s, PALETTE["ink"], (bx, row.y + 15, bw, 6), 1)
                draw_mixed(s, st.display(setting.key), (row.right - 12, row.y + 9),
                           13, PALETTE["ink"], align="right")
            elif setting.kind == "choice":
                draw_mixed(s, st.display(setting.key), (row.right - 12, row.y + 9),
                           13, PALETTE["ink"], align="right")
                if sel:
                    draw_mixed(s, "←", (row.right - 92, row.y + 10), 12,
                               PALETTE["ink_soft"], PALETTE["gold"])
                    draw_mixed(s, "→", (row.right - 74, row.y + 10), 12,
                               PALETTE["ink_soft"], PALETTE["gold"])
            else:
                draw_mixed(s, "查看", (row.right - 12, row.y + 9), 13,
                           PALETTE["ink_soft"], PALETTE["gold"], align="right")
            row_y += 40

        # 提示
        cur = st.current()
        draw_mixed(s, cur.hint_cn, (r.x + 28, r.bottom - 52), 11,
                   PALETTE["ink_soft"], PALETTE["gold"])
        draw_mixed(s, "↑↓ 选择   ←→ 调整   ESC 返回 · Esc to go back",
                   (r.centerx, r.bottom - 30), 11, PALETTE["ink_soft"],
                   PALETTE["gold"], align="center")

        # 操作说明浮层
        if st.show_controls:
            self.draw_controls(s)

    def draw_controls(self, s: pygame.Surface) -> None:
        """操作说明浮层。"""
        ov = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
        ov.fill((20, 18, 26, 185))
        s.blit(ov, (0, 0))
        w, h = 460, 380
        r = pygame.Rect(BASE_W // 2 - w // 2, BASE_H // 2 - h // 2, w, h)
        panel(s, r, PALETTE["paper"], 250, PALETTE["ink"], 215,
              accent=PALETTE["gold"])
        y = rule_title(s, r.x + 26, r.y + 18, "操作说明", "Controls", 19)
        divider(s, r.x + 26, y, r.right - 26)
        yy = y + 14
        for cn, en in CONTROLS:
            draw_mixed(s, cn, (r.x + 34, yy), 13, PALETTE["ink"])
            draw_mixed(s, en, (r.right - 26, yy + 2), 10, PALETTE["ink_soft"],
                       PALETTE["gold"], align="right")
            yy += 26
        draw_mixed(s, "ESC / Enter 关闭 · Press ESC to close",
                   (r.centerx, r.bottom - 24), 11, PALETTE["ink_soft"],
                   PALETTE["gold"], align="center")

    def draw_craft(self, s: pygame.Surface) -> None:
        """制作面板。"""

        w, h = 620, 440
        r = pygame.Rect(BASE_W // 2 - w // 2, max(16, BASE_H // 2 - h // 2), w, h)
        panel(s, r, PALETTE["paper"], 248, PALETTE["ink"], 210,
              accent=PALETTE["gold"])

        y = rule_title(s, r.x + 26, r.y + 18, "制作", "Crafting", 19)
        draw_mixed(s, f"{len(self.crafting.available(self.player, self.craft_station))}"
                      f"/{len(RECIPES)} 可制作",
                   (r.right - 26, r.y + 26), 12, PALETTE["ink_soft"],
                   PALETTE["gold"], align="right")
        divider(s, r.x + 26, y, r.right - 26)

        # 工位切换
        mode_y = y + 10
        for i, (cn, en, key) in enumerate([("随身", "Any", ""),
                                           ("工坊", "Workshop", "workshop"),
                                           ("厨房", "Kitchen", "kitchen")]):
            mr = pygame.Rect(r.x + 26 + i * 92, mode_y, 84, 24)
            sel = (self.craft_station == key)
            panel(s, mr, PALETTE["paper"] if sel else PALETTE["paper_warm"],
                  240, PALETTE["ink"], 190 if sel else 80, radius=2, shadow=False)
            draw_mixed(s, f"{cn} {en}", (mr.centerx, mr.y + 4), 12,
                       PALETTE["ink"] if sel else PALETTE["ink_soft"],
                       align="center")

        list_y = mode_y + 36
        for i, rec in enumerate(RECIPES[:11]):
            ir = pygame.Rect(r.x + 26, list_y + i * 28, w - 52, 26)
            sel = (i == self.craft_sel)
            ok, why = self.crafting.can_craft(rec, self.player, self.craft_station)
            if sel:
                panel(s, ir, PALETTE["paper_warm"], 255, PALETTE["ink"], 170,
                      radius=2, shadow=False)
                pygame.draw.rect(s, PALETTE["gold"], ir, 1, border_radius=2)
            icon = CACHE.icons.get(rec.output)
            if icon:
                s.blit(icon, (ir.x + 4, ir.y + 5))
            name_c = PALETTE["ink"] if ok else PALETTE["ink_soft"]
            draw_mixed(s, rec.name_cn, (ir.x + 30, ir.y + 5), 13, name_c)
            nw = measure_mixed(rec.name_cn, 13)[0]
            draw_mixed(s, rec.name_en, (ir.x + 36 + nw, ir.y + 8), 10,
                       PALETTE["ink_soft"], PALETTE["gold"])
            # 材料
            mats = "　".join(
                f"{ITEMS[k].name_cn if k in ITEMS else k}"
                f"{'✓' if self.player.count(k) >= n else ''}"
                f"×{n}" for k, n in rec.inputs.items())
            draw_mixed(s, mats, (ir.right - 12, ir.y + 6), 11,
                       PALETTE["ink"] if ok else PALETTE["rose"], align="right")

        draw_mixed(s, "↑↓ 选择　Enter 制作　ESC 关闭",
                   (r.centerx, r.bottom - 28), 11, PALETTE["ink_soft"],
                   PALETTE["gold"], align="center")

    def draw_quests(self, s: pygame.Surface) -> None:
        """任务日志与成就面板。"""

        w, h = 660, 460
        r = pygame.Rect(BASE_W // 2 - w // 2, max(16, BASE_H // 2 - h // 2), w, h)
        panel(s, r, PALETTE["paper"], 248, PALETTE["ink"], 210,
              accent=PALETTE["gold"])

        y = rule_title(s, r.x + 26, r.y + 18, "任务与成就", "Quests & Achievements", 19)
        draw_mixed(s, f"{len(self.achievements.unlocked)}/{len(ACHIEVEMENTS)} 成就",
                   (r.right - 26, r.y + 26), 12, PALETTE["ink_soft"],
                   PALETTE["gold"], align="right")
        divider(s, r.x + 26, y, r.right - 26)

        # --- 左栏：任务 ---
        col_w = w - 52
        yy = y + 12
        active = self.quests.active()
        done = [q for q in QUEST_BY_KEY.values()
                if self.quests.states[q.key].turned_in]
        if active:
            draw_mixed(s, "进行中 In Progress", (r.x + 26, yy), 13,
                       PALETTE["ink_soft"], PALETTE["gold"])
            yy += 22
            for q in active[:4]:
                st = self.quests.states[q.key]
                for k, need in q.target.items():
                    st.progress[k] = min(need, self.player.count(k))
                giver = next((d.name_cn for d in NPC_DEFS
                              if d.key == q.giver), q.giver)
                box = pygame.Rect(r.x + 26, yy, col_w, 46)
                panel(s, box, PALETTE["paper_warm"], 190, PALETTE["ink"], 70,
                      radius=2, shadow=False)
                draw_mixed(s, q.name_cn, (box.x + 12, box.y + 6), 13,
                           PALETTE["ink"])
                draw_mixed(s, f"委托人 {giver}", (box.x + 12, box.y + 26), 11,
                           PALETTE["ink_soft"])
                prog = self.quests.progress_text(q.key)
                draw_mixed(s, prog, (box.right - 12, box.y + 8), 11,
                           PALETTE["ink"], align="right")
                draw_mixed(s, f"奖励 {q.reward_gold}G", (box.right - 12, box.y + 26),
                           11, PALETTE["gold"], align="right")
                yy += 52
        if done:
            yy += 6
            draw_mixed(s, "已完成 Completed", (r.x + 26, yy), 13,
                       PALETTE["ink_soft"], PALETTE["gold"])
            yy += 22
            for q in done[:3]:
                draw_mixed(s, f"✓ {q.name_cn}", (r.x + 38, yy), 12,
                           PALETTE["ink_soft"])
                yy += 19

        # --- 底部：成就（两列，显示全部）---
        ay = r.bottom - 112
        divider(s, r.x + 26, ay - 10, r.right - 26)
        draw_mixed(s, "成就 Achievements", (r.x + 26, ay), 13,
                   PALETTE["ink_soft"], PALETTE["gold"])
        ay += 20
        ach_cols = 2
        ach_col_w = (w - 52) // ach_cols
        per_col = (len(ACHIEVEMENTS) + ach_cols - 1) // ach_cols
        for i, a in enumerate(ACHIEVEMENTS):
            col = i // per_col
            row = i % per_col
            ax = r.x + 26 + col * ach_col_w
            ly = ay + row * 19
            got = a.key in self.achievements.unlocked
            tcol = PALETTE["ink"] if got else PALETTE["paper_dim"]
            # 用几何图形绘制星标，避免字体缺字形显示成方框
            sx, sy = ax + 4, ly + 3
            if got:
                pygame.draw.circle(s, PALETTE["gold"], (sx + 5, sy + 5), 5)
                pygame.draw.circle(s, shade(PALETTE["gold"], 1.25),
                                   (sx + 4, sy + 4), 2)
            else:
                pygame.draw.circle(s, PALETTE["paper_dim"], (sx + 5, sy + 5), 5,
                                   1)
            draw_mixed(s, a.name_cn, (ax + 18, ly), 12, tcol, PALETTE["gold"])
            draw_mixed(s, a.name_en, (ax + 18 + 66, ly + 2), 10,
                       PALETTE["ink_soft"], PALETTE["gold"])

        draw_mixed(s, "J / ESC 关闭 · J to close",
                   (r.centerx, r.bottom - 22), 11, PALETTE["ink_soft"],
                   PALETTE["gold"], align="center")

    def draw_day_end(self, s: pygame.Surface) -> None:
        """每日结算：极简账目面板。"""
        overlay = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
        overlay.fill((20, 18, 26, 165))
        s.blit(overlay, (0, 0))

        w, h = 480, 340
        r = pygame.Rect(BASE_W // 2 - w // 2, BASE_H // 2 - h // 2, w, h)
        panel(s, r, PALETTE["paper"], 250, PALETTE["ink"], 210,
              accent=PALETTE["gold"])
        draw_mixed(s, "新的一天", (r.centerx, r.y + 24), 24, PALETTE["ink"],
                   align="center")
        draw_mixed(s, "A NEW DAY", (r.centerx, r.y + 56), 12,
                   PALETTE["ink_soft"], PALETTE["gold"], align="center")
        draw_mixed(s, self.clock_sys.date_text + " · " +
                   WEATHER_CN.get(self.clock_sys.weather, ""),
                   (r.centerx, r.y + 78), 13, PALETTE["ink_soft"],
                   align="center")
        divider(s, r.x + 40, r.y + 104, r.right - 40)

        y = r.y + 118
        crops = self.day_end_report.get("crops", [])
        if crops:
            draw_mixed(s, "作物生长 Crops grew", (r.x + 40, y), 13,
                       PALETTE["ink_soft"], PALETTE["gold"])
            y += 22
            for key, stage in crops[:5]:
                cd = CROPS.get(key)
                if cd:
                    draw_mixed(s, f"{cd.name_cn} → 阶段 {stage}",
                               (r.x + 40, y), 13, PALETTE["ink"])
                    y += 20
            y += 6

        draw_mixed(s, "今日收入 Earnings", (r.x + 40, y), 13,
                   PALETTE["ink_soft"], PALETTE["gold"])
        y += 22
        draw_mixed(s, f"出货 {self.player.money_earned_today} G",
                   (r.x + 40, y), 14, PALETTE["ink"])
        y += 22
        draw_mixed(s, f"金币总计 {self.player.gold:,} G",
                   (r.x + 40, y), 14, PALETTE["ink"])

        # 进度条
        bar = pygame.Rect(r.x + 40, r.bottom - 54, w - 80, 5)
        pygame.draw.rect(s, PALETTE["paper_dim"], bar)
        ratio = min(1.0, self.player.exp / max(1, self.player.exp_next))
        pygame.draw.rect(s, PALETTE["gold"],
                         (bar.x, bar.y, int(bar.w * ratio), bar.h))
        draw_mixed(s, f"Level {self.player.level}   {self.player.exp}/{self.player.exp_next}",
                   (r.x + 40, bar.y - 20), 11, PALETTE["ink_soft"],
                   PALETTE["gold"])

        draw_mixed(s, "按 Enter 继续 · Press Enter",
                   (r.centerx, r.bottom - 28), 12, PALETTE["ink_soft"],
                   PALETTE["gold"], align="center")

        # 季节事件 / 节日信息
        ev_cn = self.day_end_report.get("event_cn")
        if ev_cn:
            draw_mixed(s, f"今日 · {ev_cn}", (r.centerx, r.y + 96), 12,
                       PALETTE["ink_soft"], PALETTE["gold"], align="center")
            ev_en = self.day_end_report.get("event_en")
            if ev_en:
                draw_mixed(s, ev_en, (r.centerx, r.y + 114), 10,
                           PALETTE["paper_dim"], PALETTE["gold"], align="center")
        elif self.festival:
            draw_mixed(s, f"今日：{self.festival.name_cn} · {self.festival.name_en}",
                       (r.centerx, r.y + 96), 12, PALETTE["gold"], align="center")

    def _screen_to_logic(self, pos: Tuple[int, int]) -> Tuple[int, int]:
        """把窗口坐标换算成逻辑画布坐标。

        正常情况下两者 1:1，直接返回；
        窗口被拖拽改变大小时按等比缩放换算。
        """
        sw, sh = self.screen.get_size()
        if (sw, sh) == (BASE_W, BASE_H):
            return pos
        ratio = min(sw / BASE_W, sh / BASE_H)
        tw, th = max(1, int(BASE_W * ratio)), max(1, int(BASE_H * ratio))
        ox, oy = (sw - tw) // 2, (sh - th) // 2
        return int((pos[0] - ox) / ratio), int((pos[1] - oy) / ratio)

    # ------------------------------------------------------------------
    def on_click(self, pos: Tuple[int, int]) -> None:
        """处理鼠标点击。"""
        self._panel_buf = None
        mx, my = self._screen_to_logic(pos)

        # 菜单项点击
        if self.scene == Scene.TITLE:
            if self.menu.hover >= 0:
                self.menu.index = self.menu.hover
                self.activate_menu(self.menu.activate())
            return
        if self.scene == Scene.PAUSED:
            if self.pause_menu.hover >= 0:
                self.pause_menu.index = self.pause_menu.hover
                self.activate_menu(self.pause_menu.activate())
            return

        # 小地图点击 → 快速移动 / 切场景
        if self.scene == Scene.PLAY:
            # 小地图用逻辑坐标绘制，检测时传逻辑坐标
            hit = self.minimap.hit_test(self.world, (mx, my))
            if hit:
                tx, ty = hit
                # 若是传送点则切换地图，否则直接走过去
                target = self.world.warp.get((tx, ty))
                if target:
                    self.goto(target)
                    self.audio.play("open")
                    return
                # 直接把玩家移动到点击处（已探索区域）
                if (tx, ty) in self.minimap.explored.get(self.world_key, set()):
                    if self.world.walkable(tx, ty):
                        self.player.x = tx * TILE + TILE // 2
                        self.player.y = ty * TILE + TILE // 2
                        self.audio.play("click")
                        return

        if self.scene == Scene.INVENTORY:
            # 装备槽：点击穿 / 脱
            slot = self._equipment_slot_at(mx, my)
            if slot:
                self.toggle_equipment_slot(slot)
                return
            # 找到被点击的格子
            (_r, grid, _eq, hb_y, _rows, _cols, _total) = self._inventory_layout()
            inv_keys = list(self.player.inventory.keys())
            for i, k in enumerate(inv_keys):
                cr = self.container.cell_rect(grid.x, grid.y, i)
                if cr.collidepoint(mx, my):
                    self.equip_or_use(k)
                    return
            # 快捷栏格
            for i in range(len(self.player.hotbar)):
                cr = pygame.Rect(_r.x + 26 + i * 38, hb_y, 34, 34)
                if cr.collidepoint(mx, my):
                    self.player.equip_hotbar(i)
                    return

    def equip_or_use(self, key: str) -> None:
        """背包中点击物品：装备类直接穿戴，其它装入快捷栏，食物直接食用。"""
        item = ITEMS.get(key)
        if not item:
            return
        if item.category == "food":
            self.player.remove_item(key, 1)
            self.player.energy = min(self.player.max_energy,
                                      self.player.energy + item.energy)
            self.player.hp = min(self.player.max_hp,
                                 self.player.hp + item.health)
            self.audio.play("eat")
            self.notify(f"吃下了 {item.name_cn} · Ate {item.name_en}")
            return
        # 装备类：直接穿上
        if item.category == "gear":
            self.player.equip(key)
            self.audio.play("click")
            self.notify(f"穿上了 {item.name_cn} · Equipped {item.name_en}")
            return
        # 放入快捷栏第一个空格
        for i, h in enumerate(self.player.hotbar):
            if h is None:
                self.player.hotbar[i] = key
                self.player.equip_hotbar(i)
                self.audio.play("click")
                self.notify(f"已装备 {item.name_cn} · Equipped {item.name_en}")
                return
        # 快捷栏已满：替换当前选中格
        self.player.hotbar[self.player.selected] = key
        self.player.equip_hotbar(self.player.selected)
        self.audio.play("click")
        self.notify(f"已装备 {item.name_cn} · Equipped {item.name_en}")

    def toggle_equipment_slot(self, slot: str) -> None:
        """点击装备槽：已穿则脱下，未穿则从背包里找一件穿上。"""
        from .equipment import GEAR, SLOT_LABELS
        if not slot:
            return
        current = self.player.equipment.get(slot)
        if current:
            self.player.unequip(slot)
            self.audio.play("click")
            self.notify(f"脱下了 {GEAR[current].name_cn} · "
                        f"Removed {GEAR[current].name_en}")
            return
        # 从背包里找该槽位的第一件
        for key in list(self.player.inventory.keys()):
            g = GEAR.get(key)
            if g and g.slot == slot:
                self.player.equip(key)
                self.audio.play("click")
                self.notify(f"穿上了 {g.name_cn} · Equipped {g.name_en}")
                return
        self.audio.play("error")
        self.notify(f"没有可用的{SLOT_LABELS[slot][0]} · No gear for that slot")

    def blit_to_screen(self) -> None:
        """把内部画布贴到窗口。

        内部画布与窗口同尺寸，直接 blit —— 没有任何缩放，
        所以文字与像素都是原生的、锐利的。
        """
        if self.headless:
            return
        sw, sh = self.screen.get_size()
        if (sw, sh) == self.canvas.get_size():
            self.screen.blit(self.canvas, (0, 0))
        else:
            # 窗口被拖拽改变大小：等比缩放并居中（最近邻，保持锐利）
            ratio = min(sw / BASE_W, sh / BASE_H)
            tw, th = max(1, int(BASE_W * ratio)), max(1, int(BASE_H * ratio))
            scaled = pygame.transform.scale(self.canvas, (tw, th))
            self.screen.fill((18, 16, 24))
            self.screen.blit(scaled, ((sw - tw) // 2, (sh - th) // 2))
        pygame.display.flip()

    # ------------------------------------------------------------------
    def run(self) -> None:
        last = time.perf_counter()
        while self.running:
            now = time.perf_counter()
            dt = min(0.05, now - last)
            last = now
            self.handle_events()
            self.update(dt)
            self.render()
            self.clock.tick(FPS)
        pygame.quit()


def main() -> None:
    headless = "--headless" in sys.argv
    game = Game(headless=headless)
    game.run()


if __name__ == "__main__":
    main()
