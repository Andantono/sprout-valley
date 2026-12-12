"""
Sprout Valley · 程序化音频生成器
================================
使用标准库 `wave` + `math` 合成音乐与音效，不依赖 numpy / 任何音频素材。

产出：
  BGM:
    - spring_day / spring_night
    - summer_day / summer_night
    - autumn_day / autumn_night
    - winter_day / winter_night
    - town_day（集市）
    - mine（矿洞）
    - title（标题）
  SFX:
    - hoe / can / axe / pick / harvest / plant / pickup / coin / error
    - step / open / close / eat / levelup / rain / splash

所有音频以 22050Hz 单声道 16bit PCM 输出，体积小、加载快。
"""

from __future__ import annotations

import math
import os
import struct
import wave
from typing import List, Sequence, Tuple

SR = 22050


# --------------------------------------------------------------------------
# 基础波形工具
# --------------------------------------------------------------------------
def _sine(phase: float) -> float:
    return math.sin(phase * 2 * math.pi)


def _square(phase: float, duty: float = 0.5) -> float:
    return 1.0 if (phase % 1.0) < duty else -1.0


def _tri(phase: float) -> float:
    p = phase % 1.0
    return 4 * abs(p - 0.5) - 1.0


def _saw(phase: float) -> float:
    return 2 * (phase % 1.0) - 1


def _noise(seed: int) -> float:
    """确定性伪随机，用于打击乐与噪声层。"""
    x = (seed * 1103515245 + 12345) & 0x7FFFFFFF
    x ^= (x >> 13)
    x = (x * 1274126177) & 0x7FFFFFFF
    return (x / 0x3FFFFFFF) - 1.0


WAVES = {
    "sine": _sine,
    "square": _square,
    "tri": _tri,
    "saw": _saw,
}


def _adsr(i: int, n: int, a: float = 0.01, d: float = 0.1,
          s: float = 0.7, r: float = 0.2) -> float:
    """归一化包络。"""
    if n <= 0:
        return 0.0
    t = i / n
    if t < a:
        return t / a
    if t < a + d:
        k = (t - a) / max(1e-6, d)
        return 1.0 + (s - 1.0) * k
    if t < 1.0 - r:
        return s
    k = (t - (1.0 - r)) / max(1e-6, r)
    return s * (1.0 - k)


def write_wav(path: str, samples: Sequence[float]) -> None:
    """写 16bit 单声道 WAV，samples 取值 [-1, 1]。"""
    peak = max(1e-6, max(abs(v) for v in samples))
    norm = 0.92 / peak
    frames = bytearray()
    for v in samples:
        x = int(max(-1.0, min(1.0, v * norm)) * 32767)
        frames += struct.pack("<h", x)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(bytes(frames))


def _note_hz(name: str) -> float:
    """'A4' -> 440.0"""
    notes = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6,
             "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
    idx = 0
    while idx < len(name) and name[idx] not in "0123456789":
        idx += 1
    letter = name[:idx]
    octave = int(name[idx:])
    semis = notes.get(letter, 9) + (octave - 4) * 12
    return 440.0 * (2 ** (semis / 12))


# --------------------------------------------------------------------------
# 音阶与和声
# --------------------------------------------------------------------------
SCALES = {
    "major":      [0, 2, 4, 5, 7, 9, 11],
    "minor":      [0, 2, 3, 5, 7, 8, 10],
    "dorian":     [0, 2, 3, 5, 7, 9, 10],
    "lydian":     [0, 2, 4, 6, 7, 9, 11],
    "pentatonic": [0, 2, 4, 7, 9],
    "mixolydian": [0, 2, 4, 5, 7, 9, 10],
}

MAJ = "major"
MIN = "minor"
PENT = "pentatonic"
DOR = "dorian"


def _degree(root_hz: float, scale: str, deg: int) -> float:
    sc = SCALES[scale]
    n = len(sc)
    oct_, idx = divmod(deg, n)
    return root_hz * (2 ** ((sc[idx] + 12 * oct_) / 12))


