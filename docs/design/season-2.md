# 第二季大改版设计文档（v2.0）

- 日期：2026-12-17
- 状态：已确认（全部按默认）
- 范围：施工提示词 v2 的 Phase 1–6：首页、信封与拆信、主题系统与墨迹、水晶球与转场、照片与回忆幻灯片、制作台与只读分享
- 关联文档：[开场仪式设计](opening-ceremony.md)、[更新日志](../CHANGELOG.md)

## 1. 目标与非目标

把六个模块从「能看」升级到「惊艳」，同时保持单文件交付与全部旧能力：

1. **首页**：Zhi Mang Xing 艺术字标题（字形内逐字流光）+ 7 层华彩雪夜背景 + 微缩景致下移 + 湖面镜像倒影系统 + 圣诞老人多关节步态动画。
2. **信封与拆信**：纸纤维压纹信封、红金内衬、不规则火漆（蜡泪 + 裂纹蜡屑）、2.8s 连续拆信时间线（封盖翻开 → 抽卡 → 翻封面 → 内页 ready）。
3. **主题系统**：6 套 ThemePack（`pine / santa / sakura / lavender / frost / noel`），封面 + 内页同主题，墨迹对比度 ≥ 7:1。
4. **水晶球**：球内 7,500 粒微缩粒子树 + 220 粒球内雪；四幕圆形遮罩「走进球里」转场（3.3s）。
5. **照片与回忆**：≤6 张照片本地压缩 + IndexedDB 持久化；14,000 粒子 ⇄ 照片的回忆幻灯片；语录换 ZCOOL KuaiLe 艺术字。
6. **制作台与只读分享**：右侧 5 Tab 抽屉（内容 / 主题 / 照片 / 语录 / 分享）；`#gift=` 只读链接 + 导出含照片的赠送版 HTML。

非目标：后端、账号、上传；加密或混淆只读配置；构建器 / 打包工具；外链图片或 emoji 插画。

## 2. 硬约束（H1–H14 摘要）

- **H1 单文件**：运行时仍为根目录单个 `index.html`，页面运行不依赖构建；允许 `scripts/` 与 `assets/fonts/` 辅助文件。
- **H2 资源自包含**：插画 / 纹理 / 母题 / 纸纹 / 火漆 / 雪花 / 背景全部内联 SVG / Canvas / CSS / 着色器程序化生成；字体 woff2 子集 base64 内嵌。
- **H3 字体许可**：只用 OFL 字体；每款放 `assets/fonts/OFL-*.txt`；TTF 缓存 gitignore。
- **H4 隐私**：照片只在内存 + IndexedDB（`xmas-memories` / `photos`），不上传、不写 localStorage base64、不进 Git。
- **H5 旧参数兼容**：`stage / to / from / paper / mute / test / auto / seed` 全部继续有效；`paper` 旧值映射到新主题。
- **H6 输入安全**：所有用户文本纯文本渲染，禁止 `innerHTML` 拼接。
- **H7 降级**：`prefers-reduced-motion` 降级为淡入淡出 / 静态；无 WebGL 时水晶球用 Canvas2D 粒子投影；Three.js 离线显示 `#treeFallback`；无摄像头可按钮 / 空格操作。
- **H8 性能**：DPR ≤ 2；不每帧分配对象；首页雪 Canvas 每帧 ≤ 2.5ms、球内 ≤ 1.5ms；不可见时暂停 RAF。
- **H9 体积**：`index.html` ≤ 700KB；新字体子集 ≤ 80KB（标题 ≤ 20KB）；导出 HTML ≤ 8MB。
- **H10 不改坏**：握拳 / 张手 / OK / 比心 / 四形态 / `?seed=` / 鼠标漫游 / 风铃 / 静音 / 重看贺卡。
- **H11 确定性**：新增随机全部走 `mulberry32(seed)`。
- **H12 可调试**：`?debug=1`；`__opening.debug()` 只增字段不删旧字段；`?test=1` 快照扩展。
- **H13 动画驱动**：WAAPI 或统一 RAF 时间轴，保留虚拟时间下可读终态的 `setTimeout` 兜底。
- **H14 交付**：每 Phase 更新日志（`docs/CHANGELOG.md` + `.workbuddy/memory/`）、commit、push、同步文档；无 TODO / 占位图 / `alert()` / `console.log`。

## 3. 架构与模块边界

全部代码仍在 `index.html` 内，按职责分块（新增块用注释分隔与 id 标记）：

| 块 | 职责 | 全局钩子 |
|---|---|---|
| 全局 CSS | 标题 / 首页 / 信封 / 贺卡 / 水晶球 / 转场 / 树界面 / 制作台 / 回忆 | — |
| 树 Three.js 模块 | `THEME`、粒子生成、着色器、手势、`xm:enter-tree` 桥接、抵达对齐（`uArrive`） | `window.__treeDebug`、`window.__treeReady`、`window.__treeBridge` |
| `<script id="card-lib">` | `CardLib`（预设、参数清洗、PRNG、对比度、主题解析、gift 编解码、`GLOBE / globeThemeConfig / globeTreeData`）+ `ThemePack`（6 套主题单一事实来源） | `window.CardLib`、`window.ThemePack` |
| `<script id="opening-lib">` | 状态机、`Globe` 球内微缩粒子树与推镜复制渲染器、`zoom()` 四幕转场、湖面倒影、圣诞老人关节、雪场 / 浮尘、风铃、铅笔渲染器、信封信纸时间线、主题渲染 | `window.__opening` |
| `<script id="memory-lib">` | 照片导入压缩、IndexedDB、粒子 ⇄ 照片幻灯片 | `window.__memory` |
| `<script id="console-lib">` | 制作台抽屉、草稿持久化、只读分享（链接 / 导出 HTML）、只读模式判定 | `window.__console`、`window.__XMAS_GIFT__`、`window.__XMAS_READONLY__` |
| `<script id="test-probe">` | `?test=1` 聚合状态写入 `<pre id="test-result">` | — |

### 3.1 状态机

```
landing ──btnOpen──▶ envelope ──openWax(2.8s 单时间线)──▶ card ──zoom(3.3s, Act1..4)──▶ tree
                                                           ▲                              │
                                                           └────── btnReplayCard ─────────┘
```

- `envelopeBusy` 在拆信时间线期间锁住重复点击；`replaying` 清理全部临时类 / 定时器 / portal。
- 回忆幻灯片状态机（Phase 5 落地）：`IDLE → RELEASING(1.1s 聚合) → EXHIBIT(每张 dwell = seconds×1000，默认 5s) → RETURNING(非末张 0.5s 散开 → 下一张 RELEASING；末张 1.5s 飞回圣诞树 → IDLE)`；冷却 2.6s（`MEMORY_LIMITS.cooldownMs`，冷却内重入被拒并记录 `lastReject:'cooldown'`）；握拳 / Esc / `#memBack` / `xm:replay-card` 随时中止回 `IDLE`。**设计稿中的 `PINNED` 阶段未实现**：末张散开后粒子直接回树并回 `IDLE`，不单独定格停留。
- 只读模式：`window.__XMAS_READONLY__ = true`，`EDITABLE = false`，不渲染制作台入口与抽屉。

### 3.2 ThemePack

字段：`key, name, en, paper, paperEdge, paperDeep, ink, inkSoft, accent, accent2, gold, highlight, motif, pattern, border, giftPalette, globe{skyTop,skyBottom,glow,baseA,baseB,wrap}, sealImprint`。

六套主题：

| key | 名称 | paper | ink | 母题 | 火漆压纹 |
|---|---|---|---|---|---|
| `pine`（默认） | 松绿·圣诞花环 | `#E3EFE4` | `#163A26` | 圣诞花环（可切麋鹿） | 雪花 |
| `santa` | 绯红·圣诞老人 | `#F7E6DD` | `#521A15` | 圣诞老人 | 星星 |
| `sakura` | 樱粉·樱花树 | `#FBE7EC` | `#5A2338` | 樱花树 | 樱花 |
| `lavender` | 薰紫·薰衣草 | `#EEE7F8` | `#33215A` | 薰衣草花束 | 薰衣草穗 |
| `frost` | 霜蓝·雪夜麋鹿 | `#E2ECF5` | `#17324D` | 回首麋鹿 | 麋鹿头 |
| `noel` | 暖金·烛光铃铛 | `#FBF0D8` | `#46310F` | 金色铃铛 + 烛台 | 铃铛 |

