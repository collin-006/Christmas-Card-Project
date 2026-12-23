# 开场仪式（雪夜来信 → 贺卡 → 水晶球 → 粒子圣诞树）设计文档

- 日期：2026-12-16
- 状态：已实现（v1.0.0）
- 范围：开场仪式 + 绿树暖黄主题；照片回忆挂饰留待后续版本

## 1. 目标

把一张可送给朋友的互动圣诞贺卡做成一个会动的故事：打开页面先是一幅雪夜村庄，有人寄来一张贺卡；点按钮，一封印着红火漆的信封飘到面前；拆开后是铅笔手写在纸上的祝福；贺卡右下角的水晶球里藏着一棵圣诞树，轻触后镜头推进水晶球，无缝进入 3D 粒子圣诞树界面（绿色树体 + 暖黄灯珠）。

非目标：

- 不引入构建框架、不新增运行时依赖以外的前端工程化工具；保持单文件 `index.html`。
- 不做多页祝福 / 编辑面板 / 导出。
- 不修改 Three.js 与 MediaPipe 的既有能力（手势、四形态、`?seed=`、鼠标漫游保持原样）。

## 2. 设计决策

| 编号 | 结论 |
|---|---|
| A1 | 本期范围 = 开场链路 + 绿树暖黄主题 + 树界面可运行 |
| A2 | 每次刷新都从雪夜首页开始 |
| B1 | 内联 SVG 分层矢量场景 + Canvas 雪粒 + SVG 圣诞老人雪橇 |
| B2 | 主标题「有人在这个雪夜，为你寄来了一张贺卡」+ 小字 `DEAR YOU · A LETTER FOR CHRISTMAS` |
| B3 | 衬线宋体 + 暖金渐变 + 柔光 + 流光扫过 |
| B4 | 按钮「收下这封贺卡」：暖金描边玻璃胶囊 + 呼吸光 |
| B5 | 弯月 + 星点闪烁（含淡银河） |
| B6 | 圣诞老人每约 14 秒自右向左飞过（约 9 秒），首趟约 2.2 秒后出现，循环带星尘拖尾 |
| B7 | 6 栋雪顶小屋（暖黄窗闪烁 + 炊烟）、松树、路灯、覆雪石桥、雪山、湖面倒影与冰纹、双层飘雪 |
| B8 | 仅点击 / 拆火漆 / 进水晶球 / 换纸色时响一声合成风铃（Web Audio），右上角可静音，无 BGM |
| C1 | 象牙白信封 + 烫金细边 + 红色火漆（雪花压纹） |
| C2 | 从下方旋转飘入停中央轻浮动，火漆呼吸发光 +「轻触火漆拆开」，点击翻开 |
| C3 | 火漆压纹为雪花 |
| D1 | 对开双页立体贺卡（左页插画 + To，右页祝福 + 落款） |
| D2 | 左页金线雪夜小屋 |
| D3 | 温柔走心文案，支持 `?to=名字&from=署名` 替换 |
| D4 | 逐行淡入（每行手写铅笔字依次显现） |
| E1 | 水晶球位于打开后的贺卡右下角，略压出卡片边缘 |
| E2 | 透明玻璃球 + 黄铜底座，球内迷你绿色圣诞树 + 飘雪 + 暖光星点 |
| E3 | 文案显示完后水晶球呼吸发光 +「轻触水晶球」，点击触发放大 |
| E4 | 推镜穿越：球从右下放大到全屏 → 球内树放大 → 暖金微闪 → 无缝进入 3D 粒子树 |
| E5 | 转场约 2.5 秒 |
| E6 | 树界面底部加「重看贺卡」按钮，回到已打开的贺卡 |
| F1 | 树体绿色系渐变 + 暖黄灯珠 / 暖金光带 |
| F2 | 树界面原有标题、手势提示、按钮保留，只换配色；底部新增「重看贺卡」 |
| G | 单文件；树场景在贺卡阶段后台预热；手机端卡片上下堆叠、水晶球缩小仍居右下；`prefers-reduced-motion` 跳过推镜；每阶段日志 + 提交 |

## 3. 铅笔手写贺卡文字

### 3.1 观感规格

手写体、铅笔在纸上写字：浅石墨灰、轻压、笔迹淡且半透明；有石墨颗粒感；纸纤维纹理透出、笔画不完全覆盖；笔画内部有细丝状留白、断续跳白、飞白；纸面压痕凹槽处露白、凹槽两侧有极淡阴影；低对比、低饱和；干涩铅笔质感；自然手写、不均匀、局部断续；柔和漫反射；真实纸张微距细节。

### 3.2 实现方式

