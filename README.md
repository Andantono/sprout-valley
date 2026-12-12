# 穗谷镇 · Sprout Valley

> 一个 2.5D 像素风田园沙盒游戏 —— 在山谷里种田、采矿、钓鱼、交朋友。
> A 2.5D pixel-art pastoral sandbox game built entirely with Python.

![License](https://img.shields.io/badge/license-MIT-blue)
![Python](https://img.shields.io/badge/python-3.10%2B-green)
![Deps](https://img.shields.io/badge/dependencies-pygame-orange)

---

## 这是什么 / What is this

一款类星露谷物语的完整经营沙盒游戏，包含：

- **完整游戏链路**：种田 → 收获 → 出货 → 赚钱 → 升级 → 解锁新内容
- **4 大区域**：农场、小镇、荒野、矿洞（含 4 个室内场景）
- **4 季循环**（每季 28 天）× **6 种天气** × **7 个时段**的昼夜光照
- **9 种作物**、**60+ 物品**、**9 种矿物**、**7 种鱼类**
- **4 位村民**：日程移动、对话、好感度、送礼、任务委托
- **6 个任务链** + **7 项成就** + **4 个节日**
- **图鉴系统**：7 大类收集进度，未获得的物品显示为剪影
- **小地图**：右上角实时地图，已探索区域点亮，点击可直接前往
- **战斗系统**：史莱姆三段式 AI（蓄力→突进→硬直），受击闪白、伤害数字、击退
- **季节系统**：四季影响采集物、鱼种、体力恢复，并有每日季节事件
- **钓鱼小游戏**（抛竿 → 咬钩 → 拉锯）
- **矿洞战斗**：史莱姆、掉落、等级成长
- **制作系统**：14 个配方，3 种工位

**所有美术与音乐均由代码程序化生成**，不依赖任何外部素材文件。

---

## 快速开始 / Quick Start

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 运行
python main.py
```

Windows 用户可直接双击 `run_game.bat`。

首次运行会自动生成音频素材（约 10 秒）。

---

## 操作 / Controls

| 按键 | 功能 | Key |
|------|------|-----|
| `W` `A` `S` `D` / 方向键 | 移动 | Move |
| `Ctrl` / `J`（按住） | 使用当前工具 | Use tool |
| `E` | 交互（对话 / 收获 / 采集 / 进入） | Interact |
| `空格` | 钓鱼 / 攻击 / 拉锯 | Fish / Attack |
| `1`–`0` | 切换快捷栏 | Hotbar |
| `I` / `Tab` | 背包 | Inventory |
| `J` | 任务与成就 | Quests |
| `C` | 图鉴 | Codex |
| `M` | 小地图开关 | Minimap |
| `K` | 制作 | Crafting |
| `Esc` | 暂停 | Pause |

---

## 玩法循环 / Core Loop

```
        ┌──────────────────────────────────────┐
        │                                      │
    翻地(锄头) → 播种 → 浇水 → [过夜] → 成长 → 收获
        │                                      │
        │         体力/等级/金币                │
        ↓                                      ↓
    采矿 / 砍树 / 采集  ←── 制作 ──→  商店交易 / 出货箱
        │                                      │
        └──────────→  金币 → 升级 → 新内容 ────┘
```

### 一天的开始

1. 用 **锄头**（`Ctrl` + 面向土地）翻地
2. 手里切换成 **种子**（背包里点击装备），按 `Ctrl` 播种
3. 用 **洒水壶** 浇水
4. 22:00 后回到农舍睡觉，或等到次日结算
5. 出货箱里的物品在次日自动结算为金币

---

## 项目结构 / Project Structure

```
sprout-valley/
├── main.py                  # 启动入口
├── run_game.bat             # Windows 一键启动
├── sync.bat                 # 同步到 GitHub（本地改 → 云端跟着改）
├── requirements.txt
├── sprout/
│   ├── config.py            # 全局配置：调色板、物品表、作物表、NPC 定义
│   ├── art.py               # 程序化像素美术：所有精灵由代码绘制
│   ├── audio_gen.py         # 程序化音频：标准库 wave 合成 BGM 与音效
│   ├── world.py             # 地图生成（农场/小镇/荒野/矿洞/室内）
│   ├── entities.py          # 玩家、NPC、史莱姆、碰撞与动画
│   ├── systems.py           # 时间天气、耕作、钓鱼、商店、对话、存档
│   ├── quests.py            # 任务链、成就、节日
│   ├── codex.py             # 图鉴：7 大类收集进度
│   ├── schedule.py          # NPC 日程、制作系统
│   ├── ui.py                # 中英混排衬线体 UI 框架
│   └── game.py              # 主循环与状态机
├── tools/
│   ├── selftest.py          # 68 项单元自检
│   ├── integration_test.py  # 35 项端到端集成测试
│   ├── ui_regression_test.py # 28 项 UI 与存档回归测试
│   └── screenshot.py        # 批量生成截图
└── sprout/assets/audio/     # 生成的 BGM 与音效（31 个 WAV）
```

---

## 设计与实现 / Design Notes

### 2.5D 渲染

地面是 16×16 正交瓦片，物件（树、建筑、角色）是立柱精灵。
每一帧把所有可见实体按 **Y 轴深度排序**后绘制，从而获得正确的遮挡关系：

```python
drawables.sort(key=lambda t: t[0])   # depth = y + 0.5
```

### 程序化美术

每个精灵都由像素级绘制函数生成，统一带 1px 墨线描边：

- 有限色板 + 大色块 + 两档明暗 —— 极简高级感的来源
- 季节色罩叠加在草地上，实现四季同图
- 角色为参数化的"纸娃娃"渲染，一套代码生成全部村民

### 程序化音乐

用标准库 `wave` + 数学函数合成，不依赖 numpy：

- 低音律动 + 琶音铺底 + 主旋律 + 轻打击的四层结构
- 每首曲子有独立的调式、速度与和声进行
- 12 首 BGM + 19 个音效，共 31 个 WAV（约 11 MB）

### 中英混排衬线体

UI 逐字符判断是否 CJK，分别用中文字体（Noto Serif SC / 宋体）
与拉丁衬线字体（Georgia / Times）渲染，并按 ascender 对齐基线：

```python
base = h_cn if kind == "cn" else h_en
dest.blit(surf, (x, y + (h_cn - base)))
```

字体自动探测，Windows / macOS / Linux 均可运行。

---

## 自检 / Testing

```bash
python -m tools.selftest             # 68 项单元自检
python -m tools.integration_test     # 35 项端到端集成测试
python -m tools.ui_regression_test   # 28 项 UI 与存档回归测试
python -m tools.screenshot           # 生成 13 张游戏截图
```

**单元自检**覆盖：世界生成、碰撞、耕作、生长、收获、采矿、砍树、体力、
出货经济、商店交易、钓鱼、对话好感、昼夜季节、天气、升级、存读档、
渲染管线、地图切换、字体渲染。

**集成测试**覆盖：完整游戏进程（播种→收获→出货→升级→对话送礼→制作→
钓鱼→采矿→连续跨天→存读档往返→全场景渲染→性能基准）。

**UI 回归**覆盖：HUD 元素不重叠、标题布局间距、菜单动画状态、
面板打开动画、商店滚动、存档元组键、跨地图存档、极端状态渲染。

### 性能与清晰度

内部画布与窗口 **1:1 像素对应**，不做任何缩放 —— 所有文字与像素都是
原生的、锐利的（此前用 smoothscale 放大整屏，双线性插值把文字全糊了）。

渲染优化：

| 优化项 | 手法 | 效果 |
|---|---|---|
| 地面 | 整张地图合成一张大图 | 每帧 1 次 blit（原 2040 次） |
| 小地图 | 地形预渲染缓存 | 每帧 1 次 blit（原 2700 次 draw.rect） |
| 雨 | 无缝滚动雨幕纹理 | 每帧 2 次 blit（原 280 次 draw.line） |
| 夜晚光照 | 暗角与光晕预渲染成贴图 | 不再每帧新建全屏 surface |
| 弹窗 | 动画结束后缓存画面 | 交互时才重绘 |

实测帧率（1280x720）：

| 场景 | 优化前 | 优化后 |
|---|---|---|
| 农场白天 | 58 fps | **110 fps** |
| 农场暴雨夜 | 54 fps | **103 fps** |
| 矿洞（12 史莱姆 + 50 粒子） | 72 fps | **102 fps** |
| 各类弹窗 | 63 fps | **95–99 fps** |

**最差情况 94.8 fps，全部场景稳定高于 60 fps。**

---

## 许可 / License

MIT License —— 见 [LICENSE](LICENSE)。

所有美术与音频由本项目代码程序化生成，不包含任何第三方素材。

---

## 致谢 / Credits

灵感来自 ConcernedApe 的《星露谷物语》(Stardew Valley) 的玩法结构，
但全部代码、美术与音频均为本项目独立实现。