- `CardLib.deriveInk(theme)` 校验 `contrastRatio(ink, paper) >= 7`、`inkSoft >= 4.5`，不达标按 5% 步长修正；`contrastRatio` 暴露给单测。`deriveInk` 未收到 ink 时按纸色色相推导（如自定义 `#E7D9F2` → ink `#573671`，7.19 / 4.99）。
- `applyTheme(input, opts)` 解析主题（`input = {theme, paper, motif}` 或字符串 key）并经 `applyThemeVars` 写 CSS 变量、切 `data-theme`；封面 / 内页 / 信封内衬 / 火漆 / 水晶球 / 主题芯片 / 分享配置全部取自 ThemePack，不允许各模块自写 hex。`window.__opening.theme = {keys, list, current, set, setPineMotif, setPaper}` 供控制台与后续 Phase 4–6 使用。
- 旧参数映射：`paper=ivory→pine, cream→noel, sage→pine, blush→sakura, mist→frost`；`?theme=` 优先于 `?paper=`；自定义 `#RRGGBB` 作为纸色覆盖并自动计算 ≥ 7:1 的 ink（`resolveTheme` 以 pine 为基底派生 `paperEdge = paper×.91`、`paperDeep ≈ paper×.95` 与 `swatch:'custom'`）。
- 主题资产实现（Phase 3 落地细节）：`<svg id="themeDefs">` 内 7 个 `<symbol viewBox="0 0 200 200">` 母题（`motif-wreath / motif-pine-reindeer / motif-santa / motif-sakura / motif-lavender / motif-frost / motif-noel`）与 6 个 `<pattern>` 底纹（`pat-holly-dots / pat-snow-star / pat-sakura-paper / pat-lavender-sprig / pat-frost-crystal / pat-noel-stars`，透明度 .10–.16），在初始化时由 `buildThemeDefs()` 一次生成；每次 `applyThemeArt` 重建 `#coverArt`、`#coverBorder`（彩带 + 角花 + 礼盒）、`#pageSeal`、`#pageCornersLeft/Right`、`#coverPattern` 与 `.page-pattern` 的 `<rect fill>`、`#ballTrim`。封面核心母题以 `<use x="-16" y="-16" width="232" height="232">` 放大 1.16×（约占封面高 46%–52%），中心 x≈32.8%、y≈49%。
- 联动派生：信封内衬 `linerPaletteOf(t)` 取 `accent2`（相对亮度 > .30 时改用 `accent`，如 frost 取 `#2C5C8A`）→ 三停靠点 `[×.96, ×.86, ×.76]`、金纹 `t.gold`、暗金描边 `darkenHex(gold, .36)`；水晶球写 `#ballHalo`（`globe.glow`）、`#ballSky`（`[lighten(skyTop,.16), skyTop, skyBottom]`）、`#ballBase`（`[baseA, mix, baseB]`）与 `#ballTrim[data-wrap]`（`globe.wrap` 对应的内联 SVG 缠饰）。
- 清晰墨迹参数：`ink = ThemePack.ink`、alpha 1.0；逻辑字号旧值 +8%（`to` ×1.12、称呼行 / 首行 ×1.10），行高 `clamp(21px, 1.6vw, 23px)` / `line-height:1.78`；逐字漂移 ±0.8px、旋转 ±1.2°、粗细 0.85–1.15，基础笔画 `clamp(fontPx×0.115, 2.4, 3.0)`（称呼 / 落款 / 首行 ×1.1）；噪声 ≤12%、飞白 6 条 α .14–.28；落款右对齐并取 `inkSoft`；逐行 160ms 显现（末行后 240ms 出提示，0.55s 淡入上移 4px）。`PencilRenderer.stats()` 新增 `avgAlpha`。
- 封面翻页几何：`.card-cover` 整卡宽绕左书脊 `rotateY 0 → -168°`，`tlCoverFlip` 在 54%→100% 同步把封面 `opacity → 0`（`.cover-open` 终态 `rotateY(-168deg); opacity:0; visibility:hidden`），避免翻到背面后整卡伸出视口左侧；`?stage=card` 与重看贺卡直接带 `.cover-open`。

### 3.2.1 水晶球微缩粒子树与四幕转场（Phase 4 落地细节）

