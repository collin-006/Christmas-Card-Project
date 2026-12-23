<div align="center">

# 圣诞回忆树
**Christmas Memory Tree**

拆开一封雪夜来信，翻开立体纸雕贺卡，再让圣诞树放映你们的照片。

[在线拆信](https://collin-006.github.io/Christmas-Card-Project/)　·　[打开制作台](https://collin-006.github.io/Christmas-Card-Project/?console=1)　·　[直达粒子树](https://collin-006.github.io/Christmas-Card-Project/?stage=tree)　·　[本地运行](#本地运行)　·　[反馈问题](https://github.com/collin-006/Christmas-Card-Project/issues)

[下载单文件制作台 HTML](https://github.com/collin-006/Christmas-Card-Project/releases/latest/download/Christmas-Card-Studio.html)　·　[下载完整项目 ZIP](https://github.com/collin-006/Christmas-Card-Project/releases/latest/download/Christmas-Card-Project.zip)　·　[最新发布](https://github.com/collin-006/Christmas-Card-Project/releases)

[![雪夜村庄，点图拆信](docs/screenshots/01-landing.jpg)](https://collin-006.github.io/Christmas-Card-Project/)

</div>

## 星光里的回忆

| 3D 粒子圣诞树 | 回忆幻灯片 |
| :---: | :---: |
| [![金色星光绕着绿色粒子树盘旋，远处绽放烟花](docs/screenshots/16-particle-tree.jpg)](https://collin-006.github.io/Christmas-Card-Project/?stage=tree) | ![树前的金边相框展示雪夜插画和配文，正在放映第 1 张，共 3 张](docs/screenshots/17-slideshow.jpg) |
| 张开手掌让星光散开，握拳让它重新聚拢。也可以跳过摄像头，轻触一次看完整段变化。 | 点「看回忆」按顺序放映照片。配文可以留空，手势和背景点击不会打断放映。 |

放映示例使用项目自带的雪夜插画。[换成你的照片](https://collin-006.github.io/Christmas-Card-Project/?console=1)，再导出赠送版 HTML，就能把照片和贺卡一起送出去。

**个人非商业使用免费。** 商用新增内容须事先取得书面授权。[查看许可说明](#使用许可)

## 纸艺贺卡

| 流光圣诞树 · 镭射纸折页 | 樱花来信 · 镂空花枝 |
| :---: | :---: |
| ![随光线变色的立体圣诞树](docs/screenshots/14-foil.png) | ![立体樱花树与花瓣投影](docs/screenshots/11-cherry.png) |
| **月下双兔 · 月洞错页** | **薰衣草与蝶 · 振翅起飞** |
| ![内页的雪松从侧边露出](docs/screenshots/12-moon.png) | ![一只即将从封面飞起的蝴蝶](docs/screenshots/15-butterfly.png) |

立体款先展示全景，点一下拉近读信，再点一下收起贺卡。纸页化成星光，圣诞树慢慢浮现。

## 制作与分享

1. **选一片雪景**　打开制作台，从九幅冬夜插画中选出故事开始的地方。
2. **写一张贺卡**　从十款纸艺中选一款。电脑上悬停看翻页，手机上选好后点「预览拆信」。填写称呼、正文和署名，最多可放六张照片。配文可以留空。
3. **送给对方**　进入「预览分享」，直接点「导出赠送版 HTML」卡片。把下载的文件发给对方，用浏览器打开就能拆信。通过公开网站生成的分享链接只含文字和样式。

**在手机上打开**　推荐用 Safari 或 Chrome 打开[在线制作台](https://collin-006.github.io/Christmas-Card-Project/?console=1)。如果收到的是 HTML 文件，请先保存到设备，再交给支持 JavaScript 的浏览器打开。部分聊天软件和文件管理器的预览窗口只能显示静态内容。网页分享链接不含照片。

<details>
<summary>看看制作台和纸艺细节</summary>

![制作台预览流光圣诞树](docs/screenshots/13-designs.png)

八款普通贺卡在兼容的纸型之间随机配对，选中后会和草稿、链接、文件一起保存。两款立体树有各自的折叠结构和配套封面。

</details>

## 本地运行

**有单文件版**　双击 `Christmas-Card-Studio.html`，点右上角「制作台」或按 `E`。这个文件内嵌全部插图，可以移到其他目录。

**有完整项目压缩包**　完整解压 `Christmas-Card-Project.zip`（本地打包生成的文件名为 `Christmas-Card-Studio.zip`），保留同目录的 `assets`，双击 `index.html`，按 `E`。

**只有第五季源码**　在项目根目录执行下面的命令，生成单文件版和压缩包。打包只使用 Python 标准库。修改网页或插图后请重新运行。

```sh
python3 scripts/pack_studio.py
```

**开发调试**　也可以直接从源码目录启动本地服务，免去每次修改后重新打包的步骤。

```sh
python3 -m http.server 8080 --bind 127.0.0.1
```

打开 [本地制作台](http://localhost:8080/?console=1)。在首页按 `E` 也可以编辑。结束时在终端按 `Ctrl+C`。

> 浏览器允许本地网页显示图片，却可能拦截它读取相邻文件的原始数据。直接双击未经打包的源码 `index.html` 时，可能因此在导出时报错。上面三种本地运行方式都能解决。以 `file://` 或 `localhost` 开头的链接只在本机有效，送人时请发送导出的赠送版 HTML。

## 隐私与联网

- 草稿和照片保存在本机浏览器。链接里的文字可被持有链接的人读取，导出的 HTML 包含所选照片，请留意转发范围。
- 赠送文件内嵌插画、文字和照片，断网时仍可拆信、读卡、看回忆。完整 3D 树需从 CDN 载入 Three.js 和相机控制器。
- 只有允许摄像头后才加载 MediaPipe 运行库、WASM 和手部模型。画面在设备上处理。可随时通过「控制」开启或关闭摄像头。

## 开发与验证

入口在 [index.html](index.html)，网页插图在 [assets/img/opt](assets/img/opt)。发布时保留两者的相对路径即可。逻辑测试需要 Node.js，插图校验需要 Python 和 Pillow，浏览器回归需要 Chrome。

```sh
node --test tests/test_card_lib.mjs
python3 scripts/optimize_assets.py --check
python3 scripts/pack_studio.py
python3 tests/test_season5.py -v
python3 tests/verify_opening.py -v OpeningSkeletonTest Season4Test EnvelopeAndCardLayoutTest
```

移动端回归使用 Playwright 的 iPhone 14 和 Pixel 7 设备配置。安装 Playwright、对应的 WebKit 和 Google Chrome 后，执行 `node tests/mobile_smoke.cjs`。测试从独立目录打开单文件版，导出并离线拆信，再联网加载粒子树。浏览器授权由测试模拟，实际设备和应用内预览仍可能有差异。

[更新记录](docs/CHANGELOG.md) · [许可与版权说明](LICENSE)

字形来自 [Long Cang](assets/fonts/OFL.txt)、[Zhi Mang Xing](assets/fonts/OFL-ZhiMangXing.txt) 和 [ZCOOL KuaiLe](assets/fonts/OFL-ZCOOLKuaiLe.txt)，按 SIL OFL 1.1 授权。Three.js 与 MediaPipe 分别遵循 MIT 和 Apache 2.0 许可。

## 使用许可

> **非商业使用 · Noncommercial use**
> 从 v5.0.1 起，项目新增的自有代码、文档及可授权的原创插图适用 [PolyForm Noncommercial 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0)。个人制作、赠送和非商业修改分享免费。转发软件时请保留许可链接和版权声明。收费代做、转售或商业推广等超出许可范围的用途须先取得 collin-006 的书面授权。[申请商用许可](https://github.com/collin-006/Christmas-Card-Project/issues/new)时请勿填写私人联系方式。提交申请不等于获得授权。
>
> Commercial use outside the permitted purposes requires prior written permission from collin-006. [Full notice](LICENSE).
>
> v5.0.0 及之前按 MIT 发布的内容仍适用原许可。第三方素材沿用各自许可，用户的照片和祝福文字不在本项目授权范围内。
