# 更新日志

## 第五季 · [在线体验](https://collin-006.github.io/Christmas-Card-Project/)

- 十款贺卡直接展示插画和纸型，悬停可看开合。兼容的纸型随机搭配，选中的组合随草稿、链接和赠送文件保存。立体圣诞树和樱花树保留专属封面，支持全景和近距离阅读。
- 贺卡横放在信封里，取出后旋转展开。加入错页、波浪边、分层纸雕与花瓣、蝴蝶、雪橇等开合效果。
- 流光圣诞树采用带动态彩色反射的折面，樱花树使用分枝、镂空花瓣和随纸片轮廓生成的投影。按折页和观察角度计算各层的位置，修复部分 WebKit 环境下立体树被压平、封面露出反面的问题。
- 错页卡片从同一条轮廓生成正反面裁线，阴影固定在折痕。打开薰衣草卡片时，封面的蝴蝶飞离纸面。圣诞邮局的雪橇沿驯鹿朝向飞行。
- 移除水晶球。读完后贺卡合拢，雪景淡入夜空，由 3D 圣诞树的粒子从远处聚合。进入后先询问是否使用手势，跳过或拒绝授权后可轻触连续播放。
- 照片放映独立控制。手势和背景点击不会打断放映，配文留空时只展示照片。
- 在「预览分享」直接点击卡片生成链接或导出文件。新增单文件制作台与解压即用的制作台压缩包，见[本地运行](../README.md#本地运行)。

## 第四季

- 运行时使用 25 张重新生成的 WebP 插图，素材信息见 `assets/img/opt/manifest.json`。
- 首页提供 9 种氛围。雪橇从屏幕外出发，按匀速轨迹飞行，星屑跟随尾部。页面不可见时暂停。
- 信封的正面、折边和封舌共用纸张纹理。打开封舌后才露出贺卡。抽出后同一张纸翻面，桌面绕左边翻动，手机绕上边翻动。
- 制作台按首页氛围、贺卡样式、手写祝福、回忆照片、照片配文、预览分享排列。花环和金鹿各占一个选择，撤去贺卡右下角的主题切换按钮。
- 7 款插画可搭配拱窗镂空、层叠纸雕、圆形浮雕。纸艺选择保存在草稿、只读链接和赠送版 HTML 中。旧版草稿与链接默认使用拱窗镂空。
- 调整球面、粒子和底座的绘制顺序，手机书页随可用高度调整。修正圣诞树工具栏重叠和净屏退出按钮不可点的问题。
- 配文为空时，3D 放映和离线照片模式都隐藏配文框。赠送版 HTML 内嵌 7 张所需插图及用户选择的照片。
- 新增雪橇轨迹、闭合信封、书页折痕、空配文和树界面布局测试。当前验收命令见 [README](../README.md#测试与校验)。

## v2.0.0 · 2026-12-20 — 第二季大改版收官（全流程走查 / 文档 / 截图）

第二季六个 Phase（v1.1.0 首页、v1.2.0 信封拆信、v1.3.0 六套主题与清晰墨迹、v1.4.0 水晶球四幕转场、v1.5.0 照片回忆与艺术字、v1.6.0 制作台与只读分享）全部完成后，本轮做最终总走查、文档与仓库门面收尾。

**新增**

- `tests/walkthrough_season2.py`：第二季 v2.0 收尾走查脚本，以真实 1920×1080 CSS 视口（同源 iframe 包装）顺序走查 17 段——首页 → 信封 → 拆信中段（`waxAt=1900`）→ 贺卡 × 6 主题（`theme=pine/santa/sakura/lavender/frost/noel`）→ 四幕转场 act 2（`zoomAt=1100`）/ act 3（`zoomAt=2000`）→ 到达粒子树（`zoomAt=3300`）→ 树面板 → 回忆空态纸签（`auto=memory`，0 张照片）→ 制作台内容 Tab（`?console=1`）→ `?mode=readonly` 只读预览 → 只读赠礼链接（`?test=1#gift=<payload>`，自定义 sakura 配置，`decodeGift → normalizeGift → applyConfig`）；每段断言 `errors == []`、无横向溢出、阶段 / 就绪 / 主题 / 墨迹对比度 ≥ 7、只读下无编辑能力，并保存 `tests/out/walkthrough/w2-*.png` 与 `report.json`。实测 **17/17 通过**（约 169 秒）。
- `docs/screenshots/` 刷新为第二季 8 张主图（均来自第二季实拍并压缩为 JPEG，每张 ≤ 185 KB）：`01-landing.jpg`（雪夜首页 1920×1080）、`02-envelope.jpg`（火漆信封）、`03-card.jpg`（对开手写贺卡）、`04-globe.jpg`（穿越水晶球 act 3）、`05-tree.jpg`（抵达粒子树）、`06-memory.jpg`（回忆幻灯片第 6 张）、`07-console.jpg`（发送者制作台 1920×1080）、`08-theme-sakura.jpg`（樱粉·樱花树主题封面）；旧 v1.0 四张主图由第二季画面替换，README 顶部预览表同步更新。

**变更（文档）**

- `README.md`：顶部补 v2.0 第二季流程一句话；预览表改为 4×2 共 8 张第二季画面；测试与校验命令加入走查脚本（17 段 / 约 3 分钟）；项目结构补 `tests/walkthrough_season2.py` 与 `docs/design/season-2.md`；`reset=1` 参数说明与实现对齐（同页 URL 显式参数仍生效，但不写回草稿）；已知限制补充导出 HTML 离线验收覆盖范围。
- `docs/design/season-2.md`：走查章节编号由重复的 `## 4.` 整理为 `### 4.1–4.4`，后续章节顺延为 `## 5. 验证方案`、`## 6. 文件结构`、`## 7. 决策记录与取舍`；验证方案补入 1920×1080 全流程走查脚本与结果；只读链接语录还原路径措辞修正为 `decodeGift → normalizeGift → applyConfig`。
- `docs/CHANGELOG.md`：修正 v1.6.0 条目中 `index.html` 体积数字（实际 682,815B → 689,766B，+6,951B / +1.02%，余量 10,234B）。
- 本地文档（不入库）`docs/GitHub小白操作指南.md` §8 只读说明措辞改为「底部的主题切换条和『放入回忆照片』入口也会隐藏」。

**验证**

- `node --test tests/test_card_lib.mjs`：35/35 通过。
- `python3 tests/verify_opening.py -v`：**60/60 通过**（`Ran 60 tests in 1077.853s`，17 分 58 秒，0 失败 / 0 跳过；旧 53 项断言零删除、零弱化，新增 Phase 6 `ConsoleV2Test` 7 项）。
- `python3 tests/walkthrough_season2.py`：17/17 段通过（169s）。
- `python3 scripts/embed_fonts.py --check`（flow 5,108B / joy 34,032B / pencil 35,640B woff2）、`python3 scripts/embed_pencil_font.py --check` 通过；`verify.py index.html` 结构校验通过（粒子配额 4,600 + 31,000 = 35,600，无占位符残留）。
- `index.html` 体积：689,766 B（≤ 700,000 B 红线，余量 10,234 B；本轮未改动 `index.html`）。

**已知遗留（评审 Minor / 后续可做，不阻塞 v2.0）**

- `decodeGift` 解压未设输出上限（恶意 `#gift=` 负载可触发解压膨胀）；建议后续为 `streamBytes` 加 `maxBytes` 并在超大负载时安全失败。
- 制作台导出预览与缩略图的 blob URL 在再次导出 / 关闭抽屉时未主动 `revokeObjectURL`（页面刷新即释放）。
- 首屏显现过程中（进入 card 后约 1.4s 内）用制作台编辑正文可能重播逐行显现；`restartReveal` 分支原为只读链接解码补显现而加。
- 回忆幻灯片 `PINNED` 状态未实现（末张散开后直接回 `IDLE`）；「导出配置 JSON / 导入配置」为规格可选加分项，未实现。
- 全量端到端套件 60 项含大量不稳定的 CDN 等待与像素采样，在高负载主机上约 17–26 分钟且偶有环境型波动（旧用例单独复跑可过）；后续可考虑拆分慢用例或增加内嵌依赖镜像。
- 导出 HTML 离线验收覆盖 `?stage=card&play=1`（照片回忆）与 `?stage=landing`；离线完整开场仪式（landing → 拆信 → 贺卡）与 `file://` 下无 WebGL 组合由联网路径覆盖，未单列端到端断言；`prefers-reduced-motion` 下制作台抽屉动画降级由 CSS 媒体查询保证，未单列断言。

## v1.6.0 · 2026-12-19 — 第二季 Phase 6（发送者制作台 / 只读分享 #gift= 链接 / 赠送版 HTML）

**新增**

- 制作台（`<script id="console-lib">`）：开场页右上角玻璃胶囊入口 `#btnConsole`（静音按钮左侧，`placeBtn` 跟随 `#muteBtn` 定位，`aria-controls="consoleDrawer"` / `aria-expanded`），`E` 键（非输入焦点、无修饰键）与 `?console=1` 打开；右侧抽屉 `#consoleDrawer`（`role="dialog"`、`position:fixed; top:0; right:0; bottom:0; z-index:70`、宽 `min(420px, 34vw)`、深色毛玻璃 + 暖金边、0.32s 滑入；≤700px 移动端底部 88vh 圆角抽屉），遮罩 `#consoleMask` 点击 / `Esc` / 关闭按钮收起（点遮罩不丢草稿）；头部标题「制作台 · 把这张贺卡送出去」+ 副标题「所有内容只保存在你的浏览器里」+ 关闭按钮；5 个 Tab（内容 / 主题 / 照片 / 语录 / 分享，`role=tab`）。只读模式下 `console-lib` 首行即 `return`：不创建任何节点、不绑定 `E`、不暴露 `window.__console`。
- 内容 Tab：收件人 To（≤24 字）、落款 From（≤24 字）、封面烫金短句（≤18 字）、正文 3–9 行（每行 ≤40 字，`{to}` / `{from}` 占位符，空行忽略）、输入旁实时字数计数、增删行（3–9 行边界禁用）、恢复默认文案。
- 主题 Tab：6 张主题卡片（2 列网格；每张为程序化内联 SVG 迷你封面：纸色矩形 + `<use href="#motif-…">` 母题 + 名称 + 主色 / 点缀色两枚圆点，无位图、无 emoji）、松绿卡片内「花环 / 麋鹿」胶囊、说明「封面、内页、信封、火漆与水晶球都会跟着换」；点击即应用并写入草稿（含 `pineMotif`），减弱动效下不播动画。
- 照片 Tab：完全复用 `__memory` 的照片库与压缩链路（不写第二份）；拖拽区（虚线金边，点击选多张）、缩略图网格（序号、尺寸、压缩后大小、上移 / 下移 / 删除、`blob:` 缩略图）、总张数与总大小（如「3 张 · 0.0MB」）、「清空全部照片」内联二次确认（「确定清空全部 N 张回忆照片？此操作不可恢复。」）、超 6 张 / 非图片中文提示、隐私提示「照片只留在本机浏览器，不会上传，也不会进入分享链接」。
- 语录 Tab：回忆幻灯片总开关「树界面播放回忆幻灯片（默认开）」/「关闭后：仅用手势随机祝福（保留 WISHES / HEART_WISHES）」（写 `settings.story`，经 `applyConfig` 即时生效）；每句文本 ≤36 字、关联照片下拉（不配照片 / 照片 1–6）、停留秒数 3–8 步进 0.5、上移 / 下移 / 删除、「＋ 添加一句」/「恢复默认语录」、最多 12 句、合计「共 6 句 · 约 30 秒」。
- 分享 Tab：两张对比卡片（只读链接「打开即看 · 不含照片 · 对方看到文字版回忆」/ 赠送版 HTML「含照片 · 完全只读 · 可离线打开 · 仪式完整」）+ 强制说明（「分享链接不含照片……链接和导出文件都是只读的，收件人不能改内容。」）+ 「生成只读分享链接」「复制链接」「预览只读效果」「导出赠送版 HTML（含照片）」「预览赠送版 HTML」「重置全部」（内联二次确认，可勾选同时清空照片，默认不勾）。
- 草稿与合并顺序：`localStorage` key `xmas-console-v1`，结构 `{v:2, to, from, title, lines, theme, pineMotif, quotes:[{x,p,s}], settings:{story, sound}}`；`CardLib.normalizeDraft / normalizeQuotes / mergeConfig / readUrlConfig / toGift / normalizeGift / encodeGift / decodeGift` 纯函数；合并顺序 **gift 只读 > URL 显式参数（to / from / theme，首屏生效并写回草稿）> localStorage 草稿 > 默认值**；`?reset=1` 清草稿；卡片下方旧主题芯片点选也会把当前生效配置写回草稿（`persistThemeDraft`）。编辑 120ms 防抖（`applyNow` → `OP.cfg.set(cfg, {animate:true})` + 写草稿），不重播当前阶段动画、不跳阶段。
- 只读链接：`{v:2, t, pm, to, from, ti, l, q:[{x,p,s}], o:{story,sound}}` → UTF-8 → `CompressionStream('deflate-raw')`（不可用回退无压缩）→ base64url（`- _`，去 `=`）→ `location.origin + location.pathname + '#gift=<payload>'`，不带任何 query / 可编辑参数；URL > 1800 字符时显示「链接较长（N 字符），建议改用「导出赠送版 HTML」」但仍允许生成；生成后自动全选并尝试 `navigator.clipboard.writeText`，先立即给出「请按 Ctrl/⌘ + C 手动复制（链接已全选）」，剪贴板异步成功后再改为「已复制链接」。
- 赠送版 HTML：`exportHTML()` 克隆 `document.documentElement` → `cleanClone`（移除 `[data-console]`、`#zoomPortal`、`#test-result`、`#readonlyBar`、外链 `script[src]`、`link[rel="preload"]`；`<html>` 去 class/style；`body.className='mode-opening'`；`#opening` 复位 `data-state="landing"` 并去 class / data-theme / style；`#cardBook.book`、`#envelopeStage` / `#cardStage` / `.envelope` / `.page` / `.to-line` / `.env-liner` / `#coverArt` / `#pageSeal` 去运行期状态类与内联样式；清空 `#cardCopy`、`#starLayer / #pineBack / #reflectLayer / #pineFg / #reflectGroup`、`#app`、`#memCaptionInner / #memLines`，`#memRImg` 去 src/style；`#treeFallback` 复位 hidden；`#muteBtn` 文案 / aria 复位；`#ballHint` 去 class / style 回到「轻触水晶球」；`#wish*` 清空并去 `show`；回忆层各节点去 `on/show/cur/zoom/err/done/lit`）→ `<head>` 末尾注入 `<meta name="xmas-gift" content="1">` 与 `<script id="gift-config" type="application/json">`（`toGift` 配置 + `photos:[{w,h,src:"data:image/jpeg;base64,…"}]`，照片由压缩后 blob 在本机 Canvas 重编码：长边 ≤ 1280、JPEG 0.78，超 6MB 自动降质重试并记 `lowered`）→ `Blob` 下载 `圣诞贺卡-给{to}.html`（文件名清洗非法字符）；导出提示「已导出：圣诞贺卡-给小明.html · 含 2 张照片 · 约 860KB（照片 39KB，质量 0.78）」+「预览赠送版 HTML」。
- 只读判定与行为：`#gift=` 片段（`source:'link'`）/ `meta[name="xmas-gift"]` 或 `#gift-config`（`source:'html'`）/ `?mode=readonly`（`source:'query'`）；只读下不渲染 `#btnConsole / #consoleDrawer / #consoleMask`、`window.__console` 为 `undefined`、`E` 无效、`#cardActions` 主题条与 `#btnMemoryPhotos` / 空态「放入回忆照片」隐藏、不读写 `localStorage` 草稿、不打开 IndexedDB、忽略 URL `to/from/theme/paper/console/auto`（`stage / mute / seed / test` 仍可用于调试）；`?mode=readonly` 顶部 `#readonlyBar[role=status]`「只读预览：收件人看到的样子」+「知道了」可关闭；正式链接与导出 HTML 不显示任何技术提示条。导出 HTML 内嵌照片在启动时由 dataURL 转 `blob:` 喂给 `__memory`（验收用 `?play=1` 调 `__memory.play()` 进入 EXHIBIT）。
- 调试 / 参数：`window.__console {open(tab), close(), toggle(), tabs(), setTab(), draft(), raw(), apply(), syncDraft(), shareLink({copy}), exportHTML(), reset({photos}), debug(), lastExport}`、`window.__opening.cfg.get()/set()`、`debug()` 新增 `readonly / source / console{open,tab,editable} / copy`、`window.__XMAS_READONLY__ / __XMAS_SOURCE__ / __XMAS_BOOT_CFG__ / __XMAS_APPLIED_CFG__ / __XMAS_GIFT__`；参数 `console=1`、`ctab=`、`mode=readonly`、`reset=1`、`auto=console` 与 `auto=console-<剧本>`（`tests/console_driver.js` 的 Phase 6 自动化剧本）。只读链接解码渲染后若 `PencilRenderer.updateLines` 中断了 `renderCard` 的显现调度会自动 `restartReveal()`（只读链接铅笔字仍逐行显现，水晶球提示 8/8）；`memory-lib` 启动读取 `__XMAS_APPLIED_CFG__`（无则回退 `__XMAS_BOOT_CFG__`）以恢复链接里的语录与 `settings.story`。

**变更**

- `index.html` 体积：682,815B → 689,766B（+6,951B，+1.02%），低于 700,000B 红线（余量 10,234B）：在新增 `console-lib`、只读样式与脚本钩子的同时，清理已评审稳定块中的冗余注释与行首缩进（保留 `/*FONTS_V2_BEGIN*/` / `/*FONTS_V2_END*/` / `/*PENCIL_FONT_BEGIN*/` / `/*PENCIL_FONT_END*/` 标记与 CRLF）；`scripts/embed_fonts.py --check` 与 `scripts/embed_pencil_font.py --check` 通过。
- 普通模式下点旧主题芯片切主题后写回草稿（不丢用户选择）；`copyShare` 先同步给出确定的手动复制提示；`exportHTML` 额外清理 `#ballHint.show.done`、`#coverArt / #pageSeal.theme-enter` 等运行期状态。
- 回归修复：`#btnConsole` 补上点击监听（点击可重新打开并保留上次 Tab）；只读链接铅笔字显现调度；只读链接语录 / 故事开关恢复。
- 验收钩子稳定化：`?auto=wish` 固定选择第 4 条长句心愿（仅点击瞬间以 `Math.random` 桩 `0.25` → `floor(0.25×14)=3`）并在显示时立即 `transition:none; opacity:1`（仅测试钩子路径，不影响生产）。原因：原随机选句的 14 条心愿中有 4 条仅 14–15 字，艺术字亮像素占比约 0.018–0.0197，落在旧断言 `v2-wish-font bright > 0.02` 的阈值边缘（Phase 5 报告已记 0.0172 偶发一次），Phase 6 全量两次复跑该项均因此失败（0.0197 / 0.0199）；固定长句后 `bright ≈ 0.099`（两行），旧断言与阈值未改。

**测试**

- `tests/test_card_lib.mjs` 新增 9 项（共 35 项，约 0.3s，35/35 通过）：导出接口齐全与 `DEFAULT_DRAFT` 默认形状、`normalizeDraft` 截断 / 空行 / 非法回退、`normalizeQuotes`（3–8 步进 0.5 / 照片号 1–6 / 空文本回退）、`mergeConfig` 合并顺序、`readUrlConfig` 只取显式参数、`toGift / normalizeGift` 往返与 1/0 标志位、`encodeGift / decodeGift` 压缩往返（长文案压缩后 < 原始 75%）、无压缩回退与截断 / 非法负载安全失败、缺少 `CompressionStream` 的环境回退无压缩且可解码。
- `tests/verify_opening.py` 新增 `ConsoleV2Test` 7 项（共 60 项，既有 53 项断言全部保留并通过）：`test_console_entry_tabs_and_defaults`、`test_console_edit_persist_and_merge_order`、`test_console_photos_tab_reuses_memory`、`test_share_link_and_export_html`、`test_readonly_link_mode_and_normal_regression`、`test_exported_html_offline_file`、`test_console_and_readonly_screenshots`；`tests/console_driver.js` 为无头验收驱动（`?test=1&auto=console-<剧本>` 时注入，生产不加载）；分享场景只启动一次无头 Chrome（`_share_run` 缓存）供链接 / 导出 / 离线 / 截图用例复用。
最终代码全量 **60/60 通过**（`Ran 60 tests in 1541.030s`，25 分 41 秒，≤ 26 分钟预算）；前 3 次中间复跑为 58/60、59/60、58/60，失败项均为旧用例的环境型偶发（unpkg 延迟下的 3.5s 兜底竞态、`test_memory_slideshow_storyboard` 的 `colors ≤ 40` 抓帧漂移、以及 `auto=wish` 随机短句压线 `bright > 0.02`——最后一项已通过固定长句钩子消除），单独复跑均通过。
- 截图（`tests/out/`，不入库）：`v2-console-content.png`、`v2-console-theme.png`、`v2-console-photos.png`、`v2-console-quotes.png`、`v2-console-share.png`（1440×900）、`v2-console-content-1920.png`（1920×1080）、`v2-console-mobile.png`（390×844）、`v2-readonly.png`、`v2-readonly-card.png`。

## v1.5.0 · 2026-12-19 — 第二季 Phase 5（照片导入 / 粒子回忆幻灯片 / 语录艺术字）

**新增**

- 照片导入与本地压缩（`<script id="memory-lib">` + 树界面 `#memoryLayer`）：`<input id="memoryFile" type="file" accept="image/*" multiple>` 与整页拖拽（`#memDrop` 拖拽提示层）；`createImageBitmap(file, {imageOrientation:'from-image'})` 读取（按 EXIF Orientation 自动转向）→ Canvas 压缩长边 ≤ 1600、JPEG 0.82（压缩结果 > 600KB 时改 0.78 重试，`retried:true`）→ 128px 缩略图（JPEG 0.75）→ 透明 PNG 铺白底 `#F7F3EA`。最多 6 张（第 7 张提示「最多只能放 6 张回忆照片」）、单张 ≤ 16MB（超出提示「超过 16MB」）、非图片文件中文提示「只能放入图片文件」；记录 `{id, name, type, w, h, aspect, blob, thumb, addedAt, bytes, thumbBytes, quality, retried}`。
- 隐私（H4）：照片只存在内存与 IndexedDB（库 `xmas-memories` → store `photos`，`keyPath:'id'`），刷新自动恢复、删除 / 清空同步删库；不上传、不写 `localStorage`、不进入 Git。`memory-lib` 的审核网络探针**仅在 `?test=1` 时启用**：包装并统计所有 `fetch / XMLHttpRequest / sendBeacon / 表单提交 / WebSocket`，`debug().memory.net` 暴露 `uploads / external / recorded / fetch / xhr / beacon / form / ws` 供验收断言无任何图片上传（生产路径不启用探针、不改写任何网络 API，照片只走本机 Canvas 与 IndexedDB）。
- 回忆语录与时长：默认 6 句 `DEFAULT_MEMORY_STORY`（「那天的风很轻，你笑起来比雪还亮。」等），每句纯文本渲染并经 `storyText()` 清洗、按字符截断到 36 字；`clampSeconds()` 把每张停留时长夹到 3–8 秒（默认 5 秒）；`buildStory(n, quotes, seconds)` 按照片数配对（0 张时 `photoIndex:-1`），`__memory.setQuotes / setSeconds / story()` 供制作台与控制台使用。
- 粒子回忆幻灯片（树模块 `THREE.Points`，14,000 粒 + 尾迹 / 光点着色）：照片重要性采样 `samplePhotoTargets(imageData, n, seed, opts)`（256×256 采样，亮部概率高 + 均匀采样 ≥ 25%（`uniformRatio:0.34`）+ 边缘 8%（`edgeRatio:0.08`）暖金轮廓光 `rgb(233,176,…)` 邻域混合，颜色 ×1.12 提亮，全程 `mulberry32(seed)`）。状态机 `IDLE → RELEASING(1.1s 粒子向照片聚合，云团旋转) → EXHIBIT(停留 seconds 秒，实体照片淡入 + 相框流光 + 配文逐字显现) → RETURNING(0.5s 粒子散开，末张 1.5s 飞回圣诞树) → 下一张 RELEASING / IDLE`；6 张总时长约 40 秒。单张居中放大，2 张左右分列，3 张 -2.6 / 0 / +2.6 弧形，4–6 张 2×3 弧形展位（相机坐标系，按视口自适应）。
- 幻灯片交互：张手 ≥ 0.5s / 空格 / 「看回忆」按钮（`#btnMemoryPlay`）/ `__memory.play()` 触发；握拳 / Esc / `#memBack` / `xm:replay-card` 随时中止回 `IDLE`；触发冷却 2.6s（冷却内重入被拒并记录 `lastReject:'cooldown'`）；放映中点击照片热区 `#memHit` 切换 1.25× 放大 / 还原、`#memNext` 下一张、`#memBack` 返回。状态条（`#memoryBar`）显示「正在放映 N/6」与进度；配文纸签 `#memCaption` 按照片位置自适应（优先单行、超出 1 行逐级减字号，最小 14px），使用 `Christmas Joy` 艺术字。
- 空态与单张：0 张照片时放映主题纸签（`#memoryEmpty`：圣诞花环 + 6 句回忆语录逐句显现 + 「放入回忆照片」按钮 + 隐私提示），不触发粒子聚合；1 张照片居中放大且语录只取第 1 句。
- 降级（H7）：`prefers-reduced-motion` 下不使用粒子飞散与相机运动，改用静态拍立得卡片（`#memCard`：白边相框 + 真实缩略图 + 配文）按虚拟时钟逐张停留，粒子数为 0、3D 云团与实体均不显示。
- 语录艺术字：新增开源字体 **ZCOOL KuaiLe（站酷快乐体）**，`@font-face` 家族名 `"Christmas Joy"`，子集 373 字（默认 6 句回忆语录、心愿语录、ASCII 与常见姓氏，字符表 `assets/fonts/subset-chars-joy.txt`），woff2 34,032B / base64 45,376B（≤ 80KB），许可 `assets/fonts/OFL-ZCOOLKuaiLe.txt`（SIL OFL 1.1）；缺字回退 `"Kaiti SC","STKaiti","KaiTi","Songti SC",serif`（不回退黑体 / sans）。应用于 `.wish .zh`、`#textLayer .tl1/.tl3/.tl4/.tl5`、回忆配文、状态条与空态纸签；`--joy` CSS 变量统一引用。
- 可调试 / 自动化钩子：`window.__memory = {MAX, photos(), getPhoto(id), story(), addFiles, addBlob, remove(id), clear(), play({by}), stop(), next(), isPlaying(), state(), setQuotes(), setSeconds(), freezeAt(phase, frac, index), debug()}`、`window.__memHook`（测试逐帧/阶段回调）、`window.__memStage`（冻结与同步，供 `freezeAt` 定格 `release / dwell / return / home` 四个相位）、`memory:changed` 事件；`__opening.debug()` 新增 `memory{ready, dbOk, restored, count, max, importing, lastMessage, lastMessages, lastError, items[], limits, net, theme}`、`slideshow{state, index, total, progress, mode, label, zoom, entityZoom, reduced, domCards, frozen, particles, cooldownRemaining, lastReject, caption{text, total, shown, step, font, fontSize, rect}, hotspot, barRect, emptyOn, emptyAddRect, trace[], ops[]}`、`story[]`、`stage`；`?test=1` 的 `#test-result` 同步写入 `memory` 与 `memTest`。URL 新增 `?debug=1`（调试 HUD 显示幻灯片状态 / 模式 / 进度 / 张数）、`?auto=memory`（500ms 后调用 `__memory.play()`：0 张走空态纸签，有照片走粒子幻灯片）、`?auto=memory-*` 与 `?auto=wish`（自动化验收驱动，用于记忆流程与心愿艺术字截图）。

**变更**

- 心愿浮层与题字层换用 `Christmas Joy` 艺术字（去掉旧宋体 / 黑体回退）；回忆配文纸签在 `#memCaption` 隐藏态下临时参与布局测量，再按纸签宽度与视口高度定字号，保证桌面两行内、390px 移动端单行不出现「欢。」孤行。
- `tests/memory_driver.js` 新增（无头验收驱动）：程序化 Canvas 生成示例照片（竖图 900×1600、超宽 3000×800、大图 4000×3000、透明 PNG 600、EXIF Orientation=6 JPEG、普通 1200×900、非图片 txt），通过 `DataTransfer` 注入 `#memoryFile` 或拖拽事件；同时驱动 `memory-facts / memory-reload-import / memory-reloaded / memory-fixtures / memory-fixtures-play / memory-one-play / memory-reduced-play` 等自动化剧本与字体探针。
- `index.html` 瘦身：压缩脚本内联代码的行首缩进与冗余空白（保持 CRLF 与字面量 / 模板字符串原样），**714,387B → 678,897B（−35,490B，−5.0%）**，低于 700KB 上限并为 Phase 6 留出约 21KB 余量；Phase 1–4 逻辑与既有钩子未改动。

**测试**

- `tests/test_card_lib.mjs` 新增 6 项（共 26 项，全过，约 0.3s）：`MEMORY_LIMITS / 默认语录`、`storyText` 截断 36 字与 `clampSeconds` 3–8 秒、`buildStory` 0/1/3/6 张配对与自定义语录、`fitLongSide ≤ 1600` 与 `memoryFrameAspect`、`memoryLayout` 1–6 张布局规则与移动端收拢、`samplePhotoTargets` 同种子一致 / 均匀采样 ≥ 25% / 边缘暖金 / ×1.12 提亮。
- `tests/verify_opening.py` 新增 `MemoryV2Test` 5 项（共 52 项）：`test_memory_fonts_and_import`（三款字体 `document.fonts.check` 与元素计算样式、生僻字回退楷体非 sans、子集字符表与 OFL 许可、字体脚本 `--check`、导入 6 张后的尺寸 / 缩略图 / 质量 / 重试 / EXIF 转向 / 提示、第 7 张与 16MB 与 txt 被拒、拖拽导入、IndexedDB 就绪、网络零上传）、`test_memory_reload_persistence`（刷新恢复 6 张逐项一致、删 1 剩 5、清空归 0）、`test_memory_slideshow_storyboard`（聚合 / 首张 / 散开 / 第二张 / 第 6 张 2×3 布局 / 末张回树 / 归 IDLE 各定格状态、trace 轨迹、7 张截图与像素断言、6 帧故事板 `v2-memory-frames.png`）、`test_memory_interactions_and_empty`（1.25× 放大还原、下一张、空格、返回、握拳中止、张手 ≥0.5s、冷却内重入无效、0 张空态纸签与逐句显现）、`test_memory_one_reduced_mobile_and_wish`（1 张居中单句、reduced-motion 静态卡片、390×844 不横向溢出、心愿艺术字与调试 HUD）；旧 47 项断言未删改。
- 截图（`tests/out/`，不入库）：`v2-memory-0.png`（聚合中段）、`v2-memory-1.png`（首张停留）、`v2-memory-2.png`（第二张）、`v2-memory-6.png`（第 6 张 / 6 张布局）、`v2-memory-return.png`、`v2-memory-home.png`（末张散开）、`v2-memory-tree.png`（回树）、`v2-memory-frames.png`（3×2 故事板 2176×908）、`v2-memory-empty.png`、`v2-memory-reduced.png`、`v2-memory-mobile.png`、`v2-wish-font.png`。

**评审修复（2026-12-19，紧随 Phase 5 提交 `dd117f9`）**

- **I1 相框 / 投影被照片遮挡**：`MemStage` 投影 `C` 放大到 `1.22×` 并后移 `(.015,-.075,-.05)`（更早绘制、`renderOrder 9`，渐变加深 `0.82→0.46→0`）；金框 `G` 随照片外扩 `2·max(.012,.026·a)`（`z=.006`，在照片 `.02` 之后、投影之前），内孔比照片每边大 `0.006`，框带由内亮金沿 + 1px 高光沿 + 2.8s 旋转扫光带（`wave=fract(ang-uTime/2.8)`、`uBeat`，此前被 1.0 照片遮住）组成；`debug().stage` 新增 `frameVisible / frameScale / shadowVisible`（停留首张实测 `frameVisible=true frameScale=1.052 shadowVisible=true`）。像素断言：`v2-memory-1.png` / `v2-memory-6.png` 照片边缘 1–14px 环带暖金像素占比 `0.21 / 0.26`，显著高于 22–40px 背景环 `0.02 / 0.05`。措辞更正：金框 + 高光沿 + 2.8s 扫光（流光）+ 投影此前被照片盖住，现已全部可见（第 1 轮误写为「不实现流光」）。
- **I2 无 WebGL / Three 离线死锁**：`memory-lib` 包装 `__memHook` 记录最近调用时刻，`setInterval(…, 40)` 中若 `__memStage` 未就绪或超过 260ms 未被主循环步进且不在 `IDLE`，自行以 `performance.now()` 调 `__memHook(dt, 0)` 推进（`debug().slideshow.selfDriven` 计数）；修复 0 张空态在 IndexedDB 恢复后因 `g.length && Et()` 不启动播放的问题（改为无条件 `Et()`）；`domCards` 路径的 `RELEASING / EXHIBIT` 支持 `freezeAt` 定格；新增 CSS `body.mem-playing #treeFallback{display:none}` 让离线提示条不遮挡卡片。新增 `?auto=memory-nogpu`：Three.js 离线（unpkg 屏蔽、主树模块不运行、`__memStage` 不存在）时 1 张照片约 8.5s 到 `EXHIBIT`（DOM 拍立得 + 配文 `Christmas Joy` + `particles 0` + `selfDriven 66`），自然播放 `EXHIBIT:0 → RETURNING:0 → IDLE:-1` 并隐藏卡片；0 张空态 6 句逐句走完回 `IDLE`；截图 `v2-memory-nogpu.png`。
- **I3 并发导入突破 6 张**：`addFiles` 增加同步预留计数 `rs`（`g.length+rs>=6` 即按「已满」拒绝并给中文提示「最多只能放 6 张回忆照片」，`try/finally` 释放），decode 后 `push` 前再检查一次。`memory-concurrent` 同时触发两路 `<input type=file>` change（各 4 张）与两路 `addFiles`（各 2 张）：最终恰 6 张、id 互异、提示含「最多只能放 6 张回忆照片，多出的 2 张没有放入」「已放入 2 张回忆照片（6/6）…」、网络零请求。
- **I4 `?storySeconds=` 未文档化**：`README.md` 参数表新增 `storySeconds`（3–8 秒，覆盖回忆每张停留秒数，默认 5.0）、`docs/design/season-2.md` §3.6 与本条同步；`memory-seconds` 用例断言 `?storySeconds=3` → `story[0].seconds=3`，`setSeconds(7) / (2) / (null)` → 7 / 3（夹取下限）/ 5（复位）。
- **顺手修的低成本 Minor**：Minor-1 实体淡入改为线性到 1.0（`(n-.85)/.15`，消除 0.85s 处跳变）；Minor-2 配文纸签与照片下沿间距 `clamp(.06h, 12, 26)` → `clamp(.06h, 24, 36)`（实测 24px，已加断言）；Minor-6 DOM 卡片路径播放时调用 `__memStage.lock(!0)`；Minor-10 `.mem-lines` 最大宽 420→460px、`.mem-line` 加 `text-wrap:balance`（第 6 句由「…惦记的 / 人。」孤字行变一行）；Minor-12 网络探针仅 `?test=1` 启用；Minor-13 驱动脚本仅 `auto` 以 `memory` 开头时注入。未修（记入 `task-5-report.md`）：Minor-3 放大仅放大 cover 裁切、Minor-4 0.9s 节拍未共用、Minor-5 每帧小对象 / `offsetHeight`、Minor-7 部分真实点击与 remove 后刷新未 e2e、Minor-8 四块单行可维护性、Minor-9 其余文档措辞（本次已改 `#memDrop` / 点击 `#memHit`、`stage.mode` 取值、README 补「不做在线完整字体异步加载」）、Minor-11 相册画布常驻内存。
- **测试与截图**（提交 `5d98f7f`）：`tests/test_card_lib.mjs` 26/26（0.3s）；`-k MemoryV2Test` 6/6（77.1s）；全量 `python3 tests/verify_opening.py -v` **53/53 通过，788.526s（约 13 分 08 秒）**（全量第 1 次 51/53：`home5` 定格帧偶发未停住返回 IDLE、并发用例误设「addFiles 必有拒绝」——前者改为对未停住的定格帧单独重探一次，后者改为断言两路 addFiles `added+rejected=4` 且溢出中文提示与总数 6 不变；修复后复跑全绿）；`embed_fonts.py --check`、`embed_pencil_font.py --check` 通过；`index.html` 679,923B（≤ 700KB）。重拍并目检 `v2-memory-1.png`（金框 / 投影 / 配文清晰）、`v2-memory-6.png`、`v2-memory-frames.png`、`v2-memory-empty.png`、`v2-memory-reduced.png`、`v2-memory-mobile.png`，新增 `v2-memory-nogpu.png`（离线拍立得卡片 + 配文，无离线横幅遮挡）。

**评审修复 · 第 2 轮（2026-12-19，紧随 `bd56b40` 的 Fix round 1 复审；提交 `1e82df9`）**

- **Important-R1-1（并发用例提示断言竞态）**：`memory-lib` 的 `rt` 新增 `allMessages[]`——每次导入的汇总消息在 `rt.lastMessages = r` 的同时累计 `rt.allMessages = rt.allMessages.concat(r).slice(-40)`，`debug().memory.allMessages` 暴露；`memory-concurrent` 驱动读取 `allMessages`，并在并发收尾后**顺序** `addFiles([第 7 张])` 记录 `fullTry{count, added, rejected, messages}`。e2e 不再只读被最后完成者覆盖的 `rt.lastMessages`：改为断言 `lastMessages ∪ lastMessage ∪ extra.messages ∪ allMessages` 含「最多只能放 6 张回忆照片」与「多出的」，并确定性断言第 7 张 `added 0 / code ['full'] / 提示含「最多只能放 6 张回忆照片」「多出的 1 张没有放入」/ 数量仍为 6`。
- **Minor-new-1（文档）**：Phase 5 的 H4 行与 README 隐私 / 已知限制改为「网络探针仅在 `?test=1` 时启用；生产路径不启用探针、不改写任何浏览器 API，无上传由代码路径本身保证」；`tests/memory_driver.js` 头注释改为「`?test=1` 且 `auto` 以 `memory` 开头时加载」；`index.html` test-probe 注入处补同义注释。
- **Minor-new-2（I2 边缘缺口）**：自驱定时器条件改为 `rd = !!(stage && stage.ready)`：`IDLE` 直接返回；`rd && now - hvAt < 260` 才跳过；`__memStage` 未就绪时每 40ms 以 `__memHook(now, 1)` 步进（主循环已调用但 stage 未 ready 时也推进，并在 5s / `treeReady+600ms` 后落到 `domCards` 回退；stage 就绪且主循环在跑时不自驱）。`__memHook` 首参在实现内未使用，状态机统一用内部 `i() = performance.now()` 计时。
- **Minor-new-3（文档低估实现）**：统一改为「外扩金框 + 1px 高光沿 + 2.8s 旋转扫光（流光）+ 投影」，删除「不实现流光」措辞（README / 本节 I1 行 / `docs/design/season-2.md` §3.4、§4）。
- **Minor-new-4**：相框像素环带窗口由 4–14px 改为 1–14px（覆盖约 5–6px 的实际框带），背景对照仍 22–40px，阈值不变。
- **测试抗高负载去抖（本轮连跑中暴露并定位）**：① 驱动 `playWithFreeze()` 在 `play()` 之前先等 `__memStage.ready`（最长 45s 无进展才超时）——高负载下 Three.js / WebGL 初始化慢于照片导入时，`play()` 会落到 `domCards` 回退，导致定格帧不是 3D 舞台（第 1 轮 `home5` 偶发 IDLE 与本轮 `dwell5` hotspot=None / `v2-memory-1.png` 截到 DOM 卡片均源于此）；② `waitFor(fn, timeout, label, progress)` 新增进展重置：每次 `progress()` 取值变化即重置计时，`import6 / importGpu / importSec / prePlay / stageReady` 传入导入计数等进展信号，真正卡死才记 `MT.timeouts`；③ 放宽 `MemoryV2Test` 各定格 / 导入探针的虚拟时间预算（如 storyboard 22000–110000 → 110000–185000）与 `memory-nogpu` 轮询 30s→45s；新测试并发池 6→4；④ storyboard 定格帧未命中时的重探条件收紧为「3D 舞台（`stage` 为 dict，EXHIBIT 且有 `hotspot`）+ 目标 state/index + `frozen`」，最多重探 2 次，不改任何断言。
- **测试结果**（提交 `1e82df9`）：`-k test_memory_s` 最终配置**连跑 6 次 6/6 通过**（56.9s / 208.3s / 53.5s / 59.8s / 69.0s / 89.5s，期间主机 load 约 13–20）；全量 `python3 tests/verify_opening.py -v` **53/53 通过，1118.087s（约 18 分 38 秒，当时主机 load≈13–20，无单独重跑）**；`node --test tests/test_card_lib.mjs` 26/26（314.7ms）；`embed_fonts.py --check`、`embed_pencil_font.py --check` 通过；`index.html` 680,187B（≤ 700KB）。
- **未修（记录）**：5.1「点击放大查看完整比例」当时仍为 cover 裁切后的 1.25× 放大（已在下面第 3 轮补齐）；投影由 `stage.shadowVisible` 几何断言覆盖。

**评审修复 · 第 3 轮（2026-12-19，Fix round 2 复审：规格 5.1「点击放大查看完整比例」；提交 211dbb8）**

- **交互（5.1 + 5.2）**：停留（`EXHIBIT`）点击照片进入放大态：`zoom=true`、`zoomFit='full'`，照片放大（`entityZoom≈1.25`）且**完整显示整张照片**（不再 cover 裁切、不拉伸）；再点还原到相框 cover 态（`zoom=false`、`zoomFit='cover'`、尺寸还原）。
- **Three 实体（`MemStage`）**：`showEntity(op, zoom, px, py, fit)` 新增 `fit` 目标 → `W.ent.fit` / `W.fitCur`（约 90ms 平滑）；放大态照片平面 `a×n` 由 cover 展位（`slot.W×slot.H`）平滑过渡到按源图宽高比（`F.map.image.width/height`）在视口内 fit 的基础框 `0.70vw × 0.47vh`（再乘 `zoom≈1.25`）——1440×900 下竖图 900×1600 约 298×530px、超宽 1600×427 约 1255×335px，均居中于原展位中心；纹理 `repeat/offset` 按当前平面宽高比计算，放大态恰为 `repeat=(1,1), offset=(0,0)`（不再 cover 裁切，过渡中保持满铺）；相框 `G` 跟随全比例平面（`uOuter=(a+2c, n+2c)`，`c=max(.012, min(.026a, .03n))`，宽图不再出现厚框），1px 高光沿 + 2.8s 扫光（流光）+ 投影同步适配；舞台新增 `entityRect()`（实体当前屏幕矩形，中心 + 宽高），`slideshow.hotspot` 与配文 `#memCaption` 改由它定位——放大态热区贴合完整照片、配文始终在照片下方并夹在视口 / 底部状态条之上（背景维持 0.55 压暗）。
- **DOM 静态卡片（reduced-motion / 无 WebGL 共用）**：`#memRCard` 播放中可点击（`pointer-events:auto`、`cursor:zoom-in / zoom-out`）；`Vt()` 统一算尺寸——放大态宽 `min(1.25×基准, 0.90vw, 0.66vh×原图比例)`（约 1.25×），`object-fit:contain` 且 `.zoom img{max-height:none}`，保持源图宽高比、无裁切、无 letterbox 黑底；再点还原，切张 / 返回 / 停止自动复位 `.zoom`。
- **可断言状态**：`debug().slideshow` 新增 `zoomFit: 'full' | 'cover'`（`zoom` 原有）；`debug().stage` 新增 `entityFit`（0–1 收敛度）、`entityAspect`（当前实体平面宽高比）、`entityRect{x,y,w,h}`（中心 + 宽高）、`texCrop{rx,ry,ox,oy}`（cover 竖图 `ry≈0.721`、超宽 `rx≈0.278`；放大态 `1,1,0,0`）；`?debug=1` 面板放映行在放大时追加 ` zoom:full`；`__memStage.entityRect()` 新 API。
- **测试（并入 `MemoryV2Test` 现有用例，不新增浏览器启动次数）**：`test_memory_interactions_and_empty` 在 `?memDo=ops` 同一脚本内对第 1 张（竖图 900×1600）与第 2 张（超宽 1600×427）各做「放大前 cover → 点击 → 再点还原」三次快照并断言：`zoomFit` cover/full/cover、`entityZoom` 1.25→1、`stage.entityFit` 0→≥0.99→≤0.02、`stage.entityAspect` 0.78→0.5625→0.78 与 1.04→3.747→1.04（±2%）、`stage.texCrop` `(1,0.721,0,0.139)`→`(1,1,0,0)`→还原、`entityRect` 屏幕宽高比 ≈ 源图 ±2% 且在视口内（宽图左右留边 ≥20px、上不压标题、下不压配文/状态条）、放大态热区贴合完整照片、配文在照片下方且不压底部状态条、还原后尺寸回到放大前（±3% 呼吸幅度）。`test_memory_one_reduced_mobile_and_wish` 的 `memory-reduced-play` 驱动对 `#memRCard` 真实点击两次：断言 `zoom/zoomFit`、`.zoom` 类与 `cursor: zoom-out`、`object-fit: contain`、源图 900×1600、渲染矩形比例 900/1600 ±2%、高度 ≈ 1.25×（±0.12）、整卡在视口内且不压状态条、还原尺寸回基准（±3–4px）；`v2-memory-reduced.png` 改用 `&memAt=dwell:0.5:0` 定格帧（`domCards` 支持 `freezeAt`），不再靠预算撞帧。新增截图 `v2-memory-zoom-tall.png`（竖图放大态）、`v2-memory-zoom-wide.png`（超宽图放大态）并做条带像素断言：竖图放大态顶部/底部条带（cover 时上下各裁掉约 14%）与超宽图放大态左端/右端条带（cover 时只显示中部约 28% 宽度）均为彩色照片像素（`colorful ≥ 0.7、colors ≥ 60、mean ≥ 55`），已目检完整无裁切、不拉伸、不溢出视口。
- **测试结果**（提交 211dbb8）：全量 `python3 tests/verify_opening.py -v` **53/53 通过，1219.117s（约 20 分 19 秒）**（当时主机 load≈9–17+，无超时、无单独重跑）；`node --test tests/test_card_lib.mjs` 26/26；`python3 scripts/embed_fonts.py --check`、`python3 scripts/embed_pencil_font.py --check` 通过；`index.html` 682,395 B（≤ 700,000）。
- **文档**：README「回忆玩法」/ debug 字段 / 覆盖范围 / 截图清单、`docs/design/season-2.md` §3.4·§3.7、`tests/memory_driver.js` 头注释同步为「点击放大 1.25× 并查看完整比例，再点还原」；「投影无独立像素断言」措辞从报告 / CHANGELOG 移除（投影由 `stage.shadowVisible` 几何断言覆盖）；5.1 已满足，第 2 轮「未修」中的该项随之关闭。

**评审修复 · 第 4 轮（2026-12-19，Fix round 2 复审：Important-R2-1 偏置展位放大越界 + Minor-R2-2/3；提交 1e0ce19）**

- **Important-R2-1（偏置展位放大越界）**：全比例 fit 框 `0.70vw × 0.47vh`（×1.25）此前固定挂在展位中心（`H.position = slot.c + 视差`），6 张布局侧列（展位中心偏移 ±277/±288px）的 16:9 横图（半宽 470px）右侧越界约 27–38px、全景约 187–198px，2 张左右列（±213px）/ 1 张偏右（+180px）同理。修法（`MemStage.update`）：fit 期间把实体从原展位平滑缓动到**相机轴上的视口中心并上移 5% 视口高度**给配文留位——`H.position = lerp(slot.c, 相机位置 + 前向×slot.dist + 上向×0.1·dist·tan(fov/2), fitCur)`（相机基向量取 `camera.matrixWorld`，随相机姿态；视差 `px/py` 与呼吸浮动按 `ps = 1 − .62·fitCur` 减弱保留），`fitCur→0` 时平滑回到原偏置展位；相框 `G` / 投影 / 热区 / 配文随 `H.position` 自动重算。`er()`（`__memStage.entityRect`）改为把 `H.position` 经 `camera.matrixWorld` 投影得中心、半径按实际深度 `0.5·innerHeight/(cz·tan(fov/2))` 计算（不再投影 `slot.c`；cover 时随呼吸浮动 ±4.5px，放大态随居中移动）。实测 1440×900 放大态（中心 `(720, ≈405±2)`）：6 张右上 16:9 约 `942×530`、右下全景约 `1253×334`、2 张左列全景 `1261×337`、右列 16:9 `940×529`、1 张偏右全景 `1266×338`——四边安全边距 86–250px、顶部 ≥141px 在标题带下方、中心上移后配文全部落在照片下方且不压底栏；还原后中心回到原偏置展位（x 误差 0px、y ≤8px 为呼吸浮动），宽高回 ±1.1%。
- **Minor-R2-2**：`verify_opening.py` 的 `hit_budget = 26000` / `assertIsNotNone(hit_budget)`（恒真）删除，改为检查 `v2-memory-reduced.png` 存在、> 60KB 且为 1440×900（原像素断言保留）。
- **Minor-R2-3**：README 全量耗时时限由「约 12–19 分钟」改为「约 12–21 分钟（高负载下实测最长约 20 分 19 秒）」。
- **测试（并入 `test_memory_interactions_and_empty`，同一用例/线程池；新增 2 次浏览器启动：`sideops` 探针 + `v2-memory-zoom-side-wide.png` 截图；该用例单跑 20.7s → 28.6s）**：`tests/memory_driver.js` 新增 `land16` fixture（1600×900，`paint` hue 60）、`importPlaySet()`（`?memSet=side6` = `[竖图, 4:3, 16:9, 1:1, EXIF 竖图, 全景]`：index2 右上 16:9、index5 右下全景；`?memSet=side2` = `[全景, 16:9]`）与 `?memDo=sideops` 脚本（6 张侧列 → 清空重注 2 张左右列 → 清空重注 1 张偏右全景，每组真实点击 `#memHit` 两次并记录 Before/In/Out 三段）；`verify_opening.py` 新增 `_assert_safe_rect(rect, margin=8)`，5 组用例逐组断言：放大前 cover 展位中心偏离视口中线 >100px（证明确为偏置展位）→ 放大态 `zoom/zoomFit='full'`、`entityZoom 1.25±0.02`、`entityFit≥0.99`、`entityAspect` ≈ 源图（16:9 或 1600/427）±2%、`texCrop=(1,1,0,0)`、`entityRect` 四边安全边距 ≥8px 且 `y≥80`（标题带下方）、水平居中 `|cx−720|≤6`、中心 `y≈405±8`、屏幕宽高比 ≈ 源图 ±2%、热区同比例并与实体同心（±3px）且在安全区内、配文在照片下方且 `y+h≤H−52`、照片下沿不压底栏 → 再点还原 `zoom=false/zoomFit='cover'`、`entityFit≤0.02`、中心回到放大前偏置展位（x ±3px、y ±14px 含呼吸）、宽高 ±3%。`v2-memory-zoom-side-wide.png`（`?memSet=side6&memDo=zoomside&memIdx=2`，1440×900）像素断言：左右端 160px 条带为彩色照片像素（cover 时左右各裁约 20.7%：`colorful≥0.7、colors≥60、mean≥55`，实测 .96/.94、182/111、132/140）、照片左侧为深色背景（mean<40）、下方配文纸签浅色（mean>150、bright>0.4）。已目检 `v2-memory-zoom-tall/wide/side-wide.png`：完整无裁切、无拉伸、居中不越界、配文在照片下方不压底栏。
- **测试结果**（提交 1e0ce19）：全量 `python3 tests/verify_opening.py -v` **53/53 通过，1038.988s（约 17 分 19 秒）**（主机 load≈7–12，无超时、无单独重跑）；`node --test tests/test_card_lib.mjs` 26/26（309.3ms）；`python3 scripts/embed_fonts.py --check`、`python3 scripts/embed_pencil_font.py --check` 通过；`index.html` 682,815 B（≤ 700,000）。
- **文档**：README 玩法表「点击照片」/ debug 字段 / 覆盖范围 / 截图清单 / 耗时，`docs/design/season-2.md` §3.4·§4·偏差段，`tests/memory_driver.js` 头注释同步「放大态平滑居中到视口中心（上移 5% 给配文留位）、偏置展位放大不越界」。

## v1.4.0 · 2026-12-17 — 第二季 Phase 4（水晶球微缩粒子树 / 球内飘雪 / 四幕走进球转场）

**新增**

- `CardLib.GLOBE` 常量（`size:148`、`treeParticles:7500`、`starParticles:260`、`snow:220`、`bigSnow:10`、`stars:24`、`omega:0.36`、`waveTilt:0.02`、`breath:0.015`、`breathPeriod:5.0`、`reducedAngle:0.6`、`petalColor:'#F6B8CB'`、`petalRatio:0.25`、`fireflyCount:12`、`fireflyColor:'#FFE2A0'`、`snowColor:'#F6FAFF'`、`seed:20261220`）、`CardLib.GLOBE_THEME_EXTRA` 与 `CardLib.globeThemeConfig(key)`：在 `ThemePack[key].globe{skyTop, skyBottom, glow, baseA, baseB, wrap}` 之上叠加主题粒子（pine 雪、santa 余烬 10、sakura 樱粉花瓣 55 = 25% 雪粒子、lavender 萤火暖点 12、frost 冷蓝雪、noel 暖金余烬 14，各配 `snowTint`），非法 key 回退 `pine`。
- `CardLib.globeTreeData({count, starCount, seed})` 纯函数（独立 `mulberry32(seed)`，不扰动主树随机序列）：复刻主树几何配方——9 层枝盘（`Math.max(0.42, coneRadius(t0))` 防轴心亮柱）+ 挂饰彩球 + 暖金光带 + 顶梢束 + 压暗树干 + 地面雪环 —— 输出 `positions / colors / sizes / phases / kinds`（`Float32Array`）与树顶五角星 `starPositions / starColors / starSizes / starPhases` 及 `meta{warm, green, warmRatio, greenRatio, count, starCount}`；同色板 `#0B3D2E→#1E7A46→#37B36B→#5FD98A`，暖黄灯珠 `#FFD27A / #FFC857 / #FFE8A3` 占比 22%–26%（实测 ≈24.3%），绿色 ≈68%，树顶星 `#FFD86B`。导出 `window.CardLib.{GLOBE, globeThemeConfig, globeTreeData}`。
- 球内实时渲染 `Globe` 模块（`<script id="opening-lib">`，紧邻四幕转场）：`#crystalBall` 内新增 `<span class="globe-stage"><canvas id="globeCanvas" width="148" height="148">`（逻辑 148×148 CSS px，backing = `size × min(DPR, 2)` ≤ 296）。WebGL 1 点精灵、每帧 3 次 draw call：背景贴图 quad（主题夜空径向渐变 + 24 静态星点 + 雪地椭圆，`texture2D(uBg, vec2(vUv.x, 1.0-vUv.y))`）→ 静态 `Points`（树 7,500 + 星 260 + 3 个 additive 辉光 sprite，`aKind` 区分灯珠 / 星 / 辉光）→ 动态 `Points`（220 雪 `#F6FAFF` 向下 0.15–0.45·scale/s、±0.25 横漂 + 正弦涡流、10 粒大虚化雪花 α .25、主题特殊粒子 55 花瓣 / 12 萤火 / 10–14 余烬，`updateDynamic(view)` 纯时间函数 + `bufferSubData`，不每帧 new）。顶点着色器统一变换：自转 `x'=x·cos a + z·sin a, z'=-x·sin a + z·cos a`（`a = 0.6 + 0.36·t`，`firstAngle/firstTime` 记录首帧）→ 呼吸 `1 ± 0.015·sin(2πt/5)` → `rotation.z = sin(t·0.5)·0.02` → 俯视 pitch（`PIVOT 0.55 / LIFT 2.4 / CAMZ 26 / HALF_H 7.3 / COT / SNOW_R 6.9 / PX_K 0.42`）→ 透视除法；`aSize 2.0 ≈ 0.84 CSS px @128px backing`。
- 无 WebGL 回退（H7）：`?nowebgl=1` 或 `getContext('webgl')` 返回 null 时 `Globe` 切 `mode:'2d'`，`render2DInto(ctx, …)` 用同一份 `globeTreeData` 数据投影前 7,000 点（颜色分桶 `fillRect`、`lighter` 混合、暖色 α .74 / 冷色 α .27、树顶星与 3 团光晕、雪 α .50），实测 ≈0.78ms/帧；球内与推镜层共用该函数，不回退成多边形 / emoji。
- RAF 生命周期（H8）：`shouldRun() = ok && !paused && !reduced && !hidden && visible && state==='card' && #cardStage.active`；`IntersectionObserver(#crystalBall)` + `visibilitychange` + `onStage()` 驱动，离开 card 立即停；WebGL 主画布渲染耗时 ≈0.03–0.05ms/帧（目标 ≤1.5ms）。`prefers-reduced-motion` 下只渲染固定自转角 0.6 rad 的一帧静态。
- 水晶球 DOM / CSS 重做：`.ball{right:-18px;bottom:-30px;width:148px;height:163px}`（球体直径 74% 按钮宽 ≈109.6px，`globe-stage` 位于 left 13% / top 10% / width 74%），移动端 `#cardBook .ball{right:-10px;bottom:-20px;width:102px;height:112px}`（规格 96–108）；新增 `.ball-halo`（移出 SVG，位于 canvas 之下，径向 `--globe-glow` 30% 透明，避免把球内洗白）、`.ball-shadow`（球底接触阴影）、`.ball-reflection`（底部 1 圈暖光反射）、加强玻璃高光（左上 3 条高光弧 + 右下 2 条环境反光 + 内外亮边，`#ballGlass` 边缘压暗 .58）；hover `scale(1.03) + brightness(1.05)` 且 `.ball-hl` 提亮；`.ball-pulse` 以 `left:9%;top:10.8%;width:82%` 贴合球体；底座保留 `#ballBase / #ballBaseBand` 与 `#ballTrim[data-wrap]` 主题缠饰。
- 四幕「走进球里」转场（3.3s，彻底替换旧 `zoom()` 整球 FLIP 放大 + 闪白）：`ZOOM_TOTAL=3.3`，`ZT={act2:.75, act3:1.55, arrive:2.55, stage:2.75, bloomPeak:2.80, fadeOut:2.95, end:3.30}`，`WORLD_GROW=2.4`，纯函数 `zoomParams(ctx, t)` 统一算出全部画面参数（`act, mx, my, rW, rMask, clipOn, zoom, edge, dim, cardBlur/cardBright/cardSat/cardScale, textOp, auraOp, auraR, sheenOp, sheenRot, glassOp, baseY, stageOp, viewOp, ringOp, bloomOp, snowT`），三次贝塞尔求值 `zoomBezier`：聚焦 `(.22,.8,.24,1)` / 贴近 `(.5,0,.3,1)` / 穿过 `(.55,0,.25,1)`；真实 RAF（`zoomTick`）与 `?zoomAt=<ms>` 定格（`zoomStep(ctx, t, seek)`，不跑 RAF）共用同一时间轴。
  - **Act 1 聚焦 0.00–0.75s**：卡片层 `brightness(.58) saturate(.8) blur(0→5px)`、径向暗角 `rgba(3,7,14,0) 0–18% → rgba(3,7,14,.72) 78%`、球沿 +10px 弧线从 `bw×0.37` 半径平移到视口中心并放大到 `min(0.15·min(vw,vh),150)`、香槟金焦点光环 0→.9（半径 球+10%→20%）、卡片文字淡到 0.15。
  - **Act 2 贴近玻璃 0.75–1.55s**：球到 `min(0.26·min(vw,vh),260)`（52vmin 封顶 520 直径），推镜层 `zoomPaintWorld` 按 `pxs = clamp(round(rW·2),148,1400)` 调 `Globe.viewAt(baseTime+t, zoom, pxs)` 取景（zoom 1→1.32）并由临时第二 WebGL 上下文 `renderZoomer(view, pxs)`（px 量化 64 台阶 256–1400）`drawImage` 到全屏 2D 推镜层（`dprZ = min(devicePixelRatio, 2, sqrt(3.6e6/(vw·vh)))`）保持清晰，`edge=1` 时外缘径向淡出（r·0.70→r·0.99）；镜面高光弧 `.zoom-sheen`（conic-gradient）0.85–1.45s 由 -60° 滑到 +70°，峰值 .55；卡片 `scale→.93`、`blur 5→10px`、`brightness .5→.38`；克隆玻璃层 `.zoom-glass` 的 `.ball-base` 下滑（`baseY × Hb×0.66`）。
  - **Act 3 穿过球面 1.55–2.55s**：`.zoom-frame` 以 `clip-path: circle(Rpx at 50% 50%)`（同时写 `webkitClipPath`）从球半径扩到 `max(vw,vh)×1.08`（1.0s `cubic-bezier(.55,0,.25,1)`）；玻璃门框 `.zoom-ring` 外发光金白 + 内阴影 + 色散随 R 外扩（border 8→4px 变细）；遮罩后是持续放大（`zoom` up to ×2.4）的球内世界与加速迎面飞来的雪（`snowT = 1.55 + u + 2.75u²`，另用固定种子 `mulberry32(0x5A0F5EED)` 叠 76 个径向散开的迎面雪点，2.55 后 0.32s 淡出），不黑屏；不克隆正在跑 WebGL 的 canvas。
  - **Act 4 抵达树世界 2.55–3.30s**：2.55s 遮罩全屏，球内树与主树 0.40s 交叉溶解；主树经 `window.__treeBridge.freezeArrival(angleAt(baseTime+t), 0)` 对齐与球内树相同的 `treeRoot.rotation.y` 相位且不点亮；2.75s `setStage('tree')` 并派发 `xm:enter-tree`（主树 3.4s 自下而上点亮接管，`arrivalAngle` 延续）；暖金 bloom `rgba(255,246,226,.92) → rgba(255,208,130,.55) 34% → transparent 72%`，opacity 0→.5→0，峰值 2.80s；2.95–3.30s 淡出归零并清理 DOM（`finishZoom` → `zoomDone=true; zooming=false; zoomAct=0; portalNodes=0`）。Act 4 雪速 6.5/s 延续，`edge` 在 2.55 后归 0 与主树融合。
  - 兜底与清理（H13）：`zoomLater(...stage+0.04s, end+0.08s)` 定时兜底；`cancelZoom() / replayCard()` 清理 RAF / 定时器 / portal、恢复 `#cardBook` filter 与 transform、恢复文字节点 opacity、`Globe.releaseZoomer()`（`WEBGL_lose_context`）、`Globe.st.zoom=1`、`clearArrival()`；`zooming` 锁保留，连点 `zoomCount` 只 +1；`prefers-reduced-motion` 仅 `.zoom-reduced` 暖金柔光，0.16s 切树、0.36s 收尾，无遮罩推进与缩放。
- 主树抵达对齐接口（树模块）：顶点着色器新增 `uniform float uArrive`（`vLit = max(vLit, uArrive*isTree)`；题字 `textArrive = clamp(uArrive*1.6, 0, 1)` 以 0.32→1.0 亮度随 `uLit` 淡入，不抢亮）；`window.__treeBridge = {alignArrival(angle), freezeArrival(angle, lit), clearArrival(), state()}`；`arrivalFreeze` 存在时冻结 `treeRoot.rotation.y` 并以 `1 - smoothstep(0, 0.92, uLit)` 驱动 `uArrive`；`xm:enter-tree` 监听先清 `arrivalFreeze` 再 `playLightUp()`，`xm:replay-card` 调 `clearArrival()`。
- 调试 / 测试钩子：`debug()` 新增 `zoomAct`（1–4，结束 / 未开始为 0）与 `globe{webgl, mode, ok, running, paused, treeParticles, starParticles, snow, bigSnow, stars, size, angle, time, firstAngle, firstTime, zoom, frames, avgMs, backPx, dpr, reduced, stage, zoomer, errors, theme, skyTop, skyBottom, glow, wrap, particles, petals, fireflies, embers, snowColor, snowTint, petalColor, fireflyColor, omega, reducedAngle, seed}`；`window.__opening.zoomAt(ms)`；URL 新增 `?zoomAt=<ms>`（仅 `stage=card`，页面就绪 900ms 后定格到指定毫秒）、`?nowebgl=1`（强制 Canvas 2D 回退），`?auto=` 新增 `ball-replay-ball`（进入树 → 点 `#btnReplayCard` → 再点水晶球，`zoomCount=2`）；`?auto=ball` / `ball-double` 走真实 RAF 时间轴。

**变更**

- 删除旧 `.ball-tree` 三层三角树（`#ballTier1/2/3`、`#ballStar`、`#ballStarGlow`）与静态 6 点 `.ball-snow` 及其 CSS 动画（`ballTwinkle` 等），球内树 / 雪改由 `#globeCanvas` 实时绘制；SVG 仅保留球体底色占位、玻璃层（`#ballGlass / #ballSpherClip` 高光弧与亮边）与底座。
- 水晶球按钮由 ≈84px 放大到 148×163（移动端 ≈82 → 102×112，落在规格 96–108）；球体可见直径 ≈62 → 109.6px，球心 (50%, 48%)、球径 74% 按钮宽（`themeInfo.ballRect` 仍为按钮盒几何）；`.card-actions` 等避让规则不变，主题条可见右缘与「球体可见左缘 = 按钮 x + 0.13·宽」仍保持 ≥4px 间隙（1440：1037.2 vs 1042.2；390：见测试）。
- `applyBallTheme(t)` 末尾调用 `Globe.setTheme(t.key)` 重建球内夜空贴图与动态粒子；`setStage(next)` 末尾调用 `Globe.onStage(next)`；`init` 中 `bindPaperUi()` 后调用 `Globe.init()`。
- 旧推镜层 `#zoomPortal .zoom-ball / .zoom-flash` 样式与 `ensureZoomPortal / cloneBallSvg / teardownZoomPortal` 旧实现整体替换为 `.zoom-frame / .zoom-dim / .zoom-stage / .zoom-view / .zoom-canvas / .zoom-glass / .zoom-sheen / .zoom-aura / .zoom-ring / .zoom-bloom / .zoom-reduced`；`reduced-motion` 下旧 `.zoom-flash` CSS 规则删除（改由 RAF 写 opacity）。
- `tests/verify_opening.py`：`run_shot` 不再在截图前 `unlink()` 旧文件（改为 mtime 校验新文件已写出），避免沙箱对批量删除的拦截。

**测试**

- `tests/test_card_lib.mjs` 新增 2 项（共 20 项，全过，约 0.22s）：`Phase 4：GLOBE 常量与 globeThemeConfig 六主题`（常量逐值、6 主题与 ThemePack.globe 一致、sakura petals 55/220 = 25%、lavender fireflies 12、noel embers 14、santa embers 10、非法回退 pine）、`Phase 4：globeTreeData 7,500 粒微缩粒子树`（count 7500 / star 260、数组长度、warmRatio ∈ [.22,.26] 且逐粒一致、greenRatio ≥ .55、y ∈ [-7.2, 5.2]、r ≤ 5.3、星点范围、颜色 0..1、kinds 一致、同种子复现 / 不同种子不同、count 边界 100–9000、starCount 0）。
- `tests/verify_opening.py` 新增 `GlobeZoomV2Test` 4 项（共 47 项，全过，约 11 分钟）：`test_globe_running_and_theme_linkage`（WebGL / 模式 / 7,500 粒 / 220 雪 / 10 大雪花 / 24 星 / 148 尺寸 / backPx ≤ 296 / frames 持续 / angle 首帧与当前不同且按 ω 推进 / 6 主题切换联动与 4 个不同夜空）、`test_zoom_four_acts_storyboard`（`?zoomAt` 12 帧逐幕 `zoomAct` 1→2→3→4→0、2.8s 起 `state==='tree'`、12 帧互异 + 800–1700ms 帧中心在球上 + 3×4 故事板 `v2-zoom-frames.png`）、`test_zoom_live_reentry_fallback_and_reduced`（`auto=ball` 终态干净且复制渲染器已释放、`ball-double` 只 +1、`ball-replay-ball` 二次进入 `zoomCount=2`、`nowebgl=1` 回退为 `2d` 仍自转并可走完转场、离线转场完成且 `#treeFallback` 显示、reduced 固定角 0.6 / 不跑 RAF / 转场快速完成）、`test_globe_visual_closeup_and_themes`（7 张 1440×900 截图 + 球内圆形区域像素统计：pine 绿 / 暖黄像素与亮方差、sakura 粉色花瓣、6 主题互异、`nowebgl` 画面非空、3× 特写 `v2-globe-closeup.png`）。
- 旧用例断言方式调整（未删断言 / 未删用例）：`MobileReducedSafetyTest.test_mobile_viewport` 水晶球宽度 `78–93 → 96–108`（Phase 4 移动端按钮 102×112）；`ThemeV2Test._assert_theme_state` 与移动端主题条避让改用「球体可见左缘 = 按钮盒 x + 0.13·宽」（按钮盒含透明留白，不再等同于球体本身）；`GlobeZoomV2Test` 的 `angle` 自转断言改为同页「首帧 → 当前」比较（无头虚拟时间下两次独立探针可能落在同一帧）。旧 43 项全部通过。
- 截图（`tests/out/`，不入库）：`v2-globe-closeup.png`（324×324，3× 特写）、`v2-globe-{pine,santa,sakura,lavender,frost,noel}.png`、`v2-globe-nowebgl.png`、`v2-zoom-020/050/080/110/140/170/200/230/260/280/300/330.png`、`v2-zoom-frames.png`（2176×1824，3×4 故事板）。
- `scripts/embed_fonts.py --check`、`scripts/embed_pencil_font.py --check` 通过；`index.html` ≈ 583KB（596,906B ≤ 700KB）；无 `console.log / TODO / alert(`。

**评审修复（2026-12-17，紧随 Phase 4 提交 `b13cb18`）**

- **I1 转场去重影**：`zoomParams` 新增 `ballOp`（转场启动即 0，推镜层 `#zoomPortal` 成为唯一视觉主体），`zoomApply` 把 `#crystalBall` 内联 `opacity` 写成 `ballOp`（`transition:none`），原右下角球在 Act 1–4 全程隐藏；`zoomRestoreCard()`（正常结束 / `cancelZoom` / `replayCard`）清空内联 `opacity / transition` 并 `zoomReduceClear()` 恢复原球显示。
- **I2 重看恢复自转**：`Globe.onStage('card')` 清 `paused=false`（reduced 下补画静态帧并 `sync()`）；`Globe.st` 记录 `runAngle / runTime / runFrames / runCount` 与 `angleLog`，`start()` 累加 `runCount`，`debug().globe` 回显；新增 `?auto=ball-replay`（进入树后 4100ms 只点 `#btnReplayCard`）。实测回到卡面后 `runCount=2`、`frames > runFrames`、`angle` 按 ω=0.36 继续推进、`paused=false`。
- **I3 共享生成器**：`<script id="card-lib">` 新增 `CardLib.TREE_RECIPE_PALETTE` 与 `CardLib.treeRecipe(env)`（`makeTreeRecipe({R, rand, palette, mini})`）：主树（`buildTreeParticles / buildTopStar`）与球内 `globeTreeData` 共用同一份形状 / 颜色纯函数（颜色为线性工作空间三色组，复刻 three r160）；主树只传 THEME 色相，缺省几何常量用 `Object.assign({}, TREE_RECIPE_PALETTE, e.palette)` 合并（修复只传颜色时 `TIERS=undefined` 导致 `themeStats` 异常的回归）；`mini:true` 仅改三处微缩（树干 `r ≥ 0.24` 且色 ×0.58、顶梢束、枝盘 `RR ≥ 0.42`）。主树输出不变：`lightCount 31000`、`beadCount 7822`、`greenCount 19653`（`beadRatio 0.2523 / greenRatio 0.6340`），与重构前逐粒比对 40000 粒 `maxDiff 0`。
- **I4 热区 / 主题条遮挡**：`.ball` 改 `pointer-events:none`，新增 `.ball .globe-stage{pointer-events:auto;cursor:pointer}` 让命中区收缩到球体圆形（74% 按钮宽）；新增窄桌面 / 矮视口规则 `@media (min-width:861px) and (max-width:960px), (min-width:861px) and (max-height:623px){ .card-actions{margin-right:100px;padding-right:12px} }`；900 宽实测重叠 10.7px → `vis 700 ≤ sphereLeft 721.1`；`themeInfo.chips[]` 新增 `rect / hitOk / hitName`（`elementFromPoint(芯片中心)` 命中自身），`debug()` 新增 `ballHitOk / ballHitName`。
- **M1 reduced-motion 真交叉淡入**：`ZOOM_REDUCE = {glow: 0.20, end: 0.35}`；`zoomReduceCross(p)` 写 `#opening` `opacity 1-p` 与 `#app` `opacity p`（`p = smoothstep(t/0.35)`、`transition:none !important`），`.zoom-reduced` 暖金柔光 `0.5·sin(π·t/0.20)` 0.20s 达峰 0.5 后归零；0.35s 调 `finishZoom()`，`zoomRestoreCard()` 调 `zoomReduceClear()`；不再走遮罩推进与缩放。实测 100/200/300ms `cross{opening 0.802/0.394/0.055, app 0.198/0.606/0.945, glow 0.5/0/0}`，400ms 收尾归零。
- **M2 debug 回显真实数据**：`Globe.info()` 的 `snow / bigSnow / stars / size` 改为实际数组长度与像素尺寸（实测 `snow 220 / bigSnow 10 / stars 24 / size 148`）；`?zoomAt` 上限按实现同步为 0–3400（README 同步）。
- **测试**：`tests/test_card_lib.mjs` 第 20 项扩充 `CardLib.treeRecipe` 断言（色板合并缺省几何常量 `[9.6,-4.8,4.5,9]`、`mini false`、3000 粒坐标/颜色有限、暖 20–30% / 绿 ≥0.55），20/20 通过；`tests/verify_opening.py` 47 项：两次全量均 46 ok + 1 ERROR（唯一 ERROR 为 Phase 3 截图用例 `test_theme_v2_screenshots` 的无头 Chrome 截图 60s 超时，当时主机 10 核 load avg 33–90，属环境负载；代码与测试未变，单独重跑 42.9s 通过）；全量耗时 914s / 1163s（高负载下，正常约 11–12 分钟）。新增/受影响用例全部通过：`GlobeZoomV2Test` 4/4、`CrystalZoomReplayTest` 4/4、`MobileReducedSafetyTest` 7/7、`ThemeV2Test` 3/4 + 截图项单跑通过。`ThemeV2Test` 断言主题条可见右缘 ≤ 球体热区左缘并对每个可见芯片与球心做 `elementFromPoint` 命中断言；`GlobeZoomV2Test` 故事板各帧断言 `ballOpacity===0 / ballInlineOpacity==='0'`、终态清空；live 用例重写为 14 个并发探针（新增 `ball-replay` 重看恢复自转断言、reduced 100/200/300/400ms 交叉淡入断言）。旧用例仅调整断言口径，未删断言。
- **截图重拍并目检**：`v2-zoom-020…330.png`、`v2-zoom-frames.png`（3×4 故事板全程仅中心一颗球，无重影）、`v2-globe-closeup.png`、`v2-globe-{pine,santa,sakura,lavender,frost,noel,nowebgl}.png`、`v2-theme-*-inside.png`（主题条 6 芯片完整露出于球左侧）。


**复审修复（2026-12-17，Fix round 1 re-review · I5 + m11）**

- **I5 降级交叉淡入真正包含卡片层**：降级 `zoom()` 在 t=0 不再 `setStage('tree')`——交叉期间阶段保持 `card`，`#cardStage` 维持 `display:flex`，卡片本体与水晶球随 `#opening`（1→0）一起淡出、主树 `#app`（0→1）淡入（`zoomReduceCross(p)`，`p = smoothstep(t/0.35)`，`!important` + `transition:none`）；0.2s 暖金柔光峰值 0.5 不变。走完 0.35s 才在 `finishZoom()` 里先 `zoomReduceCross(1)` 钉到终点（opening 0 / app 1），再 `setStage('tree')`（`xm:enter-tree` 主树点亮接管、`#cardStage` 此刻才 `display:none`），随后 `zoomRestoreCard()` / `zoomReduceClear()` 清内联覆盖并加 `zoom-settled`。中途取消（`cancelZoom` / `replayCard`，此时阶段仍为 card）清内联覆盖后卡片立即恢复可见；`zooming` 锁与 `zoomLater` 兜底定时器沿用。
- **debug 真实卡片可见性**：`debug().cross` 新增 `card`（`#opening × #cardBook × #cardStage` 计算 opacity 乘积）、`cardShow`、`cardDisplay`、`cardActive`。
- **m11 截图超时容错**：`tests/verify_opening.py` 的 `_invoke_chrome` 单次超时下限 60s → 90s（可用 `VERIFY_CHROME_TIMEOUT_S` 覆盖），超时后换全新临时 profile 自动重试 1 次（两次都超时才报错，不降低断言强度）。
- **测试**：`GlobeZoomV2Test.test_zoom_live_reentry_fallback_and_reduced` 的 `rm_at100/200/300/400` 改为断言真实卡片可见性：100/200/300ms 阶段仍 `card`、无 `mode-tree`、`cardActive=True`、`cardDisplay='flex'`、`cross.cardShow=True`、`ballOpacity=1`、`cross.card≈cross.opening` 且 `card+app≈1`、柔光 0.5→0；400ms 才 `state=tree`、`mode-tree`、`cardDisplay='none'`、`cardShow=False`、`card=0`、`zoomDone=True`、`portalNodes=0`、`opening=0 / app=1`；真实时间轴 `rm_ball` 终态同样断言卡片层隐藏。
- **证据（probe）**：reduced `zoomAt=100ms` → `{state card, cardActive true, cross{opening .802, app .198, glow .5, card .802, cardShow true, cardDisplay flex}, ballOpacity 1, zoomAct 0, globe.running false, angle .6}`；`200ms` `{.394/.606/0, card .394}`；`300ms` `{.055/.945/0, card .055}`；`400ms` `{state tree, zooming false, zoomDone true, body "mode-tree zoom-settled", cross{opening 0, app 1, glow 0, card 0, cardShow false, cardDisplay none}, portalNodes 0}`；`auto=ball` 终态同 400ms。另抓 reduced `zoomAt=100/200/400` 截图目检：100ms 暖金柔光下整张贺卡（含水晶球与 6 主题芯片）仍完整可见且略暗，200ms 卡片约 40% 透明叠在主树上（真交叉溶解），400ms 只剩主树（临时图已删）。
- **测试结果**：`node --test tests/test_card_lib.mjs` 20/20；`python3 tests/verify_opening.py -v` 47 项全过（`Ran 47 tests in 777.727s` → `OK`，约 13 分钟，当次主机 load avg ~7–27）；`embed_fonts.py --check`、`embed_pencil_font.py --check` 通过；`index.html` 599,455B（≤700KB，CRLF）；无 `console.log / TODO / alert(`。


**复审修复（2026-12-17，Fix round 2 re-review · I6 + m13）**

- **I6 降级路径主树「亮→暗→重新点亮」闪回**：降级 `zoom()` 在 `zoomReduceCross(0)` 之前调用 `window.__treeBridge.freezeArrival(Globe.angleAt(0) = 0.6rad, 0)`——0–0.35s 淡入的主树改为「抵达全亮待命」（`uLit=0 / uArrive=1 / frozen=true`，着色器 `vLit=max(vLit,uArrive*isTree)` 整树全亮、题字 0.32 渐入），与正常四幕 2.55s 抵达态同一套交接；`finishZoom → setStage('tree') → xm:enter-tree` 时主树模块监听器检测 `prefers-reduced-motion`：不再 `playLightUp()` 重跑 3.4s 自下而上点亮波，而是把 `litStartAt` 推到过去（`lightProgress` 恒 1）、`uLit=1 / uArrive=0 / arriveActive=false`，主树保持全亮（手动「重播点亮」仍可触发）；`cancelZoom` 原有 `clearArrival()` 保留。
- **降级收尾过渡竞态**：`zoomReduceClear()` 先移除 `opacity / visibility / pointer-events` 并保留内联 `transition:none!important`，80ms 后再移除 `transition`（避免「opacity 0→1」与 `transition-property:all`（降低动效下 0.01ms）落在同一次样式变更里触发无意义 CSS 过渡，无头虚拟时间停在预算末尾时把 `#app` 计算 opacity 读成 0）；正常四幕路径无这些内联属性直接跳过；新一轮 `zoomReduceCross` 会取消待执行的清理。
- **调试可观测性（m13）**：`debug()` 新增 `treeBridge`（`__treeBridge.state()`：`arriveActive / frozen / lit / arrive / angle`）与 `treeLit / treeArrive / treeBright`（`treeBright = max(uLit, uArrive)` 树体有效亮度系数）；`#test-probe` 同步写 `treeBridge`。`?zoomAt=<ms>` 新增可选 `zoomAtDelay=<ms>`（0–20000，默认 900，页面加载 5s 后再定格）；`?auto=` 新增 `ball-late`（5000ms 才点球）。
- **测试**：`GlobeZoomV2Test.test_zoom_live_reentry_fallback_and_reduced` 新增 4 个延迟探针（`rm_late330/360/700` = `zoomAtDelay=5000`、`rm_late_ball` = `auto=ball-late`，并发池 14→18 个探针）并断言：330ms 仍 `card`、`cardActive`、`treeBridge{frozen True, arriveActive True, lit 0, arrive 1}`、`treeBright 1.0`；360/700ms `state tree / zoomDone / cardDisplay none / portalNodes 0 / treeBridge{frozen False, arriveActive False, lit 1, arrive 0}`、`treeBright 1.0`；`treeBright(330) ≤ treeBright(360) ≤ treeBright(700)` 且 `uLit` 单调上升（无 1→0 回落）；`auto=ball-late` 终态 `lit 1 / arrive 0 / arriveActive False / treeBright 1.0`。
- **证据**：延迟 5000ms 的 reduced `?zoomAt` 探针 `330ms → {state card, cross{opening .009, app .991, card .009, cardShow true}, treeBridge{arriveActive true, frozen true, lit 0, arrive 1, angle 0.6}, treeBright 1}`；`360ms → {state tree, zoomDone true, cross{opening 0, app 1, cardDisplay none}, treeBridge{arriveActive false, frozen false, lit 1, arrive 0}, treeBright 1}`；`700ms` 同 360（`lit 1`，无点亮波回落）；`auto=ball-late` 终态 `lit 1 / arriveActive false / treeBright 1`。截图（`zoomAtDelay=5000`，150/300/360/420/700ms，临时图已删）：150ms 暖金柔光下整卡 + 水晶球可见、主树隐约；300ms 卡片 5% 余量叠在**全亮**主树前；360/420ms 主树全亮且亮度一致、无暗底闪回与重新点亮波。
- **测试结果**：`node --test tests/test_card_lib.mjs` 20/20；`python3 tests/verify_opening.py -v` 47 项全过（`Ran 47 tests in 898.696s` → `OK`，约 15 分钟，当次主机 load avg ~6–25）；修复后先单跑 `GlobeZoomV2Test.test_zoom_live_reentry_fallback_and_reduced` 通过（40.2s）；`embed_fonts.py --check`、`embed_pencil_font.py --check` 通过；`index.html` 604,084B（≤700KB，CRLF）；无 `console.log / TODO / alert(`。

## v1.3.0 · 2026-12-17 — 第二季 Phase 3（6 套贺卡主题 / 封面 + 内页同主题 / 清晰墨迹）

**新增**

- `ThemePack` 六套主题（`pine` 松绿·圣诞花环、`santa` 绯红·圣诞老人、`sakura` 樱粉·樱花树、`lavender` 薰紫·薰衣草、`frost` 霜蓝·雪夜麋鹿、`noel` 暖金·烛光铃铛），字段 `key, name, en, paper, paperEdge, paperDeep, ink, inkSoft, accent, accent2, gold, highlight, motif, pattern, border, giftPalette, globe{skyTop, skyBottom, glow, baseA, baseB, wrap}, sealImprint`，作为封面 / 内页 / 信封内衬 / 火漆压纹 / 水晶球 / 主题芯片的单一取色来源；`CardLib.resolveTheme({theme, paper, motif, pineMotif})` 返回合并后的主题（含 `swatch / customPaper / motif / pattern / ink / inkSoft / contrast / inkSoftContrast`），`CardLib.contrastRatio`、`CardLib.deriveInk`（对比度 < 7 / 4.5 时按 5% 步长修正）对外暴露。
- 主题矢量资产：`<svg id="themeDefs">` 内 7 个 `<symbol viewBox="0 0 200 200">` 母题（`motif-wreath` 20 冬青叶 + 11 红果 + 2 松果 + 缎带蝴蝶结、`motif-pine-reindeer` 麋鹿、`motif-santa` 红帽白绒球 / 白眉白须 / 红袍金扣黑腰带 / 礼袋、`motif-sakura` 深褐树干 + 30 朵三阶粉五瓣花 + 10 落瓣、`motif-lavender` 7 枝紫穗 + 细叶 + 金绳蝴蝶结、`motif-frost` 回首麋鹿覆雪鹿角 + 红金围巾 + 雪花、`motif-noel` 金铃铛一对 + 烛台烛火 + 松枝）与 6 套 `<pattern>` 底纹（`holly-dots / snow-star / sakura-paper / lavender-sprig / frost-crystal / noel-stars`，透明度 .10–.16）；随机均走固定种子 `mulberry32(THEME_ART_SEED)`，零外链图片、零位图、零 emoji。
- 封面（`.card-cover`）：纸底 + 底纹（`mix-blend-mode:multiply`）+ 距边 18–22px 双线金框（外 1.6px、内 .8px）+ 四角角花（依主题为冬青 / 星 / 花瓣 / 薰衣草 / 雪 / 铃铛）+ 左侧中央核心母题（中心 x≈32.8%、y≈49%，高约封面 46%–52%，`<use>` 放大 1.16×）+ 右侧烫金 `Merry Christmas`（`var(--gold)`、字距 .14em、压凹暗影）+ `for {to}` 纯文本（≤24 字超长自动缩字号 / 两行）+ 三边主题彩带（`#border`：`ribbon-stars / fur-candy / vine-petals / sprig-stars / frost-snow / noel-bells`，3.6px 丝带 + 1.2px 金线 + 主题小饰）+ 雪地线与 4 个礼盒（`giftPalette` + 金缎带蝴蝶结）；封面与内页根节点写入相同的 `data-theme / data-motif / data-pattern`。
- 内页：左页圆形母题印章 `#pageSeal`（复用同一 `<use href="#motif-…">`）+ 四角角花 `#pageCornersLeft / #pageCornersRight` + `To {to}`（移除旧金线雪夜小屋插画）；右页 7 行手写正文 + 角花 + 金框 + 底纹；保留 `#cardCopy / .pencil-line / #cardActions / #crystalBall / #ballHint`。主色全部改走 `#opening` 上的 CSS 变量（`--paper / --paper-edge / --paper-deep / --ink / --ink-soft / --accent / --accent2 / --gold / --highlight / --pencil / --globe-*`）。
- 主题芯片 `#cardActions`：6 个圆形母题图标（桌面 26px + 中文名 12px；≤700px 只留 28px 圆形图标，中文名隐藏并保留 `title` / `aria-label`），选中态金圈 + 放大 1.08 + 内阴影 + `aria-pressed`；横向可滚动（`overflow-x:auto; scrollbar-width:none`，隐藏滚动条），← / → / Home / End 方向键循环切换且焦点跟随（roving `tabindex`）；点击 `Chime.play('wax')`；切换时 0.35s 交叉淡入（新母题 `.theme-enter` `scale .96→1`、纸色 0.4s 过渡），`prefers-reduced-motion` 下直接落定。桌面 1440 下 6 个芯片完整显示且右缘 < 水晶球；窄平板（701–860px）主题条收窄 92px；≤700px 主题条右缘收在球左侧（`margin-right:68px`）并自动横向滚动使选中芯片可见，不遮文字与水晶球。
- 联动：信封内衬由 `accent2`（相对亮度 > .30 时改用 `accent`）经 `darkenHex` 派生三停靠点渐变 + 主题金纹（`t.gold`）+ 暗金描边（`gold×0.64`）；火漆压纹按 `sealImprint` 切换（雪花 / 星 / 樱花 / 薰衣草穗 / 麋鹿头 / 铃铛，双层错位 + 凹点）；水晶球光晕 `globe.glow`、球内夜空 `[lighten(skyTop,.16), skyTop, skyBottom]`、底座 `[baseA, mix, baseB]` 与 `globe.wrap` 缠饰（`#ballTrim[data-wrap]` 内联 SVG 6–22 个形状）。
- 清晰墨迹（`PencilRenderer` 改写）：正文 `ink = ThemePack.ink`、数值 alpha 1.0（去掉旧 `pencilAlpha 0.68` 整体压灰）；逻辑字号 +8%（`to` ×1.12、称呼行与首行 ×1.10），行高 `clamp(21–23px)` / `line-height:1.78`；逐字漂移 ±0.8px、旋转 ±1.2°、笔画粗细 0.85–1.15，基础笔画 `clamp(fontPx×0.115, 2.4, 3.0)`（称呼 / 落款 / 首行 ×1.1）；颗粒与飞白强度减半（噪声 ≤12%、飞白 6 条 alpha .14–.28）；高光 / 阴影层 + `multiply` 叠墨（落款用 `inkSoft`）；逐行 160ms（首行 160ms 起）/ 0.55s 淡入上移 4px，保留 `.pencil-line.revealed / .done` 与 `hintAfterReveal`；`pencilStats` 新增 `avgAlpha`（实测 ≈ 0.63）。
- 接口：`window.ThemePack`（6 key）；`CardLib.contrastRatio / deriveInk / resolveTheme / resolveParams`（新增 `theme / motif / mode / console / reset / debug`）；`window.__opening.theme = {keys, list, current, set, setPineMotif, setPaper}`；H5 兼容：`?paper=ivory→pine、cream→noel、sage→pine、blush→sakura、mist→frost`，`?theme=` 优先于 `?paper=`，自定义 `#RRGGBB` 作纸色覆盖（`swatch:'custom'`，以 pine 派生并自动算 ≥ 7:1 墨色），`?motif=reindeer` 仅对 pine 生效，`?auto=swatch-<key> / theme-<key> / theme-reindeer / theme-next / theme-prev`。
- 调试：`debug()` 新增 `motif / pattern / ink / inkSoft / contrast / inkSoftContrast / themeInfo`（`themeInfo` 含 `key, swatch, customPaper, motif, pattern, border, sealImprint, paper*, accent*, gold, highlight, coverMotif/Pattern, insideMotif/Pattern, coverArtSymbol, sealSymbol, coverPatternFill, pagePatternFill, chips[], actions{clientW, scrollW, scrollLeft, rect, visibleRight, overflowX, scrollbarWidth}, chipsRight, ballRect, chipFocused, nameShown, vars{…}, liner{stops, gold, border}, ball{skyStops, baseStops, glow, trimWrap, trimShapes}, waxImprint, animating, lastAnimate, lastEnterApplied, switchCount, pineMotif`）；旧字段语义保留：`swatch` → 主题 key（自定义纸色为 `'custom'`）、`paper` → 当前纸色 hex、`pencil` → 当前墨色 hex、`theme` → 当前主题 key、`wax.imprintTheme` → 压纹所属主题。

**变更**

- 默认外观由旧象牙米白 + 灰铅笔改为 `pine` 松绿主题 + 深绿清晰墨迹；旧 `paper` 预设不再一一对应原纸色（按上表映射到主题）。
- 直达 / 重看的逐行显现 `start 200→160`、提示等待 `420→240`（行间仍 160ms），`#cardBook.ball-done .ball{transition:none}` 恢复为取消全部过渡（Phase 2 改为 `transition:opacity 0s` 后运行中的 opacity 过渡不受影响，无头虚拟时间下水晶球会停在中途）。
- 封底（`.card-cover` 纸背）保持小烫金 `Merry Christmas`；封面翻页仍为绕左书脊 `rotateY 0→-168°`（`.cover-open` 后 `rotateY(-168deg); opacity:0; visibility:hidden`），`?stage=card` 直达与重看直接 `.cover-open`。
- 移动端 `.card-actions` 改为 `margin-right:68px; padding:4px 10px 4px 8px`（原 84px 右内边距不能阻止 `overflow-x:auto` 的内容在容器右缘被裁切到水晶球上方）。

**测试**

- `tests/test_card_lib.mjs` 新增 8 项（共 18 项，全过）：ThemePack 6 套字段完整性 / 规范表逐值、`contrastRatio` 参考公式与边界、`deriveInk` 6 主题对比度 ≥ 7 / ≥ 4.5 与修正步长、`resolveTheme` pine 双母题、旧 `paper` 映射与 `theme` 优先、自定义 `#RRGGBB`、`resolveParams` 新参数、`sanitizeText` 24 / 36 / 40 字边界。
- `tests/verify_opening.py` 新增 `ThemeV2Test` 4 项（共 43 项，全过，约 8.6 分钟）：`test_theme_default_pine_and_dom`、`test_theme_six_switch_and_linkage`、`test_theme_keyboard_reduced_motion_and_mobile`、`test_theme_v2_screenshots`（14 张截图 + 墨迹像素对比度 ≥ 7 断言）；原有 39 项全部保持通过（仅按新语义同步 8 处旧断言期望值，未删断言或用例）。
- 截图（`tests/out/`，不入库）：`v2-theme-{pine,santa,sakura,lavender,frost,noel}-{cover,inside}.png`、`v2-theme-pine-reindeer.png`、`v2-theme-pine-mobile.png`、`v2-theme-noel-mobile.png`、`v2-ink-closeup.png`。

## v1.2.0 · 2026-12-17 — 第二季 Phase 2（信封纸感 / 红金内衬 / 不规则火漆 / 2.8s 连贯拆信时间线）

**新增**

- 信封材质与结构：奶油白斜向渐变（`#FBF6EA → #F4ECDA → #EDE2CC`）叠 `feTurbulence` 纸纹与斜向细纤维，`#envFolds` 内 22 条随机短纤维（`mulberry32(20261219)`）、3 组明暗双边折线、金线描边、内高光与底部压暗、四角磨损；右下小邮票（齿孔边 + 砖红底金雪花）与圆形邮戳、左上 2 条淡金地址线；`.env-liner` 封盖内侧砖红渐变（`#A8322A → #9C2C25 → #8E241E`）铺 28×28 金色雪花/星点纹（`#E9C27A`、透明度 .84）与 1.5px `#7A5716` 暗金线，随封盖 `rotateX` 翻转；`.card-sheet` 预插于信封内，闭合时只露顶部约 15.2%–15.7%（规格 12%–16%），封盖翻开时上抽露出更多卡面并在抽卡阶段淡出退场。
- 不规则火漆（替换原正圆 + 圆形光环）：`mulberry32(20261217)` 生成 16 个低频半径采样点（`0.84R–1.06R`）加 3 处蜡泪（2 点 / 5 点半 / 9 点方向），共 19 点经 Catmull-Rom 转 19 段三次贝塞尔闭合路径；主体径向渐变 `#E8705E 0% → #C8402F 42% → #A52C21 78% → #7C1B14 100%`，描边 `#7E1A15` 1.2px，叠内阴影、熔蜡亮边（.955 缩放）、弧形高光、反光点与 3 枚蜡泪高光；`.wax-seal` 无 border / border-radius，`.wax-pulse` 改为沿不规则轮廓的柔光晕（blur 7px、2.6s 呼吸，无描边）；压纹主题预埋 `WAX_IMPRINT_BY_THEME`（`pine→snowflake`、`santa→star`、`sakura→sakura`、`lavender→lavender`、`frost→reindeer`、`noel→bell`），默认松绿压雪花，双层错位（暗刻 + 高光）+ 3 个随机凹点（`mulberry32(20261218)`）；拆开反馈为 4 条亮裂缝（双层描边）+ 9 片 `aria-hidden` 蜡屑（沿中心向外抛射 22–46px、旋转 ±95–215°、重力下落、0.55s 缩至 0.2 并淡出），主体 0.2s 缩至 0.85 淡出，保留 `Chime.play('wax')`。
- 2.8s 连贯拆信时间线（桌面 2.8s / ≤700px 2.6s / `prefers-reduced-motion` 0.35s 交叉淡入）：废弃 `envelopeStage.out` 硬切，改由 `#opening.tl-run` 上的 CSS 动画 + `setTimeout` 状态机（阶段标记 0 / 120 / 550 / 1250 / 1450 / 2350ms，收尾 2800 / 2600 / 350ms）驱动。0.00–0.28s 火漆裂散；0.12–0.72s 封盖 `rotateX 0 → -172°`（0.6s `cubic-bezier(.62,.02,.28,1)`，封盖投影 10px → 0）；0.55–1.25s 卡片抽出居中（`translateY 110px → 0`、`scale .86 → 1`、`rotate 2.5° → 0`，阴影 `0 18px 30px → 0 40px 70px`），信封同步后退（`translateY 10 → 14px`、`scale 1 → .9`、`brightness(.68) blur(1.6px)`、`opacity → 0`），舞台背景压暗到 `rgba(4,9,18,.52)`、场景 `brightness(.52) blur(2px) saturate(.88)`；1.25–1.45s 落定呼吸（`scale 1 → 1.008 → 1`）；1.45–2.35s 封面 `.card-cover` 绕左书脊 `rotateY 0 → -168°`（`perspective:1800px`、`backface-visibility:hidden`，纸背小烫金 “Merry Christmas” 位于书脊侧），内页从 `scale .95 / rotateY +6° / opacity .82` 回正，`#cardBook::after` 书脊阴影与封面扫光（≤.12）同步；2.35s 起内页铅笔字按现有 180ms 节奏逐行显现，2.55s 起 `#crystalBall` 淡入，`#ballHint` 仍等全部文字显现后出现；2.8s `cardStage.classList.add('ready')` 并切入 `state === 'card'`。`openWax()` 期间 `envelopeBusy = true` 拦截重复点击；`replayCard()` / `setStage()` 清理全部定时器与临时类。
- `#cardBook` 拆为 `.card-cover`（松绿主题纸 + 纸纹 + 压凹金框 + 花环占位母题 + 烫金 “Merry Christmas” + `for {to}`）与 `.card-inside`（原 `.page.left` / `.page.right` 与 `#cardCopy`、`#cardActions`、`#crystalBall`、`#ballHint` 原样保留）；`?stage=card` 与「重看贺卡」封面保持已翻开（`.cover-open`）不重播翻盖。
- 调试接口：`debug()` 新增 `envelopeBusy`、`envelope`（`timeline / phase / elapsed / total / busy / openCount / seek / reduced / coverRotateY / coverOpacity / coverVisible / coverOpen / coverRect / coverBackface / cardScale / cardTranslateY / cardRotateZ / cardOpacity / insideScale / insideRotateY / insideOpacity / envelopeOpacity / envelopeFilter / envelopeScale / envelopeTranslateY / flapRotateX / backdropOpacity / sceneFilter / sheetRatio / ballOpacity / ballIn / fibers / folds / foldLights / stamp / postmark / address / hasLiner / hasSheet / linerStops / linerPatternShapes / linerPatternStroke / linerPatternOpacity / linerBorder / tlRun / tlReduce / coverTo` 等）、`wax`（`outlinePoints / samplePoints / rMin / rMax / radiusRatio / bbox / hasDrips / drips / dripMarks / dripDirs / imprint / imprintTheme / imprintPaths / pocks / crackPaths / shards / shardsAria / cracksAria / outlinePath / curveCount / circleOutlines / borderWidth / borderRadius / pulseBorderStyle / pulseBorderWidth / pulseRadius / pulseAnim / outlineFill / outlineStroke / colorStops / rect`）、`theme`、`portalNodes`；新增 `?waxAt=<ms>`（仅 `stage=envelope`，暂停时间线全部 CSS 动画并定位到指定毫秒，供无头确定性抓帧）与 `auto=wax-double`。

**变更**

- 拆信不再硬切弹入：`enterEnvelope` / `enterCard` 改为时间线收尾交接（`fromTimeline` 路径直接 `ready` + `.ball-in`），铅笔字显现许可扩展为 `state === 'card' || (timelineActive && timelineReveal)`；`.ball` 可见性由 `#cardStage.ready .ball` 改为 `#cardBook.ball-in .ball`，并在 `.ball-in` 650ms 后追加 `.ball-done` 取消过渡，保证无头虚拟时间下水晶球不透明度确定性到位。
- `prefers-reduced-motion`：拆信降级为 0.35s 交叉淡入（隐藏封盖 / `.card-sheet` / 火漆 / 封面，内页直接显示，水晶球直接就位）；其余推镜、翻页、首页动效保持原降级。
- 移动端 ≤700px：拆信时间线 2.6s（`--tl:.9286`），封面与卡片宽 `min(88vw,420px)`，无横向溢出。

**测试**

- `tests/verify_opening.py` 新增 `EnvelopeWaxV2Test` 6 项（共 39 项）：`test_envelope_wax_static`（火漆轮廓点数 / 蜡泪方向 / 半径比 / 渐变色标 / 无圆形 border / 主题压纹 / 裂缝与蜡屑 / 纸纤维与折线 / 内衬渐变与暗金线 / 预露比例）、`test_unseal_timeline_frames`（0.1 / 0.35 / 0.6 / 0.9 / 1.2 / 1.35 / 1.5 / 1.9 / 2.2 / 2.5 / 2.8s 逐帧锚定）、`test_timeline_end_state_and_non_reentry`、`test_stage_card_replay_and_reduced`、`test_mobile_timeline_layout`、`test_v2_screenshots`。
- 原有 33 项端到端用例全部保持通过（未删除或放宽任何旧断言）；`tests/test_card_lib.mjs` 10 项、`scripts/embed_fonts.py --check`、`scripts/embed_pencil_font.py --check` 通过。

## v1.1.1 · 2026-12-17 — 首页评审修复（移动端前景与月光路径 / 离场暂停 / 缰绳随动）

**修复**

- 移动端前景松树：改为「两侧 5–7 棵剪影」——横向偏置取可见宽比例（屏幕 x = 0.022 / 0.075 / 0.130 × 视口宽，左右各 3 棵），树高按可见宽收缩（390 宽约为桌面一半）；四视口下松树均只占左右两缘、不进入中央 50%，390×844 下村庄、湖面倒影与月光路径不再被遮挡。
- 移动端月光路径：月亮屏幕位置先算出、再反算 diorama 局部 x（`landingLayout.moonLocalX` 桌面 1280、390 宽约 548），`buildMoonPath` 的 22 段光条与光柱始终位于月亮正下方；去掉 0.72 尺寸系数，光条屏幕等效宽 24–94px、高 2.2–4.4px（对齐规格 24–90 × 2–4px）。
- 离开首页暂停首页专属 RAF：`applyStageMotion` 改为仅 `landing` 且页面可见时启动雪 / 浮尘 / 流星 Canvas 与圣诞老人，进入 `envelope` / `card` / `tree` 或 `visibilitychange` 隐藏即暂停（Canvas 保留最后一帧静态雪），回到 `landing` 再恢复；`debug().scene` 新增 `rafRunning`、`santaRunning`、`dpr`。
- 缰绳随鹿头联动：`SantaFlight` 每帧按两只鹿头的实际位置（含鹿头 ±4° 转动与身体起伏）重写 4 条 `.rein` 的二次贝塞尔 `d`，控制点下垂 5–9px 并随步态做 ±6° 摆动（四段相位错开）；`debug().santaJoints` 新增 `reinA`–`reinD`。
- 圣诞老人与雪橇同起伏：`.santa-body / .santa-arm / .santa-beard`、三节围巾、礼袋与礼物盒的纵向位置统一叠加 `-sleighBob`，不再与雪橇错位；`pointAt`、腿部角度与围巾 / 礼物常量改为复用对象与模块常量，去掉死常量与每帧临时对象。
- 清理：`data-part="bridge"` 与 `data-part="lamp"` 只保留外层一层；`scripts/embed_fonts.py` 删除未使用的 `for_embed` 形参。

**测试**

- `tests/verify_opening.py` 新增 `test_landing_pause_offstage`（共 33 项）：断言 `envelope` / `card` / `tree` 下 `scene.rafRunning === false`、`scene.santaRunning === false` 且 `snowFrames` 不再增长；布局用例补充前景松树「两侧且不进入中央 50%」与移动端不遮湖面上半断言，并收紧按钮 / 标题纵向容差；圣诞老人用例补充 `reinA`–`reinD` 幅度与 `.rein` 的 `d` 随时刻变化断言；字体幂等改用临时副本 + `--target` 验证（不写仓库 `index.html`）；场景用例改断言 SnowField 实际 dpr 写法与 `scene.dpr`。
- README：URL 参数表补 `santaAt`，字体脚本注明 `pip install fonttools brotli`，测试数 33 项、约 5 分钟。

## v1.1.0 · 2026-12-17 — 第二季首页（艺术流字 / 七层背景 / 湖面反射 / 圣诞老人关节）

**新增**

- 标题艺术字：开源字体 Zhi Mang Xing（志莽行书，SIL OFL 1.1）子集化为约 5 KB woff2 内嵌，`@font-face` 家族名 `"Christmas Flow"`；标题拆为逐字 `span`（保留整句 `aria-label`），金渐变经 `background-clip: text` 裁剪在字形内部并沿笔画流动（`titleFlow` 5.2s），每字叠 `::after` 同字高光（`charGlint` 3.6s、逐字延迟 70ms），配三层 `drop-shadow` 光晕与逐字入场（60ms 错开、0.72s）；删除旧 `.art-title::after` 矩形扫光。
- 七层景深背景（SVG `viewBox="0 0 1920 1080"` + Canvas）：夜穹 6 停靠点渐变与 `feTurbulence` 极光星云；220 颗星（含 9 颗十字星芒，固定种子 `mulberry32(20261216)`）与三层光晕弯月；四层山脊与雪顶亮边、山脚雾带；90 粒金色浮尘（`lighter` 混合）；520 粒三层飘雪（预渲染 sprite、`dpr ≤ 2`、近层指针视差）；微缩雪景舞台；前景雪堆、雪松剪影、暗角与可选流星。
- 景致舞台：远山、雪坡、湖、岸、桥、松树、村庄、路灯、雪堆与圣诞老人包入 `<g id="diorama">`，按视口缩放平移到按钮下方（桌面占底部 42%、移动端 36%）；顶部雾化过渡，左右经蒙版渐隐融入夜空。
- 湖面反射：镜像倒影组（`translate(0, 700) scale(1, -1)` + 湖面裁剪 + 竖向模糊 0.4/1.4、`opacity .5`）克隆山脊、村后松树、村庄与路灯；22 段月光路径、每窗一条窗灯倒影条（随窗灯同相闪烁）、20 条水平波纹、3 组同心涟漪、28 个星芒闪斑、冰裂纹与冰面高光；湖面占景致高度 31.4%。
- 圣诞老人关节动画：两只驯鹿按语义分组（身体、头、耳、尾、四肢、小腿、鹿角），以连续时间步态驱动（周期 0.62s、两鹿错相 0.30、腿摆 ±29°、膝 ±10°、身体起伏 2 次/周期、头 ±4°、耳 ±8°、尾 ±12°）；雪橇俯仰 ±2.5° 与起伏、圣诞老人前倾 6–9°、手臂 ±12°、胡子 ±4°、围巾三节 ±8°/12°/16°、礼袋礼物 ±4–7°、帽球抖动；15 颗星屑沿历史路径拖尾。保留三点贝塞尔轨迹（首趟 2.2s、飞行 9s、每 14s 循环）与 50ms 定时器兜底。
- 调试接口：`debug()` 新增 `landingLayout`、`landingStyle`、`santaPhase`、`santaJoints`、`fonts`，`scene` 新增 `snowCount / dustCount / reflections / ripples / rippleRings / moonPath / glints / starCross`；`window.__opening` 既有 API 不变。
- 字体脚本：新增 `scripts/embed_fonts.py` 统一管理内嵌字体（`--face flow|pencil|all`、`--check`、`--font`、`--chars-file`、`--target`、`--max-bytes`）；`scripts/embed_pencil_font.py` 保持可用。

**变更**

- `prefers-reduced-motion`：标题保留静态金渐变、去掉位移与高光扫动；圣诞老人静态停在 `(1150, 170)`；倒影、月光路径与波纹静态呈现；飘雪只绘制一帧静态。
- 页面隐藏或离开首页时暂停首页动画与圣诞老人定时器（v1.1.1 修正：进入信封 / 贺卡后也真正暂停）；窗口尺寸变化防抖重建星图与景致布局。

**测试**

- `tests/verify_opening.py` 新增 7 项第二季首页用例（共 32 项）：标题流字计算样式与字体、七层背景计数、四视口景致布局、圣诞老人 8 帧关节、减弱动效、字体脚本幂等与 woff2 体积、首页截图与湖面 2× 放大图 / 圣诞老人 8 帧拼图。
- `tests/test_card_lib.mjs` 10 项不变；`scripts/embed_fonts.py --check` 与 `scripts/embed_pencil_font.py --check` 均通过。

## v1.0.0 · 2026-12-17 — 开场仪式与绿树暖黄

**新增**

- 雪夜村庄首页：内联 SVG 场景（6 栋雪顶小屋、暖黄窗灯、炊烟、松林、路灯、覆雪石桥、雪山、湖面倒影、弯月与星空）、Canvas 双层飘雪、圣诞老人雪橇约每 14 秒掠过；艺术字标题与「收下这封贺卡」按钮。
- 火漆信封：象牙白信封飘入，点击红色火漆拆开。
- 对开手写贺卡：左页金线雪夜小屋插画与称呼，右页 7 行铅笔手写祝福逐行显现；`?to=` / `?from=` 自定义称呼与落款。
- 手写字体：Long Cang（SIL OFL 1.1）子集化后约 35 KB woff2 内嵌，离线可用，缺字回退系统楷体。
- 纸色系统：5 种预设纸色 + 自选取色器；铅笔色、压痕高光 / 阴影由纸色自动推导。
- 水晶球推镜转场：右下角水晶球放大至全屏进入粒子圣诞树，防连点重入；树界面「重看贺卡」可返回。
- 绿树暖黄主题：树体 `#0B3D2E → #1E7A46 → #37B36B → #5FD98A`，暖黄灯珠（`#FFD27A / #FFC857 / #FFE8A3`）约占非文字树体粒子 25%，光带与树顶改暖金，背景 `#050B14`。
- 声音：Web Audio 合成风铃，右上角可静音（`?mute=1`）。
- 健壮性：`prefers-reduced-motion` 跳过飞入 / 翻页 / 推镜；390px 竖屏单列布局；URL 参数白名单与纯文本渲染（无 `innerHTML`）；Three.js 不可用时进场 3.5 秒后显示降级提示。

**测试**

- `tests/test_card_lib.mjs`：Node 单元测试 10 项。
- `tests/verify_opening.py`：无头 Chrome 端到端验收 25 项（约 100 秒）。
- `scripts/embed_pencil_font.py --check`：内嵌字体子集完整性校验。

## v0.1.0 · 2026-12-16 — 项目初始化

- 以手势控制 3D 粒子圣诞树为起点（Three.js 0.160 + MediaPipe HandLandmarker），建立单文件 `index.html`。
- 搭好无头 Chrome 验收脚本与本地静态服务调试流程。

## [season-3] 2026-12-17（进行中）
### 新增
- 首页 9 张氛围背景（`?bg=` / 制作台「首页氛围」）、520 雪 + 90 暖金浮尘、位图圣诞老人贝塞尔横越与火花拖尾。
- 对折纸贺卡：真实内嵌信封（露头 ≈13%）、FLIP 抽出、绕中缝摊平（Phase D）；位图封面（松绿全图 + 5 主题封面）与内页角花/边框/底纹/花环贴纸。
- 树界面：自定义摄像头权限说明浮层；结局自动循环放映回忆；点击空白处「散开→聚合」重播圣诞快乐（2.6s 冷却）。
- 回忆幻灯片 1/2 张外移半个照片宽，3 张弧线 7.6，4–6 张 7.8。
### 变更
- 照片语录默认全部为空（全局非空默认唯一例外）；分享页整理为两卡 + 脚注。
- 拆信时间线改为 2.8s 连贯镜头（0.35s reduced-motion 交叉淡入）。
### 暂缓
- 背景音乐系统（未引入 `<audio>` / 播放列表）。