- 数据：`CardLib.GLOBE` 常量 + `CardLib.globeThemeConfig(key)`（ThemePack 的 `globe{skyTop, skyBottom, glow, baseA, baseB, wrap}` + 主题粒子：pine 雪、santa 余烬 10、sakura 花瓣 55 = 25%、lavender 萤火 12、frost 冷蓝雪、noel 余烬 14）+ `CardLib.globeTreeData({count, starCount, seed})`（独立 `mulberry32`，输出 `positions / colors / sizes / phases / kinds` + 树顶五角星 260 粒 + `meta{warm, green, warmRatio, greenRatio}`）。
- 共享配方（评审 I3）：主树与球内共用 `CardLib.treeRecipe(env)`（`card-lib` 内的 `makeTreeRecipe({R, rand, palette, mini})`，导出 `treeRecipe / TREE_RECIPE_PALETTE`）——形状（9 层枝盘、挂饰 44、光带、顶梢束、树干、地面雪环、五角星顶点 `starVerts(r1,r2)` / `starContains`）与颜色（线性工作空间三色组 `treeColor(t,u)`、`toSRGB`，复刻 three r160 的 sRGB→linear 与 `getHSL / setHSL / offsetHSL`）只有这一份实现：树模块 `buildTreeParticles / buildTopStar` 调 `TREE_RECIPE.*`（配色只传 THEME 色相，缺省几何常量由 `Object.assign({}, TREE_RECIPE_PALETTE, e.palette)` 合并），`globeTreeData` 调 `makeTreeRecipe({R, rand, mini:true})`。球内只通过 `mini:true` 做三处微缩：树干 `r ≥ 0.24` 且颜色 ×0.58、顶梢束 `r = 0.10 + coneRadius(t)·(0.10+0.52u)`、枝盘 `RR = max(0.42, coneRadius(t0))`（消除轴心竖直亮柱）。主树输出与基准不变（4600 题字 + 31000 树体、`themeStats` `beadCount 7822 / greenCount 19653`）。
- DOM / CSS：`#crystalBall` 按钮 148×163（`right:-18px; bottom:-30px`），移动端 102×112（`right:-10px; bottom:-20px`，落在 96–108 规格内）；球体可见直径 = 按钮宽 × 0.74 ≈ 109.6px（移动端 ≈75.5px），球心 (50%, 48%)。内部：`.ball-halo`（canvas 之下，径向 `--globe-glow`，opacity .30）→ `.ball-shadow` / `.ball-reflection`（接触阴影与底部暖光反射）→ `.ball-pulse`（`left:9%; top:10.8%; width:82%` 贴合球体）→ `.globe-stage`（`left:13%; top:10%; width:74%; aspect-ratio:1/1; border-radius:50%; overflow:hidden`）内 `<canvas id="globeCanvas" width="148" height="148">` → `.ball-svg`（`#ballSky` 占位底、`#ballGlass` 高光弧 / 亮边 / `.ball-hl`、`#ballBase` 底座与 `#ballTrim`）。旧 `.ball-tree`（三层三角树）与静态 `.ball-snow` 已删除。热区（评审 I4）：`.ball{pointer-events:none}` 仅作外框，`.ball .globe-stage{pointer-events:auto;cursor:pointer}` 接管点击与 hover，命中区裁到球体圆形本身（直径 74% 按钮宽）；键盘焦点 / Enter 不变。避让：`@media (min-width:861px) and (max-width:960px), (min-width:861px) and (max-height:623px){ .card-actions{margin-right:100px;padding-right:12px} }` 把主题条右缘收到球体左侧（900 宽由重叠 10.7px 修到 `vis 700 ≤ sphereLeft 721.1`），其它视口沿用既有规则。
- 渲染：WebGL 1 点精灵 3 次 draw call（夜空贴图 quad → 静态树 7,500 + 星 260 + 3 辉光 → 动态雪 220 + 大虚化雪 10 + 主题粒子），顶点着色器统一做自转（`0.6 + 0.36·t`）/ 呼吸（±1.5%，5s）/ `rotation.z = sin(t·0.5)·0.02` / 俯视 pitch / 透视除法；backing = `size × min(DPR, 2)` ≤ 296。无 WebGL（含 `?nowebgl=1`）→ `render2DInto` 用同一份数据投影前 7,000 点（颜色分桶 `fillRect`、`lighter`、暖 α .74 / 冷 α .27、雪 α .50）+ 星 + 光晕 + 雪。RAF 仅在 `state==='card'` 且 `#crystalBall` 可见时运行；reduced-motion 只画固定角 0.6 rad 一帧。
- 四幕时间轴（`zoomParams(ctx, t)` 纯函数，真实 RAF 与 `?zoomAt` 定格共用）：`act2 0.75 / act3 1.55 / arrive 2.55 / stage 2.75 / bloomPeak 2.80 / fadeOut 2.95 / end 3.30`；贝塞尔 `(.22,.8,.24,1)` 聚焦、`(.5,0,.3,1)` 贴近、`(.55,0,.25,1)` 穿过；球半径 `r0 = bw×0.37 → r1 = min(0.15·min(vw,vh),150) → r2 = min(0.26·min(vw,vh),260)`，遮罩 `R: 球半径 → max(vw,vh)×1.08`，世界放大 `WORLD_GROW = 2.4`。推镜层 `#zoomPortal`：`.zoom-dim`（径向暗角）/ `.zoom-frame`（`clip-path: circle(Rpx at 50% 50%)`，同时写 `webkitClipPath`）/ `.zoom-stage`（主题夜空）/ `.zoom-view`（`.zoom-canvas` 全屏 2D 推镜画布 + `.zoom-glass` 克隆玻璃底座层 + `.zoom-sheen` 镜面高光弧）/ `.zoom-ring`（玻璃门框，border 8→4px）/ `.zoom-aura`（香槟金焦点光环）/ `.zoom-bloom`（暖金 bloom）。推镜每帧 `Globe.viewAt(baseTime+t, zoom, pxs)`（`pxs = clamp(round(rW·2), 148, 1400)`）→ 临时第二 WebGL 上下文 `Globe.acquireZoomer/renderZoomer`（px 量化 64 台阶 256–1400，`edge=1` 外缘径向淡出）`drawImage` 到推镜画布；2D 回退或第二上下文创建失败 → `Globe.render2DInto` 直接按目标尺寸绘制；不克隆运行中的 WebGL canvas。结束时 `releaseZoomer()` 调 `WEBGL_lose_context`。
- 转场期间原球隐藏（评审 I1）：`zoomParams` 输出 `ballOp`（推镜启动即 0，`#zoomPortal` 为唯一视觉主体），`zoomApply` 把 `#crystalBall` 内联 `opacity` 写成 `ballOp`（`transition:none`），`zoomRestoreCard()`（正常结束 / `cancelZoom` / `replayCard`）清空内联 `opacity / transition` 并 `zoomReduceClear()`。
- 重看恢复自转（评审 I2）：`Globe.st` 新增 `runAngle / runTime / runFrames / runCount / angleLog`；`start()` 记录本轮起点并 `runCount++`，`onStage('card')`（含 `replayCard`、`setStage('card')`）清 `paused = false`（reduced 下补画静态帧并 `sync()`），回到卡面后球内 RAF 自动恢复。
- reduced-motion 真交叉淡入（评审 M1 + I5）：`ZOOM_REDUCE = {glow: 0.20, end: 0.35}`；`zoom()` 降级分支 t=0 **不切阶段**（阶段仍为 `card`，`#cardStage` 保持 `display:flex`，卡片本体与水晶球随 `#opening` 一起淡出），由 RAF 逐帧 `zoomReduceCross(p)` 给 `#opening`（卡片层）写 `opacity 1-p !important; visibility:visible; pointer-events:none`，给 `#app`（主树场景）写 `opacity p !important; visibility:visible`（均 `transition:none !important`），`p = smoothstep(t / 0.35)`；同时 `.zoom-reduced` 暖金柔光 `0.5·sin(π·t/0.20)` 于 0.20s 达峰 0.5。**t≥0.35s** 由 `finishZoom()` 先 `zoomReduceCross(1)` 把互补透明度钉到终点（opening 0 / app 1），再 `setStage('tree')`（`xm:enter-tree` 主树点亮接管、`#cardStage` 才 `display:none`）、`zoomRestoreCard()`/`zoomReduceClear()` 清内联覆盖并加 `zoom-settled`；不再走遮罩推进与缩放（`zoomAct` 恒 0、球内只画 0.6 rad 静态帧）。中途取消（`cancelZoom` / `replayCard`，阶段仍为 card）只需 `zoomRestoreCard()` 清内联覆盖即恢复卡片可见。`zoomReduceClear()` 先移除 `opacity / visibility / pointer-events` 并保留内联 `transition:none!important`，80ms 后再移除 `transition`（避免 `opacity 0→1` 与 `transition-property:all` 落在同一次样式变更里触发无意义 CSS 过渡，正常四幕路径无这些内联属性直接跳过）。**主树亮度连续（评审 I6）**：降级 `zoom()` 在 `zoomReduceCross(0)` 之前调 `window.__treeBridge.freezeArrival(Globe.angleAt(0) = 0.6rad, 0)` —— 淡入期主树为「抵达全亮待命」（`uLit=0 / uArrive=1 / frozen=true`，着色器 `vLit=max(vLit,uArrive*isTree)` 整树全亮、题字 0.32 渐入），与正常四幕 2.55s 的抵达态一致；0.35s 切 tree 派发 `xm:enter-tree` 时，监听器检测 `prefers-reduced-motion` → 不做 `playLightUp()` 的 3.4s 自下而上点亮波，直接把 `litStartAt` 推到过去（`lightProgress` 恒 1）、`uLit=1 / uArrive=0 / arriveActive=false`，主树保持全亮（手动「重播点亮」仍可触发）→ 350ms 前后无 `uLit 1→0` 闪回。`debug()` 暴露 `treeBridge{arriveActive, frozen, lit, arrive, angle}` 与 `treeLit / treeArrive / treeBright`（`treeBright = max(uLit, uArrive)` 树体有效亮度系数），`#test-probe` 同步写入 `treeBridge`。`debug().cross` 除 `opening / app / glow` 外新增真实卡片层读数 `card`（`#opening × #cardBook × #cardStage` 计算 opacity 乘积）、`cardShow`、`cardDisplay`、`cardActive`。
- 主树抵达对齐：着色器 `uniform float uArrive`，`window.__treeBridge = {alignArrival(angle), freezeArrival(angle, lit), clearArrival(), state()}`；`xm:enter-tree` 先清 `arrivalFreeze` 再 `playLightUp()`；`xm:replay-card` 调 `clearArrival()`。
- 钩子：`?auto=ball / ball-double / ball-replay-ball / ball-replay / ball-late`（`ball-late`：页面加载 5000ms 后（主树点亮完成）才点球，验证降级交叉淡入亮度连续）；`?zoomAt=<ms>`（0–3400，默认 900ms 后定格到指定毫秒，不跑 RAF，≥3300 为终态）+ 可选 `?zoomAtDelay=<ms>`（0–20000，默认 900，评审 I6：延后定格用于主树 `uLit=1` 时取样）；`?nowebgl=1`；`window.__opening.zoomAt(ms)`。`debug()` 新增 `ballOpacity / ballInlineOpacity / ballHitOk / ballHitName / cross{opening, app, glow, card, cardShow, cardDisplay, cardActive}`，`themeInfo.chips[]` 新增 `rect / hitOk / hitName`，`globe` 新增 `runAngle / runTime / runFrames / runCount / angleLog`，`globe.snow / bigSnow / stars / size` 改回显真实数据（评审 M2）。

### 3.3 字体

| 家族名 | 字体 | 用途 | 许可文件 | 子集上限 |
|---|---|---|---|---|
| `Christmas Flow` | Zhi Mang Xing | 首页艺术字标题 | `assets/fonts/OFL-ZhiMangXing.txt` | woff2 ≤ 20KB（实测 5,108B） |
| `Christmas Joy` | ZCOOL KuaiLe | 语录 / 祝福 / 回忆配文 | `assets/fonts/OFL-ZCOOLKuaiLe.txt` | woff2 ≤ 80KB（实测 34,032B，子集 373 字） |
| `Christmas Pencil` | Long Cang | 贺卡手写正文 | `assets/fonts/OFL.txt` | 沿用（≤ 80KB，实测 35,640B） |