# --------------------------------------------------------------------------
# 音乐合成
# --------------------------------------------------------------------------
def synth_track(
    bpm: int = 88,
    bars: int = 8,
    scale: str = PENT,
    root: str = "A3",
    wave_name: str = "tri",
    duty: float = 0.5,
    bass_oct: int = -1,
    lead_pattern: Sequence[int] = (0, 2, 4, 2),
    pad: bool = True,
    drums: bool = True,
    swing: float = 0.0,
    seed: int = 7,
) -> List[float]:
    """
    生成一段循环音乐（立体声展开为单声道混合）。
    结构：低音律动 + 琶音铺底 + 主旋律 + 轻打击。
    """
    wave_fn = WAVES.get(wave_name, _tri)
    root_hz = _note_hz(root)
    beat = 60.0 / bpm
    step = beat / 2.0          # 八分音符
    total_steps = bars * 8
    n_total = int(total_steps * step * SR)
    buf = [0.0] * n_total

    def add(start: int, length: int, freq: float, amp: float,
            wfn=wave_fn, env_a=0.01, env_d=0.12, env_s=0.6, env_r=0.25,
            detune: float = 0.0):
        if freq <= 0:
            return
        ln = max(1, length)
        phase = 0.0
        for i in range(ln):
            idx = start + i
            if idx >= n_total:
                break
            f = freq * (2 ** (detune / 1200))
            phase += f / SR
            v = wfn(phase, duty) if wfn is _square else wfn(phase)
            buf[idx] += v * amp * _adsr(i, ln, env_a, env_d, env_s, env_r)

    for s in range(total_steps):
        t = s * step
        # swing：偶数 8 分音符延后
        if swing and s % 2 == 1:
            t += step * swing
        start = int(t * SR)

        # --- 低音 ---
        if s % 4 == 0:
            deg = [0, 0, 3, 4][(s // 4) % 4]
            f = _degree(root_hz * (2 ** bass_oct), scale, deg)
            add(start, int(step * 2.6 * SR), f, 0.30, WAVES["tri"],
                0.005, 0.08, 0.75, 0.35)

        # --- 琶音铺底 ---
        if s % 2 == 0:
            deg = lead_pattern[(s // 2) % len(lead_pattern)]
            f = _degree(root_hz, scale, deg)
            add(start, int(step * 1.7 * SR), f, 0.16, wave_fn,
                0.02, 0.18, 0.4, 0.4, detune=6)

        # --- 主旋律（每小节头两拍） ---
        if s % 8 in (0, 3, 5):
            deg = lead_pattern[(s // 2) % len(lead_pattern)] + (0 if s % 8 == 0 else 2)
            f = _degree(root_hz, scale, deg)
            add(start, int(step * 2.4 * SR), f, 0.22, WAVES["sine"],
                0.02, 0.2, 0.55, 0.4)

        # --- 和声垫 ---
        if pad and s % 8 == 0:
            for d in (0, 2, 4):
                f = _degree(root_hz, scale, d)
                add(start, int(step * 7.2 * SR), f, 0.05, WAVES["sine"],
                    0.4, 0.6, 0.7, 0.5, detune=-7)

        # --- 打击 ---
        if drums:
            if s % 4 == 0:
                # 底鼓
                ln = int(0.09 * SR)
                for i in range(ln):
                    idx = start + i
                    if idx < n_total:
                        k = 1 - i / ln
                        buf[idx] += _noise(seed + s) * 0.22 * k * k
            if s % 4 == 2:
                # 沙锤
                ln = int(0.05 * SR)
                for i in range(ln):
                    idx = start + i
                    if idx < n_total:
                        k = 1 - i / ln
                        buf[idx] += _noise(seed + 100 + s) * 0.07 * k

    return buf


def synth_pad(duration: float, freqs: Sequence[float], amp: float = 0.12,
              seed: int = 3) -> List[float]:
    """长音铺底，用于标题/过场。"""
    n = int(duration * SR)
    buf = [0.0] * n
    for k, f in enumerate(freqs):
        if f <= 0:
            continue
        ph = 0.0
        ph2 = 0.0
        for i in range(n):
            ph += f / SR
            ph2 += f * 1.003 / SR
            env = _adsr(i, n, 0.25, 0.3, 0.75, 0.3)
            buf[i] += (_sine(ph) + _sine(ph2)) * amp * env * 0.5
    return buf


# --------------------------------------------------------------------------
# 音效
# --------------------------------------------------------------------------
def sfx_noise_burst(dur: float, amp: float, lowpass: int = 1,
                    seed: int = 1, decay: float = 4.0) -> List[float]:
    n = int(dur * SR)
    out = []
    prev = 0.0
    for i in range(n):
        v = _noise(seed + i)
        # 一阶低通
        prev = prev + (v - prev) * (0.08 * lowpass)
        k = (1 - i / n) ** decay
        out.append(prev * amp * k)
    return out


def sfx_tone(freq: float, dur: float, amp: float = 0.4,
             wave_name: str = "sine", slide_to: float = 0.0,
             env: str = "fast") -> List[float]:
    wfn = WAVES.get(wave_name, _sine)
    n = int(dur * SR)
    out = []
    ph = 0.0
    for i in range(n):
        t = i / max(1, n)
        f = freq + (slide_to - freq) * t
        ph += f / SR
        if env == "fast":
            e = (1 - t) ** 2.2
        elif env == "soft":
            e = _adsr(i, n, 0.05, 0.15, 0.5, 0.4)
        else:
            e = min(1.0, t * 12) * (1 - t) ** 1.4
        out.append(wfn(ph) * amp * e)
    return out


def sfx_chord(freqs: Sequence[float], dur: float, amp: float = 0.3) -> List[float]:
    n = int(dur * SR)
    out = [0.0] * n
    for f in freqs:
        ph = 0.0
        for i in range(n):
            ph += f / SR
            out[i] += _sine(ph) * amp * _adsr(i, n, 0.02, 0.15, 0.6, 0.4) * 0.4
    return out


# --------------------------------------------------------------------------
# 具体音效定义
# --------------------------------------------------------------------------
def build_sfx() -> dict:
    """返回 {名称: samples}。"""
    s: dict = {}

    s["hoe"] = sfx_noise_burst(0.16, 0.5, lowpass=0.6, seed=11, decay=3.0)
    s["can"] = sfx_noise_burst(0.42, 0.28, lowpass=2.2, seed=23, decay=1.2)
    s["axe"] = sfx_noise_burst(0.22, 0.55, lowpass=0.9, seed=31, decay=2.4)
    s["pick"] = sfx_noise_burst(0.2, 0.55, lowpass=1.4, seed=41, decay=2.8)
    s["step"] = sfx_noise_burst(0.07, 0.16, lowpass=0.7, seed=53, decay=3.5)
    s["open"] = sfx_tone(520, 0.12, 0.22, "tri", 700, "soft")
    s["close"] = sfx_tone(700, 0.12, 0.22, "tri", 480, "soft")
    s["click"] = sfx_tone(880, 0.06, 0.18, "square", 900, "fast")
    s["plant"] = sfx_noise_burst(0.13, 0.3, lowpass=0.8, seed=61, decay=2.6)

    s["harvest"] = sfx_chord([523.25, 659.25, 783.99], 0.3, 0.22)
    s["pickup"] = sfx_tone(700, 0.1, 0.24, "tri", 980, "fast")
    s["coin"] = sfx_tone(1180, 0.1, 0.2, "square", 1560, "fast")
    s["error"] = sfx_tone(180, 0.22, 0.24, "square", 120, "fast")
    s["eat"] = sfx_noise_burst(0.2, 0.3, lowpass=1.2, seed=71, decay=2.0)
    s["splash"] = sfx_noise_burst(0.4, 0.35, lowpass=2.6, seed=83, decay=1.4)
    s["levelup"] = sfx_chord([523.25, 659.25, 783.99, 1046.5], 0.55, 0.2)
    s["rain"] = sfx_noise_burst(1.6, 0.12, lowpass=0.4, seed=97, decay=0.6)
    s["dialog"] = sfx_tone(760, 0.045, 0.12, "square", 820, "fast")

    # 钓竿甩出
    s["cast"] = sfx_tone(300, 0.3, 0.22, "saw", 900, "soft")
    # 战斗命中
    s["hit"] = sfx_noise_burst(0.18, 0.45, lowpass=0.8, seed=113, decay=2.2)

    # --- 战斗专用 ---
    # 敌人蓄力：低沉上行的紧张感
    s["windup"] = sfx_tone(150, 0.42, 0.26, "saw", 340, "soft")
    # 敌人突进：短促的破风声
    s["charge"] = sfx_noise_burst(0.22, 0.4, lowpass=2.2, seed=127, decay=3.4)
    # 史莱姆死亡：下坠的咕噜声
    s["slime_die"] = sfx_tone(420, 0.34, 0.3, "square", 90, "soft")
    # 玩家受击：闷响
    s["hurt"] = sfx_noise_burst(0.26, 0.5, lowpass=0.5, seed=139, decay=2.0)
    # 剑刃挥空
    s["swing"] = sfx_noise_burst(0.12, 0.26, lowpass=2.8, seed=149, decay=4.2)
    # 升级 / 成就完成的提示音（比 levelup 更短促）
    s["chime"] = sfx_chord([659.25, 987.77], 0.36, 0.18)

    # --- 天气 ---
    # 雷声：低频轰鸣 + 缓慢衰减，带一点回响感
    s["thunder"] = sfx_noise_burst(1.5, 0.5, lowpass=0.35, seed=157, decay=1.1)
    # 雨声：持续的低频沙沙
    s["rain_loop"] = sfx_noise_burst(2.4, 0.16, lowpass=0.5, seed=163, decay=0.35)
    # 风声：呼啸的宽带噪声
    s["wind"] = sfx_noise_burst(1.8, 0.2, lowpass=1.6, seed=167, decay=0.5)
    return s


# --------------------------------------------------------------------------
# BGM 曲目表
# --------------------------------------------------------------------------
def build_bgm() -> dict:
    """返回 {名称: samples}。"""
    b: dict = {}

    def add(name: str, **kw):
        b[name] = synth_track(**kw)

    # 春：明亮、跳跃
    add("spring_day", bpm=96, bars=8, scale=PENT, root="C4", wave_name="tri",
        bass_oct=-1, lead_pattern=(0, 2, 4, 2, 5, 4, 2, 0), seed=11)
    add("spring_night", bpm=74, bars=8, scale=MAJ, root="A3", wave_name="sine",
        bass_oct=-1, lead_pattern=(0, 2, 4, 3), drums=False, seed=12)
    # 夏：明亮跳跃
    add("summer_day", bpm=108, bars=8, scale=MAJ, root="F4", wave_name="square",
        duty=0.35, bass_oct=-1, lead_pattern=(0, 4, 2, 4, 5, 4, 2, 4), seed=21)
    add("summer_night", bpm=78, bars=8, scale=DOR, root="D3", wave_name="tri",
        bass_oct=-1, lead_pattern=(0, 2, 4, 2), drums=False, seed=22)
    # 秋：温柔、略带忧郁
    add("autumn_day", bpm=86, bars=8, scale=MIN, root="D4", wave_name="tri",
        bass_oct=-1, lead_pattern=(0, 2, 3, 5, 4, 2, 1, 0), seed=31)
    add("autumn_night", bpm=70, bars=8, scale=MIN, root="A3", wave_name="sine",
        bass_oct=-1, lead_pattern=(0, 1, 3, 2), drums=False, seed=32)
    # 冬：稀疏、留白
    add("winter_day", bpm=76, bars=8, scale=DOR, root="G3", wave_name="sine",
        bass_oct=-1, lead_pattern=(0, 4, 2, 0), pad=True, drums=False, seed=41)
    add("winter_night", bpm=62, bars=8, scale=MIN, root="E3", wave_name="sine",
        bass_oct=-1, lead_pattern=(0, 2, 1, 0), drums=False, seed=42)
    # 集市
    add("town_day", bpm=116, bars=8, scale=MAJ, root="G4", wave_name="square",
        duty=0.3, bass_oct=-1, lead_pattern=(0, 4, 7, 4, 5, 7, 4, 2), seed=51)
    # 矿洞
    add("mine", bpm=92, bars=8, scale=MIN, root="C3", wave_name="saw",
        bass_oct=0, lead_pattern=(0, 0, 3, 2), pad=True, seed=61)
    # 标题
    b["title"] = synth_pad(9.0, [220.0, 277.18, 329.63, 415.30], amp=0.16)
    return b


def generate_all(audio_dir: str, log=print) -> dict:
    """生成全部音频到磁盘，返回 {名称: 文件路径}。"""
    os.makedirs(audio_dir, exist_ok=True)
    out = {}

    log("生成音效 ...")
    for name, samples in build_sfx().items():
        p = os.path.join(audio_dir, f"sfx_{name}.wav")
        write_wav(p, samples)
        out[name] = p

    log("生成背景音乐 ...")
    for name, samples in build_bgm().items():
        p = os.path.join(audio_dir, f"bgm_{name}.wav")
        write_wav(p, samples)
        out[f"bgm_{name}"] = p

    return out


if __name__ == "__main__":
    import sys
    d = sys.argv[1] if len(sys.argv) > 1 else "."
    paths = generate_all(d)
    print(f"完成，共 {len(paths)} 个音频文件 -> {d}")