- **字体**：Long Cang（龙藏体，SIL OFL 1.1）。用 `pyftsubset` 子集化成 woff2（约 35KB）后 base64 内嵌到 `index.html` 的 `@font-face`（family 名 `Christmas Pencil`），离线可用；子集含默认文案、标点、ASCII 和少量常用字，`?to=` / `?from=` 出现缺字时回退 `"Kaiti SC","STKaiti","KaiTi","Songti SC",serif`。许可文件 `assets/fonts/OFL.txt` 入库；完整 TTF 不进 Git，由 `scripts/embed_pencil_font.py` 下载 / 缓存。
- **渲染**：每行祝福渲染为一个 `<canvas class="pencil-line">`（DPR 适配，保留隐藏的纯文本供读屏与复制），管线：
  1. 逐字绘制：基线漂移 ±1.2px、字距抖动、单字旋转 ±1.6°，由固定种子驱动，重绘结果一致。
  2. 压感场：低频值噪声把不透明度压到 0.42–0.9，整体 `pencilAlpha` 默认约 0.7 → 轻压、淡、半透明。
  3. 石墨颗粒：逐像素哈希在笔画内蚀出约 25% 的微孔（部分只是变淡而非全空），柔化边缘，避免实心黑块。
  4. 飞白 / 细丝留白：在字形内用 `destination-out` 划 8–16 条沿书写方向（±6°）的细丝（长 12–90px、宽 0.5–1.1px），局部断续跳白。
  5. 压痕凹槽：用蚀刻后的字形生成两张着色副本——阴影层（纸色压暗约 10%，偏移 +1.1/+1.4px，α≈0.3）与高光层（纸色提亮约 5%，偏移 −0.9/−1.2px，α≈0.55）——先画高光、再画阴影、最后 `multiply` 叠石墨层。凹槽处因主笔画蚀空露出纸色，两侧保留极淡明暗 → 压痕露白。
  6. 纸张：页面底色为纸色 + 内阴影（书脊）+ SVG `feTurbulence` 纸纤维 / 颗粒叠加层 + 轻微横向纤维纹；石墨层 `mix-blend-mode: multiply` 使纸纹透出。
- **铅笔色跟随贺卡**：`CardLib.deriveTheme(paperHex)` 把纸色转 HSL，铅笔色 = 纸色色相（跟随）、饱和度 `min(paperS×0.35, 0.12)`（低饱和）、亮度 `clamp(paperL×0.46, 0.36, 0.56)`（浅石墨灰、低对比）。派生出 `pencil`、`pencilAlpha`、`grooveShadow`、`grooveHighlight`。所有铅笔画布与 CSS 变量（`--paper/--pencil/--groove-shadow/--groove-highlight`）由它驱动，换纸色时重绘。

### 3.3 卡纸颜色（可更改）

- 预设 5 色（卡面底部圆点色卡，带 `aria-pressed`）：
  - `ivory` 象牙米白 `#F4ECDD`（默认）
  - `cream` 暖杏奶油 `#F6E4C4`
  - `sage` 雾松绿 `#E2EADF`
  - `blush` 藕粉 `#F1DFDC`
  - `mist` 月白蓝 `#DCE7EE`
- 另有「自选」色点，唤起原生 `<input type="color">`，可选任意纸色；`?paper=#RRGGBB` 或预设名可指定初始纸色，非法值回退 `ivory`。
- 纸色变化时背景、书脊阴影、铅笔字、水晶球底座高光同步（0.4s 过渡）。

### 3.4 默认文案

```
亲爱的{to}：
愿这个冬天，
有人为你挡风，有灯为你留门；
愿你惦记的人都平安，
等你回家的灯都亮着。
圣诞快乐。
—— {from}
```

默认 `to=你`，`from=一位惦记你的人`；左页落 `To {to}` 与金线小屋插画。参数最长 24 字，全部用 `textContent` / canvas 绘制，禁止拼 HTML。

## 4. 流程与状态机

```
landing ──(点「收下这封贺卡」)──▶ envelope ──(点火漆)──▶ card ──(点水晶球)──▶ zoom ──▶ tree
                                                                              ▲         │
                                                                              └─(重看贺卡)┘
```

- 「重看贺卡」回到已打开的 `card`（水晶球可再次点击进入）。
- 调试 / 验收参数：`?stage=landing|envelope|card|tree`（`zoom` 为过渡态不可直达，传 `zoom` 视作 `card`）、`?to=`、`?from=`、`?paper=`、`?mute=1`、`?test=1`。
- `prefers-reduced-motion: reduce`：跳过信封飞行、翻页、推镜（改为 0.3s 淡入淡出）；圣诞老人静态停放、雪只画静态帧。

### 4.1 页面分层（都在 `index.html`）