- `scripts/embed_fonts.py` 统一管理三款字体（`--face flow|joy|pencil|all`、`--check`、`--font`、`--chars-file`、`--target`、`--max-bytes`），字符表放 `assets/fonts/subset-chars-*.txt`；写入 `/*FONTS_V2_BEGIN*/ … /*FONTS_V2_END*/` 区块；`embed_pencil_font.py` 保持可用。
- 缺字回退 `"Kaiti SC", "STKaiti", "KaiTi", "Songti SC", serif`，不回退黑体或 sans。
- Phase 5 落地：CSS 变量 `--joy:"Christmas Joy","Kaiti SC","STKaiti","KaiTi","Songti SC",serif` 应用于 `.wish .zh`（心愿浮层）、`#textLayer .tl1/.tl3/.tl4/.tl5`（题字层）、回忆配文 `#memCaption`、状态条 `#memoryBar` 与空态纸签 `#memoryEmpty`。`subset-chars-joy.txt` 含默认 6 句回忆语录、心愿语录、ASCII 与常见姓氏（不含「龘」等生僻字，验收断言生僻字回退楷体、与 sans 渲染差异显著）。

### 3.4 照片与回忆

- 导入：`<input type="file" accept="image/*" multiple>` + 整页拖拽；`createImageBitmap(file, {imageOrientation:'from-image'})` → canvas 压缩长边 ≤ 1600、JPEG 0.82（>600KB 时降 0.78 重试）+ 128px 缩略图（0.75）；PNG 透明铺白 `#F7F3EA`；记录 `{id, w, h, blob, thumb, addedAt}`。
- 存储：IndexedDB `xmas-memories` → store `photos`（`keyPath:'id'`），刷新自动恢复；删除 / 清空同步删库。
- 幻灯片：独立 `THREE.Points`，N = 14,000；`fromPos / toPos / colorFrom / colorTo / delay / seed` 缓冲；照片重要性采样（256×256，亮部概率高 + ≥25% 均匀采样 + 边缘 8% 暖金轮廓光）；聚合 1.0–1.2s → 实体淡入 0.25s（progress ≥ 0.85）→ 停留 5.0s（默认；`?storySeconds=` 或 `__memory.setSeconds()` 可覆盖为 3–8s；照片悬浮 + 外扩金框 / 投影 + 配文逐字）→ 散开 0.6–0.8s 并与下一张交叠 0.15–0.25s → 收尾回树。
- 布局：照片高度 = 视口 28%–34%；1 张居中偏右（x≈+1.6, y≈+0.3, z≈8.6）；2 张 ±1.9；3 张 -2.6 / 0 / +2.6；4–6 张 2×3 弧形（半径 6.4–7.2）；展位用相机坐标系定位。
- 空态：0 张照片时用主题纸签逐句显现；1 张居中放大只放 1 句。
- 触发：张手 ≥ 0.5s、空格、按钮「看回忆」（`#btnMemoryPlay`）、`__memory.play()`；`xm:replay-card` / 握拳 / Esc / `#memBack` 中止。
- **Phase 5 落地细节**：
  - 限额 `MEMORY_LIMITS = {maxPhotos:6, maxFileBytes:16777216, maxSide:1600, thumbSide:128, jpegQuality:.82, jpegQualityLow:.78, jpegRetryBytes:614400, thumbQuality:.75, bgHex:'#F7F3EA', maxText:36, defaultSeconds:5, minSeconds:3, maxSeconds:8, cooldownMs:2600, particles:14000, edgeRatio:.08, uniformRatio:.34, colorBoost:1.12}`；压缩结果 > 600KB（`jpegRetryBytes`）时改 0.78 重试并记 `retried:true`，其余 0.82；EXIF Orientation 由 `createImageBitmap(file,{imageOrientation:'from-image'})` 直接转正；`items[]` 另记 `thumbW / thumbH / srcW / srcH`（原图尺寸）。
  - 采样 `samplePhotoTargets(imageData, n, seed, opts)`：`uniformRatio:0.34`（均匀采样 ≥ 25% 断言）、`edgeRatio:0.08`、边缘邻域暖金 `rgb(233,176,…)` 与照片色混合、颜色 ×1.12 提亮；随机源 `mulberry32(seed)`。树场景 `THREE.Points` 14,000 粒（含尾迹高亮子集），`stage.mode`（`MemStage.info()`）为 `off / to / burst / home / fade`（照片 / 空态区分看 `slideshow.mode` 的 `photos / empty`），`stage` 字段暴露 `{mode, tau, extT, cloudVisible, cloudAlpha, entityVisible, entityOpacity, entityZoom, entityFit, entityAspect, entityRect, texCrop, frameVisible, frameScale, shadowVisible, dim, frozen, hold, slot}`。
  - 布局（`memoryLayout(n, vw, vh)`）：照片高度 = 视口 28%–34%（`memoryFrameAspect(w,h)` 按原比例）；1 张居中偏右（相机坐标 x≈+1.6, y≈+0.3, z≈8.6）；2 张 ±1.9；3 张 -2.6 / 0 / +2.6；4–6 张 2×3 弧形（半径 6.4–7.2，移动端收拢）；展位投影到屏幕为 `slideshow.hotspot`。1 张时配文只取第 1 句并水平居中于照片下方。
  - 配文纸签 `#memCaption`：`Christmas Joy`，基准字号 `clamp(18px, 2.2vw, 30px)`，最大宽 460px，`.mem-line` 带 `text-wrap:balance`（长句均分成行、不留孤字行）；量得 `scrollHeight` 超过 1 行（`> 1.42×字号 + 26`）时逐级减 1px（至原字号 −4，最低 14px）压回单行。纸签与照片下沿间距 `clamp(0.06·照片高, 24px, 36px)`（1440×900 实测 24px；旧值 12–26px 在短句时贴得太近）。
  - 相框 / 投影（评审 I1）：照片 `P`（`z=.02, renderOrder 11`）保持 1.0；金框 `G` 随照片尺寸外扩 `2·max(.012, .026·a)`（`a` 为照片显示宽，`z=.006`，在照片之后、投影之前，`renderOrder 10`），`uOuter` = 外扩后尺寸、`uInner` = 照片每边加 `0.006`，可见框带 = 约 `0.02·a + 0.006`（内亮金沿 + 1px 高光沿 + 2.8s 旋转扫光带：`wave=fract(ang-uTime/2.8)`、`uBeat`；此前被 1.0 照片盖住）；投影 `C`（径向渐变 `rgba(0,0,0,.82)→.46→0`）缩放 `1.22`、位置 `(.015,-.075,-.05)`（`renderOrder 9`），在照片后方偏右下形成可见投影。`stage.frameVisible = H.visible && 实体已淡入`、`stage.frameScale = 外扩后宽 / 照片宽`（1440×900 实测 `1.052`）、`stage.shadowVisible` 同步暴露供断言。
  - 点击放大查看完整比例（规格 5.1 + 5.2，Fix round 2 补齐）：停留（`EXHIBIT`）时点击照片进入放大态（`zoom=true`、`zoomFit='full'`，`__memHit` 仍可点、光标 `zoom-out`），再点还原 cover 展位（`zoom=false`、`zoomFit='cover'`）。
    - Three 实体：`__memStage.showEntity(op, zoom, px, py, fit)` 新增 `fit` 目标（`W.ent.fit` → `W.fitCur` 约 90ms 平滑，收敛阈值 0.998/0.002）；放大态照片平面 `a×n` 由 cover 展位（`slot.W × slot.H`，竖图 0.78 / 超宽 1.04）过渡到按源图宽高比（`F.map.image.width/height`）在视口内 fit 的基础框 `0.70vw × 0.47vh`（再乘 `zoom≈1.25`）：1440×900 下竖图 900×1600 约 298×530px、超宽 1600×427 约 1260×336px、16:9 约 942×530px；**fit 期间实体同时从偏置展位平滑缓动到相机轴上的视口中心**（`H.position = lerp(slot.c, 相机位置 + 前向×slot.dist + 上向×0.1·dist·tan(fov/2), fitCur)`，即水平居中、中心上移 5% 视口高度给配文留位；视差偏移与呼吸浮动按 `ps = 1−0.62·fitCur` 减弱保留），因此 6 张布局侧列（展位中心 ±277/±288px）、2 张左右列（±213px）、1 张偏右（+180px）的 16:9 / 全景放大后仍居中且四边留 ≥8px 安全边距、不越出视口（Important-R2-1）；再点还原时 `fitCur→0` 平滑回到原偏置展位；纹理 `repeat/offset` 按当前平面宽高比 `a/n` 计算（放大态 `a/n = 源图比例` → `repeat=(1,1), offset=(0,0)`，不再 cover 裁切；过渡中保持满铺）；相框 `G` 随全比例平面外扩 `c = max(.012, min(.026a, .03n))`（宽图不再出现厚框），高光沿 + 2.8s 扫光 + 投影同步适配；`__memStage.entityRect()` 返回实体当前屏幕矩形（中心 + 宽高：把 `H.position` 经 `camera.matrixWorld` 投影得中心，半径 `0.5·innerHeight / (深度·tan(fov/2))`，故 cover 时随呼吸浮动、放大态随居中移动，`W.entW/W.entH/W.entS` 缓存于 update 避免一帧滞后），`slideshow.hotspot` 与配文 `#memCaption` 改由它定位（放大态热区贴合完整照片、配文在照片下方且夹在视口 / 状态条之上）。`stage` 暴露 `entityFit`（0–1 收敛度）、`entityAspect`（`a/n`，放大态 ≈ 源图宽高比）、`entityRect{x,y,w,h}`、`texCrop{rx,ry,ox,oy}`（cover 竖图 `ry≈0.721`、超宽 `rx≈0.278`；放大态 `1,1,0,0`）。
    - DOM 静态卡片（reduced-motion / 无 WebGL 共用）：`#memRCard` 播放中可点击（`#memCard.on .mem-rcard{pointer-events:auto;cursor:zoom-in}`、`.zoom{cursor:zoom-out}`），`Vt()` 统一算尺寸——基准宽 `max(200, min(min(.86vw-24, 540), max(220, .52vh·r)))`，放大态宽 `min(基准×1.25, .90vw, .66vh·r)`，`object-fit:contain` 且 `.zoom img{max-height:none}`（保持源图宽高比、无裁切、无 letterbox 黑底）；切张 `ht()` / 返回 `ft()` / 停止 `dt()` 复位 `.zoom` 与 `rt.zoom`。
  - 实体淡入（Minor-1）：`progress` 0.85→1.0 期间实体透明度线性升到 1.0（`clamp((p-.85)/.15, 0, 1)`），不再在 0.85s 处从 0.8 跳 1.0。
  - 降级：`prefers-reduced-motion` 走 DOM 静态卡片 `#memCard`（白边拍立得 + blob 图 + 配文）按虚拟时钟逐张停留（`domCards:true`、`particles:0`、无 3D 云 / 实体），不跑粒子飞散；播放时调 `__memStage.lock(true)` 并给 `body` 加 `.mem-playing`。
  - 无 WebGL / Three 离线自持驱动（评审 I2）：`memory-lib` 加载时包装 `window.__memHook` 记录最近被主循环调用的时刻 `hvAt`，并起 40ms 定时器：状态不在 `IDLE` 时，若 `__memStage.ready` 为真且 `now - hvAt < 260ms`（主循环在正常步进）则跳过；否则以 `performance.now()` 调 `__memHook(now, ready ? 0 : 1)` 步进（`slideshow.selfDriven` 计数）——`stage` 就绪但主循环停摆时只推 DOM 分支（`a=0`）；主循环在跑但 `__memStage` 一直未就绪时以 `a=1` 推进并在 5s / `treeReady+600ms` 后落到 `domCards` 回退（`__memHook` 首参在实现内未使用，计时统一走内部 `i() = performance.now()`）；`domCards` 分支的 `RELEASING / EXHIBIT` 支持 `freezeAt` 定格；0 张空态在 IndexedDB 恢复后无条件 `Et()` 启动（旧实现 `g.length && Et()` 导致离线 0 张不播放）；`body.mem-playing #treeFallback{display:none}` 防止离线提示条遮挡卡片。
  - 并发导入（评审 I3）：`addFiles` 维护同步预留计数 `rs`：逐个文件先查 `已保存 + rs ≥ 6` 即按 `code:'full'` 拒绝并给中文提示「最多只能放 6 张回忆照片」，否则 `rs++` 后进 decode，`try/finally` 释放；decode 完成 `push` 之前再查一次 `已保存 ≥ 6`。溢出汇总仍沿用「最多只能放 6 张回忆照片，多出的 N 张没有放入」；每次导入的汇总消息同时累计到 `rt.allMessages`（保留最近 40 条，`debug().memory.allMessages` 暴露），并发时不被最后完成者覆盖。
  - URL `?storySeconds=`（评审 I4）：加载时读取并 `clampSeconds` 到 3–8 秒（默认 5.0），覆盖回忆每张停留时长；`setSeconds(n)` 运行时覆盖、`setSeconds(null)` 复位。
  - 空态 `#memoryEmpty`：0 张时 `mode:'empty'`，主题纸签（圣诞花环 + 6 句 `.mem-line` 逐句显示 + 「放入回忆照片」按钮 + 隐私提示），不聚合粒子、`cloudVisible:false`，`slideshow.emptyAddRect` 为按钮命中矩形。
  - API：`window.__memory = {MAX, photos(), getPhoto(id), story(), addFiles(files), addBlob(blob, name), remove(id), clear(), play({by}), stop(), next(), isPlaying(), state(), setQuotes(q), setSeconds(s), freezeAt(phase, frac, index), debug()}`；`window.__memHook = fn(frame)` 测试逐帧回调；`window.__memStage = {api, freeze(bool), syncNow()}` 供定格；`memory:changed` 事件在照片增删 / 清空后派发。
  - 测试定格：`freezeAt(phase, frac, index)` 的 `phase ∈ release(RELEASING,1100ms) / dwell(EXHIBIT, dwell ms) / return(非末张 RETURNING,500ms) / home(末张 RETURNING,1500ms)`，命中当前阶段（`index<0` 匹配任意）后把状态钉在 `stateAt + frac×dur` 并 `__memStage.freeze(true)`，状态机不再推进但 `progress` 与配文逐字仍由 `__memHook` 逐帧计算（`domCards` 降级路径同样支持 `release / dwell` 定格）；回到 `IDLE` 时清空定格条件。

