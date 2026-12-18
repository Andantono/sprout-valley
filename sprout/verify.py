#!/usr/bin/env python3
"""
穗谷镇 · 打包自检
=================
在 **打包后的 EXE 内部** 运行一次完整的资源与渲染体检，
把结果写成 JSON 报告。用来确认单文件包里的音频、字体、
美术生成、存档路径在脱离源码树后依然一切正常。

用法（在源码下或 EXE 里都一样）：
    穗谷镇.exe --verify [报告路径.json]
"""

from __future__ import annotations

import json
import os
import sys
import traceback


def run(report_path: str) -> int:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

    report = {
        "frozen": bool(getattr(sys, "frozen", False)),
        "executable": sys.executable,
        "checks": {},
        "errors": [],
    }
    checks = report["checks"]

    def note(name: str, ok: bool, detail: str = "") -> None:
        checks[name] = {"ok": bool(ok), "detail": detail}
        if not ok:
            report["errors"].append(f"{name}: {detail}")

    try:
        import pygame
        pygame.init()
        pygame.display.set_mode((960, 540))

        # --- 1. 资源目录定位 ---
        from sprout import config
        note("resource_dir", os.path.isdir(config.ASSET_DIR),
             f"ASSET_DIR={config.ASSET_DIR}")
        note("audio_dir", os.path.isdir(config.AUDIO_DIR),
             f"AUDIO_DIR={config.AUDIO_DIR}")

        # --- 2. 存档目录可写 ---
        probe = os.path.join(config.SAVE_DIR, "_verify_probe.tmp")
        try:
            with open(probe, "w", encoding="utf-8") as fp:
                fp.write("ok")
            os.remove(probe)
            note("save_dir_writable", True, config.SAVE_DIR)
        except Exception as exc:
            note("save_dir_writable", False, str(exc))

        # --- 3. 音频资源加载 ---
        from sprout.game import Audio
        audio = Audio()
        audio.init()
        note("audio_enabled", audio.enabled, f"{len(audio.sounds)} 个音效")
        note("audio_loaded", len(audio.sounds) >= 30,
             f"加载了 {len(audio.sounds)} 个 wav")
        bgm = os.path.join(config.AUDIO_DIR, "bgm_spring_day.wav")
        note("bgm_present", os.path.exists(bgm), bgm)

        # --- 4. 字体 ---
        from sprout.ui import FONTS
        try:
            FONTS.cn(18)
            note("cjk_font", FONTS.cjk_path is not None, str(FONTS.cjk_path))
        except Exception as exc:
            note("cjk_font", False, str(exc))

        # --- 5. 完整渲染一帧（美术全靠代码生成，最容易在打包后出问题）---
        from sprout.game import Game, Scene
        game = Game(headless=True)
        game.start_new_game()
        game.scene = Scene.PLAY
        game.clock_sys.minute = 21 * 60          # 夜晚，走光照路径
        game.clock_sys.weather = "rain"
        game.weather_fx.set("rain", game.canvas.get_width(),
                            game.canvas.get_height())
        for _ in range(30):
            game.update(1 / 60)
        game.render()

        # 画面不能是纯色（说明美术没生成出来）
        px = game.canvas.get_at((game.canvas.get_width() // 2,
                                 game.canvas.get_height() // 2))
        note("render_frame", True,
             f"{game.canvas.get_size()} 中心像素={tuple(px)}")
        note("render_not_blank", tuple(px)[:3] != (0, 0, 0),
             f"中心像素 {tuple(px)}")

        shot = os.path.splitext(report_path)[0] + ".png"
        try:
            pygame.image.save(game.canvas, shot)
            note("screenshot_saved", True, shot)
        except Exception as exc:
            note("screenshot_saved", False, str(exc))

        # --- 6. 地图切换（跨场景资源）---
        for key in ("farm", "town", "wild", "mine"):
            try:
                game.goto(key)
                game.update(1 / 60)
                game.render()
            except Exception as exc:
                note(f"goto_{key}", False, str(exc))
                break
        else:
            note("map_switching", True, "farm/town/wild/mine 均可渲染")

        # --- 7. 操控可用性：模拟按键，验证角色能移动 ---
        try:
            class _DeadKeys:
                def __getitem__(self, k):
                    return False

            orig_get = pygame.key.get_pressed
            pygame.key.get_pressed = lambda: _DeadKeys()
            try:
                game.player.vx = game.player.vy = 0.0
                x0 = game.player.x
                pygame.event.post(pygame.event.Event(
                    pygame.KEYDOWN, key=pygame.K_d, mod=0))
                for _ in range(60):
                    game.handle_events()
                    game.update(1 / 60)
                pygame.event.post(pygame.event.Event(
                    pygame.KEYUP, key=pygame.K_d, mod=0))
                moved = game.player.x - x0
                note("controls_move", moved > 20.0,
                     f"SDL 状态失效时按 D 60 帧位移 {moved:.1f}px")
            finally:
                pygame.key.get_pressed = orig_get
        except Exception as exc:
            note("controls_move", False, str(exc))

        # --- 8. 装备系统可用 ---
        try:
            from sprout.equipment import GEAR
            game.player.add_item("sturdy_boots", 1)
            game.player.equip("sturdy_boots")
            ok = (game.player.equipment.get("boots") == "sturdy_boots"
                  and game.player.speed > game.player.base_speed
                  and game.player.gear_stats.get("move") == 12)
            note("equipment_works", ok,
                 f"{len(GEAR)} 件装备，速度 {game.player.speed:.1f}")
        except Exception as exc:
            note("equipment_works", False, str(exc))

        # --- 9. 存档往返 ---
        # 用独立槽位 99，绝不碰玩家的 0~9 号存档
        probe_slot = 99
        try:
            from sprout.systems import save_game, load_game, has_save
            save_game(game.player, game.clock_sys, game.worlds,
                      slot=probe_slot, quests=game.quests,
                      achievements=game.achievements,
                      collection=game.collection,
                      world_key=game.world_key)
            ok = has_save(probe_slot)
            st = load_game(game.player, game.clock_sys, game.worlds,
                           slot=probe_slot, quests=game.quests,
                           achievements=game.achievements,
                           collection=game.collection)
            note("save_roundtrip", bool(ok) and bool(st and st[0]),
                 f"槽{probe_slot} has_save={ok} 读档={st}")
        except Exception as exc:
            note("save_roundtrip", False, str(exc))
        finally:
            # 清理自检存档，不留垃圾
            try:
                probe = os.path.join(config.SAVE_DIR, f"save_{probe_slot}.json")
                if os.path.exists(probe):
                    os.remove(probe)
            except Exception:
                pass

        pygame.quit()

    except Exception as exc:
        report["errors"].append(f"致命错误: {exc}")
        report["traceback"] = traceback.format_exc()

    report["passed"] = not report["errors"]
    try:
        with open(report_path, "w", encoding="utf-8") as fp:
            json.dump(report, fp, ensure_ascii=False, indent=2)
    except Exception:
        pass

    # 打到 stdout（源码模式下可见）与 stderr（便于重定向）
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    out = (sys.argv[2] if len(sys.argv) > 2
           else os.path.join(os.path.expanduser("~"), ".sprout_valley",
                             "verify_report.json"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    sys.exit(run(out))