1. 粒子树场景模块（Three.js）——`body.mode-opening` 时隐藏 `#app/.ui/#textLayer`，但继续初始化与渲染以预热。
2. `#opening`（覆盖全屏，`z-index` 高于树）：`#scene`（SVG 雪夜村庄）+ `#snowCanvas` + `#landingCopy`（艺术字 + `#btnOpen`）+ `#envelopeStage` + `#cardStage` + `#zoomPortal` + `#muteBtn`。
3. 共享纯逻辑 `<script id="card-lib">`：`window.CardLib`（色板、换色推导、参数清洗、默认文案、固定种子 PRNG）。
4. 开场脚本 `<script id="opening-lib">`：`window.__opening`（状态机、`go/next/zoom/replayCard/debug`），雪场、圣诞老人、风铃、信封 / 贺卡 / 水晶球转场、铅笔渲染器。
5. 树模块末尾桥接：监听 `xm:enter-tree`（重播点亮）、`#btnReplayCard` 点击派发 `xm:replay-card`；`#btnReplayCard` 加入底部 `.panel`。
6. `?test=1` 时末尾 `<script id="test-probe">` 把 `window.__opening.debug()` 与 `window.__treeDebug.themeStats()` 写入 `<pre id="test-result">` 供无头 Chrome 读取。

### 4.2 关键元素 ID（测试与脚本共用）

`#opening`、`#scene`、`#snowCanvas`、`#landingCopy`、`#btnOpen`、`#muteBtn`、`#envelopeStage`、`#waxSeal`（信封火漆按钮）、`#cardStage`、`#cardBook`、`.pencil-line`、`.swatch[data-paper]`、`#paperCustom`、`#crystalBall`、`#ballHint`、`#zoomPortal`、`#btnReplayCard`、`#test-result`。
自定义事件：`xm:enter-tree`、`xm:replay-card`。body 类：`mode-opening`（默认）/ `mode-tree`。

## 5. 绿树暖黄主题

| 项 | 值 |
|---|---|
| 背景 / 雾 | `#050B14` |
| 树体渐变 | `#0B3D2E → #1E7A46 → #37B36B → #5FD98A`（枝根压暗、枝梢微亮） |
| 暖黄灯珠 | `#FFD27A` / `#FFC857` / `#FFE8A3`，占非文字树体粒子 20%–30%（目标 25%，由 `themeStats` 实测断言） |
| 光带 / 彩球 / 地面光圈 | 暖金 `#FFD98A → #FFB84D`，彩球金 / 绿两色，地面暖白光点 |
| 树顶 | 暖金 `#FFD86B` 系 |
| 星星 / 烟花 | 星星暖白；烟花盘去掉蓝紫，改金 / 红 / 绿 / 暖白 |
| CSS 变量 / 文案 | `--gold:#ffd27a`、`--ice→#bfe9cf`、`--pink→#ffe0b0`，提示文案由冷蓝改暖白 |
| 保留 | 比心手势粉色爱心、苹果红、OK 祝福等形态色属于手势结果，不属主题色，保留 |

配置集中在 `index.html` 的 `THEME` 常量（`bg/tree/beads/ribbon/top/BEAD_SHARE`）。

## 6. 音频与降级

- 风铃：`AudioContext` 合成（2–3 个正弦分音 + 指数衰减 0.5–0.7s），只在用户手势后创建 / 恢复；静音状态在 `#muteBtn` 切换（`aria-pressed` + 文案「声音：开/关」），`?mute=1` 初始静音。
- 无 Web Audio / 自动播放受限：静默失败，不抛错。
- 手机端（`max-width:700px`）：书页上下堆叠为单列、水晶球 92px 仍在右下；镜头 SVG 以 `preserveAspectRatio="xMidYMid slice"` 铺满；标题字号用 `clamp`。
- 长文案 / 非法参数：`to/from` 截断 24 字；非法 `paper`/`stage` 回退默认；`?to=<img ...>` 必须原样显示为文本、不执行。

## 7. 验证方案

- **Node 单测** `tests/test_card_lib.mjs`（`node --test`）：从 `index.html` 抽取 `<script id="card-lib">` 在 `vm` 中执行，断言色板数量、`deriveTheme` 的铅笔色相跟随、低饱和、亮度范围、非法色回退、参数清洗。
- **无头 Chrome 端到端** `tests/verify_opening.py`（`unittest` + 本地 `http.server` + Chrome `--headless=new --dump-dom/--screenshot`）：读取 `#test-result` JSON，覆盖各 stage、主题占比、字体加载、铅笔像素（alpha 方差 / 空洞占比 > 阈值）、换色后铅笔色变化、水晶球转场、重看贺卡、手机视口无横向滚动、XSS 不执行、reduced-motion 等；关键截图存 `tests/out/` 后核对。
- 测试命令：`node --test tests/test_card_lib.mjs`、`python3 tests/verify_opening.py`、`python3 scripts/embed_pencil_font.py --check`。

## 8. 文件清单

- 改：`index.html`、`README.md`、`docs/CHANGELOG.md`、`.gitignore`
- 新增：`scripts/embed_pencil_font.py`、`assets/fonts/OFL.txt`、`assets/fonts/subset-chars.txt`、`tests/test_card_lib.mjs`、`tests/verify_opening.py`、本设计文档