### 3.5 制作台与只读分享

- 入口：右上角 `#btnConsole`（静音按钮左侧）、键盘 `E`（非输入焦点）、`?console=1`；只读模式下不渲染。
- 抽屉：桌面右侧 `min(420px, 34vw)`，移动端底部 88vh；5 个 Tab：内容 / 主题 / 照片 / 语录 / 分享；120ms 防抖实时预览。
- 草稿：`localStorage` key `xmas-console-v1`，`{v:2, to, from, title, lines, theme, pineMotif, quotes, settings:{story, sound}}`；合并顺序 `gift 只读 > URL 参数（首屏） > localStorage 草稿 > 默认值`；`?reset=1` 清草稿。
- 只读链接：`{v:2, t, pm, to, from, ti, l, q, o}` → JSON → UTF-8 → `CompressionStream('deflate-raw')`（不可用则跳过）→ base64url → `#gift=<payload>`；不带任何可编辑参数；> 1800 字符给警告并建议导出 HTML。
- 赠送版 HTML：克隆 `document.documentElement`，清理运行时临时节点，注入 `<meta name="xmas-gift" content="1">` 与 `<script id="gift-config" type="application/json">`（配置 + 照片 dataURL，长边 ≤ 1280、JPEG 0.78、总量 ≤ 6MB）；只读脚本跳过制作台初始化。
- 只读判定：`location.hash.startsWith('#gift=')` / `meta[name="xmas-gift"]` / `#gift-config` / `?mode=readonly`。只读下隐藏或禁用一切编辑入口；`stage / mute / seed / test` 仍可用于调试；`debug()` 暴露 `readonly` 与 `source`。
- 纯前端只读是 UX 层锁定，不做混淆或加密；控制台分享页明确说明「链接不含照片、HTML 含照片」。

### 3.6 URL 参数

旧参数：`stage / to / from / paper / mute / test / auto / seed`（全部保留）。
新增：`theme`（6 主题 key）、`motif`（`wreath | reindeer`，仅 pine 生效）、`mode=readonly`、`console=1`、`reset=1`、`debug=1`、`auto=swatch-<key> | theme-<key> | theme-reindeer | theme-next | theme-prev | ball-replay-ball | ball-replay | console | memory`（Phase 3 已支持 `swatch-<key>` / `theme-<key>` 映射到芯片、`theme-reindeer` 切 pine 麋鹿、`theme-next / theme-prev` 对当前芯片派发 → / ← 方向键；Phase 4 新增 `ball-replay-ball`（进入树 → 重看贺卡 → 再次点球）、`ball-replay`（进入树 → 只点重看贺卡，验证球内自转恢复）、`zoomAt=<ms>`（0–3400，`stage=card` 转场定格）、`nowebgl=1`（强制球内 Canvas 2D 回退）；`console` 留给 Phase 6）。Phase 5 已支持：`debug=1`（左上角调试面板 `#debug` 显示阶段 / 水晶球 / `slideshow 状态 模式 进度 张数` / `#memoryBadge` 徽标）、`auto=memory`（加载 500ms 后 `__memory.play({by:'auto'})`：0 张走空态纸签、有照片走幻灯片）、`auto=wish`（等 `window.__treeReady` 后点 `#btnWish` 并保持 `.wish.show`，用于截图）；`auto=memory-facts / memory-reload-import / memory-reloaded / memory-fixtures / memory-fixtures-reload / memory-fixtures-play / memory-one-play / memory-reduced-play / memory-seconds / memory-concurrent / memory-nogpu` 与 `memAt` / `memDo` / `memHud` 为 `tests/memory_driver.js` 内部剧本参数（驱动读取，页面不直接消费）；新增 `storySeconds=3..8`（秒，可带小数，覆盖回忆每张停留时长，默认 5.0；越界夹取到 3–8、非法值回退默认；`memory-seconds` 用例覆盖 `?storySeconds=3` 与 `setSeconds` 夹取 / 复位）。

### 3.7 可调试钩子

`window.__opening.debug()` 扩展（不删旧字段）：`landingLayout`（`btnRect / dioramaRect / lakeRatio`）、`scene`（`stars / snowCount / dustCount / reflections / ripples`）、`santaPhase / santaJoints`、`envelopeBusy`、`theme / motif / pattern / ink / inkSoft / contrast / inkSoftContrast / themeInfo`（Phase 3 已落地；`themeInfo` 见 `docs/CHANGELOG.md` v1.3.0，含 `chips[] / actions{clientW, scrollW, scrollLeft, rect, visibleRight} / chipsRight / ballRect / vars / liner / ball / waxImprint / switchCount / pineMotif` 等）、`zoomAct`（Phase 4 已落地：1–4，结束 / 未开始为 0）、`globe{webgl, mode, ok, running, paused, treeParticles, starParticles, snow, bigSnow, stars, size, angle, time, firstAngle, firstTime, zoom, frames, avgMs, backPx, dpr, reduced, stage, zoomer, errors, theme, skyTop, skyBottom, glow, wrap, particles, petals, fireflies, embers, snowColor, snowTint, petalColor, fireflyColor, omega, reducedAngle, seed, runAngle, runTime, runFrames, runCount, angleLog}`、`ballOpacity / ballInlineOpacity / ballHitOk / ballHitName / cross{opening, app, glow, card, cardShow, cardDisplay, cardActive}`（Phase 4 已落地；`themeInfo.chips[]` 增加 `rect / hitOk / hitName`；`cross.card` 为卡片层真实可见度，评审 I5）、`treeBridge{arriveActive, frozen, lit, arrive, angle} / treeLit / treeArrive / treeBright`（评审 I6 / m13：主树亮度与抵达桥接状态）、`console{open, tab, editable}`（Phase 6）、`readonly / source`（Phase 6）、`fonts{flow, joy, pencil}`、`memory{ready, dbOk, restored, count, max, importing, lastMessage, lastMessages, allMessages, lastError, items[{id, w, h, aspect, bytes, thumbBytes, hasThumb, thumbW, thumbH, srcW, srcH, quality, retried, type, name}], limits, net{uploads, external, recorded, fetch, xhr, beacon, form, ws}, theme}`、`slideshow{state, index, total, progress, mode, label, zoom, zoomFit, entityZoom, reduced, domCards, frozen, particles, cooldownRemaining, lastReject, selfDriven, caption{text, total, shown, step, font, fontSize, rect}, hotspot, barRect, emptyOn, emptyAddRect, trace[{s, i, t}], ops[]}`（`zoomFit = zoom ? 'full' : 'cover'`；`?debug=1` 面板放映行在放大时追加 ` zoom:full`）（Phase 5 落地：`trace` 记录每次进入 `RELEASING / EXHIBIT / RETURNING / IDLE`，`i` 为照片序号或 −1，`t` 为毫秒；`selfDriven` 为无 WebGL 自持驱动步次数；`stage` 另含 `frameVisible / frameScale / shadowVisible`）` 为毫秒；`ops` 记录交互操作如 `play / next / zoom / back / reject:*`；`label` 如「正在放映 3/6」，空态为「还没有回忆照片」；`hotspot / barRect / caption.rect / emptyAddRect` 为屏幕矩形）、`story[{text, photoIndex, seconds}]`、`stage`（见 §3.4）。`#test-result` 同步写入 `memory` 与 `memTest`。旧字段语义：`swatch` 为主题 key（自定义纸色 `'custom'`）、`paper` 为当前纸色 hex、`pencil` 为当前墨色 hex。

### 4.1 主题走查与截图（Phase 3）

- `ThemeV2Test`（`tests/verify_opening.py`）4 项：默认 pine + DOM 结构、6 主题切换与联动（含旧 `paper=sage`、`theme` 优先、pine 麋鹿）、键盘 / reduced-motion / 390×844 主题条、截图与墨迹像素断言。
- 截图：`v2-theme-<key>-cover.png` / `v2-theme-<key>-inside.png`（6 套 × 桌面 1440×900）、`v2-theme-pine-reindeer.png`、`v2-theme-pine-mobile.png` / `v2-theme-noel-mobile.png`（390×844）、`v2-ink-closeup.png`（正文墨迹 2× 特写）。

### 4.2 水晶球走查与截图（Phase 4）

- `GlobeZoomV2Test`（`tests/verify_opening.py`）4 项：球内运行与 6 主题联动、`?zoomAt` 12 帧四幕故事板与 3×4 拼图、真时间轴终态 / 连点 / 重看再进入 / 无 WebGL 回退 / Three 离线 / reduced-motion、球内特写与主题截图像素断言。
- 截图：`v2-globe-closeup.png`（pine 球内 3× 特写 324×324）、`v2-globe-{pine,santa,sakura,lavender,frost,noel}.png`、`v2-globe-nowebgl.png`、`v2-zoom-020/050/080/110/140/170/200/230/260/280/300/330.png`、`v2-zoom-frames.png`（3×4 故事板 2176×1824）。
- 与设计稿的偏差：球按钮 148×163（球体可见直径 ≈109.6px，按钮盒含透明留白且 `pointer-events:none`，命中区 = `.globe-stage` 球体圆形），移动端 102×112；主题条避让以「球体热区左缘 = 按钮 x + 0.13·宽」判定（并逐个芯片 `elementFromPoint` 实测命中自身）；Canvas 2D 回退画面比 WebGL 略亮、颗粒略粗（已记入 README 已知限制）。

### 4.3 回忆走查与截图（Phase 5）

- `MemoryV2Test`（`tests/verify_opening.py`）6 项：`test_memory_fonts_and_import`（三款字体与回退、字符表与 OFL、6 张导入细节 / 第 7 张与 16MB 与 txt 被拒 / 拖拽 / 网络零上传）、`test_memory_reload_persistence`（刷新恢复 / 删 1 / 清空）、`test_memory_slideshow_storyboard`（四相位定格 + 7 张截图 + 故事板 + 像素断言；评审核查追加 `stage.frameVisible / shadowVisible / frameScale 1.03–1.10`、配文间距 22–38px、`v2-memory-1/6.png` 照片边缘 1–14px 环带暖金像素占比高于 22–40px 背景环 1.8× 以上）、`test_memory_interactions_and_empty`（点击放大 1.25× 并查看完整比例：竖图 900×1600 与超宽 1600×427 的 `zoomFit` / `entityFit` / `entityAspect`（±2%）/ `texCrop` 无裁切 / `entityRect` 在视口内 / 热区与配文跟随 / 还原尺寸；截图 `v2-memory-zoom-tall.png`、`v2-memory-zoom-wide.png` 条带像素断言；**偏置展位放大不越界** `?memSet=side6&memDo=sideops`：6 张侧列 16:9（右上）/ 全景（右下）、2 张左右列（全景 / 16:9）、1 张偏右全景 5 组「放大前偏置 cover → 放大 → 还原」：放大前中心偏离视口中线 >100px、放大态 `entityRect` 四边安全边距 ≥8px、`y≥80`（标题带下方）、水平居中（±6px）且中心 `y≈0.45H±8`、屏幕比例 ≈ 源图 ±2%、热区同心同比例、配文在照片下方且 `y+h≤H−52`，还原后回到偏置展位（x ±3px、y ±14px、宽高 ±3%）；截图 `v2-memory-zoom-side-wide.png` 条带像素断言 / 下一张 / 空格 / 返回 / 握拳中止 / 张手 ≥ 0.5s / 冷却 / 0 张空态）、`test_memory_one_reduced_mobile_and_wish`（1 张居中单句 / reduced 静态卡片含点击放大 ~1.25× 完整比例与还原 / 390×844 / 心愿艺术字 / `?debug=1`）、`test_memory_story_seconds_concurrency_and_no_webgl`（`?storySeconds=3` 与 `setSeconds` 夹取 3–8 / 复位 5；并发两路 inject + 两路 addFiles 总数恰 6、4 路累计 `allMessages` 含中文「已满」提示且收尾后顺序第 7 张以 `code:'full'` 被拒（确定性，不依赖并发完成顺序）、零上传；Three.js 离线（unpkg 屏蔽）时 1 张照片自持驱动到 `EXHIBIT`——DOM 拍立得 + 配文 + `selfDriven>0` + 离线横幅隐藏——并自然 `EXHIBIT:0 → RETURNING:0 → IDLE:-1`；离线 0 张空态 6 句逐句走完回 `IDLE`；`v2-memory-nogpu.png` 像素断言）。
- 截图（`tests/out/`，不入库）：`v2-memory-0.png`（聚合中段）、`v2-memory-1.png`（首张停留，金框 / 投影可见）、`v2-memory-2.png`、`v2-memory-6.png`（第 6 张 / 6 张布局）、`v2-memory-return.png`、`v2-memory-home.png`、`v2-memory-tree.png`、`v2-memory-frames.png`（3×2 故事板 2176×908）、`v2-memory-empty.png`、`v2-memory-reduced.png`、`v2-memory-mobile.png`、`v2-memory-nogpu.png`（无 WebGL / Three 离线的静态拍立得卡片 + 配文）、`v2-memory-zoom-tall.png`（竖图 900×1600 点击放大态：完整比例 + 金框）、`v2-memory-zoom-wide.png`（超宽 1600×427 点击放大态：完整比例两端可见 + 金框）、`v2-memory-zoom-side-wide.png`（6 张布局右上侧列 16:9 横图 1600×900 点击放大态：平滑居中到视口中央、整张两端可见 + 金框，配文在下方）、`v2-wish-font.png`。
- 与设计稿的偏差：`PINNED` 阶段未实现（末张 1.5s 散开回树后直接 `IDLE`）；采样 `uniformRatio` 由 ≥25% 提到 0.34、边缘暖金取 `rgb(233,176,…)` 邻域混合；相框为外扩金框 `2·max(.012,.026a)` + 1px 高光沿 + 2.8s 旋转扫光（流光）+ 投影，三者现均可见；规格 5.1「点击放大查看完整比例」已按上面落地（放大态按源图比例 fit 视口、由原偏置展位平滑居中到视口中心并上移 5% 给配文留位、金框/投影随全比例平面适配、DOM 卡片 `object-fit:contain`，热区与配文跟随 `entityRect()`，侧列 16:9 / 全景放大不越界）；心愿艺术字只用内嵌 373 字子集（不做在线完整字体异步加载），子集外字符回退系统楷体；示例照片由 `tests/memory_driver.js` 用 Canvas 程序化生成（专业生图场景跳过，见 `.superpowers/sdd/2026-12-17-season-2/skipped-imagegen.md`）。

### 4.4 制作台与只读分享走查与截图（Phase 6）

- `ConsoleV2Test`（`tests/verify_opening.py`）7 项：
  - `test_console_entry_tabs_and_defaults`：`?auto=console` 自动打开并停在内容 Tab；`?console=1` 的入口胶囊（`aria-expanded="true"`）/ 抽屉 `.cs-drawer.on` / 遮罩 `.cs-mask.on` / 标题副标题 / 5 Tab `role=tab` 与选中态 DOM；默认值（To 你 / From 一位惦记你的人 / 7 行正文 / 6 句 × 5.0s / 主题 pine / 说明文案），字数计数，正文增删行（空行不写草稿），`E` 开 / 关、`Esc` 保留上次 Tab、点入口重新打开保留上次 Tab、输入框聚焦时 `E` 不关闭、点遮罩关闭且防抖草稿已落盘、关闭按钮。
  - `test_console_edit_persist_and_merge_order`：进入卡片 7 行铅笔字显现 + 提示 8/8；改 To / From / 标题 / 第 2 行 / 落款行 → 封面烫金短句、封底、封面 `for 小明`、左页 `To 小明`、信封纸签、纯文本正文占位符全部联动且 7 行保持显现、不跳阶段、不重播；草稿 `xmas-console-v1` 含 `v:2 / settings`；主题 Tab sakura → pine 麋鹿 → 回 sakura（保留 `pineMotif=reindeer`）；语录改写 + 第 2 句 7.5s + 下拉选照片 2 + 关闭故事开关（`play()` 被拒 `story-off`）→ 再打开；刷新恢复文案 / 主题 / 语录 / 秒数 / 开关、制作台不自动打开、语录 Tab 回填；`reset()` 与 `?reset=1` 清草稿；URL 显式 `to/from/theme` 写回草稿（其余字段默认）；普通模式旧主题芯片切 frost 仍生效并写回草稿、打开制作台主题 Tab 回显 frost。
  - `test_console_photos_tab_reuses_memory`：0 张空态 + 隐私提示；注入 3 张 → 序号 / 尺寸 / 大小 / 缩略图；下移 / 上移（序号与顺序）；删除 1 张；清空二次确认（取消不改、确认后清空）；一次 7 张 → 只收 6 张并提示「多出的 1 张没有放入」；非图片跳过提示；拖拽补 1 张；驱动侧与页面侧网络探针 `uploads / external / recorded = 0`、请求列表为空。
  - `test_share_link_and_export_html`：分享 Tab 两张说明卡 / 强制说明 / 初始按钮；长文案（9 行 × 40 字 + 12 句 × 36 字）链接 > 1800 字符仍允许生成并警告；重置全部二次确认（取消 / 确认，不勾选照片，草稿清空）；自定义配置短链接 `^http://127.0.0.1:端口/index.html#gift=<base64url>$` 无 query、无 `console / auto / test / to / theme`，`shareLink()` 返回同一链接（`compressed:true`）；导出 `圣诞贺卡-给小明.html`（2 张照片、质量 0.78、`lowered:false`、提示文案、「预览赠送版 HTML」）；`_assert_export_html` 对导出 HTML 做全文档结构断言（`<html lang="zh-CN">`、`<body class="mode-opening">`、`#opening data-state="landing"`、`#cardBook.book`、`#cardStage / #envelopeStage` 无 class、`#cardCover data-theme="sakura"`、`#ballHint` 复位、无 `[data-console]` / `cs-*` / 运行期状态 class（`#btnRoam.on` 为首页既有微光提示类，单独豁免）、无重复 id、无 `#btnConsole / #consoleDrawer / #consoleMask / #console-lib / #zoomPortal / #test-result / #readonlyBar / #csPanel`、脚本恰为 `gift-config + importmap + module + card-lib + opening-lib + memory-lib + test-probe`、`<meta name="xmas-gift" content="1">`、`gift-config` 键序与值、2 张 `data:image/jpeg;base64` 照片为 JPEG 魔数 `FFD8` 且 `photoBytes == dataURL 总字符数`）。
  - `test_readonly_link_mode_and_normal_regression`：同一 payload 在带干扰参数（`to=HACK&from=EVIL&theme=noel&paper=cream&console=1`）的新页打开 → `readonly:true, source:'link'`、`gift.photos=0`、文案 / 主题 sakura / 语录 / 铅笔字 7 行全部显现 / 提示 8/8 / 草稿 `null` / 不打开 IndexedDB；无 `#btnConsole / #consoleDrawer / #consoleMask`、`window.__console === undefined`、无提示条、`#cardActions` 与 `#btnMemoryPhotos` 与空态按钮隐藏、`E` 无效、静音可切、回忆 0 张空态可播放、停止回 IDLE；`?mode=readonly` → 默认配置 + `#readonlyBar[role=status]`「只读预览：收件人看到的样子」+「知道了」关闭 + 无制作台；普通模式 `?stage=card` 与 `to/from/theme` 仍可编辑并生效。
  - `test_exported_html_offline_file`：导出 HTML 写盘后在 `file://` + 断网（`--host-resolver-rules=MAP * 127.0.0.1:9`）打开：`?stage=card&play=1` → 无脚本错误、只读 `source:'html'`、sakura 主题、文案为赠礼文案、`gift{has,v:2,photos:2}`、2 张照片由内嵌 dataURL 还原（不读 IndexedDB）、自动播放进入 EXHIBIT 1/2、配文「和你一起看的初雪」、DOM 拍立得卡片可见 / `memRImg` 为 `blob:` / 配文纸签 `.rcap.on`、离线横幅保持 hidden、网络零请求；`?stage=landing` → 只读首页（sakura、To 小明、For You）。
  - `test_console_and_readonly_screenshots`：9 张截图 + 像素断言（桌面 5 个 Tab：左侧预览区明亮多彩、右侧 420px 抽屉为深色玻璃且有可读文字；1920×1080 抽屉仍贴右 420px；390×844 底部抽屉深色可滚、顶部仍露出首页入口；只读首页右侧是夜雪场景、只读贺卡中心为明亮 sakura 纸面）。
- 截图（`tests/out/`，不入库）：`v2-console-content.png`、`v2-console-theme.png`、`v2-console-quotes.png`、`v2-console-photos.png`（3 张示例照片）、`v2-console-share.png`（已生成链接 + 提示）、`v2-console-content-1920.png`（1920×1080）、`v2-console-mobile.png`（390×844）、`v2-readonly.png`、`v2-readonly-card.png`。
- 与设计稿的偏差 / 落地细节：
  - 合并顺序不变（gift 只读 > URL 显式参数 > 草稿 > 默认值）；URL 显式 `to/from/theme` 首屏写回草稿的值为合并后的当前生效配置；之后卡片下方旧主题芯片切主题也会把当前生效配置（含 URL 显式值）写回草稿，避免刷新后丢掉芯片选择（同一带参 URL 再开时 URL 显式字段仍优先）。
  - `?mode=readonly` 是只读外观预览：使用默认配置、忽略 URL `to/from/theme/paper/console`、不读草稿；真实赠礼内容只来自 `#gift=` 链接或导出 HTML。
  - 只读链接的语录在链接内为紧凑 `{x,p,s}`，页内由 `decodeGift` → `normalizeGift` → `applyConfig`（`__XMAS_APPLIED_CFG__`）还原为 `__memory.story()`；`settings.story=false` 时 `__memory.play()` 以 `lastReject:'story-off'` 拒绝（保留 WISHES / HEART_WISHES 随机祝福路径）。
  - 复制链接：点击生成后先同步显示「请按 Ctrl/⌘ + C 手动复制（链接已全选）」，剪贴板异步成功后再改为「已复制链接」；无头 Chrome / 无剪贴板权限时停在手动复制提示（验收断言提示为二者之一且永不为空）。
  - 导出 HTML 保留 `test-probe` 脚本（仅 `?test=1` 时生效，用于验收离线打开）；`#ballHint` 强制复位为无 class 的「轻触水晶球」；`#muteBtn` 文案与 aria 复位；`#btnRoam` 的 `.on` 是首页既有微光提示类，不做清理。
  - 导出 HTML 的内嵌照片在本机 Canvas 重新编码为 JPEG（长边 ≤ 1280、质量 0.78），不复用原图；总量超过 6MB 时自动降质重试并在 UI 注明（`lowered`）；`photoBytes` 为内嵌 dataURL 字符总数。
  - 「导出配置 JSON / 导入配置」为规格中的可选加分项，本 Phase 未实现；`?auto=console` 之外的 `console-*` 剧本只服务无头验收（`tests/console_driver.js`，仅 `?test=1` 时注入）。
  - 验收钩子稳定化：`?auto=wish` 改为固定展示第 4 条长句心愿（原文「长路漫漫，不慌不忙，自有繁花为你绽放」）并在 `#wish.show` 时立即钉住 `opacity:1`。原实现随机选句（14 条中 4 条仅 14–15 字，亮像素占比 0.018–0.0197，压线旧断言 `bright > 0.02`；Phase 5 报告已记 0.0172 偶发）且淡入受 `__treeReady` 时机影响；固定长句后实测 `bright ≈ 0.099`（两行艺术字），旧断言与阈值未改。
  - 新增调试钩子与草稿字段见 `docs/CHANGELOG.md` v1.6.0；`docs/design/season-2.md` §3.5–§3.7 原有描述保持有效。

## 5. 验证方案

- `python3 tests/walkthrough_season2.py`（第二季 v2.0 收尾走查，1920×1080 真实 CSS 视口）：17 段自动走查 首页 → 信封 → 拆信中段（`waxAt=1900`）→ 贺卡 × 6 主题 → 四幕转场 act 2 / act 3 → 到达树（`zoomAt=3300`）→ 树面板 → 回忆空态纸签 → 制作台内容 Tab → `?mode=readonly` 只读预览 → 只读赠礼链接（`#gift=` deflate-raw + base64url 自定义 sakura 配置），每段断言 `errors == []`、无横向溢出、阶段/就绪/主题/墨迹对比度 ≥ 7，并保存 `tests/out/walkthrough/w2-*.png` 与 `report.json`；实测 17/17 通过（约 169 秒）。`docs/screenshots/01–08` 即由第二季实拍截图压缩而来。

- `node --test tests/test_card_lib.mjs`（35 项）：ThemePack 完整性（6 主题字段齐全、对比度 ≥ 7 / ≥ 4.5）、`paper` 映射、`resolveParams` 新参数、gift payload 编解码、`sanitizeText` 边界、旧用例全部保留；Phase 5 新增 `MEMORY_LIMITS / DEFAULT_MEMORY_STORY`、`storyText`（36 字截断）与 `clampSeconds`（3–8 秒）、`buildStory`（0/1/3/6 张）、`fitLongSide`（≤ 1600）与 `memoryFrameAspect`、`memoryLayout`（1–6 张与移动端收拢）、`samplePhotoTargets`（同种子一致 / 均匀采样 ≥ 25% / 边缘暖金 / ×1.12 提亮）；Phase 6 新增 9 项：导出接口与默认形状、`normalizeDraft`、`normalizeQuotes`、`mergeConfig` 合并顺序、`readUrlConfig` 显式参数、`toGift / normalizeGift` 往返、`encodeGift / decodeGift`（长文案压缩 < 75%）、无压缩回退 / 非法负载安全失败、缺 `CompressionStream` 环境回退无压缩且可解码。
- `python3 tests/verify_opening.py -v`：原有 25 例全部保留并通过（选择器变化则改用例，不删断言）；新增各 Phase 验收用例与截图（命名 `v2-*.png`）；Phase 6 增 `ConsoleV2Test` 7 项（共 60 项：53 + 7）。最终代码全量 **60/60 通过**（`Ran 60 tests in 1541.030s`，25 分 41 秒；前 3 次中间复跑 58–59/60，失败项均为旧用例的 unpkg 延迟 / 像素阈值偶发，单独复跑通过，详见 `.superpowers/sdd/2026-12-17-season-2/task-6-report.md` §5.3）。
- `python3 scripts/embed_fonts.py --check`、`python3 scripts/embed_pencil_font.py --check`。
- 截图自查：1920×1080 / 1440×900 / 390×844，每 Phase 关键帧存 `tests/out/`。

## 6. 文件结构

```
index.html                       单文件应用（所有模块）
scripts/embed_pencil_font.py     既有：Long Cang 子集
scripts/embed_fonts.py           新增：三款字体统一子集 / 校验
assets/fonts/OFL*.txt            新增两款字体的 OFL 许可
assets/fonts/subset-chars*.txt   新增 flow / joy 字符表
tests/test_card_lib.mjs          扩充单测
tests/verify_opening.py          扩充端到端验收（60 项）
tests/walkthrough_season2.py     第二季 v2.0 收尾全流程走查（1920×1080，17 段）
docs/design/season-2.md          本设计文档
docs/CHANGELOG.md                每 Phase 追加
```

## 7. 决策记录与取舍

- 执行方式：子代理驱动；分支 `feat/season-2`，每 Phase 快进并入 `main` 并推送。
- 字体下载：优先 `raw.githubusercontent.com/google/fonts`，慢则走 jsDelivr 镜像；完整 TTF 只缓存本地不入库。
- `pine` 母题二选一（花环 / 麋鹿）放在主题页开关；其余主题固定单母题。
- 只读分享两种方式都做（链接不含照片 + 导出 HTML 含照片）。
- 已知取舍：若某 Phase 受环境限制无法达成硬指标，会在 README「已知限制」与 CHANGELOG 如实记录，不静默降级。
