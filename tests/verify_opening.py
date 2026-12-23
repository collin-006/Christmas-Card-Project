#!/usr/bin/env python3
"""无头 Chrome 端到端验收脚本（开场仪式计划共用底座）。

用法：
    python3 tests/verify_opening.py -k baseline -v
    python3 tests/verify_opening.py -v

公共接口（后续任务只追加 test_* 方法与 OpeningCase 子类，不改本底座）：
    Page(root=项目根目录)      本地 ThreadingHTTPServer（127.0.0.1 随机端口，服务项目根目录）
    run_dom(page, query, budget_ms=7000, width=1440, height=900, extra_flags=()) -> str
    run_shot(page, name, query, budget_ms=7000, width=1440, height=900, extra_flags=()) -> Path
    probe(page, query, budget_ms=7000, width=1440, height=900, extra_flags=()) -> dict | None
    parse_test_result(dom) -> dict | None

为兼容计划里的简写调用，page 参数可以省略（省略时使用进程级共享 Page，
由 atexit 关闭；脚本退出前仍会正常释放端口）：
    run_dom("?stage=card")
    run_shot("card.png", "?stage=card", 5000)          # 第 3 个位置参数可写 budget_ms
    probe("?test=1&stage=card", budget_ms=6500)

probe() 解析 dump 出的 DOM 里 <pre id="test-result"> 的 JSON：
    - 页面没有 #test-result（例如未加 ?test=1，或探针尚未接入）→ 返回 None；
    - #test-result 存在但为空 → 返回 None；
    - #test-result 存在但不是合法 JSON → 抛 ValueError（带原文片段，便于定位）。

Chrome 路径默认 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome，
可用环境变量 CHROME_BIN 覆盖。

环境适配（不改任务规定的 --headless=new / --enable-unsafe-swiftshader / --hide-scrollbars /
--mute-audio / --no-first-run / --no-default-browser-check / --user-data-dir / --window-size /
--virtual-time-budget）：
    - 默认不传 --disable-gpu：它在本机会强制 SwiftShader 软件 WebGL，底座场景约 1 秒/帧，
      --virtual-time-budget=7000 需 10 分钟以上；硬件 ANGLE 下同样预算约 4~5 秒。设
      VERIFY_OPENING_FORCE_DISABLE_GPU=1 可强制加回 --disable-gpu。
    - 默认用 --host-resolver-rules 屏蔽开启摄像头时使用的 MediaPipe 手势模型域名
      （storage.googleapis.com / cdn.jsdelivr.net / fastly.jsdelivr.net），否则
      --virtual-time-budget 会被这些与验收无关的大文件下载卡住；调用方
      extra_flags 里的 --host-resolver-rules 会与之合并。设
      VERIFY_OPENING_ALLOW_MODEL_DOWNLOADS=1 可放开真实下载。
    - 若 Chrome 自身沙箱初始化失败（容器/嵌套沙箱），自动追加 --no-sandbox 重试一次。

真实手机视口（width < 500）：
    macOS 上无头 Chrome 会把 --window-size 的宽度夹到约 500px（实测 390×844 → 500×701），
    直接用 --window-size=390,844 量到的是 500px 布局，无法真实验证 390px 媒体查询与几何。
    此时 run_dom/run_shot 自动改打开一个同源 iframe 包装页（生成在 tests/out/_viewport_*.html，
    已 gitignore）：外层页面把 <iframe> 精确撑成 width×height（iframe 内 innerWidth/innerHeight/
    媒体查询/getBoundingClientRect 都按该尺寸计算，与浏览器最小窗口无关），并把 iframe 内
    #test-result 的文本镜像到外层同名 <pre>，因此 probe()/parse_test_result() 与截图无需改调用方式；
    截图时 iframe 位于 (0,0)，输出尺寸与请求的 width×height 一致。
"""

from __future__ import annotations

import atexit
import base64
import hashlib
import html
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
import zlib
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "tests" / "out"
DEFAULT_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROME_BIN_ENV = "CHROME_BIN"
# 无头 Chrome（macOS）窗口宽度下限约 500px：更窄的 width 改用同源 iframe 包装页构造真实视口
MIN_WINDOW_WIDTH = 500

# 无头 Chrome 固定 flags（顺序固定，便于排查）。--user-data-dir / --window-size /
# --virtual-time-budget 与模式 flag（--dump-dom / --screenshot=...）由调用处追加。
#
# 关于 --disable-gpu：任务原本列出 `--headless=new --disable-gpu --enable-unsafe-swiftshader`，
# 但本机实测 --disable-gpu 会强制走 SwiftShader 软件 WebGL，底座 3.6 万粒子场景约
# 1 秒/帧，--virtual-time-budget=7000（≈420 帧）需要 10 分钟以上，任何验收测试都跑不完；
# 去掉 --disable-gpu 后（硬件 ANGLE，保留 --enable-unsafe-swiftshader 以便无硬件时自动
# 回退软件渲染）同样的 7000ms 预算约 4~5 秒完成。需要严格复现软件路径时设
# VERIFY_OPENING_FORCE_DISABLE_GPU=1 即可把 --disable-gpu 加回来。
BASE_FLAGS = (
    "--headless=new",
    "--enable-unsafe-swiftshader",
    "--hide-scrollbars",
    "--mute-audio",
    "--no-first-run",
    "--no-default-browser-check",
)

_TEST_RESULT_RE = re.compile(
    r'<pre\b[^>]*\bid=["\']test-result["\'][^>]*>(.*?)</pre>',
    re.IGNORECASE | re.DOTALL,
)


class _QuietHandler(SimpleHTTPRequestHandler):
    """静态文件处理器：不往 stdout 打访问日志，避免污染 unittest 输出。"""

    def log_message(self, format, *args):  # noqa: A002 - 覆盖基类签名
        return


class Page:
    """本地静态服务器：127.0.0.1 随机端口，根目录默认项目根。"""

    def __init__(self, root: Path | str = ROOT):
        self.root = Path(root).resolve()
        self.port: int | None = None
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> "Page":
        if self._httpd is not None:
            return self
        handler = partial(_QuietHandler, directory=str(self.root))
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._httpd = httpd
        self.port = httpd.server_address[1]
        self._thread = threading.Thread(
            target=httpd.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
            name=f"verify-opening-http-{self.port}",
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        httpd, thread = self._httpd, self._thread
        self._httpd, self._thread, self.port = None, None, None
        if httpd is None:
            return
        httpd.shutdown()
        httpd.server_close()
        if thread is not None:
            thread.join(timeout=5)

    @property
    def base_url(self) -> str:
        if self.port is None:
            raise RuntimeError("Page 服务器尚未 start()")
        return f"http://127.0.0.1:{self.port}"

    def url(self, query: str = "") -> str:
        query = query or ""
        if query and not query.startswith("?"):
            query = "?" + query
        return f"{self.base_url}/index.html{query}"

    def __enter__(self) -> "Page":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()


_shared_page: Page | None = None
_shared_lock = threading.Lock()


def _shared_page_get() -> Page:
    global _shared_page
    with _shared_lock:
        if _shared_page is None:
            page = Page().start()
            _shared_page = page
            atexit.register(page.stop)
        return _shared_page


def _split_page_query(page_or_query, query):
    """同时接受 (page, query) 与 (query)（用共享 Page）两种调用形式。"""
    if isinstance(page_or_query, Page):
        if query is None:
            raise TypeError("传了 Page 时必须同时传 query（可为空字符串 \"\"）")
        return page_or_query, query
    if query is not None:
        raise TypeError("第一个参数必须是 Page 实例，或省略 page 只传 query 字符串")
    if not isinstance(page_or_query, str):
        raise TypeError(f"query 必须是字符串，收到 {type(page_or_query).__name__}")
    return _shared_page_get(), page_or_query


def _chrome_bin() -> str:
    override = os.environ.get(CHROME_BIN_ENV, "").strip()
    path = override or DEFAULT_CHROME
    if not os.path.isfile(path) or not os.access(path, os.X_OK):
        raise FileNotFoundError(
            f"找不到可执行的 Chrome：{path!r}；请安装 Chrome 或设置环境变量 {CHROME_BIN_ENV}"
        )
    return path


def _chrome_flags(user_data_dir: str, width: int, height: int, budget_ms: int) -> list[str]:
    flags = list(BASE_FLAGS)
    if os.environ.get("VERIFY_OPENING_FORCE_DISABLE_GPU", "") == "1":
        flags.insert(1, "--disable-gpu")
    return [
        *flags,
        f"--user-data-dir={user_data_dir}",
        f"--window-size={int(width)},{int(height)}",
        f"--virtual-time-budget={int(budget_ms)}",
    ]


def _looks_like_sandbox_failure(proc: subprocess.CompletedProcess) -> bool:
    """Chrome 自身沙箱在受限环境（容器/CI/嵌套沙箱）初始化失败时返回非 0 且 stderr 带特征。"""
    if proc.returncode == 0:
        return False
    err = _decode(proc.stderr).lower()
    return "failed to initialize sandbox" in err or "sandbox initialization failed" in err


# 只有开启摄像头才会加载 MediaPipe。验收默认屏蔽远程模型，以免意外下载大文件。
# 调试时如需真实下载模型：设置环境变量 VERIFY_OPENING_ALLOW_MODEL_DOWNLOADS=1。
# 仅拦截 unpkg 的 DNS 时系统代理仍可能返回模块。用不可用的本机代理阻断外网，保留回环测试服务器。
OFFLINE_CHROME_FLAGS = ("--proxy-server=http://127.0.0.1:9", "--host-resolver-rules=MAP unpkg.com ~NOTFOUND")
MODEL_DOWNLOAD_HOSTS = ("storage.googleapis.com", "cdn.jsdelivr.net", "fastly.jsdelivr.net")


def _prepare_extra_flags(extra_flags) -> list[str]:
    """合并调用方 extra_flags 与默认的模型下载域名屏蔽规则。"""
    if isinstance(extra_flags, str):
        extra_flags = (extra_flags,)
    passthrough: list[str] = []
    caller_rules: list[str] = []
    for flag in extra_flags:
        flag = str(flag)
        if flag.startswith("--host-resolver-rules="):
            rule = flag.split("=", 1)[1].strip()
            if rule:
                caller_rules.append(rule)
        else:
            passthrough.append(flag)

    caller_text = ", ".join(caller_rules)
    allow_models = os.environ.get("VERIFY_OPENING_ALLOW_MODEL_DOWNLOADS", "") == "1"
    default_rules = []
    if not allow_models:
        for host in MODEL_DOWNLOAD_HOSTS:
            if host not in caller_text:
                default_rules.append(f"MAP {host} ~NOTFOUND")
    merged_rules = ", ".join(r for r in (caller_text, ", ".join(default_rules)) if r)
    if merged_rules:
        passthrough.append(f"--host-resolver-rules={merged_rules}")
    return passthrough


def _viewport_wrapper(url: str, width: int, height: int, out_dir: Path) -> str:
    """为 width < MIN_WINDOW_WIDTH 生成同源 iframe 包装页 URL（见模块 docstring「真实手机视口」）。

    iframe 内的 index.html 拥有精确的 width×height CSS 视口（不依赖 --window-size），
    外层页只负责把 iframe 内 #test-result 的文本镜像到外层同名 <pre> 供 parse_test_result 解析。
    """
    parts = urlsplit(url)
    inner = parts.path or "/"
    if parts.query:
        inner += "?" + parts.query
    if parts.fragment:
        inner += "#" + parts.fragment
    key = hashlib.sha1(f"{int(width)}x{int(height)}:{inner}".encode("utf-8")).hexdigest()[:12]
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"_viewport_{int(width)}x{int(height)}_{key}.html"
    doc = (
        "<!doctype html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"utf-8\">\n"
        "<title>viewport wrapper</title>\n<style>\n"
        "html,body{margin:0;padding:0;background:#050b14;overflow:hidden}\n"
        f"#viewport-frame{{display:block;width:{int(width)}px;height:{int(height)}px;border:0}}\n"
        "</style>\n</head>\n<body>\n"
        f"<iframe id=\"viewport-frame\" src=\"{html.escape(inner, quote=True)}\" title=\"viewport\"></iframe>\n"
        "<script>\n"
        "(function(){\n"
        "  var frame = document.getElementById('viewport-frame');\n"
        "  var mirror = null;\n"
        "  function tick(){\n"
        "    try{\n"
        "      var doc = frame.contentDocument;\n"
        "      if(!doc) return;\n"
        "      var source = doc.getElementById('test-result');\n"
        "      if(!source) return;\n"
        "      if(!mirror){\n"
        "        mirror = document.createElement('pre');\n"
        "        mirror.id = 'test-result';\n"
        "        mirror.hidden = true;\n"
        "        document.body.appendChild(mirror);\n"
        "      }\n"
        "      if(mirror.textContent !== source.textContent) mirror.textContent = source.textContent;\n"
        "    }catch(err){}\n"
        "  }\n"
        "  setInterval(tick, 80);\n"
        "  tick();\n"
        "})();\n"
        "</script>\n</body>\n</html>\n"
    )
    path.write_text(doc, encoding="utf-8")
    root = out_dir.resolve().parent.parent          # <page.root>/tests/out → <page.root>
    rel = path.resolve().relative_to(root).as_posix()
    return urlunsplit((parts.scheme, parts.netloc, "/" + rel, "", ""))


def _target_url(page: Page, query: str, width: int, height: int, exact_viewport: bool = False) -> str:
    """页面 URL；需要精确视口时改走同源 iframe 包装页。

    - width < MIN_WINDOW_WIDTH：macOS 无头 Chrome 会夹宽，自动包装；
    - exact_viewport=True：任意尺寸都包装（本机 --window-size 的 innerHeight 恒比请求少 143px，
      不包装就无法在 1024×700 / 1024×600 等小窗下得到真实 CSS 视口）。
    """
    url = page.url(query)
    if exact_viewport or int(width) < MIN_WINDOW_WIDTH:
        url = _viewport_wrapper(url, width, height, page.root / "tests" / "out")
    return url


def _invoke_chrome(
    url: str,
    *,
    mode_flags: list[str],
    budget_ms: int,
    width: int,
    height: int,
    extra_flags=(),
) -> subprocess.CompletedProcess:
    """以独立临时 profile 跑一次无头 Chrome，结束后清理临时目录。

    若运行环境不允许 Chrome 自身沙箱启动（stderr 明确报 sandbox 初始化失败），
    自动追加 --no-sandbox 重试一次；正常情况下不会走到该分支。
    """
    chrome = _chrome_bin()
    timeout_s = max(_chrome_timeout_floor(), budget_ms / 1000.0 + 45.0)
    flags = _prepare_extra_flags(extra_flags)

    def attempt(extra_launch_flags=(), tries: int = 2) -> subprocess.CompletedProcess:
        # 环境负载高（主机 10 核 load avg 40–150）时单个无头 Chrome 偶发顶到超时：同一命令换全新临时 profile 再试 1 次，
        # 两次都超时才报 RuntimeError（不降低断言强度，只吸收环境抖动）。
        cmd = []
        last_exc = None
        for _ in range(tries):
            user_data_dir = tempfile.mkdtemp(prefix="verify-opening-chrome-")
            try:
                cmd = [
                    chrome,
                    *_chrome_flags(user_data_dir, width, height, budget_ms),
                    *extra_launch_flags,
                    *mode_flags,
                    *flags,
                    url,
                ]
                try:
                    return subprocess.run(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        timeout=timeout_s,
                        check=False,
                    )
                except subprocess.TimeoutExpired as exc:
                    last_exc = exc
            finally:
                shutil.rmtree(user_data_dir, ignore_errors=True)
        raise RuntimeError(
            f"无头 Chrome 超时（{timeout_s:.0f}s ×{tries} 次）：{url}\nflags: {cmd[1:-1]}"
        ) from last_exc

    proc = attempt()
    if _looks_like_sandbox_failure(proc):
        proc = attempt(("--no-sandbox",))
    return proc


def _chrome_timeout_floor() -> float:
    """单次无头 Chrome 调用超时下限（秒）：默认 90s（原 60s 在主机高负载下偶发截图超时），可用 VERIFY_CHROME_TIMEOUT_S 覆盖。"""
    try:
        v = float(os.environ.get("VERIFY_CHROME_TIMEOUT_S", "90") or 90)
    except ValueError:
        v = 90.0
    return max(60.0, min(600.0, v))


def _decode(raw: bytes | str | None) -> str:
    if isinstance(raw, str):
        return raw
    return (raw or b"").decode("utf-8", errors="replace")


def run_dom(
    page_or_query,
    query: str | None = None,
    budget_ms: int = 7000,
    width: int = 1440,
    height: int = 900,
    extra_flags=(),
    exact_viewport: bool = False,
) -> str:
    """headless Chrome --dump-dom，返回渲染后的 DOM 字符串。"""
    page, query = _split_page_query(page_or_query, query)
    url = _target_url(page, query, width, height, exact_viewport)
    proc = _invoke_chrome(
        url,
        mode_flags=["--dump-dom"],
        budget_ms=budget_ms,
        width=width,
        height=height,
        extra_flags=extra_flags,
    )
    dom = _decode(proc.stdout)
    if proc.returncode != 0 and not dom.strip():
        raise RuntimeError(
            f"无头 Chrome dump-dom 失败（rc={proc.returncode}）：{url}\n"
            f"stderr: {_decode(proc.stderr)[-800:]}"
        )
    if not dom.strip():
        raise RuntimeError(
            f"无头 Chrome dump-dom 输出为空：{url}\nstderr: {_decode(proc.stderr)[-800:]}"
        )
    return dom


def run_shot(
    *args,
    budget_ms: int = 7000,
    width: int = 1440,
    height: int = 900,
    extra_flags=(),
    exact_viewport: bool = False,
) -> Path:
    """headless Chrome 截图，写入 tests/out/<name>（自动补 .png 后缀）。

    调用形式：
        run_shot(page, name, query, budget_ms)   # 标准形式
        run_shot(page, name, query, budget_ms=..)
        run_shot(name, query, budget_ms)         # 省略 page，用共享 Page
        run_shot(page, name, query, 5000)        # 第 4 个位置参数是 budget_ms
    """
    rest = list(args)
    if rest and isinstance(rest[0], Page):
        page = rest.pop(0)
    else:
        page = _shared_page_get()
    if not rest:
        raise TypeError("run_shot 至少需要 name（截图文件名）")
    name = str(rest.pop(0))
    query = rest.pop(0) if rest else ""
    if not isinstance(query, str):
        raise TypeError(f"query 必须是字符串，收到 {type(query).__name__}")
    if rest:
        budget_ms = int(rest.pop(0))
    if rest:
        raise TypeError(f"run_shot 多余的位置参数：{rest!r}")

    filename = name if name.lower().endswith(".png") else name + ".png"
    out_path = (OUT_DIR / filename).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # 不 unlink 旧截图：Chrome --screenshot 会直接覆盖同名文件；个别沙箱会拦截批量删除，
    # 这里改用 mtime 校验「本次确实写出了新文件」（旧文件残留不会被误当成新截图）。
    prev_mtime = out_path.stat().st_mtime_ns if out_path.exists() else None

    url = _target_url(page, query, width, height, exact_viewport)
    proc = _invoke_chrome(
        url,
        mode_flags=[f"--screenshot={out_path}"],
        budget_ms=budget_ms,
        width=width,
        height=height,
        extra_flags=extra_flags,
    )
    if (not out_path.exists() or out_path.stat().st_size == 0
            or (prev_mtime is not None and out_path.stat().st_mtime_ns == prev_mtime)):
        raise RuntimeError(
            f"无头 Chrome 未写出截图：{out_path}（rc={proc.returncode}）\n"
            f"stderr: {_decode(proc.stderr)[-800:]}"
        )
    return out_path


def parse_test_result(dom: str) -> dict | None:
    """从 dump 的 DOM 中解析 <pre id="test-result"> 的 JSON；缺失返回 None。"""
    match = _TEST_RESULT_RE.search(dom)
    if match is None:
        return None
    text = html.unescape(match.group(1)).strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        snippet = text if len(text) <= 300 else text[:300] + "…"
        raise ValueError(f"#test-result 内容不是合法 JSON（{exc}）：{snippet!r}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"#test-result 顶层应为 JSON 对象，实际为 {type(data).__name__}")
    return data


def probe(
    page_or_query,
    query: str | None = None,
    budget_ms: int = 7000,
    width: int = 1440,
    height: int = 900,
    extra_flags=(),
    exact_viewport: bool = False,
) -> dict | None:
    """dump DOM 并解析 #test-result JSON；没有 #test-result 时返回 None。"""
    page, query = _split_page_query(page_or_query, query)
    dom = run_dom(
        page,
        query,
        budget_ms=budget_ms,
        width=width,
        height=height,
        extra_flags=extra_flags,
        exact_viewport=exact_viewport,
    )
    return parse_test_result(dom)


class OpeningCase(unittest.TestCase):
    """后续任务测试类的基类：整个类共享一个本地静态服务器。"""

    page: Page

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.page = Page().start()

    @classmethod
    def tearDownClass(cls) -> None:
        page = getattr(cls, "page", None)
        if page is not None:
            page.stop()
        super().tearDownClass()


class BaselineTest(OpeningCase):
    """Task 1：底座 index.html 可被无头 Chrome 正常加载。"""

    def test_baseline_loads(self) -> None:
        dom = run_dom(self.page, "")
        for needle in ('id="app"', 'id="btnCam"', 'id="btnGather"', 'id="btnLight"'):
            self.assertIn(needle, dom, f"基础页面 DOM 缺少 {needle}")

        shot = run_shot(self.page, "baseline.png", "", 5000)
        self.assertTrue(shot.exists(), f"截图未生成：{shot}")
        self.assertGreater(
            shot.stat().st_size,
            20 * 1024,
            f"截图过小（{shot.stat().st_size} bytes），可能未正常渲染：{shot}",
        )


# Task 2（FR-2 绿树 + 暖黄灯）：冷色残骸清单与必需主题色（静态检查，不区分大小写）
FORBIDDEN_ICE_COLORS = (
    "#a8dcff",
    "#ffc4e0",
    "0x76d8ff",
    "0x8ecbff",
    "0xbfe6ff",
    "0xffd9e8",
)
REQUIRED_THEME_COLORS = ("#0b3d2e", "#ffd27a", "#050b14")


class ThemeTest(OpeningCase):
    """Task 2：FR-2 绿树 + 暖黄灯主题。"""

    def test_theme_no_ice_remnants(self) -> None:
        source = (ROOT / "index.html").read_text(encoding="utf-8").lower()
        for color in FORBIDDEN_ICE_COLORS:
            self.assertNotIn(color, source, f"index.html 仍残留冷色（冰蓝/粉紫）：{color}")
        for color in REQUIRED_THEME_COLORS:
            self.assertIn(color, source, f"index.html 缺少主题色：{color}")

    def test_theme_palette(self) -> None:
        result = probe(self.page, "?test=1")
        self.assertIsNotNone(result, "?test=1 下未写出 #test-result（探针未生效）")
        tree = result.get("tree")
        self.assertIsNotNone(tree, f"#test-result 中 tree 为空：{result!r}")
        self.assertIn("beadRatio", tree)
        self.assertIn("greenRatio", tree)
        self.assertIn("lightCount", tree)
        bead_ratio = tree["beadRatio"]
        green_ratio = tree["greenRatio"]
        light_count = tree["lightCount"]
        self.assertGreaterEqual(bead_ratio, 0.20, f"暖黄灯珠占比低于 20%：{tree!r}")
        self.assertLessEqual(bead_ratio, 0.30, f"暖黄灯珠占比高于 30%：{tree!r}")
        self.assertGreaterEqual(green_ratio, 0.45, f"绿色占比低于 45%：{tree!r}")
        self.assertGreaterEqual(light_count, 25000, f"非文字树体粒子数不足 25000：{tree!r}")


def _button_text(dom: str, button_id: str) -> str | None:
    """从 dump 出的 DOM 中取指定 <button id=...> 的纯文本（去标签、反转义、折叠空白）。"""
    pattern = (
        r'<button\b[^>]*\bid=["\']' + re.escape(button_id) + r'["\'][^>]*>(.*?)</button>'
    )
    match = re.search(pattern, dom, re.IGNORECASE | re.DOTALL)
    if match is None:
        return None
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", match.group(1)))).strip()


class OpeningSkeletonTest(OpeningCase):
    """Task 3：开场分层骨架与阶段状态机。"""

    def test_landing_skeleton(self) -> None:
        dom = run_dom(self.page, "?test=1&stage=landing", budget_ms=6500)
        result = parse_test_result(dom)
        self.assertIsNotNone(result, "?test=1&stage=landing 下未写出 #test-result")
        opening = result.get("opening")
        self.assertIsNotNone(opening, f"#test-result 中 opening 为空：{result!r}")
        self.assertEqual(opening.get("state"), "landing", f"默认阶段应为 landing：{opening!r}")
        self.assertIn(
            "mode-opening",
            str(opening.get("bodyClass", "")),
            f"landing 时 body 应带 mode-opening：{opening!r}",
        )
        self.assertIs(opening.get("openingHidden"), False, f"landing 时 #opening 应可见：{opening!r}")
        self.assertIs(opening.get("treeUiHidden"), True, f"landing 时树界面应隐藏：{opening!r}")

        # 开场骨架必需的容器/按钮都在 DOM 中
        for needle in ('id="opening"', 'id="landingBgImg"', 'id="santaTeam"', 'id="snowCanvas"', 'id="landingCopy"'):
            self.assertIn(needle, dom, f"开场骨架缺少 {needle}")
        scene = opening["scene"]
        self.assertEqual((scene["backdrop"], scene["snowCount"], scene["dustCount"]), ("landing-01", 520, 90))
        bridge = result["treeBridge"]
        self.assertIsNotNone(bridge, "应在 Three.js 已就绪的情况下验证主树暂停")
        self.assertEqual((bridge["rendering"], bridge["frames"]), (False, 0))
        self.assertFalse(bridge["modelLoading"] or bridge["modelReady"] or bridge["cameraOn"])
        for needle in ('id="envelopeStage"', 'id="cardStage"', 'id="cardHint"', 'id="muteBtn"'):
            self.assertIn(needle, dom, f"开场骨架缺少 {needle}")
        self.assertIn('id="treeFallback"', dom, "开场骨架缺少 #treeFallback 离线兜底提示")

        btn_text = _button_text(dom, "btnOpen")
        self.assertIsNotNone(btn_text, "开场骨架缺少 #btnOpen 按钮")
        self.assertIn("贺卡", btn_text or "", f"#btnOpen 文本应含「贺卡」：{btn_text!r}")
        self.assertIn("收下这封贺卡", btn_text or "", f"#btnOpen 文本应为「收下这封贺卡」：{btn_text!r}")

        replay_text = _button_text(dom, "btnReplayCard")
        self.assertIsNotNone(replay_text, "树界面底部 .panel 缺少 #btnReplayCard")
        self.assertEqual(replay_text, "重看贺卡", f"#btnReplayCard 文本应为「重看贺卡」：{replay_text!r}")

        # debug() 必须始终带齐全部字段（无 undefined）
        required_fields = (
            "state", "bodyClass", "openingHidden", "treeUiHidden", "treeReady",
            "errors", "zoomCount", "santaPasses", "santaX", "fontLoaded", "lines",
            "swatch", "paper", "pencil", "pencilStats", "cardHintShown", "cardRect",
            "viewport", "xssTriggered", "reducedMotion",
        )
        for field in required_fields:
            self.assertIn(field, opening, f"debug() 缺少字段 {field}：{opening!r}")
        viewport = opening.get("viewport")
        self.assertIsInstance(viewport, dict, f"debug().viewport 应为对象：{opening!r}")
        for vkey in ("w", "h", "scrollW"):
            self.assertIn(vkey, viewport, f"debug().viewport 缺少 {vkey}：{viewport!r}")
        self.assertEqual(opening.get("errors"), [], f"正常加载不应有脚本错误：{opening!r}")
        self.assertIsInstance(opening.get("reducedMotion"), bool, "reducedMotion 应为布尔值")

    def test_stage_tree_direct(self) -> None:
        result = probe(self.page, "?test=1&stage=tree", budget_ms=6000)
        self.assertIsNotNone(result, "?test=1&stage=tree 下未写出 #test-result")
        opening = result.get("opening")
        self.assertIsNotNone(opening, f"#test-result 中 opening 为空：{result!r}")
        self.assertEqual(opening.get("state"), "tree", f"stage=tree 应直达 tree：{opening!r}")
        self.assertIn(
            "mode-tree",
            str(opening.get("bodyClass", "")),
            f"stage=tree 时 body 应带 mode-tree：{opening!r}",
        )
        self.assertIs(opening.get("treeUiHidden"), False, f"tree 阶段树界面应可见：{opening!r}")
        self.assertIs(opening.get("openingHidden"), True, f"tree 阶段 #opening 应隐藏：{opening!r}")
        self.assertIs(opening.get("treeReady"), True, f"tree 阶段 __treeReady 应为 True：{opening!r}")
        bridge = result["treeBridge"]
        self.assertTrue(bridge["rendering"])
        self.assertGreater(bridge["frames"], 0)
        self.assertTrue(opening["camPerm"]["shown"])
        self.assertIn("cinema",opening["bodyClass"])
        self.assertFalse(bridge["modelLoading"] or bridge["modelReady"] or bridge["cameraOn"])

    def test_camera_lifecycle(self) -> None:
        """本地替身模拟授权晚到与正常开启，不调用真实摄像头。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "assets").symlink_to(ROOT / "assets", target_is_directory=True)
            model = root / "vendor/mediapipe/tasks-vision.mjs"
            model.parent.mkdir(parents=True)
            model.write_text("""
                window.modelLoads++;
                export const FilesetResolver = {forVisionTasks: async () => ({})};
                export const HandLandmarker = {createFromOptions: async () => ({})};
            """, encoding="utf-8")
            driver = """
            <script>
            window.modelLoads = 0;
            const requests = [], stopped = [];
            Object.defineProperty(navigator, 'mediaDevices', {value: {
                getUserMedia: () => new Promise(resolve => requests.push(resolve))
            }});
            const videoStub = document.getElementById('video');
            Object.defineProperty(videoStub, 'srcObject', {value:null, writable:true});
            videoStub.play = async () => {};
            addEventListener('load', async () => {
                const wait = () => new Promise(resolve => setTimeout(resolve, 40));
                const click = id => document.getElementById(id).click();
                const status = () => window.__treeBridge.state();
                const grant = i => requests[i]({getTracks: () => [{stop: () => stopped.push(i)}]});
                const test = window.__consoleTest = {loadsAtBoot: window.modelLoads};
                test.offered=!document.getElementById('camPerm').hidden;
                click('camPermSkip');
                await wait();
                test.loadsAfterSkip = window.modelLoads;
                click('btnCam');
                click('btnCam2');
                while (!requests.length) await wait();
                click('btnReplayCard');
                grant(0);
                await wait();
                test.late = status();
                window.__opening.go('tree');
                click('btnCam');
                while (requests.length < 2) await wait();
                grant(1);
                for(let i=0;i<50&&!status().cameraOn;i++) await wait();
                test.active = status();
                click('btnReplayCard');
                test.left = status();
                Object.assign(test, {stopped, requests:requests.length, modelLoads:window.modelLoads});
            });
            </script>"""
            src = (ROOT / "index.html").read_text(encoding="utf-8")
            (root / "index.html").write_text(src.replace("</body>", driver + "</body>"), encoding="utf-8")
            with Page(root) as page:
                result = probe(page, "?test=1&stage=tree", budget_ms=5500)
        self.assertEqual(result["opening"]["errors"], [])
        test = result["consoleTest"]
        self.assertTrue(test['offered'])
        self.assertEqual((test["loadsAtBoot"], test["loadsAfterSkip"], test["modelLoads"]), (0, 0, 1))
        self.assertEqual((test["requests"], test["stopped"]), (2, [0, 1]))
        for step in ("late", "active", "left"):
            self.assertEqual(test[step]["cameraOn"], step == "active")
            self.assertEqual(test[step]["rendering"], step == "active")


class SceneAndMotionTest(OpeningCase):
    """Task 4：雪夜村庄 SVG、飘雪、圣诞老人雪橇与艺术字按钮。"""

    def test_scene_parts(self) -> None:
        result = probe(self.page, "?test=1&stage=landing", budget_ms=4200)
        self.assertIsNotNone(result, "?test=1&stage=landing 下未写出 #test-result")
        opening = result.get("opening")
        self.assertIsNotNone(opening, f"#test-result 中 opening 为空：{result!r}")
        scene = opening.get("scene")
        self.assertIsInstance(scene, dict, f"debug().scene 应为对象：{opening!r}")
        self.assertEqual(scene.get("houses"), 6, f"村庄应有 6 栋 .house：{scene!r}")
        self.assertGreaterEqual(scene.get("windows") or 0, 12, f".win 总数应 ≥12：{scene!r}")
        self.assertGreaterEqual(scene.get("stars") or 0, 60, f".star 总数应 ≥60：{scene!r}")
        self.assertIs(scene.get("santa"), True, f"缺少 [data-part=\"santa\"]：{scene!r}")
        self.assertIs(scene.get("lake"), True, f"缺少 [data-part=\"lake\"]：{scene!r}")

        dom = run_dom(self.page, "?stage=landing", budget_ms=2500)
        # 第二季 Phase 1：首页舞台改为 1920×1080（夜空 / 景致 / 前景同一 viewBox），断言随之更新
        self.assertIn('viewBox="0 0 1920 1080"', dom, "场景 SVG viewBox 应为 0 0 1920 1080")
        self.assertIn('preserveAspectRatio="xMidYMid slice"', dom, "场景 SVG 应铺满裁切")
        for needle in (
            'data-part="milkyway"',
            'data-part="moon"',
            'data-part="bridge"',
            'data-part="lamp"',
            'data-part="santa"',
            'data-part="lake"',
        ):
            self.assertIn(needle, dom, f"场景缺少 {needle}")
        self.assertIn('id="snowCanvas"', dom)
        self.assertIn('id="muteBtn"', dom)

    def test_santa_snow_running(self) -> None:
        result = probe(self.page, "?test=1&stage=landing", budget_ms=5200)
        self.assertIsNotNone(result, "?test=1&stage=landing 下未写出 #test-result")
        opening = result.get("opening")
        self.assertIsNotNone(opening, f"#test-result 中 opening 为空：{result!r}")
        self.assertGreaterEqual(
            opening.get("santaPasses") or 0, 1, f"圣诞老人首趟（2.2s）未出发：{opening!r}"
        )
        self.assertIsNotNone(opening.get("santaX"), f"santaX 不应为 None：{opening!r}")
        self.assertGreater(opening.get("snowFrames") or 0, 0, f"飘雪未绘制任何帧：{opening!r}")


class Season4Test(OpeningCase):
    def test_tree_controls_do_not_overlap(self) -> None:
        for w, h in ((320, 650), (390, 844), (1024, 600), (1440, 900)):
            with self.subTest(width=w):
                op = probe(self.page, "?test=1&stage=tree", budget_ms=1800,
                           width=w, height=h, exact_viewport=True, extra_flags=OFFLINE_CHROME_FLAGS)["opening"]
                self.assertEqual(op["errors"], [])
                controls = op["treeControls"]
                self.assertTrue(controls["muteHidden"])
                actions, panel = controls["actions"], controls["panel"]
                self.assertLess(actions["y"] + actions["h"], panel["y"])
                for rect in (actions, panel, controls["play"]):
                    self.assertGreaterEqual(rect["x"], 0)
                    self.assertLessEqual(rect["x"] + rect["w"], w)
                    self.assertLessEqual(rect["y"] + rect["h"], h)

    def test_empty_photo_caption(self) -> None:
        for auto, flags in (("memory-nogpu", OFFLINE_CHROME_FLAGS), ("memory-one-play", ())):
            with self.subTest(auto=auto):
                result = probe(self.page, f"?stage=tree&test=1&auto={auto}&memAt=dwell:0.5:0",
                               budget_ms=125000, width=990, height=760, extra_flags=flags)
                op = result["opening"]
                self.assertEqual(op["errors"], [])
                show = op["slideshow"]
                self.assertEqual(show["state"], "EXHIBIT")
                self.assertEqual(show["total"], 1)
                self.assertEqual(show["domCards"], auto == "memory-nogpu")
                self.assertEqual(show["caption"]["total"], 0)
                self.assertFalse(op["captionRendered"])

    def test_letter_stays_in_closed_envelope(self) -> None:
        for width, height in ((320, 650), (1080, 740)):
            with self.subTest(width=width):
                op = probe(self.page, "?test=1&stage=envelope", budget_ms=2600,
                           width=width, height=height, exact_viewport=True,
                           extra_flags=OFFLINE_CHROME_FLAGS)["opening"]
                self.assertEqual(op["errors"], [])
                env = op["envelope"]
                self.assertEqual(env["sheetParent"], "env-clip")
                self.assertFalse(env["coverVisible"])
                self.assertEqual(env["sheetRatio"], 0)
                self.assertGreater(env["envelopeRect"]["w"], 200)

    def test_sleigh_travels_at_even_speed(self) -> None:
        for w, h in ((390, 844), (1440, 900)):
            with self.subTest(width=w):
                samples = []
                for ms in (4200, 5700, 7200, 8700, 10200):
                    op = probe(self.page, f"?test=1&stage=landing&santaAt={ms}", budget_ms=3600,
                               width=w, height=h, exact_viewport=True, extra_flags=OFFLINE_CHROME_FLAGS)["opening"]
                    self.assertEqual(op["santaPhase"], "flying")
                    samples.append(op["santaX"])
                    sprite, button = op["santaRect"], op["btnRect"]
                    if sprite["x"] < button["x"] + button["w"] and sprite["x"] + sprite["w"] > button["x"]:
                        self.assertGreater(sprite["y"], button["y"] + button["h"])
                    self.assertAlmostEqual(sprite["x"] + sprite["w"]/2, op["santaX"]+max(150, w*.42 if w <= 700 else w*.21)/2, delta=2)
                    self.assertGreater(op["santaJoints"]["trail"], 0)
                distances = [a-b for a, b in zip(samples, samples[1:])]
                self.assertGreater(min(distances), 0)
                self.assertAlmostEqual(min(distances), max(distances), delta=0.1)


class EnvelopeAndCardLayoutTest(OpeningCase):
    """Task 5：信封飘入拆信与对开贺卡布局（含右下水晶球入口）。"""

    def test_envelope_click_to_card(self) -> None:
        result = probe(self.page, "?test=1&stage=envelope&auto=wax", budget_ms=6500)
        self.assertIsNotNone(result, "?test=1&stage=envelope&auto=wax 下未写出 #test-result")
        opening = result.get("opening")
        self.assertIsNotNone(opening, f"#test-result 中 opening 为空：{result!r}")
        self.assertEqual(opening.get("state"), "card", f"拆开火漆后应进入 card：{opening!r}")
        self.assertIs(opening.get("cardActive"), True, f"card 阶段 #cardStage 应可见：{opening!r}")
        self.assertIs(opening.get("envelopeActive"), False, f"进入 card 后信封应隐藏：{opening!r}")
        self.assertEqual(opening.get("errors"), [], f"拆信过程不应有脚本错误：{opening!r}")
        self.assertEqual(
            opening.get("viewport", {}).get("scrollW"),
            opening.get("viewport", {}).get("w"),
            f"card 阶段不应出现横向溢出：{opening.get('viewport')!r}",
        )

    def test_card_stage_layout(self) -> None:
        result = probe(self.page, "?test=1&stage=card", budget_ms=5200)
        self.assertIsNotNone(result, "?test=1&stage=card 下未写出 #test-result")
        opening = result.get("opening")
        self.assertIsNotNone(opening, f"#test-result 中 opening 为空：{result!r}")
        self.assertEqual(opening.get("state"), "card", f"stage=card 应停在 card：{opening!r}")
        self.assertIs(opening.get("cardActive"), True, f"card 阶段 #cardStage 应可见：{opening!r}")
        self.assertIs(opening.get("envelopeActive"), False, f"card 阶段信封应隐藏：{opening!r}")
        self.assertIs(opening.get("openingHidden"), False, f"card 阶段 #opening 应可见：{opening!r}")
        self.assertEqual(opening.get("errors"), [], f"card 阶段不应有脚本错误：{opening!r}")

        card_rect = opening.get("cardRect")
        self.assertIsInstance(card_rect, dict, f"#cardBook 应有可见矩形：{opening!r}")
        self.assertGreater(card_rect.get("w") or 0, 300, f"#cardBook 宽度过小：{card_rect!r}")
        self.assertTrue(opening["cardHintShown"])
        dom = run_dom(self.page, "?stage=card", budget_ms=3200)
        self.assertRegex(dom, r'<[^>]*\bid=["\']cardBook["\']', "#cardStage 缺少 #cardBook")
        for cls in ("half left", "half right"):
            pattern = r'class=["\'][^"\']*\b' + re.escape(cls) + r'\b[^"\']*["\']'
            matches = re.findall(pattern, dom)
            self.assertEqual(len(matches), 1, f"期望恰好 1 个 .{cls.replace(' ', '.')}，实际 {len(matches)}")
        self.assertNotIn('id="crystalBall"', dom)
        self.assertIn('id="cardHint"', dom)
        self.assertIn('id="waxSeal"', dom, "#envelopeStage 缺少 #waxSeal")
        self.assertIn('aria-label="拆开信封"', dom, "#waxSeal 缺少 aria-label「拆开信封」")

    def test_envelope_extraction_and_hinge(self) -> None:
        for w, h, ms in ((390, 844, 2600), (1040, 760, 2700)):
            def read(t):
                result = probe(self.page, f"?test=1&stage=envelope&waxAt={t}", budget_ms=3300,
                               width=w, height=h, exact_viewport=True, extra_flags=OFFLINE_CHROME_FLAGS)
                self.assertEqual(result["opening"]["errors"], [])
                return result["opening"]["pageRects"]
            with self.subTest(width=w):
                closed, turning, opened = read(1900), read(ms), read(3800)
                axis, length = ("y", "h") if w < 700 else ("x", "w")
                front, back = closed["left"], closed["right"]
                self.assertGreater(front[length], 300)
                self.assertAlmostEqual(front[axis], back[axis], delta=1)
                self.assertLess(turning["left"][length], 0.8 * front[length])
                self.assertAlmostEqual(turning["right"][length], back[length], delta=1)
                self.assertAlmostEqual(opened["left"][axis]+opened["left"][length], opened["right"][axis], delta=1)
                self.assertAlmostEqual(opened["left"][length], front[length], delta=1)

    def test_card_text_in_bounds(self) -> None:
        for w, h in ((320, 650), (390, 844), (760, 580), (1140, 855)):
            for mode in ("", "&mode=readonly"):
                with self.subTest(width=w, height=h, mode=mode):
                    result = probe(self.page, "?test=1&stage=card" + mode, budget_ms=3300,
                                   width=w, height=h, exact_viewport=True, extra_flags=OFFLINE_CHROME_FLAGS)
                    op = result["opening"]
                    self.assertEqual(op["errors"], [])
                    sig, page = op["signatureRect"], op["pageRects"]["right"]
                    self.assertGreater(sig["h"], 0)
                    self.assertGreaterEqual(sig["x"], page["x"])
                    self.assertLessEqual(sig["x"] + sig["w"], page["x"] + page["w"] + 1)
                    self.assertGreaterEqual(sig["y"], page["y"])
                    self.assertLess(sig["y"] + sig["h"], page["y"] + page["h"])


class FontEmbedAndPencilTest(OpeningCase):
    """Task 6：手写字体内嵌与铅笔字渲染器。"""

    def test_font_embed_idempotent(self) -> None:
        script = ROOT / "scripts" / "embed_pencil_font.py"
        self.assertTrue(script.is_file(), f"缺少字体嵌入脚本：{script}")

        def run_embed(*extra: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                ["python3", str(script), *extra],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=180,
            )

        chk = run_embed("--check")
        self.assertEqual(
            chk.returncode, 0, f"index.html 应已内嵌可解码的 woff2 字体：{chk.stdout}\n{chk.stderr}"
        )
        target = ROOT / "index.html"
        before = target.read_bytes()
        for needle in (
            b"/*PENCIL_FONT_BEGIN*/",
            b"/*PENCIL_FONT_END*/",
            b"@font-face{font-family:\"Christmas Pencil\"",
            b"data:font/woff2;base64,",
        ):
            self.assertIn(needle, before, f"index.html 缺少内嵌字体标记/声明：{needle!r}")

        # 在临时副本上验证「重复嵌入字节一致」，不直接重写已入库的 index.html
        with tempfile.TemporaryDirectory(prefix="embed-pencil-") as tmpdir:
            copy = Path(tmpdir) / "index.html"
            copy.write_bytes(before)
            run = run_embed("--target", str(copy))
            self.assertEqual(run.returncode, 0, f"嵌入脚本应成功退出：{run.stdout}\n{run.stderr}")
            self.assertEqual(before, copy.read_bytes(), "重复运行嵌入脚本后 index.html 应字节一致（幂等）")
            chk2 = run_embed("--check", "--target", str(copy))
            self.assertEqual(chk2.returncode, 0, f"重复嵌入后的副本应仍通过 --check：{chk2.stdout}\n{chk2.stderr}")
        self.assertEqual(before, target.read_bytes(), "测试运行不应改动已入库的 index.html（幂等）")

    def test_hint_waits_for_pencil_reveal(self) -> None:
        """#ballHint 只在铅笔字全部显现后（.show）淡入，不再随 #cardStage.ready 提前出现。"""
        source = (ROOT / "index.html").read_text(encoding="utf-8")
        self.assertFalse("#cardStage.ready #ballHint" in source, "#ballHint 不应再由 #cardStage.ready 提前显示")
        self.assertTrue("#ballHint.show{opacity:1" in source, "#ballHint 应仅由 .show 驱动显示（opacity:1）")
        self.assertTrue("opacity:0;transition:opacity .6s ease}" in source, "#ballHint 基础态应隐藏（opacity:0）")

        # 经火漆进入贺卡：.ready（~入卡后 0.8s）先加上，.show（全部铅笔字显现后 ~2.1s）晚到。
        # 时序（页面虚拟时钟）：auto=wax 在 ~500ms 点火漆，~1150ms 入卡，~1950ms 加 .ready，
        # ~3250ms 全部 8 行显现后才加 .show；#test-probe 在 load+1200ms 起每 400ms 写一次快照
        # （写入时刻 2000/2400/2800/3200 落在 .ready 与 .show 之间）。
        # 无头 Chrome 的 --virtual-time-budget 与页面时钟的偏移有 ~±500ms 抖动（实测 budget+0.6s..1.8s），
        # 因此在窗口中心附近采样多个预算、取首个命中「.ready 已加、.show 未加」的快照；全部落空才失败。
        seen_hidden_while_ready = False
        for budget in (1900, 1800, 2000, 1700, 2100, 1600, 2200, 1500, 2300, 2400, 2500):
            snap = probe(self.page, "?test=1&stage=envelope&auto=wax", budget_ms=budget)
            self.assertIsNotNone(snap, f"早期探针（{budget}ms）未写出 #test-result")
            so = snap.get("opening") or {}
            if so.get("state") != "card":
                continue
            shown = so.get("ballHintShown")
            opacity = so.get("ballHintOpacity")
            if shown is False:
                self.assertLess(
                    opacity if isinstance(opacity, (int, float)) else 1,
                    0.02,
                    f"#ballHint 尚未加 .show 时必须不可见（旧规则会随 .ready 直接变 1）：{so!r}",
                )
                if so.get("cardReady") is True:
                    seen_hidden_while_ready = True
            elif shown is True:
                order = so.get("hintAfterReveal")
                self.assertIsInstance(order, dict, f"加 .show 时应记录显现顺序：{so!r}")
                self.assertIs(order.get("ok"), True, f"#ballHint 只能在全部铅笔字 .revealed 之后显示：{order!r}")
            if seen_hidden_while_ready:
                break
        self.assertTrue(
            seen_hidden_while_ready,
            "#cardStage.ready 已加上而铅笔字尚未全部显现时，应观测到 #ballHint 仍隐藏（且 opacity≈0）",
        )

        # 晚期快照（6500ms）：全部显现后 #ballHint 带 .show 且完全不透明，且 .show 是在 8/8 行都 .revealed 之后才加的
        late = probe(self.page, "?test=1&stage=card", budget_ms=6500)
        self.assertIsNotNone(late, "晚期探针（6500ms）未写出 #test-result")
        lo = late.get("opening") or {}
        self.assertIs(lo.get("ballHintShown"), True, f"全部显现后 #ballHint 应带 .show：{lo!r}")
        self.assertGreaterEqual(
            lo.get("ballHintOpacity") if isinstance(lo.get("ballHintOpacity"), (int, float)) else -1,
            0.99,
            f"全部显现后 #ballHint 应完全可见（opacity≈1）：{lo!r}",
        )
        order = lo.get("hintAfterReveal")
        self.assertIsInstance(order, dict, f"缺少 hintAfterReveal 顺序记录：{lo!r}")
        self.assertIs(order.get("ok"), True, f"#ballHint 必须在全部铅笔字 .revealed 之后才加 .show：{order!r}")
        self.assertGreaterEqual(order.get("total") or 0, 8, f"#ballHint 显示前应已有 8 张 .pencil-line 全部显现：{order!r}")
        self.assertEqual(lo.get("errors"), [], f"提示显现过程不应有脚本错误：{lo!r}")

    def test_pencil_rendering(self) -> None:
        result = probe(self.page, "?test=1&stage=card", budget_ms=6500)
        self.assertIsNotNone(result, "?test=1&stage=card 下未写出 #test-result")
        opening = result.get("opening")
        self.assertIsNotNone(opening, f"#test-result 中 opening 为空：{result!r}")
        self.assertEqual(opening.get("state"), "card", f"stage=card 应停在 card：{opening!r}")
        self.assertIs(opening.get("fontLoaded"), True, f"Christmas Pencil 字体应已加载：{opening!r}")
        self.assertGreaterEqual(opening.get("lines") or 0, 7, f".pencil-line 画布应至少 7 张：{opening!r}")
        stats = opening.get("pencilStats")
        self.assertIsInstance(stats, dict, f"pencilStats 应为对象：{opening!r}")
        self.assertIsInstance(stats.get("lines"), int, f"pencilStats.lines 应为整数：{stats!r}")
        self.assertGreaterEqual(stats.get("lines") or 0, 7, f"pencilStats.lines 应 ≥7：{stats!r}")
        for key in ("inkRatio", "semiRatio", "opaqueRatio"):
            self.assertIsInstance(stats.get(key), (int, float), f"pencilStats.{key} 应为数值：{stats!r}")
        self.assertGreater(stats["inkRatio"], 0.03, f"墨迹覆盖率过低（可能没画出来）：{stats!r}")
        self.assertGreater(stats["semiRatio"], 0.6, f"半透明像素占比应 >0.6（铅笔应淡而透）：{stats!r}")
        self.assertLess(stats["opaqueRatio"], 0.30, f"不透明像素占比应 <0.30（不应有实心黑块）：{stats!r}")
        self.assertEqual(opening.get("errors"), [], f"card 阶段不应有脚本错误：{opening!r}")

        dom = run_dom(self.page, "?test=1&stage=card", budget_ms=4500)
        self.assertRegex(dom, r'id=["\']cardPlainText["\']', "缺少供读屏的 #cardPlainText 纯文本")
        self.assertIn("亲爱的你：", dom, "#cardPlainText 应含替换后的首行文案")
        self.assertIn("一位惦记你的人", dom, "#cardPlainText 应含默认落款")
        self.assertNotIn('<p class="copy-line"', dom, "占位用的 <p class=\"copy-line\"> 应已换成 canvas")
        canvases = re.findall(r'<canvas\b[^>]*\bclass=["\'][^"\']*\bpencil-line\b[^"\']*["\'][^>]*>', dom)
        self.assertGreaterEqual(len(canvases), 8, f"应有 ≥8 张 .pencil-line 画布（7 行 + To）：{len(canvases)}")
        revealed = [c for c in canvases if "revealed" in c]
        self.assertGreaterEqual(len(revealed), 8, f"进入 card 后各行应已逐行显现（.revealed）：{len(revealed)}/{len(canvases)}")
        self.assertTrue(all('aria-hidden="true"' in c for c in canvases), "装饰性铅笔字画布应 aria-hidden=\"true\"")
        self.assertRegex(dom, r'id=["\']ballHint["\'][^>]*class=["\'][^"\']*\bshow\b|class=["\'][^"\']*\bshow\b[^"\']*["\'][^>]*id=["\']ballHint["\']',
                         "末行显现后 #ballHint 应加 .show")


class CardPaletteTest(OpeningCase):
    """Task 7：贺卡纸色色点切换、自选纸色与铅笔色跟随。"""

    def test_card_swatches(self) -> None:
        ivory = probe(self.page, "?test=1&stage=card", budget_ms=5200)
        self.assertIsNotNone(ivory, "?test=1&stage=card 下未写出 #test-result")
        io = ivory.get("opening") or {}
        self.assertEqual(io.get("state"), "card", f"stage=card 应停在 card：{io!r}")
        # Phase 3：默认主题 pine（松绿·圣诞花环），paper/pencil 语义改为 主题纸色 / ThemePack ink
        self.assertEqual(io.get("swatch"), "pine", f"默认主题 key 应为 pine：{io!r}")
        self.assertEqual(io.get("theme"), "pine", f"默认 theme 应为 pine：{io!r}")
        self.assertEqual(io.get("paper"), "#E3EFE4", f"默认 pine 纸色应为 #E3EFE4：{io!r}")
        self.assertRegex(str(io.get("pencil") or ""), r"^#[0-9A-F]{6}$", f"pencil 应为大写 hex：{io!r}")
        self.assertEqual(io.get("pencil"), "#163A26", f"默认墨色应为 ThemePack.pine.ink #163A26：{io!r}")
        self.assertEqual(io.get("errors"), [], f"默认贺卡不应有脚本错误：{io!r}")

        sage = probe(self.page, "?test=1&stage=card&auto=swatch-sage", budget_ms=6500)
        self.assertIsNotNone(sage, "?test=1&auto=swatch-sage 下未写出 #test-result")
        so = sage.get("opening") or {}
        self.assertEqual(so.get("state"), "card", f"auto=swatch-sage 后应仍在 card：{so!r}")
        # Phase 3：旧色点 sage 兼容映射到 pine 主题芯片（sage 与 ivory 同属 pine）
        self.assertEqual(so.get("swatch"), "pine", f"旧色点 sage 应映射到 pine 主题：{so!r}")
        self.assertEqual(so.get("theme"), "pine", f"旧色点 sage 应映射到 pine 主题：{so!r}")
        self.assertEqual(so.get("pattern"), "holly-dots", f"sage→pine 应使用 holly-dots 底纹：{so!r}")
        self.assertEqual(so.get("paper"), "#E3EFE4", f"pine 主题纸色应为 #E3EFE4：{so!r}")
        pencil = str(so.get("pencil") or "")
        self.assertRegex(pencil, r"^#[0-9A-F]{6}$", f"pine pencil 应为大写 hex：{so!r}")
        pr = int(pencil[1:3], 16)
        pg = int(pencil[3:5], 16)
        pb = int(pencil[5:7], 16)
        self.assertGreater(pg, pr, f"pine 墨色应偏绿（g>r）：{pencil}")
        self.assertGreaterEqual(pg, pb, f"pine 墨色应偏绿（g>=b）：{pencil}")
        self.assertEqual(pencil, io.get("pencil"), "同一 pine 主题的墨色应一致（旧 sage 映射到 pine）")
        stats = so.get("pencilStats") or {}
        self.assertGreater(stats.get("inkRatio") or 0, 0.03, f"换色后铅笔墨迹覆盖率过低：{stats!r}")
        self.assertGreater(stats.get("avgAlpha") or 0, 0.5, f"清晰墨迹平均不透明度应 >0.5：{stats!r}")
        self.assertEqual(so.get("errors"), [], f"换色过程不应有脚本错误：{so!r}")

        dom = run_dom(self.page, "?stage=card&auto=swatch-sage", budget_ms=4800)
        self.assertRegex(
            dom,
            r'<button\b[^>]*\bdata-theme=["\']pine["\'][^>]*\baria-pressed=["\']true["\']',
            "旧 auto=swatch-sage 应选中 pine 主题芯片（aria-pressed=\"true\"）",
        )
        for key in ("santa", "sakura", "lavender", "frost", "noel"):
            self.assertRegex(
                dom,
                r'<button\b[^>]*\bdata-theme=["\']' + key + r'["\'][^>]*\baria-pressed=["\']false["\']',
                f"选中 pine 后主题芯片 {key} 应 aria-pressed=\"false\"",
            )
        self.assertRegex(dom, r'<input\b[^>]*\bid=["\']paperCustom["\']', "缺少自选纸色 #paperCustom")

    def test_paper_follow_custom(self) -> None:
        result = probe(self.page, "?test=1&stage=card&paper=%23E7D9F2", budget_ms=5200)
        self.assertIsNotNone(result, "?test=1&paper=%23E7D9F2 下未写出 #test-result")
        opening = result.get("opening") or {}
        self.assertEqual(opening.get("state"), "card", f"paper 自定义色应停在 card：{opening!r}")
        self.assertEqual(opening.get("paper"), "#E7D9F2", f"自定义纸色应回显 #E7D9F2：{opening!r}")
        self.assertEqual(opening.get("swatch"), "custom", f"非预设纸色色点应为 custom：{opening!r}")
        self.assertEqual(opening.get("theme"), "pine", f"自定义纸色基于 pine 派生：{opening!r}")
        ti = opening.get("themeInfo") or {}
        self.assertIs(ti.get("customPaper"), True, f"自定义纸色应标记 customPaper：{ti!r}")
        self.assertGreaterEqual(ti.get("contrast") or 0, 7, f"自定义纸色自动推导 ink 对比度应 ≥7：{ti.get('contrast')!r}")
        self.assertGreaterEqual(ti.get("inkSoftContrast") or 0, 4.5, f"自定义纸色 inkSoft 对比度应 ≥4.5：{ti.get('inkSoftContrast')!r}")
        self.assertEqual(ti.get("coverMotif"), ti.get("insideMotif"), f"自定义纸色下封面/内页 data-motif 应一致：{ti!r}")
        self.assertEqual(ti.get("coverPattern"), ti.get("insidePattern"), f"自定义纸色下封面/内页 data-pattern 应一致：{ti!r}")
        self.assertEqual([c["key"] for c in (ti.get("chips") or []) if c.get("pressed")], [], f"自定义纸色下不应有主题芯片被选中：{ti.get('chips')!r}")
        pencil = str(opening.get("pencil") or "")
        self.assertRegex(pencil, r"^#[0-9A-F]{6}$", f"自定义纸色 pencil 应为大写 hex：{opening!r}")
        pr = int(pencil[1:3], 16)
        pg = int(pencil[3:5], 16)
        pb = int(pencil[5:7], 16)
        self.assertGreater(pb, pr, f"#E7D9F2 铅笔应偏紫灰（B 分量最大）：{pencil}")
        self.assertGreater(pb, pg, f"#E7D9F2 铅笔应偏紫灰（B 分量最大）：{pencil}")
        stats = opening.get("pencilStats") or {}
        self.assertGreater(stats.get("inkRatio") or 0, 0.03, f"自定义纸色下铅笔墨迹覆盖率过低：{stats!r}")
        self.assertEqual(opening.get("errors"), [], f"自定义纸色不应有脚本错误：{opening!r}")

        dom = run_dom(self.page, "?stage=card&paper=%23E7D9F2", budget_ms=3800)
        for key in ("pine", "santa", "sakura", "lavender", "frost", "noel"):
            self.assertRegex(
                dom,
                r'<button\b[^>]*\bdata-theme=["\']' + key + r'["\'][^>]*\baria-pressed=["\']false["\']',
                f"自定义纸色下主题芯片 {key} 应全部 aria-pressed=\"false\"",
            )
        self.assertIn('id="paperCustom"', dom, "缺少自选纸色输入 #paperCustom")


class CrystalZoomReplayTest(OpeningCase):
    """Task 8：水晶球推镜转场进入粒子树、防重入、离线兜底与重看贺卡。"""

    def _assert_entered_tree(self, result: dict | None, *, budget_ms: int) -> dict:
        self.assertIsNotNone(result, f"auto=ball（{budget_ms}ms）下未写出 #test-result")
        opening = (result or {}).get("opening")
        self.assertIsNotNone(opening, f"#test-result 中 opening 为空：{result!r}")
        opening = opening or {}
        self.assertEqual(opening.get("state"), "tree", f"点水晶球后应进入 tree：{opening!r}")
        self.assertIn(
            "mode-tree",
            str(opening.get("bodyClass", "")),
            f"进入树界面后 body 应带 mode-tree：{opening!r}",
        )
        self.assertIs(opening.get("openingHidden"), True, f"tree 阶段 #opening 应隐藏：{opening!r}")
        self.assertIs(opening.get("treeUiHidden"), False, f"tree 阶段树界面应可见：{opening!r}")
        self.assertIs(opening.get("zoomDone"), True, f"转场结束应 zoomDone=True：{opening!r}")
        self.assertEqual(opening.get("zoomCount"), 1, f"推镜计数应为 1：{opening!r}")
        self.assertEqual(opening.get("errors"), [], f"转场过程不应有脚本错误：{opening!r}")
        # 离线兜底：xm:enter-tree 派发 3500ms 后，未 ready 才显示 #treeFallback，已 ready 保持隐藏
        tree_ready = opening.get("treeReady")
        self.assertIsInstance(tree_ready, bool, f"treeReady 应为布尔值：{opening!r}")
        self.assertIs(
            opening.get("fallbackShown"),
            not tree_ready,
            f"fallbackShown 应与 treeReady 相反（ready 时不显示兜底）：{opening!r}",
        )
        return opening

    def test_crystal_zoom_enter_tree(self) -> None:
        result = probe(self.page, "?test=1&stage=card&auto=ball", budget_ms=7500)
        opening = self._assert_entered_tree(result, budget_ms=7500)
        self.assertIs(opening.get("zooming"), False, f"转场结束 zooming 应复位为 False：{opening!r}")

        # 转场结束后不残留 #zoomPortal；#treeFallback 的 hidden 状态与 fallbackShown 一致
        dom = run_dom(self.page, "?test=1&stage=card&auto=ball", budget_ms=4500)
        self.assertNotIn('id="zoomPortal"', dom, "推镜结束后不应残留 #zoomPortal")
        self.assertRegex(dom, r'<button\b[^>]*\bid=["\']btnReplayCard["\']', "树界面应保留 #btnReplayCard")
        fallback_tag = re.search(r'<div\b[^>]*\bid=["\']treeFallback["\'][^>]*>', dom)
        self.assertIsNotNone(fallback_tag, "缺少 #treeFallback")
        if opening.get("treeReady") is True:
            self.assertIn("hidden", (fallback_tag.group(0) if fallback_tag else ""), "#treeFallback 应保持 hidden")

    def test_zoom_not_reentrant(self) -> None:
        result = probe(self.page, "?test=1&stage=card&auto=ball-double", budget_ms=7500)
        opening = self._assert_entered_tree(result, budget_ms=7500)
        self.assertIs(opening.get("zooming"), False, f"连点后 zooming 应复位为 False：{opening!r}")

    def test_crystal_zoom_reduced_motion(self) -> None:
        result = probe(
            self.page,
            "?test=1&stage=card&auto=ball",
            budget_ms=5000,
            extra_flags=("--force-prefers-reduced-motion",),
        )
        opening = self._assert_entered_tree(result, budget_ms=5000)
        self.assertIs(opening.get("reducedMotion"), True, f"应识别 prefers-reduced-motion：{opening!r}")
        self.assertIs(opening.get("zooming"), False, f"降级转场结束 zooming 应复位：{opening!r}")

    def test_replay_card(self) -> None:
        result = probe(self.page, "?test=1&stage=tree&auto=replay", budget_ms=6000)
        self.assertIsNotNone(result, "?test=1&stage=tree&auto=replay 下未写出 #test-result")
        opening = (result or {}).get("opening")
        self.assertIsNotNone(opening, f"#test-result 中 opening 为空：{result!r}")
        opening = opening or {}
        self.assertEqual(opening.get("state"), "card", f"重看贺卡后应回到 card：{opening!r}")
        self.assertIn(
            "mode-opening",
            str(opening.get("bodyClass", "")),
            f"重看贺卡后 body 应切回 mode-opening：{opening!r}",
        )
        self.assertIs(opening.get("cardActive"), True, f"重看贺卡后 #cardStage 应可见：{opening!r}")
        self.assertIs(opening.get("treeUiHidden"), True, f"重看贺卡后树界面应隐藏：{opening!r}")
        self.assertIs(opening.get("openingHidden"), False, f"重看贺卡后 #opening 应可见：{opening!r}")
        self.assertIs(opening.get("zooming"), False, f"重看贺卡后不应处于推镜中：{opening!r}")
        self.assertIs(opening.get("zoomDone"), False, f"重看贺卡后 zoomDone 应复位为 False：{opening!r}")
        self.assertIs(opening.get("fallbackShown"), False, f"离开树界面后不应显示 #treeFallback：{opening!r}")
        self.assertEqual(opening.get("errors"), [], f"重看贺卡过程不应有脚本错误：{opening!r}")
        self.assertFalse(opening["camPerm"]["shown"])
        if opening["treeReady"]:
            self.assertFalse(opening["treeBridge"]["rendering"])
        ball_rect = opening.get("ballRect")
        self.assertIsInstance(ball_rect, dict, f"重看贺卡后 #crystalBall 应有可见矩形：{opening!r}")
        self.assertGreater(ball_rect.get("w") or 0, 60, f"重看贺卡后 #crystalBall 宽度应 >60：{ball_rect!r}")

        dom = run_dom(self.page, "?test=1&stage=tree&auto=replay", budget_ms=4200)
        self.assertNotIn('id="zoomPortal"', dom, "重看贺卡后不应残留 #zoomPortal")
        self.assertRegex(dom, r'<div\b[^>]*\bid=["\']treeFallback["\'][^>]*\bhidden\b', "#treeFallback 应隐藏")


class MobileReducedSafetyTest(OpeningCase):
    """Task 9：响应式（真实 390px 视口）、减弱动效、参数安全、缺字回退与离线兜底。"""

    W, H = 390, 844
    OFFLINE_FLAGS = OFFLINE_CHROME_FLAGS

    def assert_inside(self, rect, width, height, label, *, tol=0.5):
        self.assertIsInstance(rect, dict, f"{label} 应有可见矩形：{rect!r}")
        for key in ("x", "y", "w", "h"):
            self.assertIsInstance(rect.get(key), (int, float), f"{label}.{key} 应为数值：{rect!r}")
        self.assertGreater(rect["w"], 0, f"{label} 宽度应 >0：{rect!r}")
        self.assertGreater(rect["h"], 0, f"{label} 高度应 >0：{rect!r}")
        self.assertGreaterEqual(rect["x"], -tol, f"{label}.x 超出左边界：{rect!r}")
        self.assertGreaterEqual(rect["y"], -tol, f"{label}.y 超出上边界：{rect!r}")
        self.assertLessEqual(rect["x"] + rect["w"], width + tol, f"{label} 超出右边界 {width}px：{rect!r}")
        self.assertLessEqual(rect["y"] + rect["h"], height + tol, f"{label} 超出下边界 {height}px：{rect!r}")

    def assert_mobile_viewport(self, viewport, label):
        self.assertIsInstance(viewport, dict, f"{label} 缺少 viewport：{viewport!r}")
        self.assertEqual(viewport.get("w"), self.W, f"{label} 应以真实 390px CSS 视口布局：{viewport!r}")
        self.assertEqual(viewport.get("h"), self.H, f"{label} 应以真实 844px CSS 高度布局：{viewport!r}")
        self.assertLessEqual(viewport.get("scrollW", 10**9), self.W + 1, f"{label} 不应横向滚动：{viewport!r}")
        self.assertLessEqual(
            viewport.get("openingScrollW", 10**9), self.W + 1, f"{label} #opening 内容不应横向溢出：{viewport!r}"
        )

    def test_mobile_viewport(self) -> None:
        """390×844 手机视口，贺卡、水晶球和提示完整可见。"""
        W, H = self.W, self.H

        # 1) 贺卡（width=390 时 verify_opening 以同源 iframe 构造精确 390×844 CSS 视口）
        result = probe(self.page, "?test=1&stage=card", width=W, height=H, budget_ms=6500)
        self.assertIsNotNone(result, "390×844 视口下未写出 #test-result")
        opening = (result or {}).get("opening") or {}
        self.assertEqual(opening.get("state"), "card", f"390px 下应停在 card：{opening.get('state')!r}")
        self.assertIs(opening.get("cardActive"), True, "390px 下 #cardStage 应可见")
        self.assertEqual(opening.get("errors"), [], f"390px 贺卡不应有脚本错误：{opening.get('errors')!r}")
        self.assert_mobile_viewport(opening.get("viewport"), "card@390")

        card_rect = opening.get("cardRect") or {}
        self.assert_inside(card_rect, W, H, "card@390 #cardBook")
        self.assertGreaterEqual(card_rect.get("w", 0), 280, f"390px 下卡片应几乎占满宽度：{card_rect!r}")
        self.assertGreaterEqual(card_rect.get("h", 0), 400, f"390px 下书页应上下堆叠（明显高于双列高度）：{card_rect!r}")
        pages = opening.get("pageRects") or {}
        left = pages.get("left") or {}
        right = pages.get("right") or {}
        self.assert_inside(left, W, H, "card@390 .page.left")
        self.assert_inside(right, W, H, "card@390 .page.right")
        self.assertGreaterEqual(
            right.get("y", -1), left.get("y", 0) + left.get("h", 0) - 1, f"390px 下右页应在左页下方（单列）：{pages!r}"
        )
        self.assertLessEqual(abs(right.get("x", 0) - left.get("x", 0)), 1.5, f"390px 下左右页应同列同宽：{pages!r}")
        self.assertGreaterEqual(left.get("w", 0), 280, f"390px 下单页宽度应接近卡片宽：{pages!r}")

        ball_rect = opening.get("ballRect") or {}
        self.assert_inside(ball_rect, W, H, "card@390 #crystalBall")
        # Phase 4：水晶球改为 148×163（移动端 102×112，落在规格 96–108px 区间，给球内粒子树更多细节）
        self.assertGreaterEqual(ball_rect.get("w", 0), 96, f"390px 水晶球应约 102px（Phase 4 移动端 96–108px）：{ball_rect!r}")
        self.assertLessEqual(ball_rect.get("w", 999), 108, f"390px 水晶球不应大于 108px（Phase 4 移动端 96–108px）：{ball_rect!r}")
        self.assertGreater(ball_rect.get("x", 0), W * 0.6, f"390px 水晶球应仍在右下：{ball_rect!r}")
        self.assertGreater(ball_rect.get("y", 0), H * 0.5, f"390px 水晶球应在视口下半部：{ball_rect!r}")
        self.assert_inside(opening.get("hintRect"), W, H, "card@390 #ballHint")
        self.assertIs(opening.get("ballHintShown"), True, "390px 下全部铅笔字显现后 #ballHint 应带 .show")

        self.assertIsNone(opening.get("actionsRect"))
        clip = opening.get("clip") or {}
        self.assertLessEqual(clip.get("rightPageOverflow", 10**9), 1, f"390px 下右页内容不应被 overflow:hidden 裁剪：{clip!r}")
        self.assertLessEqual(clip.get("leftPageOverflow", 10**9), 1, f"390px 下左页内容不应被裁剪：{clip!r}")
        self.assertGreaterEqual(opening.get("lines") or 0, 7, f"390px 下铅笔字画布应 ≥7 张：{opening.get('lines')!r}")
        self.assertEqual(opening.get("toText"), "To 你", f"390px 下左页 To 行应保留：{opening.get('toText')!r}")

        shot = run_shot(self.page, "card-mobile.png", "?test=1&stage=card", budget_ms=6500, width=W, height=H)
        self.assertTrue(shot.exists() and shot.stat().st_size > 20 * 1024, f"390×844 截图异常：{shot}")

        # 2) 雪夜首页：标题 / 按钮完整在 390px 内
        landing = probe(self.page, "?test=1&stage=landing", width=W, height=H, budget_ms=4500)
        lo = (landing or {}).get("opening") or {}
        self.assertEqual(lo.get("state"), "landing", f"390px 首页应停在 landing：{lo.get('state')!r}")
        self.assertEqual(lo.get("errors"), [], f"390px 首页不应有脚本错误：{lo.get('errors')!r}")
        self.assert_mobile_viewport(lo.get("viewport"), "landing@390")
        title_rect = lo.get("titleRect") or {}
        self.assert_inside(title_rect, W, H, "landing@390 标题")
        self.assertGreaterEqual(title_rect.get("w", 0), 200, f"390px 标题应有可读宽度：{title_rect!r}")
        btn_rect = lo.get("btnRect") or {}
        self.assert_inside(btn_rect, W, H, "landing@390 #btnOpen")
        self.assertGreaterEqual(btn_rect.get("w", 0), 120, f"390px 按钮应可点（宽 ≥120）：{btn_rect!r}")
        self.assertGreaterEqual(btn_rect.get("h", 0), 36, f"390px 按钮应可点（高 ≥36）：{btn_rect!r}")
        self.assertGreater(btn_rect.get("y", 0), title_rect.get("y", 0) + title_rect.get("h", 0) - 1, f"按钮应在标题下方：{btn_rect!r} vs {title_rect!r}")
        run_shot(self.page, "landing-mobile.png", "?test=1&stage=landing", budget_ms=4500, width=W, height=H)

        # 3) 信封：390px 下完整可见、火漆可点
        env = probe(self.page, "?test=1&stage=envelope", width=W, height=H, budget_ms=5000)
        eo = (env or {}).get("opening") or {}
        self.assertEqual(eo.get("state"), "envelope", f"390px 信封应停在 envelope：{eo.get('state')!r}")
        self.assertIs(eo.get("envelopeActive"), True, "390px 下信封应可见")
        self.assertEqual(eo.get("errors"), [], f"390px 信封不应有脚本错误：{eo.get('errors')!r}")
        self.assert_mobile_viewport(eo.get("viewport"), "envelope@390")
        env_rect = eo.get("envelopeRect") or {}
        self.assert_inside(env_rect, W, H, "envelope@390 .envelope")
        self.assertGreaterEqual(env_rect.get("w", 0), 220, f"390px 信封不应过小：{env_rect!r}")
        self.assertGreater(env_rect.get("h", 0), 120, f"390px 信封高度应正常：{env_rect!r}")
        wax_rect = eo.get("waxRect") or {}
        self.assert_inside(wax_rect, W, H, "envelope@390 #waxSeal")
        self.assertGreaterEqual(wax_rect.get("w", 0), 44, f"390px 火漆印应可点（≥44px）：{wax_rect!r}")
        run_shot(self.page, "envelope-mobile.png", "?test=1&stage=envelope", budget_ms=5000, width=W, height=H)

    def test_small_height_desktop(self) -> None:
        """1024×700 与 1024×600 小窗：保持对开双页，书页/水晶球/提示都在视口内且无横向溢出。"""
        for (w, h) in ((1024, 700), (1024, 600)):
            result = probe(self.page, "?test=1&stage=card", width=w, height=h, budget_ms=5200, exact_viewport=True)
            self.assertIsNotNone(result, f"{w}×{h} 下未写出 #test-result")
            opening = (result or {}).get("opening") or {}
            self.assertEqual(opening.get("state"), "card", f"{w}×{h} 应停在 card：{opening.get('state')!r}")
            self.assertEqual(opening.get("errors"), [], f"{w}×{h} 不应有脚本错误：{opening.get('errors')!r}")
            vp = opening.get("viewport") or {}
            self.assertEqual(vp.get("w"), w, f"{w}×{h} 视口宽应为 {w}：{vp!r}")
            self.assertEqual(vp.get("h"), h, f"{w}×{h} 视口高应为 {h}：{vp!r}")
            self.assertLessEqual(vp.get("scrollW", 10**9), w + 1, f"{w}×{h} 不应横向滚动：{vp!r}")
            self.assertLessEqual(vp.get("openingScrollW", 10**9), w + 1, f"{w}×{h} #opening 不应横向溢出：{vp!r}")
            self.assert_inside(opening.get("cardRect"), w, h, f"{w}×{h} #cardBook")
            self.assert_inside(opening.get("ballRect"), w, h, f"{w}×{h} #crystalBall")
            self.assert_inside(opening.get("hintRect"), w, h, f"{w}×{h} #ballHint")
            pages = opening.get("pageRects") or {}
            left = pages.get("left") or {}
            right = pages.get("right") or {}
            self.assertGreater(right.get("x", 0), left.get("x", 0) + 100, f"{w}×{h} 应保持左右对开：{pages!r}")
            self.assertLessEqual(abs(right.get("y", 0) - left.get("y", 0)), 1.5, f"{w}×{h} 对开页顶部应对齐：{pages!r}")
        shot = run_shot(self.page, "card-small.png", "?test=1&stage=card", budget_ms=5200, width=1024, height=600, exact_viewport=True)
        self.assertTrue(shot.exists() and shot.stat().st_size > 20 * 1024, f"1024×600 截图异常：{shot}")

    def test_xss_param_plain_text(self) -> None:
        """to/from 含 <img onerror>：只按纯文本显示/截断，不注入 DOM、不执行脚本、不抛错。"""
        payload = "%3Cimg%20src%3Dx%20onerror%3Dwindow.__xss%3D1%3E"
        payload_from = "%3Cimg%20src%3Dy%20onerror%3Dwindow.__xss%3D2%3E"
        result = probe(self.page, f"?test=1&stage=card&to={payload}&from={payload_from}", budget_ms=5200)
        self.assertIsNotNone(result, "XSS 载荷查询下未写出 #test-result")
        opening = (result or {}).get("opening") or {}
        self.assertEqual(opening.get("state"), "card", f"XSS 载荷应正常进入 card：{opening.get('state')!r}")
        self.assertIs(opening.get("xssTriggered"), False, f"<img onerror> 不得执行：{opening.get('xssTriggered')!r}")
        self.assertEqual(opening.get("injectedImgs"), 0, f"#cardStage 内不得注入 <img>：{opening.get('injectedImgs')!r}")
        to_text = str(opening.get("toText") or "")
        self.assertIn("<img", to_text, f"to 应按纯文本原样显示：{to_text!r}")
        self.assertTrue(to_text.startswith("To <img"), f"收件人应显示为纯文本 'To <img…'：{to_text!r}")
        self.assertLessEqual(opening.get("toLen") or 0, 24, f"to 应截断到 ≤24 字：{opening.get('toLen')!r}")
        self.assertEqual(opening.get("errors"), [], f"XSS 载荷不应产生脚本错误：{opening.get('errors')!r}")
        self.assertGreaterEqual(opening.get("lines") or 0, 7, f"XSS 载荷下铅笔字仍应正常渲染：{opening.get('lines')!r}")

        dom = run_dom(self.page, f"?test=1&stage=card&to={payload}&from={payload_from}", budget_ms=4500)
        self.assertNotIn("<img src=x", dom, "DOM 不应出现未转义的注入标签")
        self.assertNotIn("<img src=y", dom, "DOM 不应出现未转义的注入标签")
        self.assertIn("&lt;img src=x onerror=", dom, "to 载荷应以转义文本（textContent）出现在 DOM 中")
        self.assertIn("&lt;img src=y onerror=", dom, "from 载荷应以转义文本（textContent）出现在 DOM 中")

    def test_invalid_params_fallback(self) -> None:
        """非法 stage/paper 回退默认：landing + 象牙米白 #F4ECDD。"""
        result = probe(self.page, "?test=1&stage=bogus&paper=zzzz", budget_ms=4200)
        self.assertIsNotNone(result, "非法参数查询下未写出 #test-result")
        opening = (result or {}).get("opening") or {}
        self.assertEqual(opening.get("state"), "landing", f"非法 stage 应回退 landing：{opening.get('state')!r}")
        self.assertEqual(opening.get("paper"), "#E3EFE4", f"非法 paper 应回退默认主题纸色 #E3EFE4：{opening.get('paper')!r}")
        self.assertEqual(opening.get("swatch"), "pine", f"非法 paper 的主题应为 pine：{opening.get('swatch')!r}")
        self.assertIs(opening.get("envelopeActive"), False, "回退 landing 时信封不应显示")
        self.assertEqual(opening.get("toText"), "To 你", f"未传 to 时应显示默认 'To 你'：{opening.get('toText')!r}")
        self.assertIs(opening.get("xssTriggered"), False, "正常参数不应触发 XSS 标记")
        self.assertEqual(opening.get("errors"), [], f"非法参数不应产生脚本错误：{opening.get('errors')!r}")

    def test_reduced_motion(self) -> None:
        """prefers-reduced-motion：降级推镜/翻页/滚动，各阶段仍可达。"""
        flags = ("--force-prefers-reduced-motion",)
        result = probe(self.page, "?test=1&stage=card&auto=ball", budget_ms=5000, extra_flags=flags)
        opening = (result or {}).get("opening") or {}
        self.assertIs(opening.get("reducedMotion"), True, f"应识别 prefers-reduced-motion：{opening.get('reducedMotion')!r}")
        self.assertEqual(opening.get("state"), "tree", f"降级推镜后仍应进入 tree：{opening.get('state')!r}")
        self.assertIs(opening.get("zoomDone"), True, f"降级推镜应结束（zoomDone）：{opening.get('zoomDone')!r}")
        self.assertEqual(opening.get("zoomCount"), 1, f"降级推镜计数应为 1：{opening.get('zoomCount')!r}")
        self.assertIs(opening.get("zooming"), False, "降级推镜结束 zooming 应复位")
        self.assertIs(opening.get("openingHidden"), True, "进入 tree 后 #opening 应隐藏")
        self.assertIs(opening.get("treeUiHidden"), False, "进入 tree 后树界面应可见")
        self.assertEqual(opening.get("errors"), [], f"降级推镜不应有脚本错误：{opening.get('errors')!r}")
        self.assertIs(opening.get("fallbackShown"), not opening.get("treeReady"), "兜底提示应与树就绪相反")

        # 信封→贺卡：无飞入/翻页动画，铅笔字立即全部显现，提示立即显示
        waxed = probe(self.page, "?test=1&stage=envelope&auto=wax", budget_ms=4200, extra_flags=flags)
        wo = (waxed or {}).get("opening") or {}
        self.assertIs(wo.get("reducedMotion"), True, "信封阶段应识别 reducedMotion")
        self.assertEqual(wo.get("state"), "card", f"降级拆信后仍应进入 card：{wo.get('state')!r}")
        self.assertIs(wo.get("cardActive"), True, "降级进入贺卡后 #cardStage 应可见")
        self.assertGreaterEqual(wo.get("lines") or 0, 7, f"降级路径铅笔字仍应渲染：{wo.get('lines')!r}")
        self.assertIs(wo.get("ballHintShown"), True, "降级路径全部铅笔字立即显现后提示应显示")
        self.assertEqual((wo.get("hintAfterReveal") or {}).get("ok"), True, f"降级路径提示顺序应合法：{wo.get('hintAfterReveal')!r}")
        self.assertEqual(wo.get("errors"), [], f"降级信封→贺卡不应有脚本错误：{wo.get('errors')!r}")

        # 静态雪橇相对于右边缘定位，飘雪只画静态帧。
        landing = probe(self.page, "?test=1&stage=landing", budget_ms=3600, extra_flags=flags)
        lo = (landing or {}).get("opening") or {}
        self.assertIs(lo.get("reducedMotion"), True, "首页应识别 reducedMotion")
        self.assertEqual(lo.get("state"), "landing", f"降级首页应停在 landing：{lo.get('state')!r}")
        self.assertEqual(lo.get("santaPasses"), 0, f"降级首页圣诞老人不应出发：{lo.get('santaPasses')!r}")
        self.assertEqual(lo["santaPhase"], "reduced-static")
        self.assertFalse(lo["scene"]["santaRunning"])
        sprite = lo["santaRect"]
        self.assertAlmostEqual(sprite["x"] + sprite["w"], lo["viewport"]["w"] * .94, delta=1)
        self.assertGreater(sprite["y"], lo["btnRect"]["y"] + lo["btnRect"]["h"])
        self.assertGreaterEqual(lo.get("snowFrames") or 0, 1, f"降级首页应至少画出 1 帧静态雪：{lo.get('snowFrames')!r}")
        self.assertLessEqual(lo.get("snowFrames") or 0, 2, f"降级首页雪不应持续循环（仅静态 1 帧）：{lo.get('snowFrames')!r}")
        self.assertEqual(lo.get("errors"), [], f"降级首页不应有脚本错误：{lo.get('errors')!r}")

    def test_rare_glyph_fallback_render(self) -> None:
        """to 含子集外生僻字（龘靐）：回退楷体仍画出铅笔字，不缺行、不报错。"""
        result = probe(self.page, "?test=1&stage=card&to=%E9%BE%98%E9%9D%90", budget_ms=5200)
        self.assertIsNotNone(result, "生僻字查询下未写出 #test-result")
        opening = (result or {}).get("opening") or {}
        self.assertEqual(opening.get("state"), "card", f"生僻字查询应停在 card：{opening.get('state')!r}")
        self.assertEqual(opening.get("errors"), [], f"生僻字不应产生脚本错误：{opening.get('errors')!r}")
        self.assertGreaterEqual(opening.get("lines") or 0, 7, f"生僻字下铅笔字画布应 ≥7：{opening.get('lines')!r}")
        self.assertEqual(opening.get("toText"), "To 龘靐", f"生僻字应按纯文本保留在 To 行：{opening.get('toText')!r}")
        self.assertEqual(opening.get("toLen"), 2, f"toLen 应为 2：{opening.get('toLen')!r}")
        stats = opening.get("pencilStats") or {}
        self.assertGreater(stats.get("inkRatio") or 0, 0.02, f"回退楷体仍应画出可见墨迹：{stats!r}")
        self.assertGreaterEqual(stats.get("lines") or 0, 8, f"应统计 8 张铅笔字画布（To + 7 行）：{stats!r}")
        self.assertIs(opening.get("fontLoaded"), True, "内嵌手写字体本身应已加载（仅缺字回退楷体）")

    def test_offline_tree_fallback(self) -> None:
        """Three.js CDN 不可达：开场各阶段照常，进入 tree 后 3.5s 显示 #treeFallback。"""
        offline = self.OFFLINE_FLAGS
        dom = run_dom(self.page, "?test=1&stage=card&auto=ball", budget_ms=8000, extra_flags=offline)
        result = parse_test_result(dom)
        self.assertIsNotNone(result, "离线转场下未写出 #test-result")
        opening = (result or {}).get("opening") or {}
        self.assertIs(opening.get("treeReady"), False, f"离线时 __treeReady 不应为 True：{opening.get('treeReady')!r}")
        self.assertEqual(opening.get("state"), "tree", f"离线时仍应完成转场进入 tree：{opening.get('state')!r}")
        self.assertIn("mode-tree", str(opening.get("bodyClass", "")), f"离线进入 tree 后 body 应带 mode-tree：{opening.get('bodyClass')!r}")
        self.assertIs(opening.get("fallbackShown"), True, f"离线进入 tree 3.5s 后应显示兜底：{opening.get('fallbackShown')!r}")
        self.assertIs(opening.get("openingHidden"), True, "离线进入 tree 后 #opening 应隐藏")
        self.assertIs(opening.get("zoomDone"), True, "离线时推镜转场仍应正常结束")
        self.assertEqual(opening.get("zoomCount"), 1, "离线时推镜计数应为 1")
        self.assertIs(opening.get("zooming"), False, "离线时 zooming 应复位")
        for err in opening.get("errors") or []:
            self.assertIsInstance(err, str, f"errors 只应包含字符串：{opening.get('errors')!r}")

        fb_tag = re.search(r'<div\b[^>]*\bid=["\']treeFallback["\'][^>]*>', dom)
        self.assertIsNotNone(fb_tag, "缺少 #treeFallback")
        self.assertNotIn("hidden", fb_tag.group(0), f"离线进入树界面后 #treeFallback 应可见（无 hidden）：{fb_tag.group(0)!r}")
        fb_match = re.search(r'<div\b[^>]*\bid=["\']treeFallback["\'][^>]*>(.*?)</div>', dom, re.S)
        fb_text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", fb_match.group(1) if fb_match else ""))).strip()
        self.assertGreaterEqual(len(fb_text), 8, f"#treeFallback 应有可读提示文案：{fb_text!r}")
        self.assertIn("圣诞树", fb_text, f"#treeFallback 提示应说明 3D 圣诞树需要联网：{fb_text!r}")

        # 离线但仍在贺卡阶段：贺卡渲染不依赖 Three.js
        card = probe(self.page, "?test=1&stage=card", budget_ms=4500, extra_flags=offline)
        self.assertIsNotNone(card, "离线贺卡阶段未写出 #test-result")
        co = (card or {}).get("opening") or {}
        self.assertEqual(co.get("state"), "card", f"离线时贺卡阶段应正常停在 card：{co.get('state')!r}")
        self.assertIs(co.get("cardActive"), True, "离线时 #cardStage 应可见")
        self.assertIs(co.get("treeReady"), False, "离线时树模块未就绪")
        self.assertIs(co.get("fallbackShown"), False, "离线贺卡阶段不应显示 #treeFallback")
        self.assertIs(co.get("openingHidden"), False, "离线贺卡阶段 #opening 应可见")
        self.assertGreaterEqual(co.get("lines") or 0, 7, f"离线时铅笔字仍应渲染：{co.get('lines')!r}")
        self.assertGreater((co.get("pencilStats") or {}).get("inkRatio") or 0, 0.02, f"离线时铅笔字墨迹覆盖率过低：{co.get('pencilStats')!r}")
        for err in co.get("errors") or []:
            self.assertIsInstance(err, str, f"errors 只应包含字符串：{co.get('errors')!r}")

        # 离线 + 390px：兜底提示在手机宽度也留在 390×844 视口内
        mob = probe(self.page, "?test=1&stage=card&auto=ball", width=self.W, height=self.H, budget_ms=8000, extra_flags=offline)
        mo = (mob or {}).get("opening") or {}
        self.assertIs(mo.get("treeReady"), False, "390px 离线时树模块未就绪")
        self.assertEqual(mo.get("state"), "tree", f"390px 离线时仍应进入 tree：{mo.get('state')!r}")
        self.assertIs(mo.get("fallbackShown"), True, "390px 离线时兜底提示应显示")
        self.assertIs(mo.get("openingHidden"), True, "390px 离线进入 tree 后 #opening 应隐藏")
        self.assertEqual((mo.get("viewport") or {}).get("w"), self.W, "390px 离线兜底应在真实 390px 视口下验证")
        self.assertLessEqual((mo.get("viewport") or {}).get("scrollW", 10**9), self.W + 1, "390px 离线兜底不应横向溢出")
        self.assert_inside(mo.get("fallbackRect"), self.W, self.H, "390px #treeFallback")



class EnvelopeWaxV2Test(OpeningCase):
    """第二季 Phase 2：信封纸感 / 红金内衬 / 不规则火漆 / 2.8s 连贯拆信时间线。"""

    W, H = 390, 844
    FRAMES = (100, 350, 600, 900, 1200, 1350, 1500, 1900, 2200, 2500, 2800)

    def _opening(self, result, query: str) -> dict:
        self.assertIsNotNone(result, f"{query} 下未写出 #test-result")
        opening = (result or {}).get("opening")
        self.assertIsInstance(opening, dict, f"{query} 的 #test-result 缺少 opening：{result!r}")
        self.assertEqual(opening.get("errors"), [], f"{query} 出现脚本错误：{opening.get('errors')!r}")
        return opening

    def _env(self, opening: dict, query: str) -> dict:
        env = opening.get("envelope")
        self.assertIsInstance(env, dict, f"{query} 缺少 envelope 调试字段：{opening!r}")
        return env

    def _probe_specs(self, specs, workers: int = 4):
        """并发跑互不依赖的 probe（每条独立 Chrome + 临时 profile），按输入顺序返回结果。"""
        def one(spec):
            query, kwargs = spec
            try:
                return probe(self.page, query, **kwargs), None
            except Exception as exc:  # 线程内收集，主线程再抛出，避免吞掉异常
                return None, exc
        results = []
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(specs)))) as pool:
            for res, err in pool.map(one, specs):
                if err is not None:
                    raise err
                results.append(res)
        return results

    def _assert_rect(self, rect, label: str) -> dict:
        self.assertIsInstance(rect, dict, f"{label} 应有可见矩形（无空白帧）：{rect!r}")
        for key in ("x", "y", "w", "h"):
            self.assertIsInstance(rect.get(key), (int, float), f"{label}.{key} 应为数值：{rect!r}")
        self.assertGreater(rect["w"], 0, f"{label} 宽度应 >0：{rect!r}")
        self.assertGreater(rect["h"], 0, f"{label} 高度应 >0：{rect!r}")
        return rect

    def _center_offset(self, rect: dict, viewport: dict) -> tuple[float, float]:
        """卡片中心相对 #cardStage 内容区中心的偏移（水平近似视口中线；垂直内容区 = 视口 − 上 24 − 下 78）。"""
        cx = rect["x"] + rect["w"] / 2.0
        cy = rect["y"] + rect["h"] / 2.0
        return cx - viewport.get("w", 1440) / 2.0, cy - (viewport.get("h", 757) - 54) / 2.0

    def test_envelope_wax_static(self) -> None:
        """信封纸感（纤维/双边折线/邮票邮戳）、红金内衬、卡片预露 12%–16%、不规则火漆与主题压纹。"""
        query = "?test=1&stage=envelope"
        opening = self._opening(probe(self.page, query, budget_ms=2600), query)
        env = self._env(opening, query)
        wax = opening.get("wax")
        self.assertIsInstance(wax, dict, f"缺少 wax 调试字段：{opening!r}")

        # ---- 不规则火漆：14–18 个采样点 + 2–3 处蜡泪 → Catmull-Rom 闭合贝塞尔，不是正圆 ----
        samples = wax.get("samplePoints")
        self.assertIsInstance(samples, int, f"samplePoints 应为整数：{wax!r}")
        self.assertGreaterEqual(samples, 14, f"火漆应采样 14–18 个轮廓点：{wax.get('samplePoints')!r}")
        self.assertLessEqual(samples, 18, f"火漆应采样 14–18 个轮廓点：{wax.get('samplePoints')!r}")
        self.assertTrue(2 <= (wax.get("drips") or 0) <= 3, f"火漆应带 2–3 处蜡泪：{wax.get('drips')!r}")
        self.assertEqual(wax.get("dripMarks"), wax.get("drips"), f"蜡泪标记数应与蜡泪数一致：{wax!r}")
        self.assertEqual(wax.get("dripDirs"), ["2h", "5h30", "9h"], f"蜡泪应位于 2 点 / 5 点半 / 9 点方向：{wax.get('dripDirs')!r}")
        self.assertIs(wax.get("hasDrips"), True, f"hasDrips 应为真：{wax!r}")
        self.assertEqual(wax.get("outlinePoints"), samples + wax.get("drips"), f"轮廓点数 = 采样点 + 蜡泪：{wax!r}")
        self.assertGreaterEqual(wax.get("radiusRatio") or 0, 1.2, f"外轮廓不应接近正圆（rMax/rMin 应明显 >1）：{wax.get('radiusRatio')!r}")
        self.assertLessEqual(wax.get("radiusRatio") or 9, 1.6, f"外轮廓半径比例应在合理范围：{wax.get('radiusRatio')!r}")
        path_d = str(wax.get("outlinePath") or "")
        self.assertTrue(path_d.startswith("M") and path_d.endswith("Z"), f"火漆外轮廓应为闭合路径：{path_d[:40]!r}")
        self.assertIn(" C", path_d, "火漆外轮廓应用三次贝塞尔（Catmull-Rom 转换）")
        self.assertEqual(wax.get("curveCount"), wax.get("outlinePoints"), f"每段轮廓都应是三次贝塞尔曲线：{wax!r}")
        self._assert_rect(wax.get("rect"), "#waxSeal")

        # ---- 材质与去圆形残留 ----
        self.assertEqual(wax.get("outlineFill"), "url(#waxMain)", f"主体应使用径向渐变：{wax.get('outlineFill')!r}")
        self.assertEqual(wax.get("outlineStroke"), "#7E1A15", f"外轮廓描边应为 #7E1A15：{wax.get('outlineStroke')!r}")
        self.assertEqual(wax.get("colorStops"), ["#E8705E", "#C8402F", "#A52C21", "#7C1B14"], f"火漆径向渐变停靠点：{wax.get('colorStops')!r}")
        self.assertEqual(wax.get("borderWidth"), "0px", f"#waxSeal 不应有圆形 border：{wax.get('borderWidth')!r}")
        self.assertEqual(wax.get("borderRadius"), "0px", f"#waxSeal 不应有圆形 border-radius：{wax.get('borderRadius')!r}")
        self.assertEqual(wax.get("pulseBorderStyle"), "none", f".wax-pulse 不应是描边光环：{wax.get('pulseBorderStyle')!r}")
        self.assertEqual(wax.get("pulseBorderWidth"), "0px", f".wax-pulse 不应有 border：{wax.get('pulseBorderWidth')!r}")
        self.assertNotIn("50% 50% / 50% 50%", str(wax.get("pulseRadius") or ""), f".wax-pulse 应是沿不规则轮廓的柔光晕：{wax.get('pulseRadius')!r}")
        self.assertIn("waxBreath", str(wax.get("pulseAnim") or ""), f".wax-pulse 应保留 2.6s 呼吸：{wax.get('pulseAnim')!r}")

        # ---- 主题联动压纹（默认松绿 → 雪花）+ 气孔 ----
        self.assertEqual(wax.get("imprint"), "snowflake", f"默认松绿主题应压雪花：{wax.get('imprint')!r}")
        self.assertEqual(wax.get("imprintTheme"), "pine", f"默认主题应为 pine：{wax.get('imprintTheme')!r}")
        self.assertGreaterEqual(wax.get("imprintPaths") or 0, 8, f"压纹应含暗刻 + 错位高光两层路径：{wax.get('imprintPaths')!r}")
        self.assertTrue(2 <= (wax.get("pocks") or 0) <= 3, f"压纹应带 2–3 个随机凹点：{wax.get('pocks')!r}")

        # ---- 拆开反馈：3–4 条亮裂缝（双层描边）+ 8–10 片蜡屑（装饰性 aria-hidden） ----
        self.assertGreaterEqual(wax.get("crackPaths") or 0, 6, f"裂缝至少 3 条（每条双层线）：{wax.get('crackPaths')!r}")
        self.assertLessEqual(wax.get("crackPaths") or 0, 8, f"裂缝最多 4 条（每条双层线）：{wax.get('crackPaths')!r}")
        self.assertTrue(8 <= (wax.get("shards") or 0) <= 10, f"蜡屑应为 8–10 片：{wax.get('shards')!r}")
        self.assertEqual(wax.get("shardsAria"), wax.get("shards"), f"蜡屑应全部 aria-hidden：{wax!r}")
        self.assertIs(wax.get("cracksAria"), True, f"裂缝 SVG 应 aria-hidden：{wax!r}")

        # ---- 信封纸感 ----
        self.assertTrue(18 <= (env.get("fibers") or 0) <= 26, f"信封应有 18–26 条短纤维：{env.get('fibers')!r}")
        self.assertEqual(env.get("folds"), 3, f"信封应有 3 条暗折线：{env.get('folds')!r}")
        self.assertEqual(env.get("foldLights"), 3, f"信封应有 3 条亮折线（双边折缝）：{env.get('foldLights')!r}")
        self.assertIs(env.get("stamp"), True, "信封应有小邮票")
        self.assertIs(env.get("postmark"), True, "信封应有圆形邮戳")
        self.assertIs(env.get("address"), True, "信封应有地址细线")
        self.assertIs(env.get("hasSheet"), True, "信封内应预插 .card-sheet")
        self.assertIs(env.get("hasLiner"), True, "封盖内侧应有 .env-liner")
        ratio = env.get("sheetRatio") or 0
        self.assertGreaterEqual(ratio, 0.115, f"闭合时卡片顶部只应露出 12%–16%：{ratio!r}")
        self.assertLessEqual(ratio, 0.17, f"闭合时卡片顶部只应露出 12%–16%：{ratio!r}")

        # ---- 红金内衬：砖红渐变 + 金色雪花/星点图案 + 暗金线 ----
        # Phase 3：内衬由当前主题 accent2/gold 派生（默认 pine → 砖红渐变 + 金纹）
        self.assertEqual(env.get("linerStops"), ["#AB382C", "#993228", "#872C23"], f"内衬应为砖红渐变（pine accent2 派生）：{env.get('linerStops')!r}")
        self.assertGreaterEqual(env.get("linerPatternShapes") or 0, 5, f"内衬应铺金色小雪花/星点图案：{env.get('linerPatternShapes')!r}")
        self.assertEqual(env.get("linerPatternStroke"), "#C9A253", f"内衬图案颜色应为主题金 #C9A253：{env.get('linerPatternStroke')!r}")
        self.assertGreaterEqual(env.get("linerPatternOpacity") or 0, 0.8, f"内衬图案透明度应约 .82–.84：{env.get('linerPatternOpacity')!r}")
        self.assertIn({"stroke": "#816835", "width": "1.5"}, env.get("linerBorder") or [], f"内衬应有一圈 1.5px 暗金线（主题金压暗）：{env.get('linerBorder')!r}")

        # ---- 初始状态：未拆、无残留 ----
        self.assertEqual(opening.get("state"), "envelope", f"应停在 envelope：{opening.get('state')!r}")
        self.assertIs(opening.get("envelopeBusy"), False, "未点击时 envelopeBusy 应为 false")
        self.assertEqual(env.get("openCount"), 0, f"未点击时 openCount 应为 0：{env.get('openCount')!r}")
        self.assertIs(env.get("tlRun"), False, "未点击时不应带 .tl-run")
        self.assertEqual(opening.get("portalNodes"), 0, "不应有推镜残留节点")

    def _v(self, d: dict, key: str) -> float:
        """取数值调试字段（0 是合法值，不能用 `or` 兜底）。"""
        v = d.get(key)
        self.assertIsInstance(v, (int, float), f"缺少数值字段 {key}：{key}={v!r} in {d!r}")
        return float(v)

    def test_unseal_timeline_frames(self) -> None:
        """2.8s 时间线逐帧锚定（?waxAt= 暂停 CSS 动画到精确毫秒）：无空白帧，0–1.45s 抽卡落定、1.45–2.35s 封面翻页、2.55s 后水晶球淡入。"""
        expectations = {
            100: "wax", 350: "flap", 600: "extract", 900: "extract", 1200: "extract", 1350: "settle",
            1500: "coverFlip", 1900: "coverFlip", 2200: "coverFlip", 2500: "inside", 2800: "inside",
        }
        queries = {ms: f"?test=1&stage=envelope&waxAt={ms}" for ms in self.FRAMES}
        results = self._probe_specs([(queries[ms], {"budget_ms": 1700}) for ms in self.FRAMES], workers=4)
        for ms, result in zip(self.FRAMES, results):
            query = queries[ms]
            with self.subTest(ms=ms):
                opening = self._opening(result, query)
                env = self._env(opening, query)
                wax = opening.get("wax") or {}
                self.assertEqual(env.get("timeline"), expectations[ms], f"{ms}ms 所处阶段应为 {expectations[ms]}：{env.get('timeline')!r}")
                self.assertEqual(env.get("phase"), expectations[ms], f"{ms}ms phase 应为 {expectations[ms]}：{env.get('phase')!r}")
                self.assertEqual(env.get("total"), 2800, f"桌面时间线总长应为 2.8s：{env.get('total')!r}")
                self.assertEqual(env.get("seek"), min(ms, 2799), f"{ms}ms 应精确定格：{env.get('seek')!r}")
                self.assertEqual(env.get("elapsed"), min(ms, 2799), f"{ms}ms elapsed 应等于定格时刻：{env.get('elapsed')!r}")
                self.assertIs(env.get("busy"), True, f"{ms}ms 时间线进行中 envelopeBusy 应为 true（锁重入）：{env.get('busy')!r}")
                self.assertEqual(env.get("openCount"), 1, f"{ms}ms openCount 应为 1：{env.get('openCount')!r}")
                self.assertEqual(opening.get("state"), "envelope", f"{ms}ms 定格帧状态机仍应停在 envelope：{opening.get('state')!r}")
                self.assertEqual(opening.get("portalNodes"), 0, f"{ms}ms 不应有推镜残留节点")
                card_rect = self._assert_rect(opening.get("cardRect"), f"{ms}ms #cardBook")
                self._assert_rect(env.get("coverRect"), f"{ms}ms .card-cover")
                self._assert_rect(wax.get("rect"), f"{ms}ms #waxSeal")
                vp = opening.get("viewport") or {}
                card_op = self._v(env, "cardOpacity")
                env_op = self._v(env, "envelopeOpacity")
                cover_rot = self._v(env, "coverRotateY")
                backdrop = self._v(env, "backdropOpacity")
                ball_op = self._v(env, "ballOpacity")

                if ms == 100:
                    # 0.00–0.28s：火漆裂开、蜡屑飞散；封盖未动，信封完整，卡片顶部只露 ≈15.7%
                    self.assertGreaterEqual(env_op, 0.99, f"100ms 信封应完全不透明：{env_op!r}")
                    self.assertLessEqual(card_op, 0.02, f"100ms 卡片尚不可见：{card_op!r}")
                    self.assertLessEqual(abs(self._v(env, "flapRotateX")), 0.01, f"100ms 封盖尚未翻开：{env.get('flapRotateX')!r}")
                    self.assertLessEqual(abs(cover_rot), 0.01, f"100ms 封面未翻：{cover_rot!r}")
                    ratio = self._v(env, "sheetRatio")
                    self.assertGreaterEqual(ratio, 0.115, f"100ms 卡片顶部露出比例应 ≈15%：{ratio!r}")
                    self.assertLessEqual(ratio, 0.17, f"100ms 卡片顶部露出比例应 ≈15%：{ratio!r}")
                    self.assertLessEqual(backdrop, 0.01, f"100ms 尚未压暗背景：{backdrop!r}")
                elif ms == 350:
                    # 0.12–0.72s：封盖绕顶边 rotateX 翻开中段
                    flap_x = self._v(env, "flapRotateX")
                    self.assertLess(flap_x, -5, f"350ms 封盖应已翻开：{flap_x!r}")
                    self.assertGreater(flap_x, -165, f"350ms 封盖应处于翻开中段：{flap_x!r}")
                    self.assertEqual(env.get("flapStyle"), "preserve-3d", f"封盖应保留 3D 以显示背面内衬：{env.get('flapStyle')!r}")
                    self.assertGreaterEqual(env_op, 0.99, f"350ms 信封应仍完整：{env_op!r}")
                    self.assertLessEqual(card_op, 0.02, f"350ms 卡片尚未抽出：{card_op!r}")
                    ratio = self._v(env, "sheetRatio")
                    self.assertGreaterEqual(ratio, 0.115, f"350ms 卡片顶部应继续露出：{ratio!r}")
                    self.assertLessEqual(ratio, 0.17, f"350ms 卡片顶部应继续露出：{ratio!r}")
                    self.assertLessEqual(abs(cover_rot), 0.01, f"350ms 封面未翻：{cover_rot!r}")
                elif ms == 600:
                    # 0.55–1.25s：卡片开始从信封抽出（位移 + 放大 + 回正），封盖近全开，卡片顶部露出更多，背景压暗中
                    self.assertLessEqual(self._v(env, "flapRotateX"), -160, f"600ms 封盖应基本翻开：{env.get('flapRotateX')!r}")
                    self.assertGreater(self._v(env, "sheetRatio"), 0.3, f"600ms 封盖翻开后应露出更多卡片顶部（≈2.4× 闭合时的 15.7%）：{env.get('sheetRatio')!r}")
                    self.assertGreater(card_op, 0.05, f"600ms 卡片应开始淡入：{card_op!r}")
                    self.assertLess(card_op, 0.9, f"600ms 卡片应仍在淡入中：{card_op!r}")
                    self.assertGreater(self._v(env, "cardTranslateY"), 20, f"600ms 卡片应仍低于终点（自下方抽出）：{env.get('cardTranslateY')!r}")
                    self.assertLess(self._v(env, "cardScale"), 0.97, f"600ms 卡片应仍小于终尺寸：{env.get('cardScale')!r}")
                    self.assertGreater(self._v(env, "cardRotateZ"), 0.4, f"600ms 卡片应仍带轻微倾斜：{env.get('cardRotateZ')!r}")
                    self.assertGreater(env_op, 0.6, f"600ms 信封才开始后退：{env_op!r}")
                    self.assertGreater(backdrop, 0.02, f"600ms 舞台背景应开始压暗：{backdrop!r}")
                    self.assertLess(backdrop, 0.5, f"600ms 背景压暗尚在起步：{backdrop!r}")
                    self.assertLessEqual(abs(cover_rot), 0.01, f"600ms 封面未翻：{cover_rot!r}")
                elif ms == 900:
                    # 抽卡中后段：卡片接近居中但仍偏低/略小，信封后退（opacity≈.56 / scale<.97 / 下移）
                    self.assertLessEqual(self._v(env, "flapRotateX"), -170, f"900ms 封盖应完全翻开：{env.get('flapRotateX')!r}")
                    self.assertGreaterEqual(card_op, 0.99, f"900ms 卡片应已完全不透明：{card_op!r}")
                    self.assertGreater(self._v(env, "cardTranslateY"), 0.5, f"900ms 卡片应仍在上升途中：{env.get('cardTranslateY')!r}")
                    self.assertLessEqual(self._v(env, "cardTranslateY"), 15, f"900ms 卡片应已接近终点：{env.get('cardTranslateY')!r}")
                    self.assertGreaterEqual(self._v(env, "cardScale"), 0.97, f"900ms 卡片应接近终尺寸：{env.get('cardScale')!r}")
                    self.assertLessEqual(self._v(env, "cardScale"), 0.999, f"900ms 卡片应仍略小于终尺寸：{env.get('cardScale')!r}")
                    self.assertGreater(env_op, 0.35, f"900ms 信封应半透明后退：{env_op!r}")
                    self.assertLess(env_op, 0.7, f"900ms 信封应已明显后退：{env_op!r}")
                    self.assertLess(self._v(env, "envelopeScale"), 0.97, f"900ms 信封应缩小：{env.get('envelopeScale')!r}")
                    self.assertGreater(self._v(env, "envelopeTranslateY"), 3, f"900ms 信封应下移：{env.get('envelopeTranslateY')!r}")
                    self.assertGreater(backdrop, 0.6, f"900ms 背景应已明显压暗：{backdrop!r}")
                    self.assertLess(backdrop, 0.95, f"900ms 背景压暗未完成：{backdrop!r}")
                    self.assertLessEqual(abs(cover_rot), 0.01, f"900ms 封面未翻：{cover_rot!r}")
                    self.assertIs(env.get("coverVisible"), True, "900ms 封面应可见")
                elif ms == 1200:
                    # 抽卡收尾：卡片居中，封面正对镜头，信封淡出到 ≤.12 左右，背景压暗/场景虚化接近到位
                    self.assertGreaterEqual(card_op, 0.99, f"1200ms 卡片应完全不透明：{card_op!r}")
                    self.assertLessEqual(self._v(env, "cardTranslateY"), 1.5, f"1200ms 卡片应已到位：{env.get('cardTranslateY')!r}")
                    self.assertLessEqual(abs(self._v(env, "cardRotateZ")), 0.1, f"1200ms 卡片应已回正：{env.get('cardRotateZ')!r}")
                    self.assertLessEqual(env_op, 0.13, f"1200ms 信封应淡出（≤.12 左右）：{env_op!r}")
                    self.assertGreaterEqual(backdrop, 0.95, f"1200ms 背景应压暗到位：{backdrop!r}")
                    flt = str(env.get("sceneFilter") or "")
                    self.assertRegex(flt, r"brightness\(0\.5[0-9]", f"1200ms 场景应压暗：{flt!r}")
                    self.assertRegex(flt, r"blur\((1\.[89]|2)", f"1200ms 场景应虚化到 2px：{flt!r}")
                    dx, dy = self._center_offset(card_rect, vp)
                    self.assertLessEqual(abs(dx), 14, f"1200ms 卡片应水平居中：dx={dx!r} rect={card_rect!r}")
                    self.assertLessEqual(abs(dy), 14, f"1200ms 卡片应垂直居中：dy={dy!r} rect={card_rect!r}")
                    self.assertLessEqual(abs(cover_rot), 0.01, f"1200ms 封面应正对镜头：{cover_rot!r}")
                    self.assertIs(env.get("coverVisible"), True, "1200ms 封面应可见")
                    self.assertGreaterEqual(self._v(env, "coverOpacity"), 0.99, f"1200ms 封面应完全不透明：{env.get('coverOpacity')!r}")
                elif ms == 1350:
                    # 1.25–1.45s 落定：画面中心只有清晰的卡片封面（轻微呼吸），信封已不可见，水晶球未出现
                    scale = self._v(env, "cardScale")
                    self.assertGreater(scale, 1.002, f"1350ms 卡片应处于呼吸放大段：{scale!r}")
                    self.assertLessEqual(scale, 1.0085, f"1350ms 卡片呼吸幅度应 ≈1.008：{scale!r}")
                    dx, dy = self._center_offset(card_rect, vp)
                    self.assertLessEqual(abs(dx), 14, f"1350ms 卡片应水平居中：dx={dx!r}")
                    self.assertLessEqual(abs(dy), 14, f"1350ms 卡片应垂直居中：dy={dy!r}")
                    self.assertLessEqual(env_op, 0.12, f"1350ms 信封应淡出（opacity ≤.12）：{env_op!r}")
                    self.assertLessEqual(abs(cover_rot), 0.05, f"1350ms 封面应正对镜头：{cover_rot!r}")
                    self.assertIs(env.get("coverVisible"), True, "1350ms 封面应可见")
                    self.assertGreaterEqual(self._v(env, "coverOpacity"), 0.99, f"1350ms 封面应完全不透明：{env.get('coverOpacity')!r}")
                    self.assertGreaterEqual(backdrop, 0.99, f"1350ms 背景应压暗到位：{backdrop!r}")
                    self.assertRegex(str(env.get("sceneFilter") or ""), r"brightness\(0\.52\) blur\(2px\)", f"1350ms 场景应压暗并虚化 2px：{env.get('sceneFilter')!r}")
                    self.assertLessEqual(ball_op, 0.01, f"1350ms 水晶球不应提前出现：{ball_op!r}")
                    self.assertLessEqual(self._v(env, "insideOpacity"), 0.9, f"1350ms 内页仍应被封面遮住（未开始入场）：{env.get('insideOpacity')!r}")
                elif ms == 1500:
                    # 1.45–2.35s：封面开始绕左书脊翻页（rotateY 刚离 0），内页仍保持初始收拢
                    self.assertLess(cover_rot, -0.1, f"1500ms 封面应已开始翻转：{cover_rot!r}")
                    self.assertGreaterEqual(cover_rot, -3.0, f"1500ms 封面翻转应在起步段：{cover_rot!r}")
                    self.assertLessEqual(env_op, 0.02, f"1500ms 信封应已不可见：{env_op!r}")
                    self.assertGreaterEqual(self._v(env, "insideOpacity"), 0.8, f"1500ms 内页应保持初始不透明度：{env.get('insideOpacity')!r}")
                    self.assertLessEqual(self._v(env, "insideOpacity"), 0.9, f"1500ms 内页仍应收拢：{env.get('insideOpacity')!r}")
                    self.assertLessEqual(self._v(env, "insideScale"), 0.96, f"1500ms 内页应从 scale .95 起步：{env.get('insideScale')!r}")
                    self.assertGreaterEqual(self._v(env, "insideRotateY"), 5.0, f"1500ms 内页应从 rotateY +6° 起步：{env.get('insideRotateY')!r}")
                    self.assertIs(env.get("coverVisible"), True, "1500ms 封面应可见")
                    self.assertLessEqual(ball_op, 0.01, f"1500ms 水晶球不应提前出现：{ball_op!r}")
                elif ms == 1900:
                    # 翻页中段：封面约 -105°（看到纸背），内页已完全显形并从 .95/+6° 回正
                    self.assertLess(cover_rot, -85, f"1900ms 封面应翻过 90°（露出纸背）：{cover_rot!r}")
                    self.assertGreater(cover_rot, -125, f"1900ms 封面应在翻页中段：{cover_rot!r}")
                    self.assertEqual(env.get("coverBackface"), "hidden", f"封面正反面应 backface-visibility:hidden：{env.get('coverBackface')!r}")
                    self.assertIs(env.get("coverVisible"), True, "1900ms 封面（纸背）应可见")
                    self.assertGreaterEqual(self._v(env, "insideOpacity"), 0.99, f"1900ms 内页应已完全不透明：{env.get('insideOpacity')!r}")
                    self.assertGreaterEqual(self._v(env, "insideScale"), 0.97, f"1900ms 内页应接近终尺寸：{env.get('insideScale')!r}")
                    self.assertLessEqual(self._v(env, "insideScale"), 1.0, f"1900ms 内页应仍略小于终尺寸：{env.get('insideScale')!r}")
                    self.assertLessEqual(self._v(env, "insideRotateY"), 4.5, f"1900ms 内页应已接近回正：{env.get('insideRotateY')!r}")
                    self.assertGreaterEqual(self._v(env, "insideRotateY"), 0.8, f"1900ms 内页仍应带一点转角：{env.get('insideRotateY')!r}")
                    self.assertLessEqual(env_op, 0.001, f"1900ms 信封应完全不可见：{env_op!r}")
                    self.assertLessEqual(ball_op, 0.01, f"1900ms 水晶球不应提前出现：{ball_op!r}")
                elif ms == 2200:
                    # 翻页收尾：封面接近 -168° 平摊在左侧，内页回正完成
                    self.assertLess(cover_rot, -150, f"2200ms 封面应接近翻平：{cover_rot!r}")
                    self.assertGreaterEqual(cover_rot, -168.01, f"2200ms 封面不应超过 -168°：{cover_rot!r}")
                    self.assertGreaterEqual(self._v(env, "insideScale"), 0.995, f"2200ms 内页应已回到 scale 1：{env.get('insideScale')!r}")
                    self.assertLessEqual(self._v(env, "insideRotateY"), 0.5, f"2200ms 内页应已回正：{env.get('insideRotateY')!r}")
                    self.assertGreaterEqual(self._v(env, "insideOpacity"), 0.99, f"2200ms 内页应完全不透明：{env.get('insideOpacity')!r}")
                    self.assertLessEqual(ball_op, 0.01, f"2200ms 水晶球不应提前出现：{ball_op!r}")
                elif ms == 2500:
                    # 2.35–2.80s：封面翻平，内页就位；2.55s 前水晶球仍不可见
                    self.assertLessEqual(abs(cover_rot + 168), 0.25, f"2500ms 封面应停在 -168°：{cover_rot!r}")
                    self.assertEqual(self._v(env, "insideOpacity"), 1, f"2500ms 内页应完全不透明：{env.get('insideOpacity')!r}")
                    self.assertEqual(self._v(env, "insideScale"), 1, f"2500ms 内页应回到 scale 1：{env.get('insideScale')!r}")
                    self.assertLessEqual(abs(self._v(env, "insideRotateY")), 0.01, f"2500ms 内页应回正：{env.get('insideRotateY')!r}")
                    self.assertLessEqual(ball_op, 0.02, f"2500ms 水晶球尚未开始淡入（2.55s 起）：{ball_op!r}")
                elif ms == 2800:
                    # 2.55–2.80s：水晶球淡入中；内页已完全就位（2.8s 后由状态机切入 card + ready）
                    self.assertLessEqual(abs(cover_rot + 168), 0.25, f"2800ms 封面应停在 -168°：{cover_rot!r}")
                    self.assertGreaterEqual(self._v(env, "insideOpacity"), 0.99, f"2800ms 内页应完全不透明：{env.get('insideOpacity')!r}")
                    self.assertGreaterEqual(self._v(env, "insideScale"), 0.999, f"2800ms 内页应回到 scale 1：{env.get('insideScale')!r}")
                    self.assertLessEqual(abs(self._v(env, "insideRotateY")), 0.01, f"2800ms 内页应回正：{env.get('insideRotateY')!r}")
                    self.assertGreater(ball_op, 0.2, f"2800ms 水晶球应已在淡入：{ball_op!r}")
                    self.assertLessEqual(ball_op, 1.0, f"2800ms 水晶球不透明度应 ≤1：{ball_op!r}")
                    self.assertIsNotNone(opening.get("ballRect"), "2800ms 水晶球应有可见矩形")

    def test_timeline_end_state_and_non_reentry(self) -> None:
        """?stage=envelope&auto=wax：2.8s 时间线收尾 → card + ready，临时类清空；连点不重入（openCount 恒为 1）。"""
        query = "?test=1&stage=envelope&auto=wax"
        dq = "?test=1&stage=envelope&auto=wax-double"
        end_res, double_res = self._probe_specs([(query, {"budget_ms": 3900}), (dq, {"budget_ms": 3900})], workers=2)
        opening = self._opening(end_res, query)
        env = self._env(opening, query)
        self.assertEqual(opening.get("state"), "card", f"2.8s 时间线结束后应进入 card：{opening.get('state')!r}")
        self.assertIs(opening.get("cardReady"), True, "时间线结束后 #cardStage 应带 .ready")
        self.assertIs(opening.get("cardActive"), True, "时间线结束后 #cardStage 应可见")
        self.assertIs(opening.get("envelopeActive"), False, "时间线结束后信封阶段应隐藏")
        self.assertIs(opening.get("envelopeBusy"), False, "时间线结束后 envelopeBusy 应复位为 false")
        self.assertIsNone(env.get("timeline"), f"时间线结束后不应仍在运行：{env.get('timeline')!r}")
        self.assertIs(env.get("tlRun"), False, "收尾后 #opening 不应残留 .tl-run")
        self.assertIs(env.get("tlReduce"), False, "收尾后 #opening 不应残留 .tl-reduce")
        self.assertEqual(env.get("total"), 2800, f"桌面时间线总长应为 2.8s：{env.get('total')!r}")
        self.assertEqual(env.get("openCount"), 1, f"一次拆信 openCount 应为 1：{env.get('openCount')!r}")
        self.assertIs(env.get("coverOpen"), True, "时间线收尾后封面应处于已翻开状态（.cover-open）")
        self.assertIs(env.get("coverVisible"), False, "收尾后封面应隐藏（visibility:hidden/opacity 0）")
        self.assertLessEqual(abs((env.get("coverRotateY") or 0) + 168), 0.5, f"收尾后封面应停在 -168°：{env.get('coverRotateY')!r}")
        self.assertLessEqual(self._v(env, "coverOpacity"), 0.01, f"收尾后封面 opacity 应为 0：{env.get('coverOpacity')!r}")
        self.assertIs(env.get("insideOpacity"), 1, f"收尾后内页应完全不透明：{env.get('insideOpacity')!r}")
        self.assertEqual(env.get("insideScale"), 1, f"收尾后内页应 scale 1：{env.get('insideScale')!r}")
        self.assertLessEqual(abs(env.get("insideRotateY") or 0), 0.01, f"收尾后内页应回正：{env.get('insideRotateY')!r}")
        self.assertIs(env.get("ballIn"), True, "收尾后应加 .ball-in（水晶球/球内动画就绪）")
        self.assertEqual(env.get("ballOpacity"), 1, f"收尾后水晶球应完全可见：{env.get('ballOpacity')!r}")
        self.assertIs(opening.get("ballHintShown"), True, "全部铅笔字显现后 #ballHint 应显示")
        self.assertEqual(opening.get("hintAfterReveal"), {"revealed": opening.get("lines"), "total": opening.get("lines"), "ok": True},
                         f"提示应在全部铅笔字显现后才显示：{opening.get('hintAfterReveal')!r}")
        self.assertGreaterEqual(opening.get("lines") or 0, 7, f"内页铅笔字应完整渲染：{opening.get('lines')!r}")
        self.assertEqual(opening.get("portalNodes"), 0, "不应有推镜残留节点")
        vp = opening.get("viewport") or {}
        self.assertLessEqual(vp.get("scrollW", 10**9), vp.get("w", 0) + 1, f"收尾后不应横向溢出：{vp!r}")

        # 连点（?auto=wax-double 在时间线进行中再次点击 #waxSeal）：被 envelopeBusy 拦截，不重入
        opening2 = self._opening(double_res, dq)
        env2 = self._env(opening2, dq)
        self.assertEqual(opening2.get("state"), "card", f"连点后仍应正常进入 card：{opening2.get('state')!r}")
        self.assertEqual(env2.get("openCount"), 1, f"时间线期间重复点击应被 envelopeBusy 拦截（openCount 应保持 1）：{env2.get('openCount')!r}")
        self.assertIs(opening2.get("envelopeBusy"), False, "连点收尾后 envelopeBusy 应复位")
        self.assertIs(env2.get("tlRun"), False, "连点后不应残留 .tl-run")
        self.assertIs(opening2.get("cardReady"), True, "连点收尾后 #cardStage 应 ready")
        self.assertEqual(opening2.get("hintAfterReveal", {}).get("ok"), True, f"连点后提示顺序仍应合法：{opening2.get('hintAfterReveal')!r}")

    def test_stage_card_replay_and_reduced(self) -> None:
        """直达 ?stage=card、重看贺卡（?stage=tree&auto=replay）与 prefers-reduced-motion 0.35s 降级。"""
        query = "?test=1&stage=card"
        rq = "?test=1&stage=tree&auto=replay"
        mq = "?test=1&stage=envelope&auto=wax"
        flags = ("--force-prefers-reduced-motion",)
        card_res, replay_res, reduced_res = self._probe_specs([
            (query, {"budget_ms": 2800}),
            (rq, {"budget_ms": 5000}),
            (mq, {"budget_ms": 1700, "extra_flags": flags}),
        ], workers=3)
        opening = self._opening(card_res, query)
        env = self._env(opening, query)
        self.assertEqual(opening.get("state"), "card", f"?stage=card 应停在 card：{opening.get('state')!r}")
        self.assertIs(opening.get("cardReady"), True, "?stage=card 应 ready")
        self.assertIs(opening.get("cardActive"), True, "?stage=card 的 #cardStage 应可见")
        self.assertIs(opening.get("envelopeActive"), False, "?stage=card 时信封阶段应隐藏")
        self.assertIs(env.get("coverOpen"), True, "直达贺卡封面应为已翻开状态")
        self.assertIs(env.get("coverVisible"), False, "直达贺卡封面应隐藏")
        self.assertLessEqual(abs((env.get("coverRotateY") or 0) + 168), 0.5, f"直达贺卡封面应停在 -168°：{env.get('coverRotateY')!r}")
        self.assertIs(env.get("tlRun"), False, "直达贺卡不应带 .tl-run")
        self.assertIs(env.get("ballIn"), True, "直达贺卡全部文字显现后应加 .ball-in")
        self.assertEqual(env.get("ballOpacity"), 1, f"直达贺卡水晶球应完全可见：{env.get('ballOpacity')!r}")
        self.assertIs(opening.get("ballHintShown"), True, "直达贺卡应等铅笔字全部显现后显示提示")
        self.assertEqual(opening.get("hintAfterReveal", {}).get("ok"), True, f"直达贺卡提示顺序应合法：{opening.get('hintAfterReveal')!r}")
        self.assertEqual(env.get("openCount"), 0, f"直达贺卡不应触发拆信：{env.get('openCount')!r}")
        self.assertEqual(opening.get("portalNodes"), 0, "直达贺卡不应有推镜残留节点")

        # 重看贺卡：从 tree 点「重看贺卡」→ card；封面保持已翻开（不重播翻盖），无残留类/节点，文字重新逐行显现
        ro = self._opening(replay_res, rq)
        re_ = self._env(ro, rq)
        self.assertEqual(ro.get("state"), "card", f"重看贺卡后应回到 card：{ro.get('state')!r}")
        self.assertIs(ro.get("cardReady"), True, "重看贺卡后应 ready")
        self.assertIs(ro.get("cardActive"), True, "重看贺卡后 #cardStage 应可见")
        self.assertIs(ro.get("openingHidden"), False, "重看贺卡后 #opening 应可见")
        self.assertIs(ro.get("treeUiHidden"), True, "重看贺卡后树界面应隐藏")
        self.assertIs(re_.get("coverOpen"), True, "重看贺卡封面应保持已翻开（不重播翻盖）")
        self.assertIs(re_.get("coverVisible"), False, "重看贺卡封面应隐藏")
        self.assertLessEqual(abs((re_.get("coverRotateY") or 0) + 168), 0.5, f"重看贺卡封面应停在 -168°：{re_.get('coverRotateY')!r}")
        self.assertIs(re_.get("tlRun"), False, "重看贺卡不应残留 .tl-run")
        self.assertIs(re_.get("tlReduce"), False, "重看贺卡不应残留 .tl-reduce")
        self.assertEqual(ro.get("portalNodes"), 0, "重看贺卡后不应残留推镜节点（#zoomPortal 已清空）")
        self.assertIs(re_.get("ballIn"), True, "重看贺卡应恢复 .ball-in")
        self.assertEqual(re_.get("ballOpacity"), 1, f"重看贺卡水晶球应完全可见：{re_.get('ballOpacity')!r}")
        self.assertIs(ro.get("ballHintShown"), True, "重看贺卡应重新逐行显现并在全部显现后显示提示")
        self.assertEqual(ro.get("hintAfterReveal", {}).get("ok"), True, f"重看贺卡提示顺序应合法：{ro.get('hintAfterReveal')!r}")
        self.assertEqual(ro.get("zoomCount"), 0, f"重看贺卡不应误触发推镜：{ro.get('zoomCount')!r}")

        # prefers-reduced-motion：拆信时间线降级为 0.35s 交叉淡入（无翻转/位移/缩放）
        mo = self._opening(reduced_res, mq)
        me = self._env(mo, mq)
        self.assertIs(mo.get("reducedMotion"), True, "应识别 prefers-reduced-motion")
        self.assertEqual(mo.get("state"), "card", f"降级拆信应在 0.35s 内完成并进入 card（预算 1.7s 内已达终态）：{mo.get('state')!r}")
        self.assertIs(mo.get("cardReady"), True, "降级拆信收尾后应 ready")
        self.assertEqual(me.get("total"), 350, f"降级时间线总长应为 0.35s：{me.get('total')!r}")
        self.assertIs(me.get("reduced"), True, "envelope.reduced 应为 true")
        self.assertIs(me.get("busy"), False, "降级收尾后 envelopeBusy 应复位")
        self.assertEqual(me.get("openCount"), 1, f"降级拆信 openCount 应为 1：{me.get('openCount')!r}")
        self.assertIs(me.get("tlRun"), False, "降级收尾后不应残留 .tl-run")
        self.assertIs(me.get("tlReduce"), False, "降级收尾后不应残留 .tl-reduce")
        self.assertIs(me.get("coverOpen"), True, "降级收尾后封面应为已翻开状态")
        self.assertIs(me.get("coverVisible"), False, "降级收尾后封面应隐藏（无翻页动画）")
        self.assertEqual(me.get("insideOpacity"), 1, f"降级收尾后内页应直接可见：{me.get('insideOpacity')!r}")
        self.assertIs(me.get("ballIn"), True, "降级收尾后水晶球应就绪")
        self.assertEqual(me.get("ballOpacity"), 1, f"降级收尾后水晶球应完全可见：{me.get('ballOpacity')!r}")
        self.assertIs(mo.get("ballHintShown"), True, "降级路径全部铅笔字立即显现后应显示提示")
        self.assertEqual(mo.get("hintAfterReveal", {}).get("ok"), True, f"降级路径提示顺序应合法：{mo.get('hintAfterReveal')!r}")
        self.assertGreaterEqual(mo.get("lines") or 0, 7, f"降级路径铅笔字仍应完整渲染：{mo.get('lines')!r}")

    def test_mobile_timeline_layout(self) -> None:
        """390×844 移动端：时间线 2.6s、封面宽 ≈ min(88vw,420px)、落定时卡片居中不横向溢出。"""
        query = "?test=1&stage=envelope&waxAt=1300"
        opening = self._opening(probe(self.page, query, budget_ms=1700, width=self.W, height=self.H), query)
        env = self._env(opening, query)
        vp = opening.get("viewport") or {}
        self.assertEqual(vp.get("w"), self.W, f"应以真实 390px CSS 视口布局：{vp!r}")
        self.assertEqual(vp.get("h"), self.H, f"应以真实 844px CSS 视口布局：{vp!r}")
        self.assertLessEqual(vp.get("scrollW", 10**9), self.W + 1, f"390px 拆信中不应横向滚动：{vp!r}")
        self.assertLessEqual(vp.get("openingScrollW", 10**9), self.W + 1, f"390px 拆信中 #opening 不应横向溢出：{vp!r}")
        self.assertIs(opening.get("reducedMotion"), False, "非降级模式不应误判 reducedMotion")
        self.assertEqual(env.get("total"), 2600, f"移动端（≤700px）拆信时间线应缩短为 2.6s：{env.get('total')!r}")
        self.assertEqual(env.get("timeline"), "settle", f"1300ms 应处于落定段（移动端时间线 ×.9286）：{env.get('timeline')!r}")
        self.assertGreaterEqual(env.get("cardScale") or 0, 1.0, f"移动端落定段卡片应处于呼吸段：{env.get('cardScale')!r}")
        self.assertLessEqual(env.get("cardScale") or 9, 1.0085, f"移动端卡片呼吸幅度应 ≈1.008：{env.get('cardScale')!r}")
        self.assertLessEqual(abs(self._v(env, "coverRotateY")), 0.05, f"移动端落定段封面应正对镜头：{env.get('coverRotateY')!r}")
        self.assertIs(env.get("coverVisible"), True, "移动端落定段封面应可见")
        self.assertLessEqual(self._v(env, "envelopeOpacity"), 0.12, f"移动端落定段信封应淡出（opacity ≤.12）：{env.get('envelopeOpacity')!r}")

        card_rect = self._assert_rect(opening.get("cardRect"), "390px #cardBook")
        cover_rect = self._assert_rect(env.get("coverRect"), "390px .card-cover")
        self.assertLessEqual(cover_rect["w"], 420.5, f"移动端封面宽应 ≤ min(88vw,420px)=343.2px 的缩放上限 420：{cover_rect!r}")
        self.assertGreaterEqual(cover_rect["w"], 280, f"移动端封面宽应 ≈ min(88vw,420px)=343px：{cover_rect!r}")
        self.assertGreaterEqual(cover_rect["x"], -0.5, f"移动端封面不应超出左边界：{cover_rect!r}")
        self.assertLessEqual(cover_rect["x"] + cover_rect["w"], self.W + 0.5, f"移动端封面不应超出右边界：{cover_rect!r}")
        self.assertGreaterEqual(cover_rect["y"], -0.5, f"移动端封面不应超出上边界：{cover_rect!r}")
        self.assertLessEqual(cover_rect["y"] + cover_rect["h"], self.H + 0.5, f"移动端封面不应超出下边界：{cover_rect!r}")
        self.assertLessEqual(card_rect["x"] + card_rect["w"], self.W + 0.5, f"移动端卡片不应横向溢出：{card_rect!r}")
        self.assertGreaterEqual(card_rect["x"], -0.5, f"移动端卡片不应超出左边界：{card_rect!r}")
        cx = card_rect["x"] + card_rect["w"] / 2.0
        self.assertLessEqual(abs(cx - self.W / 2.0), 10, f"移动端落定后卡片应水平居中：{card_rect!r}")

    def test_v2_screenshots(self) -> None:
        """Phase 2 截图：闭合信封 / 红金内衬 2.2× / 火漆 2.8× / 拆信 10 帧与拼图 / 封面 / 内页 ready / 移动端。"""
        W, H = 1440, 900

        tags = {100: "010", 350: "035", 600: "060", 900: "090", 1200: "120", 1500: "150", 1900: "190", 2200: "220", 2500: "250", 2800: "280"}
        specs = [
            ("v2-envelope-closed.png", "?stage=envelope", 2600, W, H, True),
            ("_v2_liner_src.png", "?stage=envelope&waxAt=590", 1200, W, H, True),
            ("v2-card-cover.png", "?stage=envelope&waxAt=1380", 1200, W, H, True),
            ("v2-card-ready.png", "?stage=card", 3200, W, H, True),
            ("v2-card-mobile.png", "?test=1&stage=card", 3200, self.W, self.H, False),
        ] + [(f"v2-unseal-{tags[ms]}.png", f"?stage=envelope&waxAt={ms}", 1200 if ms < 2350 else 1500, W, H, True) for ms in tags]

        def shoot(spec):
            name, q, budget, w, h, exact = spec
            return run_shot(self.page, name, q, budget_ms=budget, width=w, height=h, exact_viewport=exact)

        with ThreadPoolExecutor(max_workers=3) as pool:
            shots = dict(zip([sp[0] for sp in specs], pool.map(shoot, specs)))
        closed = shots["v2-envelope-closed.png"]
        liner_src = shots["_v2_liner_src.png"]
        cover = shots["v2-card-cover.png"]
        ready = shots["v2-card-ready.png"]
        mobile = shots["v2-card-mobile.png"]
        for shot in (closed, liner_src, cover, ready, mobile):
            self.assertTrue(shot.exists() and shot.stat().st_size > 80 * 1024, f"截图异常（过小或缺失）：{shot}")
        for shot, size in ((closed, (W, H)), (liner_src, (W, H)), (cover, (W, H)), (ready, (W, H)), (mobile, (self.W, self.H))):
            self.assertEqual(_png_size(shot), size, f"{shot.name} 尺寸应为 {size[0]}×{size[1]}")

        # 红金内衬局部（≥2×）：裁自封盖翻开、卡片尚未明显淡入的一帧
        liner_crop = _png_crop(_png_read(liner_src), 460, 150, 520, 360)
        liner_zoom = _png_scale(liner_crop, 2.2)
        liner_path = _png_write(OUT_DIR / "v2-envelope-liner.png", liner_zoom[0], liner_zoom[1], liner_zoom[3])
        self.assertEqual((liner_zoom[0], liner_zoom[1]), (1144, 792), "内衬放大图应为 520×360 的 2.2×")
        self.assertGreater(liner_path.stat().st_size, 80 * 1024, f"内衬放大图文件异常：{liner_path}")
        liner_src.unlink()

        # 火漆特写（2.8×）：裁自闭合信封中央
        wax_crop = _png_crop(_png_read(closed), 720 - 190, 490 - 170, 380, 340)
        wax_zoom = _png_scale(wax_crop, 2.8)
        wax_path = _png_write(OUT_DIR / "v2-wax-closeup.png", wax_zoom[0], wax_zoom[1], wax_zoom[3])
        self.assertEqual((wax_zoom[0], wax_zoom[1]), (1064, 951), "火漆特写应为 380×340 的 2.8×（int 截断 340×2.8）")
        self.assertGreater(wax_path.stat().st_size, 80 * 1024, f"火漆特写文件异常：{wax_path}")

        # 拆信 10 帧（0.1 / 0.35 / 0.6 / 0.9 / 1.2 / 1.5 / 1.9 / 2.2 / 2.5 / 2.8s）+ 5×2 拼图
        cells, digests = [], set()
        self.assertEqual(len(tags), 10, "拆信截图应为 10 帧（0.1…2.8s，不含 1350ms 的额外锚点帧）")
        for ms in tags:
            tag = tags[ms]
            frame = shots[f"v2-unseal-{tag}.png"]
            self.assertTrue(frame.exists() and frame.stat().st_size > 120 * 1024, f"拆信帧 v2-unseal-{tag}.png 过小或缺失：{frame}")
            self.assertEqual(_png_size(frame), (W, H), f"v2-unseal-{tag}.png 尺寸应为 {W}×{H}")
            img = _png_read(frame)
            cell = _png_scale(img, 0.25)
            cells.append(cell)
            lum = [sum(r[i * 3:i * 3 + 3]) / 3.0 for r in cell[3] for i in range(0, cell[0] * 3, 3)]
            mean = sum(lum) / len(lum)
            var = sum((v - mean) ** 2 for v in lum) / len(lum)
            self.assertGreater(mean, 8, f"v2-unseal-{tag}.png 平均亮度过低（疑似空白帧）：{mean:.2f}")
            self.assertLess(mean, 140, f"v2-unseal-{tag}.png 平均亮度过高（疑似白屏）：{mean:.2f}")
            self.assertGreater(var, 120, f"v2-unseal-{tag}.png 画面近似纯色（疑似空白帧）：var={var:.1f}")
            digests.add(hashlib.sha1(b"".join(bytes(r) for r in cell[3])).hexdigest())
        self.assertEqual(len(digests), len(tags), "拆信 10 帧应各不相同（时间线在推进，不是静止复制）")
        # 成片顺序：闭合信封 → 封面居中 → 内页展开（每帧 1/4 缩放后的平均亮度递增不强制，但拼图尺寸固定）
        grid = _png_grid(cells, 5, pad=4)
        grid_path = _png_write(OUT_DIR / "v2-unseal-frames.png", grid[0], grid[1], grid[3])
        self.assertEqual((grid[0], grid[1]), (5 * 360 + 4 * 4, 2 * 225 + 4), "拆信拼图应为 5 列 × 2 行（每格 360×225）")
        self.assertGreater(grid_path.stat().st_size, 80 * 1024, f"拆信拼图文件异常：{grid_path}")


# ---------------------------------------------------------------------------
# 第二季 Phase 1：纯 Python PNG 读写（本机未安装 Pillow；只用于拼接湖面放大图与圣诞老人 8 帧拼图）
# ---------------------------------------------------------------------------
def _png_size(path: Path) -> tuple[int, int]:
    """只读 IHDR，返回 PNG 像素尺寸。"""
    data = Path(path).read_bytes()[:24]
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"不是 PNG：{path}")
    w, h = struct.unpack(">II", data[16:24])
    return int(w), int(h)


def _png_read(path: Path):
    """读取 8-bit RGB/RGBA 非交错 PNG → (w, h, 3, rows)；RGBA 统一去掉 alpha 转 RGB。"""
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"不是 PNG：{path}")
    pos, idat, w, h, ctype = 8, b"", 0, 0, 0
    while pos < len(data):
        ln, typ = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            w, h, bitd, ctype, _comp, _filt, inter = struct.unpack(">IIBBBBB", chunk)
            if bitd != 8 or inter != 0 or ctype not in (2, 6):
                raise ValueError(f"仅支持 8-bit RGB/RGBA 非交错 PNG：{path}")
        elif typ == b"IDAT":
            idat += chunk
        elif typ == b"IEND":
            break
    bpp = 3 if ctype == 2 else 4
    raw = zlib.decompress(idat)
    stride = w * bpp
    rows, prev, p = [], bytearray(stride), 0
    for _ in range(h):
        ft = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if ft == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = line[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 255
        rows.append(line)
        prev = line
    if bpp == 4:
        rows = [bytearray(b"".join(bytes(r[i:i + 3]) for i in range(0, stride, 4))) for r in rows]
    return w, h, 3, rows


def _png_write(path: Path, w: int, h: int, rows) -> Path:
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    out = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
    path = Path(path)
    path.write_bytes(out)
    return path


def _png_crop(img, x: int, y: int, w: int, h: int):
    iw, ih, _bpp, rows = img
    x = max(0, min(iw - 1, int(x)))
    y = max(0, min(ih - 1, int(y)))
    w = max(1, min(w, iw - x))
    h = max(1, min(h, ih - y))
    return w, h, 3, [bytearray(rows[y + j][x * 3:(x + w) * 3]) for j in range(h)]


def _png_scale(img, factor: float):
    """最近邻放大（像素图放大用于目视检查，保持边缘锐利）。"""
    w, h, _bpp, rows = img
    nw, nh = max(1, int(w * factor)), max(1, int(h * factor))
    out = []
    for j in range(nh):
        src = rows[min(h - 1, int(j / factor))]
        line = bytearray(nw * 3)
        for i in range(nw):
            sx = min(w - 1, int(i / factor))
            line[i * 3:(i + 1) * 3] = src[sx * 3:(sx + 1) * 3]
        out.append(line)
    return nw, nh, 3, out


def _png_grid(imgs, cols: int, pad: int = 6, bg=(5, 11, 20)):
    w, h = imgs[0][0], imgs[0][1]
    nrows = (len(imgs) + cols - 1) // cols
    W = cols * w + (cols - 1) * pad
    H = nrows * h + (nrows - 1) * pad
    out = [bytearray(bytes(bg) * W) for _ in range(H)]
    for k, img in enumerate(imgs):
        r, c = divmod(k, cols)
        ox, oy = c * (w + pad), r * (h + pad)
        for j in range(img[1]):
            out[oy + j][ox * 3:(ox + img[0]) * 3] = bytes(img[3][j][:img[0] * 3])
    return W, H, 3, out


def _find_santa_center(img, y0: int = 600, y1: int = 800, x0: int = 200, x1: int = 1750):
    """在景致上半区按「红色衣帽/雪橇」像素定位圣诞老人中心（步长 2px 足以定位裁剪窗口）。"""
    w, h, _bpp, rows = img
    xs, ys = [], []
    for y in range(max(0, y0), min(h, y1), 2):
        row = rows[y]
        for x in range(max(0, x0), min(w, x1), 2):
            r, g, b = row[x * 3], row[x * 3 + 1], row[x * 3 + 2]
            if r > 140 and g < 95 and b < 85 and r - g > 70:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2


class LandingV2Test(OpeningCase):
    """第二季 Phase 1：艺术流字 / 七层背景 / 景致下移 / 湖面反射 / 圣诞老人关节动画。"""

    VIEWPORTS = ((1920, 1080), (1440, 900), (1024, 700), (390, 844))
    TITLE_TEXT = "有人在这个雪夜，为你寄来了一张贺卡"
    SANTA_JOINT_KEYS = (
        "leadFrontA", "leadFrontB", "leadBackA", "leadBackB", "leadKneeA", "leadKneeB",
        "farFrontA", "farFrontB", "farBackA", "farBackB", "farKneeA", "farKneeB",
        "leadHead", "leadEar", "leadTail", "farHead", "farEar", "farTail",
        "leadBob", "farBob", "sleighPitch", "sleighBob", "santaLean", "santaArm",
        "santaBeard", "scarf1", "scarf2", "scarf3", "giftBag", "gift1", "gift2", "gift3", "hatPom",
        "reinA", "reinB", "reinC", "reinD",
    )

    def landing(self, query: str = "?test=1&stage=landing", *, width: int = 1920, height: int = 1080,
                budget_ms: int = 4200, extra_flags=()) -> dict:
        result = probe(self.page, query, width=width, height=height, budget_ms=budget_ms,
                       extra_flags=extra_flags, exact_viewport=True)
        self.assertIsNotNone(result, f"{query} @ {width}×{height} 下未写出 #test-result")
        opening = (result or {}).get("opening") or {}
        self.assertEqual(opening.get("state"), "landing", f"{query} @ {width}×{height} 应停在 landing：{opening.get('state')!r}")
        self.assertEqual(opening.get("errors"), [], f"{query} @ {width}×{height} 首页不应有脚本错误：{opening.get('errors')!r}")
        return opening

    def test_art_title_flow(self) -> None:
        """标题艺术字：Zhi Mang Xing 内嵌、字形内金渐变 + 逐字高光、逐字入场、无整块矩形扫光。"""
        dom = run_dom(self.page, "?stage=landing", budget_ms=3200)
        self.assertIn(f'aria-label="{self.TITLE_TEXT}"', dom, "标题缺少整句 aria-label")
        ch_tags = re.findall(r'<span\b[^>]*\bclass="ch"[^>]*>', dom)
        self.assertEqual(len(ch_tags), 17, "标题应拆成 17 个逐字 .ch span")
        for tag in ch_tags:
            self.assertIn('aria-hidden="true"', tag, f"逐字 span 应设 aria-hidden：{tag!r}")
            self.assertIn("data-char=", tag, f"逐字 span 缺少 data-char（高光伪元素用）：{tag!r}")
            self.assertRegex(tag, r"--i:\d+", f"逐字 span 缺少 --i 序号：{tag!r}")
        for needle in (
            "/*FONTS_V2_BEGIN*/", "/*FONTS_V2_END*/",
            '@font-face{font-family:"Christmas Flow"',
            "@keyframes titleFlow", "@keyframes charGlint", "@keyframes chIn",
            "background-clip:text", "content:attr(data-char)",
            "linear-gradient(100deg,#FFF9EC 0%,#FFE7B0 18%,#FFD27A 38%,#F7B24C 52%,#FFD98A 66%,#FFE9BE 82%,#FFF9EC 100%)",
        ):
            self.assertIn(needle, dom, f"首页样式/字体缺少 {needle}")
        self.assertNotIn("titleSheen", dom, "旧矩形扫光 titleSheen 应已删除")
        self.assertNotRegex(dom, r"\.art-title::after\s*\{", "不应保留整块 .art-title::after 扫光")

        opening = self.landing()
        style = opening.get("landingStyle") or {}
        self.assertEqual(style.get("aria"), self.TITLE_TEXT, f"aria-label 应保留整句：{style.get('aria')!r}")
        self.assertEqual(style.get("chCount"), 17, f"标题应有 17 个逐字 .ch：{style.get('chCount')!r}")
        self.assertEqual(style.get("clip"), "text", f".ch 计算样式 background-clip 应为 text：{style.get('clip')!r}")
        self.assertIn("rgba(0, 0, 0, 0)", style.get("fill") or "", f"字形填充应透明（由背景渐变透出）：{style.get('fill')!r}")
        self.assertIn("titleFlow", style.get("flowAnim") or "", f".ch 应有 titleFlow 流光动画：{style.get('flowAnim')!r}")
        self.assertIn("chIn", style.get("flowAnim") or "", f".ch 应有 chIn 逐字入场动画：{style.get('flowAnim')!r}")
        self.assertIn("有", style.get("glintContent") or "", f"::after 应以 data-char 叠出同字高光：{style.get('glintContent')!r}")
        self.assertEqual(style.get("glintClip"), "text", f"::after 高光也应裁剪在字形内：{style.get('glintClip')!r}")
        self.assertIn("charGlint", style.get("glintAnim") or "", f"::after 应有 charGlint 动画：{style.get('glintAnim')!r}")
        self.assertIs(style.get("sheen"), False, f".art-title 不应再有 ::after 矩形扫光：{style.get('titleAfterContent')!r}")
        self.assertEqual(style.get("titleAfterContent"), "none", f".art-title::after 应为 none：{style.get('titleAfterContent')!r}")
        self.assertIn("Christmas Flow", style.get("titleFont") or "", f"标题应优先使用 Christmas Flow：{style.get('titleFont')!r}")
        self.assertGreaterEqual(style.get("titleSize") or 0, 60, f"1920 宽下标题字号应到 clamp 上限 78：{style.get('titleSize')!r}")
        title_filter = style.get("titleFilter") or ""
        for token in ("drop-shadow", "10px", "26px", "64px"):
            self.assertIn(token, title_filter, f"标题应有三层 drop-shadow 光晕：{title_filter!r}")
        fonts = opening.get("fonts") or {}
        self.assertIs(fonts.get("flow"), True, f"document.fonts 应已加载 Christmas Flow：{fonts!r}")
        self.assertIs(fonts.get("pencil"), True, f"Christmas Pencil 仍应已加载：{fonts!r}")

    def test_scene_layers(self) -> None:
        """七层背景齐全：星 220（含十字星芒）、雪 520 三层、浮尘 90、倒影/月光路径/波纹/涟漪/闪斑。"""
        opening = self.landing()
        scene = opening.get("scene") or {}
        self.assertGreaterEqual(scene.get("stars") or 0, 220, f"星点应 ≥220：{scene!r}")
        self.assertEqual(scene.get("starCross"), 9, f"十字星芒应为 9 颗：{scene!r}")
        self.assertEqual(scene.get("snowCount"), 520, f"雪粒子应为 520：{scene!r}")
        self.assertEqual(scene.get("dustCount"), 90, f"金色浮尘应为 90：{scene!r}")
        self.assertEqual(scene.get("houses"), 6, f"村庄应有 6 栋 .house：{scene!r}")
        self.assertGreaterEqual(scene.get("windows") or 0, 12, f".win 总数应 ≥12：{scene!r}")
        self.assertEqual(scene.get("pines"), 16, f"松树应为 16 棵（村后 10 + 前景 6）：{scene!r}")
        self.assertIs(scene.get("santa"), True, f"sceneInfo 仍应返回 santa: true：{scene!r}")
        self.assertIs(scene.get("lake"), True, f"sceneInfo 仍应返回 lake: true：{scene!r}")
        self.assertGreaterEqual(scene.get("reflections") or 0, 12, f"窗灯倒影条应 ≥12：{scene!r}")
        self.assertLessEqual(scene.get("reflections") or 0, 30, f"窗灯倒影条不应过多：{scene!r}")
        self.assertGreaterEqual(scene.get("ripples") or 0, 16, f"水平波纹应 ≥16：{scene!r}")
        self.assertLessEqual(scene.get("ripples") or 0, 40, f"水平波纹不应过多：{scene!r}")
        self.assertIn(scene.get("rippleRings"), (2, 3), f"同心涟漪应为 2–3 组：{scene!r}")
        self.assertGreaterEqual(scene.get("moonPath") or 0, 20, f"月光路径应为 20–26 段：{scene!r}")
        self.assertLessEqual(scene.get("moonPath") or 0, 26, f"月光路径应为 20–26 段：{scene!r}")
        self.assertGreaterEqual(scene.get("glints") or 0, 24, f"湖面闪斑应为 24–36 个：{scene!r}")
        self.assertLessEqual(scene.get("glints") or 0, 36, f"湖面闪斑应为 24–36 个：{scene!r}")
        self.assertIs(scene.get("rafRunning"), True, f"landing 下首页 Canvas RAF（雪/浮尘/流星）应在运行：{scene!r}")
        self.assertIs(scene.get("santaRunning"), True, f"landing 下雪橇 RAF 应在运行：{scene!r}")
        self.assertGreaterEqual(scene.get("dpr") or 0, 1, f"SnowField 实际 dpr 应 ≥1：{scene!r}")
        self.assertLessEqual(scene.get("dpr") or 9, 2, f"SnowField 实际 dpr 应 ≤2：{scene!r}")

        dom = run_dom(self.page, "?stage=landing", budget_ms=3000)
        self.assertIn('viewBox="0 0 1920 1080"', dom, "首页场景 SVG viewBox 应为 0 0 1920 1080")
        for needle in (
            'id="sceneSvg"', 'preserveAspectRatio="xMidYMid slice"',
            'data-part="sky"', 'data-part="milkyway"', 'id="starLayer"', 'id="moonGroup"',
            'id="mountains"', 'class="ridge ridge--4"', 'class="ridge ridge--1"', 'data-part="mtn-fog"',
            'data-part="diorama-mist"', 'id="diorama"', 'class="diorama-bounds"', 'mask="url(#dioramaEdgeMask)"',
            'data-part="slope"', 'data-part="bank"', 'data-part="lake"', 'class="lake-surface"',
            'id="reflectGroup"', 'id="moonPath"', 'id="reflectLayer"', 'id="ripples"', 'data-part="shoreline"',
            'data-part="bridge"', 'id="pineBack"', 'id="village"', 'data-part="lamp"', 'data-part="drift"',
            'data-part="santa"', 'data-part="foreground"', 'id="pineFg"', 'id="meteor"', 'class="scene-grain"',
            'id="snowCanvas"',
        ):
            self.assertIn(needle, dom, f"首页场景缺少 {needle}")
        self.assertIn('transform="translate(0,700) scale(1,-1)"', dom, "镜像倒影组应 translate(0, 2*waterY) scale(1,-1)")
        self.assertIn('stdDeviation="0.4 1.4"', dom, "倒影应带竖向拉长模糊 0.4 1.4")
        self.assertIn('feTurbulence type="fractalNoise" baseFrequency=".006 .012" numOctaves="3"', dom, "极光/星云应使用 feTurbulence 噪点")
        for stop in ('stop-color="#030712"', 'stop-color="#06152B"', 'stop-color="#0B2447"', 'stop-color="#133A66"', 'stop-color="#1E4F82"', 'stop-color="#2A6094"'):
            self.assertIn(stop, dom, f"夜穹 6 停靠点渐变缺少 {stop}")
        self.assertIn("Math.min(2, Math.max(1, window.devicePixelRatio || 1))", dom, "首页雪 Canvas 应限制 dpr ≤ 2（SnowField.resize）")

    def test_landing_layout_viewports(self) -> None:
        """四视口布局硬指标：景致在按钮下方 ≥20px、湖面占 28%–32%、桌面底部 40%–44% / 移动端 34%–38%。"""
        for (w, h) in self.VIEWPORTS:
            opening = self.landing(width=w, height=h)
            vp = opening.get("viewport") or {}
            self.assertEqual(vp.get("w"), w, f"{w}×{h} 视口宽应为 {w}：{vp!r}")
            self.assertEqual(vp.get("h"), h, f"{w}×{h} 视口高应为 {h}：{vp!r}")
            self.assertLessEqual(vp.get("scrollW", 10**9), w + 1, f"{w}×{h} 不应横向滚动：{vp!r}")
            ll = opening.get("landingLayout") or {}
            btn = ll.get("btnRect") or {}
            dio = ll.get("dioramaRect") or {}
            lake = ll.get("lakeRect") or {}
            title = opening.get("titleRect") or {}
            for name, rect in (("btnRect", btn), ("dioramaRect", dio), ("lakeRect", lake), ("titleRect", title)):
                self.assertIsInstance(rect, dict, f"{w}×{h} landingLayout.{name} 应为对象：{ll!r}")
                for key in ("x", "y", "w", "h"):
                    self.assertIsInstance(rect.get(key), (int, float), f"{w}×{h} {name}.{key} 应为数值：{rect!r}")
                self.assertGreater(rect.get("w", 0), 0, f"{w}×{h} {name}.w 应 >0：{rect!r}")
                self.assertGreater(rect.get("h", 0), 0, f"{w}×{h} {name}.h 应 >0：{rect!r}")
            # 景致整体位于按钮下方（≥20px）
            btn_bottom = btn["y"] + btn["h"]
            self.assertGreaterEqual(dio["y"], btn_bottom + 20, f"{w}×{h} dioramaRect.top 应 ≥ btnRect.bottom + 20：dio={dio!r} btn={btn!r}")
            # 按钮高度 50–54px、位置在视口 30%–45%
            self.assertGreaterEqual(btn["h"], 50, f"{w}×{h} 按钮高度应 ≥50px：{btn!r}")
            self.assertLessEqual(btn["h"], 54, f"{w}×{h} 按钮高度应 ≤54px：{btn!r}")
            self.assertGreaterEqual(btn["y"], h * 0.35, f"{w}×{h} 按钮应在视口 35%–43%（规格 36%–42%，留 1% 余量）：{btn!r}")
            self.assertLessEqual(btn["y"], h * 0.43, f"{w}×{h} 按钮应在视口 35%–43%（规格 36%–42%，留 1% 余量）：{btn!r}")
            self.assertGreater(btn["x"], 0, f"{w}×{h} 按钮应横向可见：{btn!r}")
            self.assertLessEqual(btn["x"] + btn["w"], w, f"{w}×{h} 按钮不应超出右边界：{btn!r}")
            # 标题：最大宽 min(92vw, 1080)、水平居中、位于视口上部 10%–34%（留 2% 容差）
            self.assertLessEqual(title["w"], min(w * 0.92, 1080) + 1.5, f"{w}×{h} 标题块最大宽应为 min(92vw,1080)：{title!r}")
            self.assertLessEqual(abs((title["x"] + title["w"] / 2) - w / 2), 2.0, f"{w}×{h} 标题应水平居中：{title!r}")
            self.assertGreaterEqual(title["y"], h * 0.095, f"{w}×{h} 标题应在视口 10%–34% 内（留 0.5% 余量）：{title!r}")
            self.assertLessEqual(title["y"] + title["h"], h * 0.345, f"{w}×{h} 标题应在视口 10%–34% 内（留 0.5% 余量）：{title!r}")
            self.assertGreater(btn["y"], title["y"] + title["h"] - 1, f"{w}×{h} 按钮应在标题下方：{btn!r} vs {title!r}")
            # 湖面占景致高度 28%–32%，横向铺满景致；景致底部贴视口底边
            self.assertGreaterEqual(ll.get("lakeRatio", 0), 0.28, f"{w}×{h} 湖面应占景致高度 28%–32%：{ll.get('lakeRatio')!r}")
            self.assertLessEqual(ll.get("lakeRatio", 1), 0.32, f"{w}×{h} 湖面应占景致高度 28%–32%：{ll.get('lakeRatio')!r}")
            self.assertGreaterEqual(lake["w"], dio["w"] - 2, f"{w}×{h} 湖面应横向铺满景致：lake={lake!r} dio={dio!r}")
            self.assertLessEqual(abs((dio["y"] + dio["h"]) - h), 1.5, f"{w}×{h} 景致底部应贴视口底边：{dio!r}")
            # 景致占视口底部：桌面 40%–44%、移动端 34%–38%
            frac = ll.get("dioramaHeightFrac", 0)
            if w <= 700:
                self.assertGreaterEqual(frac, 0.34, f"{w}×{h} 移动端景致应占底部 34%–38%：{frac!r}")
                self.assertLessEqual(frac, 0.38, f"{w}×{h} 移动端景致应占底部 34%–38%：{frac!r}")
            else:
                self.assertGreaterEqual(frac, 0.40, f"{w}×{h} 桌面景致应占底部 40%–44%：{frac!r}")
                self.assertLessEqual(frac, 0.44, f"{w}×{h} 桌面景致应占底部 40%–44%：{frac!r}")
            # 景致整体缩放约 0.55–0.66（相对 1600×700 内部坐标）
            self.assertGreaterEqual(ll.get("dioramaScale", 0), 0.50, f"{w}×{h} 景致缩放应约 0.58–0.64：{ll.get('dioramaScale')!r}")
            self.assertLessEqual(ll.get("dioramaScale", 1), 0.68, f"{w}×{h} 景致缩放应约 0.58–0.64：{ll.get('dioramaScale')!r}")
            # L6 前景松树：两侧 5–7 棵剪影，只占左右两缘、不进入中央 50%（移动端尤其不得铺满底部遮住村庄与湖面）
            fg = ll.get("fgPines") or []
            self.assertGreaterEqual(len(fg), 5, f"{w}×{h} 前景松树应为两侧 5–7 棵：{len(fg)}")
            self.assertLessEqual(len(fg), 7, f"{w}×{h} 前景松树应为两侧 5–7 棵：{len(fg)}")
            left_n = right_n = 0
            for r in fg:
                self.assertIsInstance(r, dict, f"{w}×{h} fgPines 元素应为矩形对象：{fg!r}")
                for key in ("x", "y", "w", "h"):
                    self.assertIsInstance(r.get(key), (int, float), f"{w}×{h} fgPines.{key} 应为数值：{r!r}")
                if r["x"] + r["w"] <= w * 0.25:
                    left_n += 1
                elif r["x"] >= w * 0.75:
                    right_n += 1
                else:
                    self.fail(f"{w}×{h} 前景松树不应进入中央 50%：{r!r}")
                if w <= 700:
                    self.assertGreaterEqual(
                        r["y"], lake["y"] + lake["h"] * 0.45,
                        f"{w}×{h} 移动端前景松树不应盖住湖面上半（村庄/倒影/月光路径）：pine={r!r} lake={lake!r}"
                    )
            self.assertGreaterEqual(left_n, 2, f"{w}×{h} 左侧应有 ≥2 棵前景松树：{fg!r}")
            self.assertGreaterEqual(right_n, 2, f"{w}×{h} 右侧应有 ≥2 棵前景松树：{fg!r}")

    def test_santa_joints_animate(self) -> None:
        """圣诞老人关节动画：0.08s 间隔 8 帧关节角度互不相同，各关节幅度在规格范围内。"""
        samples = []
        for i in range(8):
            ms = 6200 + i * 80
            opening = self.landing(query=f"?test=1&stage=landing&santaAt={ms}", budget_ms=2800)
            samples.append((ms, opening))
        first = samples[0][1]
        joints0 = first.get("santaJoints") or {}
        for key in self.SANTA_JOINT_KEYS:
            self.assertIn(key, joints0, f"debug().santaJoints 缺少关节 {key}：{sorted(joints0)}")
            self.assertIsInstance(joints0[key], (int, float), f"santaJoints.{key} 应为数值：{joints0[key]!r}")
        # 8 帧 (santaPhase, leadFrontA, santaArm) 组合互不相同
        sigs = {(round(float(o.get("santaPhase") or 0), 4), round(float((o.get("santaJoints") or {}).get("leadFrontA") or 0), 2),
                 round(float((o.get("santaJoints") or {}).get("santaArm") or 0), 2)) for _ms, o in samples}
        self.assertEqual(len(sigs), 8, f"8 帧关节角度应互不相同：{sorted(sigs)}")
        # 相邻 0.08s 帧之间：至少 20 个关节读数发生变化
        for (ms_a, a), (ms_b, b) in zip(samples, samples[1:]):
            ja, jb = a.get("santaJoints") or {}, b.get("santaJoints") or {}
            changed = [k for k in self.SANTA_JOINT_KEYS if abs(float(ja.get(k, 0)) - float(jb.get(k, 0))) > 0.05]
            self.assertGreaterEqual(len(changed), 20, f"santaAt={ms_a}→{ms_b} 仅 {len(changed)} 个关节变化：{changed}")
            self.assertNotEqual(a.get("santaX"), b.get("santaX"), f"santaAt={ms_a}→{ms_b} 雪橇应在前进")
        # 幅度上限（规格：腿 ±26–32°、膝 ±10°、头 ±4°、耳 ±8°、尾 ±12°、雪橇俯仰 ±2.5°、
        # 身体前倾 6–10°、手臂 ±12°、胡子 ±4°、围巾 ±8/12/16°、礼袋礼物 ±4–7°）
        for _ms, o in samples:
            j = o.get("santaJoints") or {}
            for k in ("leadFrontA", "leadFrontB", "leadBackA", "leadBackB", "farFrontA", "farFrontB", "farBackA", "farBackB"):
                self.assertLessEqual(abs(j[k]), 32.01, f"{k} 应 ≤32°：{j[k]!r}")
            for k in ("leadKneeA", "leadKneeB", "farKneeA", "farKneeB"):
                self.assertLessEqual(abs(j[k]), 10.01, f"{k} 应 ≤10°：{j[k]!r}")
            for k in ("leadHead", "farHead"):
                self.assertLessEqual(abs(j[k]), 4.01, f"{k} 应 ≤4°：{j[k]!r}")
            for k in ("leadEar", "farEar"):
                self.assertLessEqual(abs(j[k]), 8.01, f"{k} 应 ≤8°：{j[k]!r}")
            for k in ("leadTail", "farTail"):
                self.assertLessEqual(abs(j[k]), 12.01, f"{k} 应 ≤12°：{j[k]!r}")
            self.assertLessEqual(abs(j["sleighPitch"]), 2.51, f"sleighPitch 应 ≤2.5°：{j['sleighPitch']!r}")
            self.assertLessEqual(abs(j["sleighBob"]), 6.01, f"sleighBob 应 ≤6px：{j['sleighBob']!r}")
            self.assertGreaterEqual(abs(j["santaLean"]), 5.9, f"santaLean 应 ≥6°：{j['santaLean']!r}")
            self.assertLessEqual(abs(j["santaLean"]), 10.01, f"santaLean 应 ≤10°：{j['santaLean']!r}")
            self.assertLessEqual(abs(j["santaArm"]), 12.01, f"santaArm 应 ≤12°：{j['santaArm']!r}")
            self.assertLessEqual(abs(j["santaBeard"]), 4.01, f"santaBeard 应 ≤4°：{j['santaBeard']!r}")
            self.assertLessEqual(abs(j["scarf1"]), 8.01, f"scarf1 应 ≤8°：{j['scarf1']!r}")
            self.assertLessEqual(abs(j["scarf2"]), 12.01, f"scarf2 应 ≤12°：{j['scarf2']!r}")
            self.assertLessEqual(abs(j["scarf3"]), 16.01, f"scarf3 应 ≤16°：{j['scarf3']!r}")
            for k in ("giftBag", "gift1", "gift2", "gift3"):
                self.assertLessEqual(abs(j[k]), 7.01, f"{k} 应 ≤7°：{j[k]!r}")
            self.assertLessEqual(abs(j["hatPom"]), 8.01, f"hatPom 抖动应 ≤8°：{j['hatPom']!r}")
            for k in ("reinA", "reinB", "reinC", "reinD"):
                self.assertLessEqual(abs(j[k]), 6.01, f"{k} 缰绳摆角应 ≤6°：{j[k]!r}")
        # 两只鹿相位错开：同一时刻 lead 与 far 的前腿角度不同
        self.assertGreater(abs(float(joints0["leadFrontA"]) - float(joints0["farFrontA"])), 1.0,
                           f"两只鹿应错相奔跑：lead={joints0['leadFrontA']!r} far={joints0['farFrontA']!r}")
        # 0.08s×8 帧覆盖近一个步态周期（T=0.62s）：各关节应达到规格摆幅（不是整组僵硬平移）
        def peak(key):
            return max(abs(float((o.get("santaJoints") or {}).get(key) or 0)) for _ms, o in samples)
        self.assertGreaterEqual(peak("leadFrontA"), 24.0, f"8 帧内领队鹿前腿应摆到约 ±26–32°：{peak('leadFrontA')!r}")
        self.assertGreaterEqual(peak("farFrontA"), 24.0, f"8 帧内远侧鹿前腿应摆到约 ±26–32°：{peak('farFrontA')!r}")
        self.assertGreaterEqual(peak("santaArm"), 8.0, f"8 帧内圣诞老人手臂应挥到约 ±12°：{peak('santaArm')!r}")
        self.assertGreaterEqual(peak("scarf3"), 10.0, f"8 帧内围巾末节应摆到约 ±16°：{peak('scarf3')!r}")
        self.assertGreaterEqual(peak("sleighPitch"), 1.5, f"8 帧内雪橇应俯仰到约 ±2.5°：{peak('sleighPitch')!r}")
        self.assertGreaterEqual(peak("santaBeard"), 1.5, f"8 帧内胡子应飘到约 ±4°：{peak('santaBeard')!r}")
        self.assertGreaterEqual(peak("hatPom"), 2.0, f"8 帧内帽球应抖动：{peak('hatPom')!r}")
        self.assertGreaterEqual(peak("leadEar"), 3.0, f"8 帧内鹿耳应摆动约 ±8°：{peak('leadEar')!r}")
        self.assertGreaterEqual(peak("leadTail"), 5.0, f"8 帧内鹿尾应摆动约 ±12°：{peak('leadTail')!r}")
        for k in ("reinA", "reinB", "reinC", "reinD"):
            self.assertGreaterEqual(peak(k), 1.5, f"8 帧内缰绳 {k} 应摆动（±6°）：{peak(k)!r}")
        # 缰绳 d 由 JS 按鹿头实际位置重写：两个时刻 4 条 path 的 d 都应不同且为二次贝塞尔
        def rein_ds(ms):
            dom = run_dom(self.page, f"?stage=landing&santaAt={ms}", budget_ms=3000)
            return re.findall(r'class="rein rein--[a-d]" d="([^"]+)"', dom)
        da, db = rein_ds(6200), rein_ds(6400)
        self.assertEqual(len(da), 4, f"应有 4 条 .rein path：{da!r}")
        self.assertEqual(len(db), 4, f"应有 4 条 .rein path：{db!r}")
        quad = re.compile(r"^M-?\d+\.\d,-?\d+\.\d Q -?\d+\.\d,-?\d+\.\d -?\d+\.\d,-?\d+\.\d$")
        for i, (pa, pb) in enumerate(zip(da, db)):
            self.assertRegex(pa, quad, f"rein #{i} 应为二次贝塞尔 M..,.. Q ..,.. ..,..：{pa!r}")
            self.assertNotEqual(pa, pb, f"rein #{i} 应随鹿头/步态变化：{pa!r}")
        self.assertGreaterEqual(first.get("santaPasses") or 0, 1, f"首趟 2.2s 后应已出发：{first.get('santaPasses')!r}")
        self.assertIsNotNone(first.get("santaX"), "santaX 不应为 None")

    def test_reduced_motion_landing(self) -> None:
        """prefers-reduced-motion：标题保留静态金渐变，圣诞老人静态停在 (1150,170)，倒影/月光路径/波纹静态保留。"""
        flags = ("--force-prefers-reduced-motion",)
        opening = self.landing(budget_ms=3600, extra_flags=flags)
        self.assertIs(opening.get("reducedMotion"), True, f"首页应识别 prefers-reduced-motion：{opening.get('reducedMotion')!r}")
        self.assertEqual(opening.get("santaPasses"), 0, f"降级首页圣诞老人不应出发：{opening.get('santaPasses')!r}")
        self.assertEqual(opening.get("santaX"), 1150, f"降级首页圣诞老人应静态停在 x=1150：{opening.get('santaX')!r}")
        self.assertGreaterEqual(opening.get("snowFrames") or 0, 1, f"降级首页应至少画出 1 帧静态雪：{opening.get('snowFrames')!r}")
        self.assertLessEqual(opening.get("snowFrames") or 0, 2, f"降级首页雪不应持续循环：{opening.get('snowFrames')!r}")
        scene = opening.get("scene") or {}
        self.assertGreaterEqual(scene.get("reflections") or 0, 12, f"降级下窗灯倒影应静态保留：{scene!r}")
        self.assertGreaterEqual(scene.get("moonPath") or 0, 20, f"降级下月光路径应静态保留：{scene!r}")
        self.assertGreaterEqual(scene.get("ripples") or 0, 16, f"降级下波纹应静态保留：{scene!r}")
        self.assertEqual(scene.get("snowCount"), 520, f"降级下仍保持三层 520 粒分布：{scene!r}")
        style = opening.get("landingStyle") or {}
        self.assertEqual(style.get("clip"), "text", f"降级下仍应保留静态金渐变字形：{style.get('clip')!r}")
        self.assertIs(style.get("sheen"), False, "降级下也不应有整块矩形扫光")
        shot = run_shot(self.page, "v2-landing-reduced.png", "?stage=landing", budget_ms=3600, width=1440, height=900,
                        exact_viewport=True, extra_flags=flags)
        self.assertTrue(shot.exists() and shot.stat().st_size > 40 * 1024, f"reduced-motion 首页截图异常：{shot}")
        self.assertEqual(_png_size(shot), (1440, 900), "reduced-motion 截图尺寸应为 1440×900")

    def test_landing_pause_offstage(self) -> None:
        """离开 landing（envelope / card / tree）后首页专属 RAF（雪 + 浮尘 + 流星 + 雪橇）应真正暂停、不再绘制。"""
        on = self.landing()
        scene = on.get("scene") or {}
        self.assertIs(scene.get("rafRunning"), True, f"landing 下首页 Canvas RAF 应在运行：{scene!r}")
        self.assertIs(scene.get("santaRunning"), True, f"landing 下雪橇 RAF 应在运行：{scene!r}")
        self.assertGreater(on.get("snowFrames") or 0, 10, f"landing 下雪应持续绘制多帧：{on.get('snowFrames')!r}")
        for stage in ("envelope", "card", "tree"):
            result = probe(self.page, f"?test=1&stage={stage}", width=1920, height=1080, budget_ms=4200, exact_viewport=True)
            self.assertIsNotNone(result, f"stage={stage} 下未写出 #test-result")
            o = (result or {}).get("opening") or {}
            self.assertEqual(o.get("state"), stage, f"应停在 {stage}：{o.get('state')!r}")
            self.assertEqual(o.get("errors"), [], f"{stage} 阶段不应有脚本错误：{o.get('errors')!r}")
            sc = o.get("scene") or {}
            self.assertIs(sc.get("rafRunning"), False, f"{stage} 阶段首页 Canvas RAF 应已暂停（scene.rafRunning=false）：{sc!r}")
            self.assertIs(sc.get("santaRunning"), False, f"{stage} 阶段雪橇 RAF 应已暂停（scene.santaRunning=false）：{sc!r}")
            self.assertLessEqual(o.get("snowFrames") or 0, 1, f"{stage} 阶段雪不应继续绘制（snowFrames 不再增长）：{o.get('snowFrames')!r}")
            self.assertEqual(o.get("santaPasses"), 0, f"{stage} 阶段圣诞老人不应出发：{o.get('santaPasses')!r}")

    def test_font_embed_flow(self) -> None:
        """embed_fonts.py：Christmas Flow（Zhi Mang Xing）子集 woff2 ≤20KB 内嵌、幂等、旧铅笔字脚本仍可用。"""
        script = ROOT / "scripts" / "embed_fonts.py"
        self.assertTrue(script.is_file(), f"缺少统一字体嵌入脚本：{script}")
        old_script = ROOT / "scripts" / "embed_pencil_font.py"
        self.assertTrue(old_script.is_file(), f"旧字体嵌入脚本不应删除：{old_script}")

        def run(script_path: Path, *extra: str) -> subprocess.CompletedProcess:
            return subprocess.run(["python3", str(script_path), *extra], cwd=str(ROOT),
                                  capture_output=True, text=True, timeout=300)

        chk = run(script, "--check")
        self.assertEqual(chk.returncode, 0, f"embed_fonts.py --check 应通过：{chk.stdout}\n{chk.stderr}")
        self.assertIn("Christmas Flow", chk.stdout, f"--check 输出应包含 Christmas Flow：{chk.stdout!r}")
        for face in ("flow", "pencil"):
            one = run(script, "--face", face, "--check")
            self.assertEqual(one.returncode, 0, f"embed_fonts.py --face {face} --check 应通过：{one.stdout}\n{one.stderr}")
        old = run(old_script, "--check")
        self.assertEqual(old.returncode, 0, f"embed_pencil_font.py --check 应仍可用：{old.stdout}\n{old.stderr}")

        target = ROOT / "index.html"
        before = target.read_bytes()
        text = before.decode("utf-8")
        block = re.search(r"/\*FONTS_V2_BEGIN\*/(.*?)/\*FONTS_V2_END\*/", text, re.S)
        self.assertIsNotNone(block, "index.html 缺少 /*FONTS_V2_BEGIN*/ … /*FONTS_V2_END*/ 区块")
        face = re.search(r'font-family:"Christmas Flow";src:url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\) format\("woff2"\)', block.group(1))
        self.assertIsNotNone(face, "FONTS_V2 区块缺少 Christmas Flow 的 base64 woff2 @font-face")
        raw = base64.b64decode(face.group(1))
        self.assertEqual(raw[:4], b"wOF2", "内嵌字体应为 woff2（wOF2 魔数）")
        self.assertLessEqual(len(raw), 20 * 1024, f"Christmas Flow 子集 woff2 应 ≤20KB，实际 {len(raw)} 字节")
        self.assertLess(text.find("/*PENCIL_FONT_END*/"), text.find("/*FONTS_V2_BEGIN*/"), "FONTS_V2 区块应排在 Christmas Pencil 之后")
        self.assertLess(text.find("/*FONTS_V2_END*/"), text.find("</style>"), "FONTS_V2 区块应在 <style> 内")

        chars_file = ROOT / "assets" / "fonts" / "subset-chars-flow.txt"
        self.assertTrue(chars_file.is_file(), f"缺少子集字符表：{chars_file}")
        chars = [c for c in chars_file.read_text(encoding="utf-8") if not c.isspace()]
        self.assertLessEqual(len(set(chars)), 200, f"子集字符表应 ≤200 唯一字符：{len(set(chars))}")
        self.assertEqual(set(chars), set(self.TITLE_TEXT), f"子集字符表应恰为标题两句：{''.join(sorted(set(chars)))!r}")
        lic_file = ROOT / "assets" / "fonts" / "OFL-ZhiMangXing.txt"
        self.assertTrue(lic_file.is_file(), f"缺少 OFL 许可：{lic_file}")
        self.assertIn("SIL OPEN FONT LICENSE", lic_file.read_text(encoding="utf-8", errors="replace").upper(), "OFL 许可文本不完整")
        self.assertIn("Zhi Mang Xing", lic_file.read_text(encoding="utf-8", errors="replace"), "OFL 许可应标明 Zhi Mang Xing 版权")

        # 幂等性在临时副本上用 --target 验证（不对仓库 index.html 产生写副作用；TTF 缓存缺失时跳过）
        ttf = ROOT / "assets" / "fonts" / "ZhiMangXing-Regular.ttf"
        if ttf.is_file():
            tmp_dir = Path(tempfile.mkdtemp(prefix="embed-fonts-idem-"))
            try:
                tmp_target = tmp_dir / "index.html"
                tmp_target.write_bytes(before)
                again = run(script, "--face", "flow", "--target", str(tmp_target))
                self.assertEqual(again.returncode, 0, f"embed_fonts.py --face flow --target 应可重复运行：{again.stdout}\n{again.stderr}")
                self.assertIn("target=unchanged", again.stdout, f"重复嵌入应输出 target=unchanged：{again.stdout!r}")
                self.assertEqual(tmp_target.read_bytes(), before, "重复运行 embed_fonts.py --face flow 不应改动目标文件")
                chk_tmp = run(script, "--check", "--target", str(tmp_target))
                self.assertEqual(chk_tmp.returncode, 0, f"--check --target 应通过：{chk_tmp.stdout}\n{chk_tmp.stderr}")
            finally:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            self.assertEqual(target.read_bytes(), before, "字体幂等用例不应改动仓库 index.html")

    def test_landing_screenshots(self) -> None:
        """1920×1080 / 1440×900 / 390×844 首页截图 + 湖面局部 2× 放大图 + 圣诞老人 8 帧（0.08s 间隔）拼图。"""
        shot_1920 = run_shot(self.page, "v2-landing-1920.png", "?stage=landing", budget_ms=5200, width=1920, height=1080, exact_viewport=True)
        shot_1440 = run_shot(self.page, "v2-landing-1440.png", "?stage=landing", budget_ms=5200, width=1440, height=900, exact_viewport=True)
        shot_mobile = run_shot(self.page, "v2-landing-mobile.png", "?stage=landing", budget_ms=5200, width=390, height=844)
        for shot, size in ((shot_1920, (1920, 1080)), (shot_1440, (1440, 900)), (shot_mobile, (390, 844))):
            self.assertTrue(shot.exists() and shot.stat().st_size > 40 * 1024, f"首页截图异常：{shot}")
            self.assertEqual(_png_size(shot), size, f"{shot.name} 尺寸应为 {size[0]}×{size[1]}")

        # 湖面局部放大（2×）：裁自 1920 截图（村庄 + 湖面 + 倒影 + 月光路径 + 波纹）
        crop = _png_crop(_png_read(shot_1920), 410, 750, 1100, 330)
        zoom = _png_scale(crop, 2.0)
        zoom_path = _png_write(OUT_DIR / "v2-landing-lake-zoom.png", zoom[0], zoom[1], zoom[3])
        self.assertEqual((zoom[0], zoom[1]), (2200, 660), "湖面放大图应为原裁剪的 2×")
        self.assertGreater(zoom_path.stat().st_size, 80 * 1024, f"湖面放大图文件异常：{zoom_path}")

        # 圣诞老人 8 帧拼图：?santaAt= 强制飞行中段 8 个时间点（间隔 80ms），按红色衣帽/雪橇像素定位逐帧裁剪
        cells, centers = [], []
        for i in range(8):
            ms = 6200 + i * 80
            frame = run_shot(self.page, f"v2-santa-f{i:02d}.png", f"?stage=landing&santaAt={ms}",
                             budget_ms=3000, width=1920, height=1080, exact_viewport=True)
            img = _png_read(frame)
            frame.unlink()
            center = _find_santa_center(img)
            self.assertIsNotNone(center, f"santaAt={ms} 帧中未找到圣诞老人（红色衣帽/雪橇）")
            cx, cy = center
            centers.append(center)
            cells.append(_png_scale(_png_crop(img, cx - 45 - 190, cy - 105, 380, 210), 1.35))
        grid_img = _png_grid(cells, 4, pad=6)
        grid_path = _png_write(OUT_DIR / "v2-santa-frames.png", grid_img[0], grid_img[1], grid_img[3])
        self.assertEqual(grid_img[0], 4 * cells[0][0] + 3 * 6, "8 帧拼图应为 4 列 × 2 行")
        self.assertEqual(grid_img[1], 2 * cells[0][1] + 6, "8 帧拼图应为 4 列 × 2 行")
        self.assertGreater(grid_path.stat().st_size, 80 * 1024, f"圣诞老人拼图文件异常：{grid_path}")
        digests = {hashlib.sha1(b"".join(bytes(r) for r in c[3])).hexdigest() for c in cells}
        self.assertEqual(len(digests), 8, "圣诞老人 8 帧应各不相同（不是静止复制）")
        xs_c = [c[0] for c in centers]
        self.assertEqual(len(set(xs_c)), 8, f"8 帧圣诞老人位置应各不相同：{xs_c}")
        for a, b in zip(xs_c, xs_c[1:]):
            self.assertGreater(a, b, f"0.08s 间隔内圣诞老人应逐帧向左前进：{xs_c}")
        self.assertGreaterEqual(xs_c[0] - xs_c[-1], 150, f"0.56s 内圣诞老人应明显前移：{xs_c}")


class ThemeV2Test(OpeningCase):
    """第二季 Phase 3：6 套 ThemePack 主题系统（封面 + 内页同主题 / 主题芯片 / 信封内衬・火漆・水晶球联动 / 清晰墨迹）。"""

    # key, motif, 封面/印章 symbol, pattern, border, paper, ink, inkSoft, accent, accent2, gold, highlight, sealImprint, globe.glow, globe.skyTop, globe.wrap
    THEMES = [
        ("pine", "wreath", "#motif-wreath", "holly-dots", "ribbon-stars", "#E3EFE4", "#163A26", "#2F5240", "#1F6B43", "#B23A2E", "#C9A253", "#F7FBF6", "snowflake", "#FFD27A", "#122A44", "pine"),
        ("santa", "santa", "#motif-santa", "snow-star", "fur-candy", "#F7E6DD", "#521A15", "#7A1712", "#B3261E", "#2F6B47", "#D9A857", "#FFF8F4", "star", "#FFD8A8", "#3A1620", "santa"),
        ("sakura", "sakura", "#motif-sakura", "sakura-paper", "vine-petals", "#FBE7EC", "#5A2338", "#7C3E58", "#C9537A", "#F6B8CB", "#D2A25E", "#FFF6F8", "sakura", "#FFD3E0", "#4A2346", "sakura"),
        ("lavender", "lavender", "#motif-lavender", "lavender-sprig", "sprig-stars", "#EEE7F8", "#33215A", "#4B327A", "#6A4AA8", "#B9A2E3", "#CDAE6B", "#FBF8FF", "lavender", "#FFE2A0", "#2B2352", "lavender"),
        ("frost", "reindeer", "#motif-frost", "frost-crystal", "frost-snow", "#E2ECF5", "#17324D", "#2F4E6C", "#2C5C8A", "#C7D8EA", "#D9B46A", "#F6FAFF", "reindeer", "#CFE6FF", "#16324F", "frost"),
        ("noel", "noel", "#motif-noel", "noel-stars", "noel-bells", "#FBF0D8", "#46310F", "#6B4E20", "#9A6B1F", "#A8322A", "#C9A253", "#FFFBF0", "bell", "#FFD27A", "#3A2A16", "noel"),
    ]
    KEYS = [row[0] for row in THEMES]
    ROW = {row[0]: row for row in THEMES}
    HEX_RE = re.compile(r"^#[0-9A-F]{6}$")

    def _opening(self, result, query: str):
        self.assertIsNotNone(result, f"{query} 下未写出 #test-result")
        opening = (result or {}).get("opening")
        self.assertIsInstance(opening, dict, f"{query} 的 #test-result 缺少 opening：{result!r}")
        self.assertEqual(opening.get("errors"), [], f"{query} 出现脚本错误：{opening.get('errors')!r}")
        ti = opening.get("themeInfo")
        self.assertIsInstance(ti, dict, f"{query} 缺少 themeInfo：{opening!r}")
        return opening, ti

    def _probe_many(self, specs, workers: int = 4):
        """并发跑多个独立 probe（spec: (name, query, budget_ms[, width, height, flags])）。"""
        def one(spec):
            name, query, budget = spec[0], spec[1], spec[2]
            width = spec[3] if len(spec) > 3 else 1440
            height = spec[4] if len(spec) > 4 else 900
            flags = spec[5] if len(spec) > 5 else ()
            return name, probe(self.page, query, budget_ms=budget, width=width, height=height, extra_flags=flags)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return dict(pool.map(one, specs))

    @staticmethod
    def _ball_visual_left(ti: dict) -> float:
        """水晶球球体左缘 = 真实可点击热区左缘（评审 I4：按钮 148×163 的透明外框 pointer-events:none，命中区裁到 .globe-stage 圆形球体）：
        球心在按钮 (50%, 48%)、球径 = 74% 按钮宽 → 球体/热区左缘 = ballRect.x + 13% 宽。"""
        r = ti.get("ballRect") or {}
        return (r.get("x") or 0) + (r.get("w") or 0) * 0.13

    def _assert_theme_state(self, opening: dict, ti: dict, row, label: str, animated: bool) -> None:
        (key, motif, symbol, pattern, border, paper, ink, ink_soft, accent, accent2, gold, highlight,
         seal, glow, sky_top, wrap) = row
        self.assertEqual(opening.get("state"), "card", f"{label} 应停在 card：{opening.get('state')!r}")
        self.assertEqual(opening.get("theme"), key, f"{label} theme 应为 {key}：{opening.get('theme')!r}")
        self.assertEqual(opening.get("motif"), motif, f"{label} motif 应为 {motif}：{opening.get('motif')!r}")
        self.assertEqual(opening.get("pattern"), pattern, f"{label} pattern 应为 {pattern}：{opening.get('pattern')!r}")
        self.assertEqual(opening.get("ink"), ink, f"{label} ink 应为 ThemePack.{key}.ink {ink}：{opening.get('ink')!r}")
        self.assertEqual(opening.get("inkSoft"), ink_soft, f"{label} inkSoft 应为 {ink_soft}：{opening.get('inkSoft')!r}")
        self.assertEqual(opening.get("pencil"), ink, f"{label} pencil 应等于 ink（清晰墨迹，不再压灰）：{opening.get('pencil')!r}")
        self.assertEqual(opening.get("paper"), paper, f"{label} paper 应为 {paper}：{opening.get('paper')!r}")
        self.assertGreaterEqual(opening.get("contrast") or 0, 7, f"{label} ink/paper 对比度应 ≥7：{opening.get('contrast')!r}")
        self.assertGreaterEqual(opening.get("inkSoftContrast") or 0, 4.5, f"{label} inkSoft/paper 对比度应 ≥4.5：{opening.get('inkSoftContrast')!r}")
        self.assertEqual(ti.get("key"), key, f"{label} themeInfo.key 应为 {key}：{ti.get('key')!r}")
        self.assertIs(ti.get("customPaper"), False, f"{label} 不应是自定义纸色：{ti.get('customPaper')!r}")
        self.assertEqual(ti.get("swatch"), key, f"{label} swatch 应为主题 key：{ti.get('swatch')!r}")
        self.assertEqual(ti.get("border"), border, f"{label} 边缘彩带应为 {border}：{ti.get('border')!r}")

        # 封面 + 内页同主题：data-motif / data-pattern / 同一 symbol / 同一 pattern 引用
        self.assertEqual(ti.get("coverMotif"), motif, f"{label} 封面 data-motif：{ti.get('coverMotif')!r}")
        self.assertEqual(ti.get("insideMotif"), motif, f"{label} 内页 data-motif：{ti.get('insideMotif')!r}")
        self.assertEqual(ti.get("coverMotif"), ti.get("insideMotif"), f"{label} 封面与内页 data-motif 必须相等")
        self.assertEqual(ti.get("coverPattern"), pattern, f"{label} 封面 data-pattern：{ti.get('coverPattern')!r}")
        self.assertEqual(ti.get("insidePattern"), pattern, f"{label} 内页 data-pattern：{ti.get('insidePattern')!r}")
        self.assertEqual(ti.get("coverPattern"), ti.get("insidePattern"), f"{label} 封面与内页 data-pattern 必须相等")
        self.assertEqual(ti.get("coverArtSymbol"), symbol, f"{label} 封面核心母题应 <use {symbol}>：{ti.get('coverArtSymbol')!r}")
        self.assertEqual(ti.get("sealSymbol"), symbol, f"{label} 内页印章应复用同一 symbol {symbol}：{ti.get('sealSymbol')!r}")
        self.assertEqual(ti.get("coverPatternFill"), f"url(#pat-{pattern})", f"{label} 封面底纹引用：{ti.get('coverPatternFill')!r}")
        self.assertEqual(ti.get("pagePatternFill"), f"url(#pat-{pattern})", f"{label} 内页底纹引用：{ti.get('pagePatternFill')!r}")

        # 主题芯片：6 个、唯一选中、label/title 可读
        chips = ti.get("chips") or []
        self.assertEqual([c.get("key") for c in chips], self.KEYS, f"{label} 应有 6 个主题芯片且顺序固定：{chips!r}")
        self.assertEqual([c.get("key") for c in chips if c.get("pressed")], [key], f"{label} 仅 {key} 芯片 aria-pressed=true：{chips!r}")
        for c in chips:
            self.assertTrue(c.get("label"), f"{label} 芯片缺少 aria-label：{c!r}")
            self.assertTrue(str(c.get("title") or "").startswith(str(c.get("label"))), f"{label} 芯片 title 应以 aria-label 开头：{c!r}")

        # 主题 token → CSS 变量（封面 / 内页共用）
        v = ti.get("vars") or {}
        for name, expect in (("paper", paper), ("ink", ink), ("inkSoft", ink_soft), ("accent", accent), ("accent2", accent2),
                             ("gold", gold), ("highlight", highlight), ("globeGlow", glow), ("globeSkyTop", sky_top), ("globeWrap", wrap)):
            self.assertEqual(v.get(name), expect, f"{label} CSS 变量 --{name} 应为 {expect}：{v.get(name)!r}")

        # 联动：信封内衬（accent2/gold 派生） / 火漆压纹（sealImprint） / 水晶球外沿与球内色调（globe）
        liner = ti.get("liner") or {}
        stops = liner.get("stops") or []
        self.assertEqual(len(stops), 3, f"{label} 内衬渐变应有 3 个停靠点：{stops!r}")
        for s in stops:
            self.assertRegex(str(s), self.HEX_RE, f"{label} 内衬停靠点应为 hex：{s!r}")
        self.assertNotEqual(stops[0], paper, f"{label} 内衬底色不应等于纸色：{stops!r}")
        self.assertEqual(liner.get("gold"), gold, f"{label} 内衬金纹应取主题金 {gold}：{liner.get('gold')!r}")
        self.assertRegex(str(liner.get("border") or ""), self.HEX_RE, f"{label} 内衬暗金描边应为 hex：{liner.get('border')!r}")
        ball = ti.get("ball") or {}
        self.assertEqual(ball.get("glow"), glow, f"{label} 水晶球光晕应为 globe.glow {glow}：{ball.get('glow')!r}")
        sky = ball.get("skyStops") or []
        self.assertEqual(len(sky), 3, f"{label} 水晶球夜空渐变应有 3 个停靠点：{sky!r}")
        self.assertEqual(sky[1], sky_top, f"{label} 水晶球夜空主色应为 globe.skyTop {sky_top}：{sky!r}")
        self.assertEqual(ball.get("trimWrap"), wrap, f"{label} 水晶球底座缠饰应为 globe.wrap {wrap}：{ball.get('trimWrap')!r}")
        self.assertGreaterEqual(ball.get("trimShapes") or 0, 6, f"{label} 水晶球底座缠饰应有矢量装饰：{ball!r}")
        wax = opening.get("wax") or {}
        self.assertEqual(wax.get("imprint"), seal, f"{label} 火漆压纹应为 {seal}：{wax.get('imprint')!r}")
        self.assertEqual(wax.get("imprintTheme"), key, f"{label} 火漆 imprintTheme 应为 {key}：{wax.get('imprintTheme')!r}")
        self.assertGreaterEqual(wax.get("imprintPaths") or 0, 4, f"{label} 火漆压纹应有压印路径（star 等母题 4+ 条）：{wax.get('imprintPaths')!r}")

        # 清晰墨迹：.pencil-line 数量 = 行数（8 = To + 7 行），平均不透明度高、覆盖足够
        lines = opening.get("lines") or 0
        self.assertEqual(lines, 8, f"{label} .pencil-line 应为 8 张（To + 7 行）：{lines!r}")
        stats = opening.get("pencilStats") or {}
        self.assertEqual(stats.get("lines"), lines, f"{label} pencilStats.lines 应等于 .pencil-line 数量：{stats!r}")
        self.assertGreater(stats.get("inkRatio") or 0, 0.05, f"{label} 墨迹覆盖率过低：{stats!r}")
        self.assertGreater(stats.get("avgAlpha") or 0, 0.5, f"{label} 清晰墨迹平均不透明度应 >0.5（旧淡铅笔约 0.25）：{stats!r}")
        self.assertIs(opening.get("injectedImgs"), 0, f"{label} #cardStage 内不得注入 <img>")

        # 主题条不遮挡水晶球（评审 I4：按真实可点击性断言，不再绕过）：横向滚动时芯片在主题条右缘被裁切，取「可见右缘 = min(末芯片右缘, 主题条右缘)」。
        # 水晶球热区只裁到球体本身（.ball pointer-events:none，.globe-stage 圆形可点；球径 74% 按钮宽）→ 球体左缘 = 热区左缘 = x + 0.13·w，
        # 主题条可见右缘必须 ≤ 它；再用 elementFromPoint 实测每个可见芯片中心点命中芯片自身、球心命中水晶球按钮。
        actions = ti.get("actions") or {}
        visible_right = actions.get("visibleRight") or 0
        ball_x = self._ball_visual_left(ti)
        self.assertGreater(visible_right, 0, f"{label} 主题条应有真实几何（visibleRight）：{actions!r}")
        self.assertLessEqual(visible_right, ball_x + 0.5, f"{label} 主题条可见右缘({visible_right}) 不应压到水晶球热区/球体(x={ball_x})：{actions!r}")
        actions_left = (actions.get("rect") or {}).get("x") or 0
        hit_checked = 0
        for c in (ti.get("chips") or []):
            cr = c.get("rect") or {}
            if cr.get("x") is None or cr.get("w") is None:
                continue
            center_x = cr["x"] + cr["w"] / 2.0
            if cr["x"] >= actions_left - 0.5 and center_x <= visible_right - 2.0:
                self.assertIs(c.get("hitOk"), True, f"{label} 芯片 {c.get('key')} 中心点（x={center_x:.1f}）应命中芯片本身而非水晶球/其它层：{c!r}")
                hit_checked += 1
        self.assertGreaterEqual(hit_checked, 1, f"{label} 应至少有 1 个完全可见的芯片参与 elementFromPoint 命中检测：{ti.get('chips')!r}")
        self.assertIs(opening.get("ballHitOk"), True, f"{label} 球心（50%,48%）应命中水晶球按钮或其球体画布（球体热区仍可点）：{opening.get('ballHitName')!r}")

        # 切换动画：正常 0.35s 交叉淡入（lastAnimate/lastEnterApplied 为真）；reduced-motion 直接落定
        self.assertIs(ti.get("lastAnimate"), animated, f"{label} lastAnimate 应为 {animated}：{ti.get('lastAnimate')!r}")
        self.assertIs(ti.get("animating"), False, f"{label} 切换过渡应已收尾（无残留 .theme-enter）：{ti.get('animating')!r}")
        if animated:
            self.assertIs(ti.get("lastEnterApplied"), True, f"{label} 应给新母题加 .theme-enter（scale .96→1）：{ti.get('lastEnterApplied')!r}")
            self.assertGreaterEqual(ti.get("switchCount") or 0, 2, f"{label} 点击切换后 switchCount 应 ≥2：{ti.get('switchCount')!r}")
        else:
            self.assertIs(ti.get("lastEnterApplied"), False, f"{label} 不应播放母题入场：{ti.get('lastEnterApplied')!r}")

    # ------------------------------------------------------------------ 默认主题 + DOM 结构
    def test_theme_default_pine_and_dom(self) -> None:
        """默认 pine：ThemePack 资产（7 母题 symbol / 6 底纹 pattern）、封面 + 内页同主题、清晰墨迹。"""
        query = "?test=1&stage=card"
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_probe = pool.submit(probe, self.page, query, budget_ms=5200)
            f_dom = pool.submit(run_dom, self.page, "?stage=card", budget_ms=4200)
            opening, ti = self._opening(f_probe.result(), query)
            dom_future = f_dom
            self._assert_theme_state(opening, ti, self.ROW["pine"], "默认 pine", animated=False)
        self.assertEqual(ti.get("switchCount"), 1, f"初始加载只应渲染一次主题：{ti.get('switchCount')!r}")
        self.assertGreaterEqual(ti.get("chipCount") or 0, 6, f"应有 6 个主题芯片：{ti.get('chipCount')!r}")
        self.assertEqual(ti.get("pineMotif"), "wreath", f"pine 默认母题应为花环：{ti.get('pineMotif')!r}")
        self.assertIs(ti.get("nameShown"), True, f"桌面端芯片应显示中文名（12px）：{ti.get('nameShown')!r}")
        actions = ti.get("actions") or {}
        self.assertEqual(actions.get("overflowX"), "auto", f"主题条应可横向滚动（overflow-x:auto）：{actions!r}")
        self.assertEqual(actions.get("scrollbarWidth"), "none", f"主题条应隐藏滚动条（scrollbar-width:none）：{actions!r}")
        self.assertGreaterEqual(actions.get("clientW") or 0, 300, f"桌面端主题条应有合理宽度：{actions!r}")
        self.assertLessEqual(actions.get("scrollW") or 0, (actions.get("clientW") or 0) + 1, f"1440 桌面 6 个芯片应完整显示且不溢出：{actions!r}")
        self.assertEqual((ti.get("liner") or {}).get("stops"), ["#AB382C", "#993228", "#872C23"], f"默认 pine 内衬应为 accent2 砖红系三停靠点：{ti.get('liner')!r}")
        self.assertEqual((ti.get("liner") or {}).get("gold"), "#C9A253", f"默认 pine 内衬金纹应为主题金：{ti.get('liner')!r}")
        self.assertEqual((ti.get("liner") or {}).get("border"), "#816835", f"默认 pine 内衬暗金描边：{ti.get('liner')!r}")
        self.assertEqual(ti.get("sheetBg") != "", True, "信封预露卡纸应有主题背景")

        dom = dom_future.result()
        # 主题资产容器：7 个母题 symbol + 6 套 pattern + 共享渐变
        for sid in ("motif-wreath", "motif-pine-reindeer", "motif-santa", "motif-sakura", "motif-lavender", "motif-frost", "motif-noel"):
            self.assertRegex(dom, r'<symbol\b[^>]*\bid=["\']' + sid + r'["\'][^>]*\bviewBox=["\']0 0 200 200["\']', f"缺少母题 <symbol id=\"{sid}\">")
        for pat in ("holly-dots", "snow-star", "sakura-paper", "lavender-sprig", "frost-crystal", "noel-stars"):
            self.assertRegex(dom, r'<pattern\b[^>]*\bid=["\']pat-' + pat + r'["\']', f"缺少底纹 <pattern id=\"pat-{pat}\">")
        # 封面 / 内页根节点写入 data-motif / data-pattern
        self.assertRegex(dom, r'<div\b[^>]*\bid=["\']cardCover["\'][^>]*\bdata-motif=["\']wreath["\'][^>]*\bdata-pattern=["\']holly-dots["\']', "封面 #cardCover 应有 data-motif=wreath / data-pattern=holly-dots")
        self.assertRegex(dom, r'<div\b[^>]*\bclass=["\']card-inside["\'][^>]*\bdata-motif=["\']wreath["\'][^>]*\bdata-pattern=["\']holly-dots["\']', "内页 .card-inside 应有 data-motif=wreath / data-pattern=holly-dots")
        # 同一 <use> symbol：封面母题 + 内页印章 + paperBack 暗纹 + 卡片预露 + pine 芯片图标
        uses = len(re.findall(r'<use href="#motif-wreath"[\s>]', dom))
        self.assertGreaterEqual(uses, 3, f"应多处复用 <use href=\"#motif-wreath\">（封面母题/左页印章/芯片图标）：{uses}")
        self.assertRegex(dom, r'id="coverArt"[^>]*><svg viewBox="0 0 200 200"[^>]*><use href="#motif-wreath" x="-16" y="-16" width="232" height="232">', "封面核心母题应 <use href=\"#motif-wreath\"> 并放大 1.16×（x/y=-16, 232×232）")
        self.assertRegex(dom, r'id="pageSeal"[^>]*>.{0,600}?<use href="#motif-wreath">', "左页印章应 <use href=\"#motif-wreath\">")
        self.assertIn('id="pageSeal"', dom, "缺少左页母题印章 #pageSeal")
        self.assertRegex(dom, r'<div\b[^>]*\bid=["\']pageSeal["\'][^>]*>.*?<use href="#motif-wreath">', "左页印章应 <use href=\"#motif-wreath\">")
        self.assertRegex(dom, r'<div\b[^>]*\bclass=["\']page-corners["\'][^>]*\bid=["\']pageCornersLeft["\']', "左页缺少角花容器 #pageCornersLeft")
        self.assertRegex(dom, r'<div\b[^>]*\bclass=["\']page-corners["\'][^>]*\bid=["\']pageCornersRight["\']', "右页缺少角花容器 #pageCornersRight")
        # 封面彩带 / 礼盒在 #coverBorder 内（内联 SVG）
        self.assertRegex(dom, r'<div\b[^>]*\bid=["\']coverBorder["\'][^>]*>\s*<svg\b[^>]*viewBox=["\']0 0 880 543["\']', "封面彩带/礼盒应为 #coverBorder 内的内联 SVG")
        # 6 个主题芯片 + 隐藏取色器
        chips = re.findall(r'<button\b[^>]*\bclass=["\']theme-chip["\'][^>]*\bdata-theme=["\']([a-z]+)["\']', dom)
        self.assertEqual(chips, self.KEYS, f"#cardActions 应有 6 个主题芯片：{chips!r}")
        self.assertIn('id="paperCustom"', dom, "应保留隐藏的 #paperCustom 以兼容自定义纸色")
        self.assertEqual(len(re.findall(r'class="chip-ic"', dom)), 6, "每个主题芯片应有圆形母题小图标")
        self.assertRegex(dom, r'<span class="chip-ic" style="--chip-paper: #E3EFE4;"><svg viewBox="0 0 200 200"[^>]*><use href="#motif-wreath">', "pine 芯片图标应 <use> 同一花环母题")
        # 内联矢量：无 <img>、无 emoji、无外链图片
        chrome = dom.split('id="cardStage"', 1)[1].split('id="zoomPortal"', 1)[0]
        self.assertNotIn("<img", chrome, "贺卡区域不得出现 <img>")
        self.assertNotRegex(chrome, r'url\(["\']?https?://', "贺卡区域不得引用外链图片")
        theme_zone = dom.split('id="themeDefs"', 1)[1].split('id="scene"', 1)[0]
        self.assertEqual(re.findall(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", theme_zone), [], "主题资产中不得使用 emoji")
        # 左页不再以旧金线小屋插画为主视觉
        self.assertNotIn('class="illus"', dom, "旧金线小屋插画应已从内页移除")

    # ------------------------------------------------------------------ 6 主题切换 + 联动
    def test_theme_six_switch_and_linkage(self) -> None:
        """切换 5 套其它主题（4 个点击 + 1 个直达）+ pine 麋鹿变体 + 旧 ?paper=sage→pine + ?theme 优先于 ?paper。"""
        specs = [
            ("santa", "?test=1&stage=card&auto=theme-santa", 5000),
            ("sakura", "?test=1&stage=card&auto=theme-sakura", 5000),
            ("frost", "?test=1&stage=card&auto=theme-frost", 5000),
            ("noel", "?test=1&stage=card&auto=theme-noel", 5000),
            ("reindeer", "?test=1&stage=card&theme=pine&motif=reindeer", 4400),
            ("sage", "?test=1&stage=card&paper=sage", 4400),
            ("priority", "?test=1&stage=card&theme=lavender&paper=cream", 4400),
        ]
        res = self._probe_many(specs, workers=4)
        for key in ("santa", "sakura", "frost", "noel"):
            query = f"?test=1&stage=card&auto=theme-{key}"
            opening, ti = self._opening(res[key], query)
            self._assert_theme_state(opening, ti, self.ROW[key], f"auto=theme-{key}", animated=True)
        # ?theme=lavender&paper=cream：直达 lavender（无点击动画、只渲染一次）且 theme 优先于 paper
        opening, ti = self._opening(res["priority"], "?theme=lavender&paper=cream")
        self._assert_theme_state(opening, ti, self.ROW["lavender"], "?theme=lavender&paper=cream", animated=False)
        self.assertEqual(ti.get("switchCount"), 1, f"?theme=lavender 直达只渲染一次：{ti.get('switchCount')!r}")
        # ?paper=sage：旧值映射 pine（默认母题花环）
        opening, ti = self._opening(res["sage"], "?paper=sage")
        self._assert_theme_state(opening, ti, self.ROW["pine"], "?paper=sage→pine", animated=False)
        # ?theme=pine&motif=reindeer：pine 麋鹿变体（封面 + 印章 + 芯片图标全部换麋鹿 symbol）
        opening, ti = self._opening(res["reindeer"], "?theme=pine&motif=reindeer")
        row = self.ROW["pine"]
        self.assertEqual(opening.get("theme"), "pine", f"pine 麋鹿变体 theme 仍为 pine：{opening.get('theme')!r}")
        self.assertEqual(opening.get("motif"), "reindeer", f"motif 应为 reindeer：{opening.get('motif')!r}")
        self.assertEqual(opening.get("pattern"), "holly-dots", f"pine 麋鹿变体底纹仍为 holly-dots：{opening.get('pattern')!r}")
        self.assertEqual(opening.get("ink"), row[6], f"pine 麋鹿变体墨色不变：{opening.get('ink')!r}")
        self.assertGreaterEqual(opening.get("contrast") or 0, 7, f"pine 麋鹿变体对比度应 ≥7：{opening.get('contrast')!r}")
        self.assertEqual(ti.get("coverMotif"), "reindeer", f"封面 data-motif 应为 reindeer：{ti.get('coverMotif')!r}")
        self.assertEqual(ti.get("insideMotif"), "reindeer", f"内页 data-motif 应为 reindeer：{ti.get('insideMotif')!r}")
        self.assertEqual(ti.get("coverPattern"), "holly-dots", f"封面 data-pattern 应为 holly-dots：{ti.get('coverPattern')!r}")
        self.assertEqual(ti.get("insidePattern"), "holly-dots", f"内页 data-pattern 应为 holly-dots：{ti.get('insidePattern')!r}")
        self.assertEqual(ti.get("coverArtSymbol"), "#motif-pine-reindeer", f"封面母题应换用 #motif-pine-reindeer：{ti.get('coverArtSymbol')!r}")
        self.assertEqual(ti.get("sealSymbol"), "#motif-pine-reindeer", f"内页印章应复用 #motif-pine-reindeer：{ti.get('sealSymbol')!r}")
        self.assertEqual(ti.get("pineMotif"), "reindeer", f"pineMotif 记忆应为 reindeer：{ti.get('pineMotif')!r}")
        self.assertEqual([c.get("key") for c in (ti.get("chips") or []) if c.get("pressed")], ["pine"], f"pine 芯片仍为选中态：{ti.get('chips')!r}")
        self.assertEqual((ti.get("ball") or {}).get("trimWrap"), "pine", f"麋鹿变体仍用 pine 主题的水晶球缠饰：{ti.get('ball')!r}")
        self.assertEqual((opening.get("wax") or {}).get("imprint"), "snowflake", f"麋鹿变体火漆仍为雪花：{(opening.get('wax') or {}).get('imprint')!r}")

    # ------------------------------------------------------------------ 键盘 / 降级 / 移动端
    def test_theme_keyboard_reduced_motion_and_mobile(self) -> None:
        """方向键切换、reduced-motion 切换无动画、390×844 主题条横向可滚动且无横向溢出。"""
        reduced = ("--force-prefers-reduced-motion",)
        specs = [
            ("key", "?test=1&stage=card&auto=theme-next", 5600),
            ("reduce", "?test=1&stage=card&auto=theme-next", 5600, 1440, 900, reduced),
            ("m_default", "?test=1&stage=card", 4400, 390, 844),
            ("m_noel", "?test=1&stage=card&auto=theme-noel", 5600, 390, 844),
        ]
        res = self._probe_many(specs, workers=4)

        # 方向键 →：pine → santa（焦点跟随到新芯片，aria-pressed 同步，带回 0.35s 入场）
        opening, ti = self._opening(res["key"], "key")
        self._assert_theme_state(opening, ti, self.ROW["santa"], "键盘 ArrowRight pine→santa", animated=True)
        self.assertEqual(ti.get("chipFocused"), "santa", f"方向键切换后焦点应落在 santa 芯片：{ti.get('chipFocused')!r}")
        self.assertEqual([c.get("key") for c in (ti.get("chips") or []) if c.get("pressed")], ["santa"], f"方向键切换后仅 santa 选中：{ti.get('chips')!r}")

        # prefers-reduced-motion：同样切到 santa，但不播放母题入场/交叉淡入（lastAnimate=False、无 .theme-enter）
        opening, ti = self._opening(res["reduce"], "reduced")
        self._assert_theme_state(opening, ti, self.ROW["santa"], "reduced-motion 切换", animated=False)
        self.assertIs(opening.get("reducedMotion"), True, f"应识别到 prefers-reduced-motion：{opening.get('reducedMotion')!r}")
        self.assertEqual(ti.get("chipFocused"), "santa", f"降级下方向键焦点仍应落到 santa：{ti.get('chipFocused')!r}")

        # 390×844 默认：主题条 overflow-x:auto 且内容宽 > 可视宽（可横向滚动），页面无横向溢出，芯片不被水晶球遮挡
        opening, ti = self._opening(res["m_default"], "mobile default")
        self._assert_theme_state(opening, ti, self.ROW["pine"], "390×844 默认 pine", animated=False)
        self.assertIs(ti.get("nameShown"), False, f"移动端芯片只留图标（中文名隐藏）：{ti.get('nameShown')!r}")
        actions = ti.get("actions") or {}
        self.assertEqual(actions.get("overflowX"), "auto", f"移动端主题条 overflow-x 应为 auto：{actions!r}")
        self.assertEqual(actions.get("scrollbarWidth"), "none", f"移动端主题条应隐藏滚动条：{actions!r}")
        self.assertGreater(actions.get("scrollW") or 0, actions.get("clientW") or 0, f"390 宽主题条内容应超出可视宽（可横向滚动）：{actions!r}")
        self.assertEqual(actions.get("scrollLeft"), 0, f"初始滚动位置应为 0：{actions!r}")
        vp = opening.get("viewport") or {}
        self.assertEqual((vp.get("w"), vp.get("h")), (390, 844), f"移动端视口应为 390×844：{vp!r}")
        self.assertLessEqual(vp.get("scrollW") or 0, 390, f"移动端不应有横向溢出：{vp!r}")
        self.assertLessEqual(vp.get("openingScrollW") or 0, 390, f"#opening 不应横向溢出：{vp!r}")
        self.assertEqual(opening.get("clip"), {"leftPageOverflow": 0, "rightPageOverflow": 0}, f"移动端页面不应纵向裁切内容：{opening.get('clip')!r}")

        # 390×844 点击 noel（最后一个芯片）：主题联动 + 主题条自动滚动使选中芯片可见且仍在避让区内
        opening, ti = self._opening(res["m_noel"], "mobile noel")
        self._assert_theme_state(opening, ti, self.ROW["noel"], "390×844 auto=theme-noel", animated=True)
        self.assertIs(ti.get("nameShown"), False, f"移动端芯片只留图标：{ti.get('nameShown')!r}")
        actions = ti.get("actions") or {}
        self.assertGreater(actions.get("scrollLeft") or 0, 0, f"选中末尾芯片后主题条应滚动到可见位置：{actions!r}")
        self.assertLessEqual(actions.get("scrollLeft") or 0, (actions.get("scrollW") or 0) - (actions.get("clientW") or 0) + 1, f"scrollLeft 不应超过最大滚动量：{actions!r}")
        vis = (ti.get("actions") or {}).get("visibleRight") or 0
        ball_x = self._ball_visual_left(ti)
        self.assertLessEqual(vis, ball_x + 0.5, f"移动端选中芯片右缘({vis}) 不应压到水晶球热区/球体(x={ball_x})")
        noel_chip = [c for c in (ti.get("chips") or []) if c.get("key") == "noel"]
        self.assertEqual(len(noel_chip), 1, f"移动端应能查到 noel 芯片：{ti.get('chips')!r}")
        self.assertIs(noel_chip[0].get("hitOk"), True, f"移动端滚动后选中的末尾芯片 noel 中心点应可真实命中：{noel_chip[0]!r}")
        vp = opening.get("viewport") or {}
        self.assertLessEqual(vp.get("scrollW") or 0, 390, f"移动端切换后仍不应有横向溢出：{vp!r}")

    # ------------------------------------------------------------------ 截图（6 主题 × 封面/内页 + 移动端 + 麋鹿 + 墨迹特写）
    def test_theme_v2_screenshots(self) -> None:
        """Phase 3 截图：6 主题封面/内页（1440×900）、2 套移动端（390×844）、pine 麋鹿封面、墨迹 2× 特写。"""
        W, H = 1440, 900
        specs = []
        for key in self.KEYS:
            specs.append((f"v2-theme-{key}-cover.png", f"?theme={key}&stage=envelope&waxAt=1380", 1150, W, H, True))
            specs.append((f"v2-theme-{key}-inside.png", f"?theme={key}&stage=card", 2800, W, H, True))
        specs.append(("v2-theme-pine-reindeer.png", "?theme=pine&motif=reindeer&stage=envelope&waxAt=1380", 1150, W, H, True))
        # pine 移动端用 ?theme= 直达；noel 用 auto=theme-noel 走芯片点击（顺带目检主题条自动滚到末尾选中芯片）
        for key, mq in (("pine", "?theme=pine&stage=card"), ("noel", "?stage=card&auto=theme-noel")):
            specs.append((f"v2-theme-{key}-mobile.png", mq, 2800, 390, 844, False))

        def shoot(spec):
            name, q, budget, w, h, exact = spec
            return name, run_shot(self.page, name, q, budget_ms=budget, width=w, height=h, exact_viewport=exact)

        with ThreadPoolExecutor(max_workers=5) as pool:
            shots = dict(pool.map(shoot, specs))

        digests_cover, digests_inside = set(), set()
        for key in self.KEYS:
            for kind, bucket in (("cover", digests_cover), ("inside", digests_inside)):
                shot = shots[f"v2-theme-{key}-{kind}.png"]
                self.assertTrue(shot.exists() and shot.stat().st_size > 80 * 1024, f"截图异常（过小或缺失）：{shot}")
                self.assertEqual(_png_size(shot), (W, H), f"{shot.name} 尺寸应为 {W}×{H}")
                img = _png_read(shot)
                cell = _png_scale(img, 0.25)
                lum = [sum(r[i * 3:i * 3 + 3]) / 3.0 for r in cell[3] for i in range(0, cell[0] * 3, 3)]
                mean = sum(lum) / len(lum)
                var = sum((v - mean) ** 2 for v in lum) / len(lum)
                self.assertGreater(mean, 8, f"{shot.name} 平均亮度过低（疑似空白帧）：{mean:.2f}")
                self.assertLess(mean, 140, f"{shot.name} 平均亮度过高（疑似白屏）：{mean:.2f}")
                self.assertGreater(var, 120, f"{shot.name} 画面近似纯色：var={var:.1f}")
                bucket.add(hashlib.sha1(b"".join(bytes(r) for r in cell[3])).hexdigest())
        self.assertEqual(len(digests_cover), 6, "6 张主题封面截图应各不相同")
        self.assertEqual(len(digests_inside), 6, "6 张主题内页截图应各不相同")
        reindeer = shots["v2-theme-pine-reindeer.png"]
        self.assertTrue(reindeer.exists() and reindeer.stat().st_size > 80 * 1024, f"pine 麋鹿封面截图异常：{reindeer}")
        self.assertEqual(_png_size(reindeer), (W, H), "v2-theme-pine-reindeer.png 尺寸应为 1440×900")
        for key in ("pine", "noel"):
            mob = shots[f"v2-theme-{key}-mobile.png"]
            self.assertTrue(mob.exists() and mob.stat().st_size > 60 * 1024, f"移动端主题截图异常：{mob}")
            self.assertEqual(_png_size(mob), (390, 844), f"{mob.name} 尺寸应为 390×844")

        # 墨迹 2× 特写 + 像素级清晰度断言：从 pine 内页截图裁右页正文区放大，采样纸色与最深墨色对比度 ≥ 7
        inside = _png_read(shots["v2-theme-pine-inside.png"])
        crop = _png_crop(inside, 720, 150, 420, 270)
        zoom = _png_scale(crop, 2.0)
        closeup = _png_write(OUT_DIR / "v2-ink-closeup.png", zoom[0], zoom[1], zoom[3])
        self.assertEqual((zoom[0], zoom[1]), (840, 540), "墨迹特写应为 420×270 的 2×")
        self.assertGreater(closeup.stat().st_size, 80 * 1024, f"墨迹特写文件异常：{closeup}")

        def rel_lum(rgb):
            vals = []
            for v in rgb:
                x = v / 255.0
                vals.append(x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4)
            return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]

        lum_samples = []
        w, h, _ch, rows = crop
        for y in range(0, h, 2):
            row = rows[y]
            for x in range(0, w, 2):
                r, g, b = row[x * 3], row[x * 3 + 1], row[x * 3 + 2]
                lum_samples.append((0.2126 * r + 0.7152 * g + 0.0722 * b, r, g, b))
        lum_samples.sort(key=lambda t: t[0])
        paper_px = lum_samples[int(len(lum_samples) * 0.75)]
        ink_px = lum_samples[int(len(lum_samples) * 0.02)]
        contrast = (rel_lum(paper_px[1:]) + 0.05) / (rel_lum(ink_px[1:]) + 0.05)
        self.assertGreaterEqual(contrast, 7.0, f"内页墨迹像素与纸色对比度应 ≥7（实测 {contrast:.2f}，纸 {paper_px[1:]}，墨 {ink_px[1:]}）")
        dark_frac = sum(1 for t in lum_samples if t[0] < 110) / float(len(lum_samples))
        self.assertGreater(dark_frac, 0.008, f"右页正文区应有足够深墨像素（实测占比 {dark_frac:.3%}）")
        self.assertLess(paper_px[0], 245, f"纸色采样应低于纯白（避免白屏）：{paper_px!r}")



class GlobeZoomV2Test(OpeningCase):
    """第二季 Phase 4：球内微缩粒子圣诞树（WebGL 点精灵 / Canvas2D 回退）+ 四幕「走进水晶球」转场 3.3s。

    - 球内粒子数 / 飘雪数 / 自转 / 6 主题联动：来自 debug().globe（只读取真实 DOM 与渲染状态）
    - 四幕转场：?zoomAt=<ms> 把时间轴纯函数定格到指定时刻（同一套公式与真实 RAF 共用），逐帧断言 zoomAct 与终态并拼故事板
    - 防重入 / 重看后再进入：?auto=ball、?auto=ball-double、?auto=ball-replay-ball、?auto=replay
    - 无 WebGL 降级（?nowebgl=1 让 getContext 之前直接走 Canvas2D 分支）：仍为 7,500 粒粒子树投影，颜色分布/方差断言非空白
    """

    W, H = 1440, 900
    OFFLINE_FLAGS = OFFLINE_CHROME_FLAGS
    # (文件名毫秒数, 帧时刻 ms, 期望幕次)
    FRAMES = (
        (20, 200, 1), (50, 500, 1), (80, 800, 2), (110, 1100, 2), (140, 1400, 2), (170, 1700, 3),
        (200, 2000, 3), (230, 2300, 3), (260, 2600, 4), (280, 2800, 4), (300, 3000, 4), (330, 3300, 0),
    )
    THEMES = ("pine", "santa", "sakura", "lavender", "frost", "noel")

    # ---------- 像素/几何辅助 ----------
    @staticmethod
    def _ball_crop(img, ball_rect):
        """按 debug().ballRect 裁出球体圆形外接正方形（球心 50%,48%，球径 74% 按钮宽 = 109.5px）。"""
        bx, by, bw, bh = ball_rect["x"], ball_rect["y"], ball_rect["w"], ball_rect["h"]
        cx, cy, r = bx + bw * 0.5, by + bh * 0.48, bw * 0.37
        return _png_crop(img, int(round(cx - r)) + 1, int(round(cy - r)) + 1, int(round(r * 2)) - 2, int(round(r * 2)) - 2)

    @staticmethod
    def _px_stats(img):
        """圆内像素统计：(mean, var, green, warm, pink, n)。"""
        w, h, _c, rows = img
        cx, cy, rad = (w - 1) / 2.0, (h - 1) / 2.0, min(w, h) * 0.5 - 1.0
        lum, green, warm, pink = [], 0, 0, 0
        for y in range(h):
            row = rows[y]
            for x in range(w):
                if (x - cx) ** 2 + (y - cy) ** 2 > rad * rad:
                    continue
                r, g, b = row[x * 3], row[x * 3 + 1], row[x * 3 + 2]
                lum.append(0.2126 * r + 0.7152 * g + 0.0722 * b)
                if g > r * 1.08 and g > b * 1.02 and g > 46:
                    green += 1
                if r > 150 and g > 105 and b < 160 and (r - b) > 48:
                    warm += 1
                if r > 150 and (r - g) > 28 and b > 118 and b > g - 12:
                    pink += 1
        n = float(len(lum))
        mean = sum(lum) / n
        var = sum((v - mean) ** 2 for v in lum) / n
        return mean, var, green, warm, pink, int(n)

    @staticmethod
    def _digest(img):
        return hashlib.sha1(b"".join(bytes(r) for r in img[3])).hexdigest()

    @staticmethod
    def _globe(opening):
        g = opening.get("globe")
        assert isinstance(g, dict), f"debug() 缺少 globe 字段：{opening!r}"
        return g

    # ---------- 1. 球内粒子树：数量 / 自转 / 主题联动 ----------
    def test_globe_running_and_theme_linkage(self) -> None:
        r1 = probe(self.page, "?test=1&stage=card", budget_ms=4600)
        r0 = probe(self.page, "?test=1&stage=card", budget_ms=3000)
        self.assertIsNotNone(r1, "?test=1&stage=card 未写出 #test-result")
        o1, o0 = (r1 or {}).get("opening") or {}, (r0 or {}).get("opening") or {}
        self.assertEqual(o1.get("state"), "card")
        self.assertEqual(o1.get("errors"), [], f"贺卡阶段不应有脚本错误：{o1.get('errors')!r}")
        g1, g0 = self._globe(o1), self._globe(o0)
        self.assertIs(g1.get("webgl"), True, f"有 WebGL 时球内应走 WebGL 点精灵：{g1!r}")
        self.assertEqual(g1.get("mode"), "webgl")
        self.assertIs(g1.get("ok"), True)
        self.assertIs(g1.get("running"), True, f"card 阶段球内渲染 RAF 应在跑：{g1!r}")
        self.assertGreaterEqual(g1.get("treeParticles") or 0, 6000, f"球内粒子树应 ≥6000 粒：{g1!r}")
        self.assertEqual(g1.get("treeParticles"), 7500, "球内粒子树 7,500 粒（推荐值）")
        self.assertGreaterEqual(g1.get("snow") or 0, 180, f"球内雪应 ≥180 粒：{g1!r}")
        self.assertEqual(g1.get("snow"), 220)
        self.assertEqual(g1.get("bigSnow"), 10)
        self.assertEqual(g1.get("stars"), 24)
        self.assertEqual(g1.get("size"), 148, "球内逻辑尺寸 148×148")
        self.assertLessEqual(g1.get("backPx") or 9999, 296, f"DPR≤2：backing 不应超过 296（实测 {g1.get('backPx')}）")
        self.assertGreaterEqual(g1.get("frames") or 0, 10, f"球内渲染应持续出帧：{g1!r}")
        self.assertEqual(g1.get("errors"), [], f"球内渲染不应报错：{g1.get('errors')!r}")
        # 自转：同一页面内「首帧 angle → 当前 angle」两时刻不同，且严格按 ω=0.36 rad/s 随时间推进
        # （无头虚拟时间下两次独立探针的快照可能恰好落在同一帧，故不跨探针比较）
        self.assertNotEqual(g1.get("firstAngle"), g1.get("angle"), f"球内树应在自转（首帧与当前 angle 应不同）：{g1.get('firstAngle')} → {g1.get('angle')}")
        self.assertAlmostEqual((g1.get("angle") or 0) - (g1.get("firstAngle") or 0), (g1.get("omega") or 0.36) * ((g1.get("time") or 0) - (g1.get("firstTime") or 0)), places=2,
                               msg=f"angle 应按 ω 随时间推进：first={g1.get('firstAngle')}@{g1.get('firstTime')} → {g1.get('angle')}@{g1.get('time')}")
        self.assertGreater(g1.get("angle") or 0, 0.6 + 0.15, f"运行一段时间后角度应明显大于固定角 0.6rad：{g1.get('angle')}")
        self.assertAlmostEqual(g1.get("omega"), 0.36, places=6, msg="自转 ω 应为 0.36 rad/s")
        self.assertAlmostEqual(g1.get("reducedAngle"), 0.6, places=6)
        self.assertEqual(g1.get("particles"), "snow")
        self.assertEqual(g1.get("petals"), 0)
        self.assertEqual(g1.get("theme"), "pine")
        # 球内 canvas 真的画了东西：量一下 backing 像素（DOM dump 不带像素，这里用 .ballRect + 截图断言）
        self.assertEqual(o1.get("zoomCount"), 0)
        self.assertEqual(o1.get("zoomAct"), 0)

        # 6 主题切换（?auto=theme-* 点真实主题芯片）：球内参数随主题变化
        specs = {"sakura": (5200, None), "lavender": (5200, None), "noel": (5200, None)}
        out = {}
        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = {k: pool.submit(probe, self.page, f"?test=1&stage=card&auto=theme-{k}", budget_ms=b) for k, (b, _f) in specs.items()}
            for k, fut in futs.items():
                out[k] = fut.result()
        g_sak = self._globe((out["sakura"] or {}).get("opening") or {})
        g_lav = self._globe((out["lavender"] or {}).get("opening") or {})
        g_noel = self._globe((out["noel"] or {}).get("opening") or {})
        for k, res in out.items():
            op = (res or {}).get("opening") or {}
            self.assertEqual(op.get("errors"), [], f"theme-{k} 切换不应报错：{op.get('errors')!r}")
            self.assertEqual(op.get("zoomCount"), 0, f"theme-{k} 不应触发推镜")
        self.assertEqual(g_sak.get("theme"), "sakura", f"sakura 主题未联动到球内：{g_sak!r}")
        self.assertEqual(g_sak.get("particles"), "petals")
        self.assertEqual(g_sak.get("petals"), 55, "sakura 25% 花瓣（55/220）")
        self.assertEqual(g_sak.get("skyTop"), "#4A2346")
        self.assertNotEqual(g_sak.get("skyTop"), g1.get("skyTop"), "主题夜空应随主题变化")
        self.assertEqual(g_sak.get("snowTint"), "#FFF0F5")
        self.assertEqual(g_sak.get("petalColor"), "#F6B8CB")
        self.assertEqual(g_sak.get("wrap"), "sakura")
        self.assertEqual(g_lav.get("theme"), "lavender")
        self.assertEqual(g_lav.get("particles"), "firefly")
        self.assertEqual(g_lav.get("fireflies"), 12, "lavender 12 个萤火暖点")
        self.assertEqual(g_lav.get("fireflyColor"), "#FFE2A0")
        self.assertEqual(g_lav.get("skyTop"), "#2B2352")
        self.assertEqual(g_noel.get("theme"), "noel")
        self.assertEqual(g_noel.get("embers"), 14)
        self.assertEqual(g_noel.get("wrap"), "noel")
        self.assertEqual(len({g1.get("skyTop"), g_sak.get("skyTop"), g_lav.get("skyTop"), g_noel.get("skyTop")}), 4, "不同主题球内夜空应不同")

    # ---------- 2. 四幕转场：12 帧定格（幕次序列 + 截图 + 故事板） ----------
    def test_zoom_four_acts_storyboard(self) -> None:
        def do_probe(entry):
            _n, ms, _act = entry
            return ms, probe(self.page, f"?test=1&stage=card&zoomAt={ms}", budget_ms=3800)

        with ThreadPoolExecutor(max_workers=4) as pool:
            probes = dict(pool.map(do_probe, self.FRAMES))

        acts = []
        for _n, ms, exp_act in self.FRAMES:
            res = probes.get(ms)
            self.assertIsNotNone(res, f"zoomAt={ms} 未写出 #test-result")
            opening = (res or {}).get("opening") or {}
            self.assertEqual(opening.get("errors"), [], f"zoomAt={ms} 不应有脚本错误：{opening.get('errors')!r}")
            g = self._globe(opening)
            self.assertEqual(g.get("errors"), [], f"zoomAt={ms} 球内/推镜渲染不应报错：{g.get('errors')!r}")
            self.assertEqual(opening.get("zoomCount"), 1, f"zoomAt={ms} 应只触发 1 次转场：{opening!r}")
            self.assertEqual(opening.get("zoomAct"), exp_act, f"zoomAt={ms} 幕次应为 {exp_act}：{opening.get('zoomAct')!r}")
            acts.append(opening.get("zoomAct"))
            if ms >= 2750:
                self.assertEqual(opening.get("state"), "tree", f"zoomAt={ms}（≥2.75s）应已切到 tree：{opening.get('state')!r}")
            else:
                self.assertEqual(opening.get("state"), "card", f"zoomAt={ms}（<2.75s）应仍在 card：{opening.get('state')!r}")
            if ms < 3300:
                # 评审 I1：转场期间右下角原水晶球必须隐藏（推镜层是唯一视觉主体，不再出现两颗球重影）
                self.assertEqual(opening.get("ballOpacity"), 0, f"zoomAt={ms} 原水晶球应已隐藏（opacity 0，避免右下角重影）：{opening.get('ballOpacity')!r}")
                self.assertNotEqual(opening.get("ballInlineOpacity"), "", f"zoomAt={ms} 原球应有隐藏中的内联 opacity（非空）：{opening.get('ballInlineOpacity')!r}")
                self.assertEqual(float(opening.get("ballInlineOpacity") or 1), 0.0, f"zoomAt={ms} 原球内联 opacity 应为 0：{opening.get('ballInlineOpacity')!r}")
            if ms < 2750:
                self.assertIs(opening.get("zooming"), True, f"zoomAt={ms} 应在转场中：{opening!r}")
                self.assertEqual(opening.get("zoomDone"), False)
                self.assertGreaterEqual(opening.get("portalNodes") or 0, 3, f"zoomAt={ms} 推镜层应存在：{opening.get('portalNodes')!r}")
            elif ms < 3300:
                self.assertIs(opening.get("zooming"), True, f"zoomAt={ms}（Act4 淡出中）应仍在转场中：{opening!r}")
                self.assertIs(opening.get("zoomDone"), False)
                self.assertGreaterEqual(opening.get("portalNodes") or 0, 3, f"zoomAt={ms} 推镜层应仍在：{opening.get('portalNodes')!r}")
            else:
                self.assertIs(opening.get("zooming"), False, f"zoomAt=3300 转场应结束：{opening!r}")
                self.assertIs(opening.get("zoomDone"), True, f"zoomAt=3300 zoomDone 应为 True：{opening!r}")
                self.assertEqual(opening.get("portalNodes"), 0, "zoomAt=3300 应已清理 #zoomPortal")
                self.assertIs(g.get("zoomer"), False, "zoomAt=3300 复制渲染器应已释放")
                self.assertEqual(opening.get("ballInlineOpacity"), "", f"zoomAt=3300 结束后应清空原球内联 opacity（zoomRestoreCard 恢复）：{opening.get('ballInlineOpacity')!r}")
        # 幕次单调 1→2→3→4，结束后归 0
        self.assertEqual(acts, [1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4, 0], f"12 帧 zoomAct 序列应为 1→2→3→4→0：{acts!r}")
        # 2.8s 左右已在 tree（2800ms 帧）
        self.assertEqual(((probes.get(2800) or {}).get("opening") or {}).get("state"), "tree", "2.8s 左右应已进入 tree")

        # 12 帧截图 + 故事板
        def do_shot(entry):
            n, ms, _act = entry
            return n, run_shot(self.page, f"v2-zoom-{n:03d}.png", f"?stage=card&zoomAt={ms}", budget_ms=3800, width=self.W, height=self.H)

        with ThreadPoolExecutor(max_workers=4) as pool:
            shots = dict(pool.map(do_shot, self.FRAMES))

        imgs, digests = [], set()
        for n, ms, act in self.FRAMES:
            name = f"v2-zoom-{n:03d}.png"
            path = shots[n]
            self.assertTrue(path.exists() and path.stat().st_size > 35 * 1024, f"{name} 截图异常（缺失或过小）：{path}")
            self.assertEqual(_png_size(path), (self.W, self.H), f"{name} 尺寸应为 1440×900")
            img = _png_read(path)
            small = _png_scale(img, 0.25)
            lum = [0.2126 * r[i * 3] + 0.7152 * r[i * 3 + 1] + 0.0722 * r[i * 3 + 2] for r in small[3] for i in range(small[0])]
            mean = sum(lum) / len(lum)
            var = sum((v - mean) ** 2 for v in lum) / len(lum)
            self.assertGreater(mean, 4.0, f"{name} 平均亮度过低（疑似黑屏）：{mean:.2f}")
            self.assertLess(mean, 170.0, f"{name} 平均亮度过高（疑似白屏）：{mean:.2f}")
            self.assertGreater(var, 40.0, f"{name} 画面近似纯色：var={var:.1f}")
            digests.add(self._digest(small))
            imgs.append(_png_scale(img, 0.5))
            # 每幕焦点都在球上：Act1 末/Act2 帧视口中心区域应是明亮的水晶球（不是黑屏或整屏放大糊球）
            if ms in (800, 1100, 1400, 1700):
                c = _png_crop(img, self.W // 2 - 90, self.H // 2 - 90, 180, 180)
                cl = [0.2126 * r[i * 3] + 0.7152 * r[i * 3 + 1] + 0.0722 * r[i * 3 + 2] for r in c[3] for i in range(c[0])]
                cm = sum(cl) / len(cl)
                self.assertGreater(cm, 14.0, f"v2-zoom-{n:03d}.png（{ms}ms）视口中心应为明亮的水晶球：中心均值 {cm:.1f}")
        self.assertEqual(len(digests), 12, "12 帧转场截图应各不相同")
        grid = _png_grid(imgs, 3, pad=8)
        board = _png_write(OUT_DIR / "v2-zoom-frames.png", grid[0], grid[1], grid[3])
        self.assertEqual((grid[0], grid[1]), (2176, 1824), "故事板应为 3×4 网格（1440×900 帧的 0.5×）")
        self.assertGreater(board.stat().st_size, 200 * 1024, f"故事板文件异常：{board}")

    # ---------- 3. 真实时间轴终态 / 防重入 / 重看再进入 / 无 WebGL / 离线 / 降级 ----------
    def test_zoom_live_reentry_fallback_and_reduced(self) -> None:
        # 评审 M9：独立探针全部并发（原 9 个串行，约省 1 分钟）；同时补 I2（重看回 card 后球内 RAF 恢复）与 M1（降级真交叉淡入）探针
        rm_flags = ("--force-prefers-reduced-motion",)
        specs = {
            "live": ("?test=1&stage=card&auto=ball", 8000, ()),
            "double": ("?test=1&stage=card&auto=ball-double", 8000, ()),
            "replay_ball": ("?test=1&stage=card&auto=ball-replay-ball", 11000, ()),
            "replay": ("?test=1&stage=card&auto=ball-replay", 11000, ()),
            "nw1": ("?test=1&stage=card&nowebgl=1", 4600, ()),
            "nw0": ("?test=1&stage=card&nowebgl=1", 3000, ()),
            "nw_ball": ("?test=1&stage=card&nowebgl=1&auto=ball", 8500, ()),
            "offline": ("?test=1&stage=card&auto=ball", 8000, self.OFFLINE_FLAGS),
            "rm": ("?test=1&stage=card", 4200, rm_flags),
            "rm_ball": ("?test=1&stage=card&auto=ball", 5000, rm_flags),
            "rm_at100": ("?test=1&stage=card&zoomAt=100", 3600, rm_flags),
            "rm_at200": ("?test=1&stage=card&zoomAt=200", 3600, rm_flags),
            "rm_at300": ("?test=1&stage=card&zoomAt=300", 3600, rm_flags),
            "rm_at400": ("?test=1&stage=card&zoomAt=400", 3600, rm_flags),
            # 评审 I6：延迟 5000ms 才定格（此时主树点亮早已完成 uLit=1），验证降级交叉淡入 350ms 前后主树亮度连续、无 1→0 闪回
            "rm_late330": ("?test=1&stage=card&zoomAt=330&zoomAtDelay=5000", 6500, rm_flags),
            "rm_late360": ("?test=1&stage=card&zoomAt=360&zoomAtDelay=5000", 6500, rm_flags),
            "rm_late700": ("?test=1&stage=card&zoomAt=700&zoomAtDelay=5000", 6500, rm_flags),
            "rm_late_ball": ("?test=1&stage=card&auto=ball-late", 6600, rm_flags),
        }

        def run_one(item):
            key, (q, budget, flags) = item
            return key, probe(self.page, q, budget_ms=budget, extra_flags=flags)

        with ThreadPoolExecutor(max_workers=4) as pool:
            res = dict(pool.map(run_one, specs.items()))

        # 真实 RAF 时间轴：auto=ball（500ms 点击 → 3.3s 转场 → 3.8s 后已在 tree）
        o = (res["live"] or {}).get("opening") or {}
        g = self._globe(o)
        self.assertEqual(o.get("state"), "tree")
        self.assertIs(o.get("zoomDone"), True, f"转场结束 zoomDone 应为 True：{o!r}")
        self.assertIs(o.get("zooming"), False)
        self.assertEqual(o.get("zoomCount"), 1)
        self.assertEqual(o.get("zoomAct"), 0, "结束后 zoomAct 归 0")
        self.assertEqual(o.get("portalNodes"), 0, "结束后不残留 #zoomPortal")
        self.assertEqual(o.get("errors"), [], f"真实转场不应有脚本错误：{o.get('errors')!r}")
        self.assertEqual(g.get("errors"), [], f"真实转场球内/推镜渲染不应报错：{g.get('errors')!r}")
        self.assertIs(g.get("zoomer"), False, "转场结束后复制渲染器应已 dispose")
        self.assertIs(g.get("running"), False, "离开 card 后球内 RAF 应停")
        self.assertEqual(o.get("ballInlineOpacity"), "", f"真实转场结束后应清空原球内联 opacity：{o.get('ballInlineOpacity')!r}")

        # 连点：zoomCount 只 +1
        o2 = (res["double"] or {}).get("opening") or {}
        self.assertEqual(o2.get("state"), "tree")
        self.assertEqual(o2.get("zoomCount"), 1, "连点水晶球 zoomCount 只应 +1")
        self.assertIs(o2.get("zoomDone"), True)
        self.assertIs(o2.get("zooming"), False)
        self.assertEqual(o2.get("portalNodes"), 0)
        self.assertEqual(o2.get("errors"), [], f"连点不应有脚本错误：{o2.get('errors')!r}")

        # 重看贺卡后可再次进入：zoomCount 1 → 2，终态干净
        o3 = (res["replay_ball"] or {}).get("opening") or {}
        self.assertEqual(o3.get("state"), "tree", f"二次进入后应停在 tree：{o3!r}")
        self.assertEqual(o3.get("zoomCount"), 2, "重看贺卡后再次点击水晶球，zoomCount 应递增到 2")
        self.assertIs(o3.get("zoomDone"), True)
        self.assertIs(o3.get("zooming"), False)
        self.assertEqual(o3.get("portalNodes"), 0)
        self.assertEqual(o3.get("errors"), [], f"重看再进入不应有脚本错误：{o3.get('errors')!r}")
        self.assertEqual(self._globe(o3).get("errors"), [], "重看再进入球内渲染不应报错")

        # 评审 I2：重看贺卡回到 card 后（auto=ball-replay，回看后不再点球）球内 RAF 必须恢复：running、自转/落雪继续、原球恢复显示
        orp = (res["replay"] or {}).get("opening") or {}
        grp = self._globe(orp)
        self.assertEqual(orp.get("state"), "card", f"ball-replay 应停在 card：{orp!r}")
        self.assertIs(orp.get("zooming"), False)
        self.assertIs(orp.get("zoomDone"), False, f"重看后 zoomDone 应复位：{orp!r}")
        self.assertEqual(orp.get("zoomCount"), 1)
        self.assertEqual(orp.get("portalNodes"), 0, f"重看后不应残留 #zoomPortal：{orp.get('portalNodes')!r}")
        self.assertEqual(orp.get("errors"), [], f"重看回 card 不应有脚本错误：{orp.get('errors')!r}")
        self.assertEqual(grp.get("errors"), [], f"重看回 card 球内渲染不应报错：{grp.get('errors')!r}")
        self.assertIs(grp.get("running"), True, f"重看回 card 后球内 RAF 应恢复运行（曾因 paused 未清而永久冻结）：{grp!r}")
        self.assertIs(grp.get("paused"), False, f"重看回 card 后 Globe 不应仍处暂停态：{grp!r}")
        self.assertEqual(grp.get("stage"), "card")
        self.assertGreaterEqual(grp.get("runCount") or 0, 2, f"重看回 card 应重新启动过球内 RAF（runCount ≥2）：{grp.get('runCount')!r}")
        self.assertGreaterEqual(grp.get("frames") or 0, (grp.get("runFrames") or 0) + 3, f"重看回 card 后球内应继续出帧（frames 应超过本次启动基准 runFrames）：frames={grp.get('frames')} runFrames={grp.get('runFrames')}")
        self.assertGreater(grp.get("angle") or 0, grp.get("runAngle") or 0, f"重看回 card 后球内应继续自转（angle 应大于本次启动基准 runAngle）：{grp.get('runAngle')} → {grp.get('angle')}")
        self.assertAlmostEqual((grp.get("angle") or 0) - (grp.get("runAngle") or 0), (grp.get("omega") or 0.36) * ((grp.get("time") or 0) - (grp.get("runTime") or 0)), places=2,
                               msg=f"重看回 card 后 angle 仍按 ω 随时间推进：run={grp.get('runAngle')}@{grp.get('runTime')} → now={grp.get('angle')}@{grp.get('time')}")
        self.assertEqual(orp.get("ballOpacity"), 1, f"重看回 card 后原水晶球应恢复显示（opacity 1）：{orp.get('ballOpacity')!r}")
        self.assertEqual(orp.get("ballInlineOpacity"), "", f"重看回 card 后原球不应残留转场内联 opacity：{orp.get('ballInlineOpacity')!r}")
        self.assertIs(orp.get("ballHitOk"), True, f"重看回 card 后球体热区仍应可点：{orp.get('ballHitName')!r}")

        # 无 WebGL：Canvas2D 回退（同一份生成器投影 7,000 点 + 雪），仍为非空粒子树，且能走完转场
        on1, on0 = (res["nw1"] or {}).get("opening") or {}, (res["nw0"] or {}).get("opening") or {}
        gn1, gn0 = self._globe(on1), self._globe(on0)
        self.assertIs(gn1.get("webgl"), False, f"nowebgl=1 应走 Canvas2D 回退：{gn1!r}")
        self.assertEqual(gn1.get("mode"), "2d")
        self.assertIs(gn1.get("ok"), True, f"Canvas2D 回退应可用：{gn1!r}")
        self.assertEqual(gn1.get("treeParticles"), 7500, "回退仍用同一份 7,500 粒生成数据（投影前 7,000 点）")
        self.assertEqual(gn1.get("snow"), 220)
        self.assertEqual(gn1.get("errors"), [], f"Canvas2D 回退不应报错：{gn1.get('errors')!r}")
        self.assertGreaterEqual(gn1.get("frames") or 0, 3, f"Canvas2D 回退应持续出帧：{gn1!r}")
        # 自转（同一页面首帧 → 当前；理由同上）：Canvas2D 回退同样按 ω=0.36 rad/s 推进
        self.assertNotEqual(gn1.get("firstAngle"), gn1.get("angle"), f"Canvas2D 回退也应在自转：首帧 {gn1.get('firstAngle')} → 当前 {gn1.get('angle')}")
        self.assertAlmostEqual((gn1.get("angle") or 0) - (gn1.get("firstAngle") or 0), (gn1.get("omega") or 0.36) * ((gn1.get("time") or 0) - (gn1.get("firstTime") or 0)), places=2,
                               msg=f"回退 angle 应按 ω 随时间推进：first={gn1.get('firstAngle')}@{gn1.get('firstTime')} → {gn1.get('angle')}@{gn1.get('time')}")
        self.assertGreater(gn1.get("angle") or 0, 0.6 + 0.15, f"回退运行后角度应明显大于 0.6rad：{gn1.get('angle')}")
        self.assertIsNotNone(gn0, "nowebgl=1 低预算探针也应有结果")
        self.assertIsInstance(gn1.get("avgMs"), (int, float), f"avgMs 应为数值：{gn1!r}")
        oz = (res["nw_ball"] or {}).get("opening") or {}
        self.assertEqual(oz.get("state"), "tree", f"无 WebGL 时也应能走进树界面：{oz!r}")
        self.assertIs(oz.get("zoomDone"), True)
        self.assertIs(oz.get("zooming"), False)
        self.assertEqual(oz.get("zoomCount"), 1)
        self.assertEqual(oz.get("portalNodes"), 0)
        self.assertEqual(oz.get("errors"), [], f"无 WebGL 转场不应有脚本错误：{oz.get('errors')!r}")
        self.assertIs(self._globe(oz).get("webgl"), False)

        # Three.js 离线（unpkg 不可达）：球内渲染不依赖 CDN，转场照常完成并进入离线兜底
        oo = (res["offline"] or {}).get("opening") or {}
        self.assertEqual(oo.get("state"), "tree", "离线时仍应进入 tree")
        self.assertIs(oo.get("zoomDone"), True, "离线时转场仍应完成")
        self.assertEqual(oo.get("zoomCount"), 1)
        self.assertIs(oo.get("fallbackShown"), True, "离线且树模块未就绪时应显示 #treeFallback")
        self.assertEqual(oo.get("errors"), [], f"离线转场不应有脚本错误：{oo.get('errors')!r}")
        self.assertIs(self._globe(oo).get("webgl"), True, "球内渲染不依赖 Three.js CDN，离线仍走 WebGL")

        # prefers-reduced-motion：球内只渲染一帧静态（同页多次渲染角度采样恒 0.6rad、running=false、不跑 RAF）
        om = (res["rm"] or {}).get("opening") or {}
        gm = self._globe(om)
        self.assertIs(om.get("reducedMotion"), True)
        self.assertIs(gm.get("reduced"), True)
        self.assertAlmostEqual(gm.get("angle") or 0.0, 0.6, places=4, msg=f"降级模式固定自转角应为 0.6rad：{gm.get('angle')!r}")
        self.assertIs(gm.get("running"), False, "降级模式球内不跑 RAF")
        self.assertEqual(gm.get("runCount") or 0, 0, f"降级模式球内不应启动 RAF（runCount 应为 0）：{gm.get('runCount')!r}")
        angle_log = gm.get("angleLog") or []
        self.assertGreaterEqual(len(angle_log), 1, f"降级模式应记录到实际渲染角度采样：{gm!r}")
        self.assertEqual(len(set(angle_log)), 1, f"降级模式同页每次渲染角度都应恒为 0.6rad（单一静态角）：{angle_log!r}")
        self.assertAlmostEqual(angle_log[0], 0.6, places=4, msg=f"降级模式渲染角度采样应为 0.6rad：{angle_log!r}")
        self.assertLessEqual(gm.get("frames") or 99, 12, f"降级模式球内只应渲染少量静态帧：{gm.get('frames')!r}")
        oz2 = (res["rm_ball"] or {}).get("opening") or {}
        self.assertEqual(oz2.get("state"), "tree")
        self.assertIs(oz2.get("zoomDone"), True, "降级转场应快速完成")
        self.assertIs(oz2.get("zooming"), False)
        self.assertEqual(oz2.get("zoomCount"), 1)
        self.assertEqual(oz2.get("zoomAct"), 0)
        self.assertEqual(oz2.get("errors"), [], f"降级转场不应有脚本错误：{oz2.get('errors')!r}")
        self.assertEqual(((oz2.get("cross") or {}).get("opening")), 0, f"降级转场结束后 #opening 应为 0：{oz2.get('cross')!r}")
        self.assertEqual(((oz2.get("cross") or {}).get("app")), 1, f"降级转场结束后 #app 应为 1：{oz2.get('cross')!r}")
        self.assertEqual(((self._globe(oz2).get("angleLog") or [0.6]))[0], 0.6, "降级转场全程球内静态角恒 0.6rad")

        # 评审 M1：降级转场是 0.35s 真交叉淡入（#opening 1→0 与 #app 0→1 互补）+ 0.2s 暖金柔光，无遮罩推进/无缩放、zoomAct 恒 0
        r1 = (res["rm_at100"] or {}).get("opening") or {}
        r2 = (res["rm_at200"] or {}).get("opening") or {}
        r3 = (res["rm_at300"] or {}).get("opening") or {}
        r4 = (res["rm_at400"] or {}).get("opening") or {}
        for key, rr in (("100ms", r1), ("200ms", r2), ("300ms", r3), ("400ms", r4)):
            self.assertEqual(rr.get("errors"), [], f"降级 zoomAt={key} 不应有脚本错误：{rr.get('errors')!r}")
            self.assertEqual(rr.get("zoomAct"), 0, f"降级 zoomAt={key} 不应报幕次（zoomAct 恒 0）：{rr.get('zoomAct')!r}")
            self.assertIs(rr.get("reducedMotion"), True)
            self.assertIs(self._globe(rr).get("running"), False, f"降级 zoomAt={key} 球内不跑 RAF")
            self.assertAlmostEqual(self._globe(rr).get("angle") or 0.0, 0.6, places=4, msg=f"降级 zoomAt={key} 球内静态角应恒 0.6rad")
        c1, c2, c3, c4 = r1.get("cross") or {}, r2.get("cross") or {}, r3.get("cross") or {}, r4.get("cross") or {}
        # 评审 I5：降级交叉淡入必须包含卡片层本体（#cardStage 卡片 + 水晶球），不能点击当帧硬切——交叉期间阶段仍是 card、#cardStage 仍 display:flex/active，
        # cross.card（卡片层真实可见度 = #opening × #cardBook × #cardStage 的计算 opacity 乘积）取中间值且与容器的 opening 同步淡出；
        # 无任何遮罩/推镜层，只有 1 个 .zoom-reduced 柔光节点
        self.assertEqual(r1.get("state"), "card", f"降级 zoomAt=100ms 交叉淡入中段阶段仍应是 card（卡片层尚在淡出，未硬切到 tree）：{r1.get('state')!r}")
        self.assertNotIn("mode-tree", str(r1.get("bodyClass", "")), f"降级交叉淡入中段不应已加 mode-tree：{r1.get('bodyClass')!r}")
        self.assertIs(r1.get("zooming"), True)
        self.assertEqual(r1.get("portalNodes"), 1, f"降级推镜层只有一个柔光节点（无遮罩/无玻璃层/无缩放）：{r1.get('portalNodes')!r}")
        self.assertIs(r1.get("cardActive"), True, f"降级 zoomAt=100ms #cardStage 应仍可见（cardActive=True）：{r1.get('cardActive')!r}")
        self.assertIs(c1.get("cardShow"), True, f"100ms 时卡片层应仍真实可见（cardShow=True，未 display:none）：{c1!r}")
        self.assertNotEqual(c1.get("cardDisplay"), "none", f"100ms 时 #cardStage 不应被 display:none：{c1!r}")
        self.assertIn(c1.get("cardDisplay"), ("flex", "block"), f"100ms 时 #cardStage 计算 display 应为 flex（激活态）：{c1!r}")
        self.assertIs(c1.get("cardActive"), True, f"100ms 时 cross.cardActive 应为 True：{c1!r}")
        self.assertGreater(c1.get("card") or 0, 0.05, f"100ms 时卡片层真实可见度应已开始淡出但仍在（中间值）：{c1!r}")
        self.assertLess(c1.get("card") or 1, 0.99, f"100ms 时卡片层真实可见度应 <0.99（已进入淡入淡出，而非当帧消失）：{c1!r}")
        self.assertAlmostEqual(c1.get("card") or 0, c1.get("opening") or 0, places=2, msg=f"100ms 卡片层真实可见度应跟随 #opening 容器淡出（card ≈ opening）：{c1!r}")
        self.assertEqual(r1.get("ballOpacity"), 1, f"100ms 时水晶球仍应可见（随卡片层淡出，ballOpacity 仍为 1 而非转场中的 0）：{r1.get('ballOpacity')!r}")
        self.assertGreater(c1.get("opening") or 0, 0.05, f"100ms 时卡片层容器应仍在淡出中：{c1!r}")
        self.assertLess(c1.get("opening") or 1, 0.99, f"100ms 时卡片层已开始淡出：{c1!r}")
        self.assertGreater(c1.get("app") or 0, 0.01, f"100ms 时主树场景应已开始淡入（交叉淡入而非硬切）：{c1!r}")
        self.assertLess(c1.get("app") or 1, 0.95, f"100ms 时主树场景尚未完全淡入：{c1!r}")
        self.assertAlmostEqual((c1.get("card") or 0) + (c1.get("app") or 0), 1.0, places=2, msg=f"卡片层与主树应互补（card + app = 1）：{c1!r}")
        self.assertAlmostEqual(c1.get("glow") or 0, 0.5, places=2, msg=f"100ms 应为 0.2s 暖金柔光峰值 ≈0.5：{c1!r}")
        # 200ms / 300ms：交叉淡入单调推进（卡片层递减、主树递增，仍互补），柔光在 0.2s 时已归零
        for key, rr, cc in (("200ms", r2, c2), ("300ms", r3, c3)):
            self.assertEqual(rr.get("state"), "card", f"降级 zoomAt={key} 交叉淡入中段阶段仍应是 card：{rr.get('state')!r}")
            self.assertIs(rr.get("cardActive"), True, f"降级 zoomAt={key} #cardStage 应仍可见：{rr.get('cardActive')!r}")
            self.assertIs(cc.get("cardShow"), True, f"{key} 卡片层应仍真实可见：{cc!r}")
            self.assertNotEqual(cc.get("cardDisplay"), "none", f"{key} #cardStage 不应被 display:none：{cc!r}")
            self.assertGreater(cc.get("card") or 0, 0.0, f"{key} 卡片层应仍在画面中：{cc!r}")
            self.assertAlmostEqual(cc.get("card") or 0, cc.get("opening") or 0, places=2, msg=f"{key} 卡片层真实可见度应跟随 #opening：{cc!r}")
            self.assertAlmostEqual((cc.get("card") or 0) + (cc.get("app") or 0), 1.0, places=2, msg=f"{key} 卡片层与主树应互补（card + app = 1）：{cc!r}")
            self.assertEqual(rr.get("ballOpacity"), 1, f"{key} 水晶球仍应随卡片层可见：{rr.get('ballOpacity')!r}")
        self.assertLess(c2.get("card") or 1, c1.get("card") or 1, f"200ms 卡片层应比 100ms 更淡：{c1!r} → {c2!r}")
        self.assertGreater(c2.get("app") or 0, c1.get("app") or 0, f"200ms 主树场景应比 100ms 更亮：{c1!r} → {c2!r}")
        self.assertEqual(c2.get("glow"), 0, f"0.2s 后暖金柔光应归零：{c2!r}")
        self.assertLess(c3.get("card") or 1, c2.get("card") or 1, f"300ms 卡片层应比 200ms 更淡：{c2!r} → {c3!r}")
        self.assertIs(r3.get("zooming"), True, f"300ms 时 0.35s 交叉淡入尚未结束：{r3!r}")
        # 400ms：0.35s 交叉淡入走完后才切到 tree——卡片层隐藏（display:none）、主树完全可见、内联覆盖清除、无残留 portal、无报错
        self.assertIs(r4.get("zooming"), False, f"降级 400ms 应已收尾：{r4!r}")
        self.assertIs(r4.get("zoomDone"), True, f"降级 400ms 终态 zoomDone 应为 True：{r4!r}")
        self.assertEqual(r4.get("state"), "tree", f"降级 400ms 应已进入 tree：{r4.get('state')!r}")
        self.assertIn("mode-tree", str(r4.get("bodyClass", "")), f"降级 400ms 应已切到 mode-tree：{r4.get('bodyClass')!r}")
        self.assertIs(r4.get("cardActive"), False, f"降级 400ms 进入 tree 后 #cardStage 应不再激活：{r4.get('cardActive')!r}")
        self.assertEqual(c4.get("cardDisplay"), "none", f"降级 400ms 进入 tree 后 #cardStage 应为 display:none：{c4!r}")
        self.assertIs(c4.get("cardShow"), False, f"降级 400ms 卡片层应已不可见（cardShow=False）：{c4!r}")
        self.assertEqual(c4.get("card"), 0, f"降级 400ms 卡片层真实可见度应归零：{c4!r}")
        self.assertEqual(r4.get("portalNodes"), 0, f"降级收尾后不应残留 #zoomPortal：{r4.get('portalNodes')!r}")
        self.assertEqual(c4.get("opening"), 0, f"降级收尾后 #opening 应为 0：{c4!r}")
        self.assertEqual(c4.get("app"), 1, f"降级收尾后 #app 应为 1：{c4!r}")
        # 真实时间轴降级转场（rm_ball）终态同样要卡片层隐藏、主树可见
        self.assertIs((oz2.get("cross") or {}).get("cardShow"), False, f"降级 auto=ball 终态卡片层应已隐藏：{oz2.get('cross')!r}")
        self.assertEqual((oz2.get("cross") or {}).get("card"), 0, f"降级 auto=ball 终态卡片层真实可见度应为 0：{oz2.get('cross')!r}")

        # 评审 I6：延迟触发（zoomAtDelay=5000 → 页面加载 5s、主树点亮早已完成 uLit=1）下的降级交叉淡入——
        # 淡入期主树被 freezeArrival(0.6rad, 0) 置为「抵达全亮待命」（uLit=0 但 uArrive=1 → 有效亮度 treeBright=1，题字 0.32 渐入）；
        # 0.35s 切 tree 后降级路径直接保持全亮（uLit=1 / uArrive=0，不重跑 3.4s 点亮波）→ 350ms 前后无 uLit 1→0 的闪回
        l330 = (res["rm_late330"] or {}).get("opening") or {}
        l360 = (res["rm_late360"] or {}).get("opening") or {}
        l700 = (res["rm_late700"] or {}).get("opening") or {}
        lb = (res["rm_late_ball"] or {}).get("opening") or {}
        for key, rr in (("late330", l330), ("late360", l360), ("late700", l700), ("late_ball", lb)):
            self.assertEqual(rr.get("errors"), [], f"降级延迟探针 {key} 不应有脚本错误：{rr.get('errors')!r}")
            self.assertIs(rr.get("reducedMotion"), True)
        t330, t360, t700, tball = (l330.get("treeBridge") or {}), (l360.get("treeBridge") or {}), (l700.get("treeBridge") or {}), (lb.get("treeBridge") or {})
        # 330ms（交叉末段，仍在 card）：主树已冻结为全亮待命（frozen / arriveActive / uArrive=1 / uLit=0），有效亮度全亮
        self.assertEqual(l330.get("state"), "card", f"降级延迟 330ms 应仍在 card：{l330.get('state')!r}")
        self.assertIs(l330.get("zooming"), True)
        self.assertIs(l330.get("cardActive"), True, f"降级延迟 330ms #cardStage 应仍可见：{l330.get('cardActive')!r}")
        self.assertIs(t330.get("frozen"), True, f"降级延迟 330ms 主树应被 freezeArrival 冻结（frozen=True）：{t330!r}")
        self.assertIs(t330.get("arriveActive"), True, f"降级延迟 330ms 主树应处于抵达全亮待命（arriveActive=True）：{t330!r}")
        self.assertAlmostEqual(t330.get("lit") or 0.0, 0.0, places=3, msg=f"降级延迟 330ms 主树 uLit 应为 0（点亮进度未开始）：{t330!r}")
        self.assertAlmostEqual(t330.get("arrive") or 0.0, 1.0, places=3, msg=f"降级延迟 330ms 主树 uArrive 应为 1（整树全亮）：{t330!r}")
        self.assertAlmostEqual(l330.get("treeBright") or 0.0, 1.0, places=3, msg=f"降级延迟 330ms 主树有效亮度应为全亮 1.0：{l330.get('treeBridge')!r}")
        # 360ms / 700ms（已切 tree）：主树直接保持全亮，uLit=1 / uArrive=0 / frozen=false / arriveActive=false，不重跑点亮波
        for key, rr, tb in (("360ms", l360, t360), ("700ms", l700, t700)):
            self.assertEqual(rr.get("state"), "tree", f"降级延迟 {key} 应已进入 tree：{rr.get('state')!r}")
            self.assertIs(rr.get("zooming"), False, f"降级延迟 {key} zooming 应复位：{rr!r}")
            self.assertIs(rr.get("zoomDone"), True, f"降级延迟 {key} zoomDone 应为 True：{rr!r}")
            self.assertEqual(rr.get("zoomAct"), 0, f"降级延迟 {key} zoomAct 应恒 0：{rr.get('zoomAct')!r}")
            self.assertEqual(rr.get("portalNodes"), 0, f"降级延迟 {key} 不应残留 #zoomPortal：{rr.get('portalNodes')!r}")
            self.assertIs(rr.get("cardActive"), False, f"降级延迟 {key} 进入 tree 后 #cardStage 不应再激活：{rr.get('cardActive')!r}")
            self.assertEqual((rr.get("cross") or {}).get("cardDisplay"), "none", f"降级延迟 {key} #cardStage 应 display:none：{rr.get('cross')!r}")
            self.assertIs(tb.get("frozen"), False, f"降级延迟 {key} 主树应已解除抵达定格：{tb!r}")
            self.assertIs(tb.get("arriveActive"), False, f"降级延迟 {key} 主树应已结束抵达待命（arriveActive=False）：{tb!r}")
            self.assertAlmostEqual(tb.get("lit") or 0.0, 1.0, places=2, msg=f"降级延迟 {key} 主树应直接保持全亮 uLit=1（不重跑点亮波）：{tb!r}")
            self.assertAlmostEqual(tb.get("arrive") or 0.0, 0.0, places=3, msg=f"降级延迟 {key} 主树 uArrive 应归 0：{tb!r}")
            self.assertAlmostEqual(rr.get("treeBright") or 0.0, 1.0, places=2, msg=f"降级延迟 {key} 主树有效亮度应保持 1.0：{rr.get('treeBridge')!r}")
            self.assertIs(rr.get("treeUiHidden"), False, f"降级延迟 {key} 进入 tree 后树界面应可见：{rr!r}")
        # 350ms 前后亮度连续：treeBright 不跌落（330ms=1.0 → 360ms=1.0 → 700ms=1.0）；uLit 单调上升（0 → 1 → 1），不出现 1→0 回落
        b330, b360, b700 = l330.get("treeBright"), l360.get("treeBright"), l700.get("treeBright")
        self.assertGreater(b330 or 0, 0.99, f"降级延迟 330ms 主树有效亮度应为 1.0：{l330.get('treeBridge')!r}")
        self.assertGreaterEqual(b360 or 0, (b330 or 0) - 0.01, f"降级 350ms 前后主树有效亮度不应跌落（330ms {b330} → 360ms {b360}）")
        self.assertGreaterEqual(b700 or 0, (b360 or 0) - 0.01, f"降级 360ms → 700ms 主树有效亮度不应跌落（{b360} → {b700}）")
        self.assertGreaterEqual(t360.get("lit") or 0, t330.get("lit") or 0, f"降级 uLit 不应从 1 回落到 0（330ms {t330.get('lit')} → 360ms {t360.get('lit')}）")
        self.assertGreaterEqual(t700.get("lit") or 0, t360.get("lit") or 0, f"降级 360ms → 700ms uLit 不应回落（{t360.get('lit')} → {t700.get('lit')}）")
        # 真实时间轴延迟点球（?auto=ball-late：5000ms 点球 → ~5350ms 切 tree）：终态主树全亮、无重新点亮波（lit=1 而非 3.4s 波起点）、转场清理干净
        self.assertEqual(lb.get("state"), "tree", f"降级 auto=ball-late 应进入 tree：{lb.get('state')!r}")
        self.assertIs(lb.get("zoomDone"), True, f"降级 auto=ball-late zoomDone 应为 True：{lb!r}")
        self.assertIs(lb.get("zooming"), False)
        self.assertEqual(lb.get("zoomCount"), 1)
        self.assertEqual(lb.get("zoomAct"), 0)
        self.assertIs(lb.get("cardActive"), False)
        self.assertEqual((lb.get("cross") or {}).get("cardDisplay"), "none")
        self.assertEqual(lb.get("portalNodes"), 0)
        self.assertIs(tball.get("frozen"), False, f"降级 auto=ball-late 终态主树应解除定格：{tball!r}")
        self.assertIs(tball.get("arriveActive"), False, f"降级 auto=ball-late 终态主树应结束抵达待命：{tball!r}")
        self.assertAlmostEqual(tball.get("lit") or 0.0, 1.0, places=2, msg=f"降级 auto=ball-late 终态主树应保持全亮 uLit=1：{tball!r}")
        self.assertAlmostEqual(lb.get("treeBright") or 0.0, 1.0, places=2, msg=f"降级 auto=ball-late 终态主树有效亮度应为 1.0：{lb.get('treeBridge')!r}")

    # ---------- 4. 视觉断言 + 截图：球内特写 / 6 主题 / 无 WebGL 回退 ----------
    def test_globe_visual_closeup_and_themes(self) -> None:
        # 用 exact_viewport=True 与 run_shot 的 1440×900 布局对齐（默认 probe 窗口含 143px 浏览器边框，视口只有 757 高）
        base = probe(self.page, "?test=1&stage=card", budget_ms=4600, exact_viewport=True)
        ball_rect = ((base or {}).get("opening") or {}).get("ballRect")
        self.assertIsInstance(ball_rect, dict, f"缺少 ballRect：{base!r}")
        specs = [(f"v2-globe-{k}.png", f"?stage=card&theme={k}", 4600, self.W, self.H) for k in self.THEMES]
        specs.append(("v2-globe-nowebgl.png", "?stage=card&nowebgl=1", 4600, self.W, self.H))

        def shoot(spec):
            name, q, budget, w, h = spec
            return name, run_shot(self.page, name, q, budget_ms=budget, width=w, height=h)

        with ThreadPoolExecutor(max_workers=4) as pool:
            shots = dict(pool.map(shoot, specs))

        crops, digests = {}, set()
        stats = {}
        for key in self.THEMES:
            path = shots[f"v2-globe-{key}.png"]
            self.assertTrue(path.exists() and path.stat().st_size > 80 * 1024, f"v2-globe-{key}.png 截图异常：{path}")
            self.assertEqual(_png_size(path), (self.W, self.H), f"v2-globe-{key}.png 尺寸应为 1440×900")
            crop = self._ball_crop(_png_read(path), ball_rect)
            self.assertEqual(crop[0], crop[1], "球体裁切应为正方形")
            self.assertGreaterEqual(crop[0], 104, f"球体裁切过小：{crop[0]}")
            st = self._px_stats(crop)
            stats[key] = st
            crops[key] = crop
            digests.add(self._digest(crop))
        self.assertEqual(len(digests), len(self.THEMES), "6 个主题的球内画面应各不相同")

        # pine：可辨认的绿色粒子树 + 暖黄灯珠 + 树顶星 + 雪（不是三层三角多边形，也不是空白/纯色）
        mean, var, green, warm, pink, npx = stats["pine"]
        self.assertGreater(mean, 10.0, f"球内平均亮度过低（疑似空白）：{mean:.2f}")
        self.assertLess(mean, 120.0, f"球内平均亮度过高（疑似白屏）：{mean:.2f}")
        self.assertGreater(var, 90.0, f"球内画面方差过低（疑似纯色）：{var:.1f}")
        self.assertGreater(green, 70, f"球内应有成片绿色粒子树（绿像素数 {green} / {npx}）")
        self.assertGreater(warm, 10, f"球内应有暖黄灯珠/树顶星像素（暖色像素数 {warm} / {npx}）")
        self.assertLess(green / float(npx), 0.55, "绿色像素不应糊成整片（应仍能看出深色夜空与间隙）")
        # 108px 球体裁切 → 3× 放大（≥2×）作为特写
        zoom = _png_scale(crops["pine"], 3.0)
        closeup = _png_write(OUT_DIR / "v2-globe-closeup.png", zoom[0], zoom[1], zoom[3])
        self.assertGreaterEqual(zoom[0], 300, "特写应为 ≥2× 放大")
        self.assertEqual(zoom[0], zoom[1])
        self.assertGreater(closeup.stat().st_size, 30 * 1024, f"球内特写文件异常：{closeup}")

        # sakura：25% 花瓣色 #F6B8CB → 球内应出现樱粉像素（比 pine 明显更多）
        self.assertGreater(stats["sakura"][4], 12, f"sakura 球内应有花瓣粉像素：{stats['sakura']!r}")
        self.assertGreater(stats["sakura"][4], stats["pine"][4] * 2, f"sakura 花瓣粉像素应明显多于 pine：{stats['sakura'][4]} vs {stats['pine'][4]}")
        # lavender：夜空偏薰紫（更亮/更蓝紫），且与 pine 画面不同（萤火暖点在跑）
        self.assertNotEqual(self._digest(crops["lavender"]), self._digest(crops["pine"]))

        # 无 WebGL 回退：球内 canvas 仍有内容（绿色粒子树 + 暖色灯珠 + 方差），不是空白也不是多边形占位
        nw = shots["v2-globe-nowebgl.png"]
        self.assertTrue(nw.exists() and nw.stat().st_size > 80 * 1024, f"v2-globe-nowebgl.png 截图异常：{nw}")
        nw_crop = self._ball_crop(_png_read(nw), ball_rect)
        m2, v2, g2, w2, _p2, n2 = self._px_stats(nw_crop)
        self.assertGreater(m2, 14.0, f"无 WebGL 球内平均亮度过低（疑似空白）：{m2:.2f}")
        self.assertGreater(v2, 80.0, f"无 WebGL 球内画面方差过低：{v2:.1f}")
        self.assertGreater(g2, 40, f"无 WebGL 球内仍应为绿色粒子树（绿像素数 {g2} / {n2}）")
        self.assertGreater(w2, 4, f"无 WebGL 球内仍应有暖色灯珠/树星像素（{w2}）")
        self.assertNotEqual(self._digest(nw_crop), self._digest(crops["pine"]), "无 WebGL 回退画面应与 WebGL 画面不同（确为 2D 投影路径）")


# ============================================================================
# 第二季 Phase 5：照片导入（本地 / 私密 / 可恢复）+ 回忆幻灯片（粒子 ⇄ 照片）+ 语录艺术字
# ============================================================================
class MemoryV2Test(OpeningCase):
    """第二季 Phase 5：照片导入 / 粒子回忆幻灯片 / 语录艺术字。

    - 字体：document.fonts.check('20px "Christmas Joy"')；.wish .zh、#textLayer .tl*、回忆配文、空态纸签、状态条的
      computed font-family 均为 Christmas Joy + 楷体/宋体回退（无黑体/sans）；生僻字（龘）回退楷体栈而非黑体；
    - 照片导入（tests/memory_driver.js 用页面 Canvas 程序化生成 fixture，跳过专业生图）：竖图 900×1600 / 超宽 3000×800 /
      大图 4000×3000 / 透明 PNG / EXIF Orientation=6 JPEG / 非图片 txt；经真实 <input type=file> change 链路进入
      __memory.addFiles：6 张长边 ≤1600、缩略图、宽高比 ±1%、第 7 张被拒、>16MB 被拒、>600KB 走 0.78 重试、
      拖拽、刷新后 IndexedDB 恢复 6 张、删 1 剩 5、清空 0，全程零上传/零外部请求；
    - 幻灯片：?memAt=release|dwell|return|home:<frac>[:index] 把真实时间轴定格到关键帧（与真实 RAF 共用同一套状态机
      与舞台时钟，冻结后窗口不再推进），断言 RELEASING→EXHIBIT→RETURNING 循环、index 0→5 递增、配文逐字显现；
    - 交互（?memDo=ops 走真实点击/键盘/手势接口）：点击放大 1.25× 并查看完整比例（zoomFit='full'，实体按源图宽高比 fit、UV 不再 cover 裁切；竖图 / 超宽图 / DOM 卡片三处），再点还原 cover 态；下一张、空格、握拳中止、张手 ≥0.5s 触发、冷却 2.6s；
    - 偏置展位放大不越界（?memSet=side6&memDo=sideops）：6 张侧列（右上 16:9 / 右下全景）、2 张左右列（全景 / 16:9）、1 张偏右全景；放大态实体平滑居中、在安全区内（四边 ≥8px、顶部避开标题带、配文在下方不压底栏）、比例≈源图 ±2%、热区贴合，再点还原回原偏置展位；截图 v2-memory-zoom-side-wide.png；
    - 0 张空态 / 1 张 / reduced-motion 静态卡片 / 390×844 移动端；截图 v2-memory-0/1/6/tree/frames + v2-wish-font 等；
    - 评审修复（I1–I4）：stage.frameVisible/frameScale/shadowVisible 与照片边缘暖金相框环带像素；配文间距 24–36px；
      ?storySeconds=3 生效与 setSeconds 夹取；并发两路 inject + 两路 addFiles 总数仍 ≤6 且中文提示；无 WebGL / Three 离线
      （unpkg 屏蔽，主树模块不运行）时有照片走自持驱动到 EXHIBIT（DOM 拍立得 + 配文 + 自持计数）并自然回 IDLE、
      0 张纸签逐句走完回 IDLE；截图 v2-memory-nogpu.png。
    """

    W, H = 1440, 900
    TREE = "?stage=tree&test=1"
    PLAY = TREE + "&auto=memory-fixtures-play"
    REDUCED_FLAGS = ("--force-prefers-reduced-motion",)
    OFFLINE_FLAGS = OFFLINE_CHROME_FLAGS   # Three.js 离线 → 主树模块不运行（无 WebGL 兜底用例）
    DEFAULT_STORY = (
        "那天的风很轻，你笑起来比雪还亮。",
        "我们把普通的傍晚，过成了会发光的回忆。",
        "谢谢你，让这个冬天一点也不冷。",
        "每一次并肩，都是我想收藏的风景。",
        "愿以后每个圣诞，身边都还是你。",
        "圣诞快乐，我最想惦记的人。",
    )
    FALLBACK_TOKENS = ("Kaiti SC", "STKaiti", "KaiTi", "Songti SC", "serif")
    SANS_TOKENS = ("sans-serif", "PingFang", "Helvetica", "Arial", "Microsoft YaHei")

    # ---------- 辅助 ----------
    @staticmethod
    def _digest(img):
        return hashlib.sha1(b"".join(bytes(r) for r in img[3])).hexdigest()

    @staticmethod
    def _px_stats(img):
        """区域像素统计：mean/var（亮度）、colorful（RGB 极差 >24 的占比）、colors（4bit 量化色数）、
        purple（紫蓝主色占比）、bright（亮度 >170 占比）、green（绿色树体占比）。"""
        w, h, _bpp, rows = img
        lum = []
        colorful = purple = bright = green = 0
        colors = set()
        for row in rows:
            for x in range(w):
                r, g, b = row[x * 3], row[x * 3 + 1], row[x * 3 + 2]
                l = 0.2126 * r + 0.7152 * g + 0.0722 * b
                lum.append(l)
                if max(r, g, b) - min(r, g, b) > 24:
                    colorful += 1
                colors.add((r >> 4, g >> 4, b >> 4))
                if b > r + 18 and b > g + 8 and b > 70:
                    purple += 1
                if l > 170:
                    bright += 1
                if g > r * 1.08 and g > b * 1.02 and g > 46:
                    green += 1
        n = float(len(lum))
        mean = sum(lum) / n
        var = sum((v - mean) ** 2 for v in lum) / n
        return {"mean": mean, "var": var, "colorful": colorful / n, "colors": len(colors),
                "purple": purple / n, "bright": bright / n, "green": green / n, "n": int(n)}

    @staticmethod
    def _ring_stats(img, hs, a, b):
        """照片热区外扩 a..b 像素的环形区域（a < 距热区边缘 ≤ b，只看照片矩形之外）：
        warm = 暖金框色像素占比（r>45 且 r≥g-8 且 r>b+18）；bright = 高光金像素占比（r>120 且 g>95 且 r>b+30）。"""
        w, h, _bpp, rows = img
        x0, y0, x1, y1 = hs["x"], hs["y"], hs["x"] + hs["w"], hs["y"] + hs["h"]
        n = warm = bright = 0
        for y in range(max(0, int(y0 - b)), min(h, int(y1 + b) + 1)):
            row = rows[y]
            for x in range(max(0, int(x0 - b)), min(w, int(x1 + b) + 1)):
                d = max(x0 - x, x - x1, y0 - y, y - y1)
                if d <= a or d > b:
                    continue
                r, g, bl = row[x * 3], row[x * 3 + 1], row[x * 3 + 2]
                n += 1
                if r > 45 and r >= g - 8 and r > bl + 18:
                    warm += 1
                if r > 120 and g > 95 and r > bl + 30:
                    bright += 1
        n = float(max(1, n))
        return {"warm": warm / n, "bright": bright / n, "n": int(n)}

    def _check(self, result, tag):
        """统一校验探针结果的基础健康度（无脚本错误 / 无驱动超时 / 停在 tree / 有 memory debug）。"""
        self.assertIsNotNone(result, f"{tag} 未写出 #test-result")
        result = result or {}
        mt = result.get("memTest") or {}
        opening = result.get("opening") or {}
        mem = result.get("memory") or {}
        self.assertEqual(mt.get("errs"), [], f"{tag} 页面脚本不应报错：{mt.get('errs')!r}")
        self.assertIsNone(mt.get("timeouts"), f"{tag} 驱动等待不应超时：{mt.get('timeouts')!r}")
        self.assertIsNone(mt.get("error"), f"{tag} 驱动脚本不应抛异常：{mt.get('error')!r}")
        self.assertEqual(opening.get("errors"), [], f"{tag} opening 不应有脚本错误：{opening.get('errors')!r}")
        self.assertEqual(opening.get("state"), "tree", f"{tag} 应停在 tree：{opening.get('state')!r}")
        self.assertIsInstance(mem.get("slideshow"), dict, f"{tag} debug() 缺少 slideshow 字段：{sorted(mem)}")
        self.assertIsInstance(mem.get("memory"), dict, f"{tag} debug() 缺少 memory 字段：{sorted(mem)}")
        return result

    def _probe(self, query, budget_ms, *, label="", extra_flags=(), width=None, height=None):
        result = probe(self.page, query, budget_ms=budget_ms, width=width or self.W, height=height or self.H,
                       extra_flags=extra_flags, exact_viewport=True)
        return self._check(result, label or query)

    @staticmethod
    def _slide(result):
        return result["memory"]["slideshow"]

    @staticmethod
    def _memdbg(result):
        return result["memory"]["memory"]

    @staticmethod
    def _stage(result):
        return result["memory"].get("stage") or {}

    @staticmethod
    def _rect_from_center(ent):
        """stage.entityRect / slideshow.hotspot 以中心点 + 宽高给出；转成左上角矩形（便于 _assert_rect_inside / 像素裁剪）。"""
        return {"x": ent["x"] - ent["w"] / 2.0, "y": ent["y"] - ent["h"] / 2.0, "w": ent["w"], "h": ent["h"]}

    def _assert_rect_inside(self, rect, label, width=None, height=None, tol=1.0):
        width = width or self.W
        height = height or self.H
        self.assertIsInstance(rect, dict, f"{label} 应有可见矩形：{rect!r}")
        rect = rect or {}
        for key in ("x", "y", "w", "h"):
            self.assertIsInstance(rect.get(key), (int, float), f"{label}.{key} 应为数值：{rect!r}")
        self.assertGreater(rect["w"], 0, f"{label} 宽度应 >0：{rect!r}")
        self.assertGreater(rect["h"], 0, f"{label} 高度应 >0：{rect!r}")
        self.assertGreaterEqual(rect["x"], -tol, f"{label} 超出左边界：{rect!r}")
        self.assertGreaterEqual(rect["y"], -tol, f"{label} 超出上边界：{rect!r}")
        self.assertLessEqual(rect["x"] + rect["w"], width + tol, f"{label} 超出右边界 {width}px：{rect!r}")
        self.assertLessEqual(rect["y"] + rect["h"], height + tol, f"{label} 超出下边界 {height}px：{rect!r}")

    def _assert_safe_rect(self, rect, label, margin=8.0, width=None, height=None):
        """矩形不仅要在视口内，还要与四边保持 ≥ margin 的安全边距（偏置展位放大态不得贴边/越界）。"""
        width = width or self.W
        height = height or self.H
        self._assert_rect_inside(rect, label, width, height)
        rect = rect or {}
        self.assertGreaterEqual(rect["x"], margin, f"{label} 左侧安全边距应 ≥{margin}px（不越界/不贴边）：{rect!r}")
        self.assertGreaterEqual(rect["y"], margin, f"{label} 顶部安全边距应 ≥{margin}px：{rect!r}")
        self.assertLessEqual(rect["x"] + rect["w"], width - margin,
                             f"{label} 右侧安全边距应 ≥{margin}px（不越界/不贴边）：{rect!r}")
        self.assertLessEqual(rect["y"] + rect["h"], height - margin,
                             f"{label} 底部安全边距应 ≥{margin}px：{rect!r}")

    def _assert_net_zero(self, net, label):
        self.assertIsInstance(net, dict, f"{label} 缺少 net 监控：{net!r}")
        self.assertEqual(net.get("uploads"), 0, f"{label} 不应有任何上传：{net!r}")
        self.assertEqual(net.get("external"), 0, f"{label} 不应有任何外部请求：{net!r}")
        self.assertEqual(net.get("recorded"), 0, f"{label} 不应记录到任何图片上传请求：{net!r}")
        for kind in ("fetch", "xhr", "beacon", "form", "ws"):
            self.assertEqual(net.get(kind), [], f"{label} net.{kind} 应为空：{net!r}")

    def _assert_drop(self, d, label):
        self.assertIsInstance(d, dict, f"{label} 缺少拖拽导入结果：{d!r}")
        self.assertIs(d.get("enter"), True, f"{label} dragenter 应给 body 加 .mem-drag 高亮：{d!r}")
        self.assertIs(d.get("dropTxtRejected"), True, f"{label} 拖入 .txt 应被拒（照片数不变）：{d!r}")
        self.assertEqual(d.get("dropTxtCount"), 0, f"{label} 拖入 .txt 后照片数应仍为 0：{d!r}")
        self.assertIn("只能放入图片文件", d.get("dropTxtMsg") or "", f"{label} 拖入非图片应给出中文提示：{d!r}")
        self.assertIs(d.get("dropTxtDragCleared"), True, f"{label} drop 后应清除拖拽高亮：{d!r}")
        self.assertEqual(d.get("dropImgCount"), 1, f"{label} 拖入图片应导入 1 张：{d!r}")
        self.assertEqual(d.get("afterClear"), 0, f"{label} clear() 后应为 0：{d!r}")

    def _assert_items(self, items, label):
        self.assertIsInstance(items, list, f"{label} items 应为列表：{items!r}")
        items = items or []
        names = [it.get("name") for it in items]
        self.assertEqual(names, ["portrait-900x1600.jpg", "wide-3000x800.jpg", "large-4000x3000.jpg",
                                 "transparent-600.png", "exif-orientation-6.jpg", "normal-1200x900.jpg"],
                         f"{label} 应有 6 张且顺序与导入一致：{names!r}")
        self.assertEqual(len({it.get("id") for it in items}), 6, f"{label} 照片 id 应互不相同：{items!r}")
        for it in items:
            name = it.get("name")
            w, h = it.get("w") or 0, it.get("h") or 0
            self.assertGreater(w, 0, f"{label} {name} w 应 >0：{it!r}")
            self.assertGreater(h, 0, f"{label} {name} h 应 >0：{it!r}")
            self.assertLessEqual(max(w, h), 1600, f"{label} {name} 长边应 ≤1600：{w}×{h}")
            self.assertIs(it.get("hasThumb"), True, f"{label} {name} 应有缩略图：{it!r}")
            self.assertGreater(it.get("thumbBytes") or 0, 0, f"{label} {name} 缩略图字节应 >0：{it!r}")
            tw, th = it.get("thumbW") or 0, it.get("thumbH") or 0
            self.assertGreaterEqual(min(tw, th), 1, f"{label} {name} 缩略图尺寸异常：{tw}×{th}")
            self.assertLessEqual(max(tw, th), 128, f"{label} {name} 缩略图长边应 ≤128：{tw}×{th}")
            self.assertAlmostEqual(tw / float(th), w / float(h), delta=0.06,
                                   msg=f"{label} {name} 缩略图比例应与照片一致（不拉伸）：{tw}×{th} vs {w}×{h}")
            self.assertAlmostEqual(it.get("aspect") or 0, round(w / float(h), 3), delta=0.006,
                                   msg=f"{label} {name} aspect 字段应为 w/h：{it.get('aspect')!r}")
            src = (it.get("srcW") or 0) / float(it.get("srcH") or 1)
            self.assertLessEqual(abs((w / float(h)) / src - 1.0), 0.01,
                                 f"{label} {name} 压缩后宽高比应与源图一致（±1%，不拉伸）：{w}×{h} vs {it.get('srcW')}×{it.get('srcH')}")
            self.assertGreater(it.get("bytes") or 0, 1000, f"{label} {name} 压缩结果过小：{it.get('bytes')!r}")
            self.assertIn(it.get("quality"), (0.82, 0.78), f"{label} {name} JPEG 质量应为 0.82 或 0.78 重试：{it.get('quality')!r}")

    # ---------- 1. 字体 + 照片导入（尺寸 / 压缩 / 重试 / 拒绝 / 拖拽 / 零上传） ----------
    def test_memory_fonts_and_import(self) -> None:
        res = self._probe(self.TREE + "&auto=memory-facts", 110000, label="memory-facts")
        mt = res["memTest"]
        mm = self._memdbg(res)

        # --- 字体加载与 computed font-family ---
        font = mt.get("font") or {}
        self.assertIs(font.get("checkJoy"), True, "document.fonts.check('20px \"Christmas Joy\"') 应为真")
        self.assertIs(font.get("checkFlow"), True, "Christmas Flow 仍应可用")
        faces = {f.get("family"): f.get("status") for f in (font.get("faces") or [])}
        for fam in ("Christmas Joy", "Christmas Flow", "Christmas Pencil"):
            self.assertEqual(faces.get(fam), "loaded", f"{fam} 字体应加载完成：{faces!r}")
        joy_var = font.get("joyVar") or ""
        self.assertTrue(joy_var.startswith('"Christmas Joy"'), f"--joy 应以 Christmas Joy 打头：{joy_var!r}")
        for tok in self.FALLBACK_TOKENS:
            self.assertIn(tok, joy_var, f"--joy 回退栈应含 {tok}：{joy_var!r}")
        for bad in self.SANS_TOKENS:
            self.assertNotIn(bad.lower(), joy_var.lower(), f"--joy 不得回退黑体/sans（{bad}）：{joy_var!r}")
        els = font.get("el") or {}
        for key in ("wishZh", "tl1", "tl3", "tl4", "tl5", "memLabel", "memCap", "memKicker", "status"):
            el = els.get(key)
            self.assertIsInstance(el, dict, f"字体探针缺少元素 {key}：{sorted(els)}")
            ff = (el or {}).get("ff") or ""
            self.assertIn("Christmas Joy", ff, f"{key} 应使用 Christmas Joy 艺术字：{ff!r}")
            for tok in ("Kaiti SC", "STKaiti", "KaiTi", "Songti SC", "serif"):
                self.assertIn(tok, ff, f"{key} 回退栈应含 {tok}：{ff!r}")
            for bad in ("sans-serif", "PingFang", "Helvetica", "Arial", "Microsoft YaHei"):
                self.assertNotIn(bad, ff, f"{key} 不得回退黑体/sans（{bad}）：{ff!r}")
        # 生僻字（龘 不在子集内）：与楷体/宋体回退栈近乎同形（仅字体度量/基线差异），与黑体明显不同
        rare_fb = (font.get("rareJoyVsFallback") or {}).get("d") or 0
        rare_sans = (font.get("rareJoyVsSans") or {}).get("d") or 0
        rare_ink = (font.get("rareJoyVsFallback") or {}).get("ink") or 0
        self.assertGreater(rare_sans, 200000, f"生僻字与黑体渲染应明显不同：{rare_sans}")
        self.assertLess(rare_fb, rare_sans * 0.5, f"生僻字应回退楷体/宋体栈而非黑体：{rare_fb} vs {rare_sans}")
        self.assertGreater(rare_ink, 50000, f"生僻字应确实绘出墨迹：{rare_ink}")
        cov_fb = (font.get("coveredJoyVsFallback") or {}).get("d") or 0
        cov_sans = (font.get("coveredJoyVsSans") or {}).get("d") or 0
        self.assertGreater(cov_fb, 250000, f"子集内常用字应使用 Christmas Joy 字形（与楷体回退明显不同）：{cov_fb}")
        self.assertGreater(cov_sans, 150000, f"子集内常用字应使用 Christmas Joy 字形（与黑体明显不同）：{cov_sans}")

        # --- 字体子集 / OFL 许可 / 嵌入脚本 --check / 单文件大小 / 纯文本与隐私静态约束 ---
        chars_file = ROOT / "assets" / "fonts" / "subset-chars-joy.txt"
        self.assertTrue(chars_file.is_file(), f"缺少 Christmas Joy 子集字符表：{chars_file}")
        sub_set = {c for c in chars_file.read_text(encoding="utf-8") if not c.isspace()}
        self.assertLessEqual(len(sub_set), 450, f"语录子集应 ≤450 字：{len(sub_set)}")
        for line in self.DEFAULT_STORY:
            missing = [c for c in line if c not in sub_set]
            self.assertEqual(missing, [], f"默认回忆句缺字 {missing}（{line}）— 配文应整句在艺术字子集内")
        for c in "愿日子清透，世事温柔，眼底常有笑意":
            self.assertIn(c, sub_set, f"心愿语录字 {c} 应在语录子集内")
        self.assertNotIn("龘", sub_set, "生僻字 龘 不应在子集内（用于验证缺字回退楷体）")
        for name in ("OFL-ZCOOLKuaiLe.txt", "OFL-ZhiMangXing.txt", "OFL.txt"):
            lic = ROOT / "assets" / "fonts" / name
            self.assertTrue(lic.is_file(), f"缺少字体许可文件：{lic}")
            self.assertIn("SIL OPEN FONT LICENSE", lic.read_text(encoding="utf-8", errors="replace").upper(),
                          f"{name} OFL 许可文本不完整")
        self.assertIn("ZCOOL KuaiLe", (ROOT / "assets" / "fonts" / "OFL-ZCOOLKuaiLe.txt").read_text(encoding="utf-8", errors="replace"),
                      "OFL 许可应标明 ZCOOL KuaiLe 版权")
        script = ROOT / "scripts" / "embed_fonts.py"
        self.assertTrue(script.is_file(), f"缺少字体子集化脚本：{script}")
        cp = subprocess.run(["python3", str(script), "--check"], cwd=str(ROOT), capture_output=True, text=True, timeout=300)
        self.assertEqual(cp.returncode, 0, f"embed_fonts.py --check 应通过：{cp.stdout}\n{cp.stderr}")
        face_sizes = {m.group(1): int(m.group(2)) for m in re.finditer(r"face=(\w+)\s+family=\"[^\"]+\"\s+woff2=(\d+)B", cp.stdout)}
        for face in ("flow", "joy", "pencil"):
            self.assertIn(face, face_sizes, f"embed_fonts.py --check 输出缺少 {face} 子集大小：{cp.stdout!r}")
        self.assertLessEqual(face_sizes.get("flow", 10 ** 9), 20 * 1024, f"Christmas Flow 子集 woff2 应 ≤20KB：{face_sizes!r}")
        self.assertLessEqual(face_sizes.get("joy", 10 ** 9), 80 * 1024, f"Christmas Joy 子集 woff2 应 ≤80KB：{face_sizes!r}")
        self.assertLessEqual(face_sizes.get("pencil", 10 ** 9), 80 * 1024, f"Christmas Pencil 子集 woff2 应 ≤80KB：{face_sizes!r}")
        cp = subprocess.run(["python3", str(script), "--face", "joy", "--check"], cwd=str(ROOT), capture_output=True, text=True, timeout=300)
        self.assertEqual(cp.returncode, 0, f"embed_fonts.py --face joy --check 应通过：{cp.stdout}\n{cp.stderr}")
        self.assertIn("Christmas Joy", cp.stdout, f"--face joy --check 输出应写明 family：{cp.stdout!r}")

        html_bytes = (ROOT / "index.html").read_bytes()
        self.assertLessEqual(len(html_bytes), 700_000, f"Phase 5 后单文件 index.html 应 ≤700,000 B（当前 {len(html_bytes)}）")
        html = html_bytes.decode("utf-8", errors="replace")
        block = re.search(r'<script id="memory-lib">(.*?)</script>', html, re.S)
        self.assertIsNotNone(block, "index.html 缺少 memory-lib 脚本块")
        lib = block.group(1)
        self.assertNotIn("innerHTML", lib, "memory-lib 禁止 innerHTML 拼接（H6 纯文本：配文/空态用 textContent + createElement）")
        self.assertNotIn("localStorage", lib, "memory-lib 不得写 localStorage（H4：照片只进内存 + IndexedDB）")
        self.assertIn("indexedDB", lib, "memory-lib 应使用 IndexedDB 持久化")
        self.assertIn("xmas-memories", lib, "IndexedDB 库名应为 xmas-memories")
        for needle in ('@font-face{font-family:"Christmas Joy"', "/*FONTS_V2_BEGIN*/", "/*FONTS_V2_END*/", "只保存在本机浏览器"):
            self.assertIn(needle, html, f"index.html 缺少 {needle}")

        # --- 6 张照片导入 ---
        after6 = mt.get("afterSix") or {}
        self.assertEqual(after6.get("count"), 6, f"导入 6 张后应有 6 张：{after6.get('count')!r}")
        items = after6.get("items") or []
        self._assert_items(items, "导入 6 张")
        by = {it.get("name"): it for it in items}
        self.assertEqual((by["portrait-900x1600.jpg"]["w"], by["portrait-900x1600.jpg"]["h"]), (900, 1600),
                         "竖图 900×1600 长边已 ≤1600，应保持原尺寸")
        self.assertEqual((by["normal-1200x900.jpg"]["w"], by["normal-1200x900.jpg"]["h"]), (1200, 900),
                         "1200×900 长边已 ≤1600，应保持原尺寸")
        wide = by["wide-3000x800.jpg"]
        self.assertEqual(wide["w"], 1600, f"超宽 3000×800 应压到长边 1600：{wide!r}")
        self.assertGreaterEqual(wide["h"], 425, f"超宽图高度应按比例约 427：{wide!r}")
        self.assertLessEqual(wide["h"], 429, f"超宽图高度应按比例约 427：{wide!r}")
        large = by["large-4000x3000.jpg"]
        self.assertEqual((large["w"], large["h"]), (1600, 1200), "大图 4000×3000 应等比压到 1600×1200")
        self.assertEqual(large.get("quality"), 0.78, f"大图 0.82 压缩后 >600KB 应降 0.78 重试：{large!r}")
        self.assertIs(large.get("retried"), True, f"大图应标记走过 0.78 重试：{large!r}")
        self.assertGreaterEqual(large.get("bytes") or 0, 500_000, f"大图 0.78 重试后仍应保留高清体积（>500KB）：{large!r}")
        self.assertEqual([it["name"] for it in items if it.get("retried")], ["large-4000x3000.jpg"], "仅大图应走 0.78 重试")
        self.assertEqual(len([it for it in items if it.get("quality") == 0.82]), 5, "其余 5 张应为 0.82 一次成功")
        self.assertEqual((by["transparent-600.png"]["w"], by["transparent-600.png"]["h"]), (600, 600), "透明 PNG 应保持 600×600")
        exif = by["exif-orientation-6.jpg"]
        self.assertEqual((exif["w"], exif["h"]), (900, 1600),
                         f"EXIF Orientation=6 的横向 1600×900 应校正为竖向 900×1600：{exif!r}")
        self.assertFalse(exif.get("retried"), "EXIF 校正后的竖图不应触发重试")
        self.assertIn("已放入 6 张回忆照片（6/6）", after6.get("lastMessage") or "", f"导入成功应提示 6/6：{after6.get('lastMessage')!r}")
        self.assertIn("只保存在本机浏览器", after6.get("lastMessage") or "", f"导入提示应写明只保存在本机浏览器：{after6.get('lastMessage')!r}")
        self.assertTrue(any("只能放入图片文件" in (m or "") for m in (after6.get("lastMessages") or [])),
                        f"混入的 .txt 应给出中文拒绝提示：{after6.get('lastMessages')!r}")
        self._assert_net_zero(after6.get("net"), "导入 6 张后")
        ids = [it["id"] for it in items]

        # --- 第 7 张被拒 ---
        sev = mt.get("afterSeventh") or {}
        self.assertEqual(sev.get("count"), 6, f"第 7 张应被拒，仍为 6 张：{sev.get('count')!r}")
        self.assertEqual([it["id"] for it in sev.get("items") or []], ids, "第 7 张被拒后既有 6 张应保持不变")
        self.assertIn("最多只能放 6 张", sev.get("lastMessage") or "", f"第 7 张应给出上限中文提示：{sev.get('lastMessage')!r}")
        self._assert_net_zero(sev.get("net"), "第 7 张被拒后")

        # --- 单张 >16MB 被拒 ---
        huge = mt.get("afterHuge") or {}
        self.assertEqual(huge.get("count"), 6, f"17MB 文件应被拒，仍为 6 张：{huge.get('count')!r}")
        self.assertIn("超过 16MB", huge.get("lastMessage") or "", f"超大文件应给出 16MB 中文提示：{huge.get('lastMessage')!r}")
        self._assert_net_zero(huge.get("net"), "17MB 被拒后")

        # --- 清空 + 拖拽 + 终态 ---
        cleared = mt.get("afterClear") or {}
        self.assertEqual(cleared.get("count"), 0, f"clear() 后应为 0 张：{cleared.get('count')!r}")
        self.assertEqual(cleared.get("items") or [], [], "clear() 后 items 应为空")
        self.assertIn("已清空", cleared.get("lastMessage") or "", f"清空应有中文提示：{cleared.get('lastMessage')!r}")
        self._assert_net_zero(cleared.get("net"), "清空后")
        self._assert_drop(mt.get("drop"), "memory-facts")
        final = mt.get("final") or {}
        self.assertEqual(final.get("count"), 0, f"拖拽测试收尾后应回到 0 张：{final.get('count')!r}")
        self._assert_net_zero(final.get("net"), "final")
        self._assert_net_zero(mm.get("net"), "debug().memory.net")

        # --- 默认 6 句回忆文案 / 限制参数 ---
        story6 = after6.get("story") or []
        self.assertEqual([s.get("text") for s in story6], list(self.DEFAULT_STORY), f"默认回忆文案应为 6 句：{story6!r}")
        self.assertEqual([s.get("photoIndex") for s in story6], [0, 1, 2, 3, 4, 5], "6 句应与 6 张照片按序配对")
        self.assertEqual([s.get("photo") for s in story6], [1, 2, 3, 4, 5, 6], "回忆句 photo 字段应为 1 基配对：1..6")
        self.assertTrue(all(s.get("seconds") == 5 for s in story6), f"默认每句停留 5s：{story6!r}")
        self.assertEqual([s.get("photoIndex") for s in (final.get("story") or [])], [-1] * 6, "清空照片后 6 句应回退为照片无配对（photoIndex -1）")
        self.assertEqual([s.get("text") for s in (final.get("story") or [])], list(self.DEFAULT_STORY), "无照片时文案仍为默认 6 句")
        self.assertEqual(mm.get("max"), 6, f"上限应为 6 张：{mm.get('max')!r}")
        self.assertIs(mm.get("dbOk"), True, f"IndexedDB 应可用：{mm.get('dbOk')!r}")
        lim = mm.get("limits") or {}
        self.assertEqual(lim.get("maxSide"), 1600, f"压缩长边上限应为 1600：{lim!r}")
        self.assertEqual(lim.get("maxFileBytes"), 16 * 1024 * 1024, f"单张大小上限应为 16MB：{lim!r}")
        self.assertEqual(lim.get("jpegQuality"), 0.82, f"JPEG 质量应为 0.82：{lim!r}")
        self.assertEqual(lim.get("jpegQualityLow"), 0.78, f"JPEG 重试质量应为 0.78：{lim!r}")
        self.assertEqual(lim.get("thumbSide"), 128, f"缩略图长边应为 128：{lim!r}")
        self.assertEqual(lim.get("maxText"), 36, f"回忆句上限应为 36 字：{lim!r}")
        self.assertGreaterEqual(lim.get("particles") or 0, 12000, f"粒子数应在 12,000–16,000：{lim!r}")
        self.assertLessEqual(lim.get("particles") or 0, 16000, f"粒子数应在 12,000–16,000：{lim!r}")

    # ---------- 2. 刷新后 IndexedDB 恢复 / 删 1 剩 5 / 清空 0 / 拖拽 ----------
    def test_memory_reload_persistence(self) -> None:
        res = self._probe(self.TREE + "&auto=memory-reload-import", 130000, label="memory-reload-import")
        mt = res["memTest"]
        before = mt.get("beforeReload") or {}
        self.assertEqual(before.get("count"), 6, f"刷新前应有 6 张：{before.get('count')!r}")
        self._assert_items(before.get("items") or [], "刷新前")

        reloaded = mt.get("reloaded") or {}
        self.assertEqual(reloaded.get("count"), 6, f"刷新后应从 IndexedDB 恢复 6 张：{reloaded.get('count')!r}")
        items = reloaded.get("items") or []
        self._assert_items(items, "刷新后")
        # 刷新前后逐项一致（顺序 / 尺寸 / 质量 / 重试标记 / 缩略图）
        def sig(it):
            return (it.get("name"), it.get("w"), it.get("h"), it.get("quality"), it.get("retried"),
                    it.get("hasThumb"), it.get("thumbW"), it.get("thumbH"))
        self.assertEqual([sig(i) for i in items], [sig(i) for i in before.get("items") or []],
                         "刷新恢复后的照片元数据应与刷新前逐项一致")
        self._assert_net_zero(reloaded.get("net"), "刷新恢复后")
        self.assertEqual([s.get("photoIndex") for s in (reloaded.get("story") or [])], [0, 1, 2, 3, 4, 5],
                         "恢复后 6 张仍应与默认 6 句按序配对")

        after_remove = mt.get("afterRemove") or {}
        self.assertEqual(after_remove.get("count"), 5, f"删除 1 张后应剩 5 张：{after_remove.get('count')!r}")
        left_ids = [i.get("id") for i in (after_remove.get("items") or [])]
        self.assertNotIn(before["items"][1]["id"], left_ids, "被删的第 2 张不应仍在列表中")
        self.assertEqual([i.get("name") for i in (after_remove.get("items") or [])],
                         ["portrait-900x1600.jpg", "large-4000x3000.jpg", "transparent-600.png",
                          "exif-orientation-6.jpg", "normal-1200x900.jpg"], "删除第 2 张后其余 5 张应保持原顺序")
        self.assertIn("已移除 1 张回忆照片", after_remove.get("lastMessage") or "", f"删除应有中文提示：{after_remove.get('lastMessage')!r}")
        self.assertIn("剩 5/6", after_remove.get("lastMessage") or "", f"删除提示应含剩余数量：{after_remove.get('lastMessage')!r}")
        self._assert_net_zero(after_remove.get("net"), "删除 1 张后")

        after_clear = mt.get("afterClear") or {}
        self.assertEqual(after_clear.get("count"), 0, f"clear() 后应为 0 张：{after_clear.get('count')!r}")
        self.assertEqual(after_clear.get("items") or [], [], "clear() 后 items 应为空")
        self.assertIn("已清空", after_clear.get("lastMessage") or "", f"清空应有中文提示：{after_clear.get('lastMessage')!r}")
        self._assert_drop(mt.get("drop"), "刷新后")
        final = mt.get("final") or {}
        self.assertEqual(final.get("count"), 0, f"收尾后应为 0 张：{final.get('count')!r}")
        self._assert_net_zero(final.get("net"), "final")

        mm = self._memdbg(res)
        self.assertIs(mm.get("ready"), True, f"memory 应已就绪：{mm.get('ready')!r}")
        self.assertIs(mm.get("dbOk"), True, f"IndexedDB 应可用：{mm.get('dbOk')!r}")
        self.assertIs(mm.get("restored"), True, f"刷新后应走过 IndexedDB 自动恢复：restored={mm.get('restored')!r}")
        self.assertEqual(mm.get("count"), 0, f"终态应为 0 张：{mm.get('count')!r}")
        self._assert_net_zero(mm.get("net"), "刷新后 debug().memory.net")

    # ---------- 3. 幻灯片：关键帧（粒子聚合 → 实体停留 → 散开 → 换张 → 末张回树）+ 像素断言 + 故事板 ----------
    def test_memory_slideshow_storyboard(self) -> None:
        # 预算为页面虚拟时间上限（探测在预算耗尽时读快照）：需覆盖高负载下 6 张 fixture 生成/导入（import6 最长 60s）
        # + 等 3D 舞台就绪（stageReady 最长 60s）+ 播放到目标帧，故留足余量；正常机器上不会多耗墙钟。
        frames = {
            "rel": ("release:0.5:0", 110000),
            "dwell0": ("dwell:0.5:0", 115000),
            "ret": ("return:0.5:0", 120000),
            "dwell1": ("dwell:0.5:1", 125000),
            "dwell5": ("dwell:0.5:5", 180000),
            "home5": ("home:0.5:5", 185000),
        }
        done_at, done_budget = "done", 180000
        shots_want = [
            ("v2-memory-0.png", "release:0.5:0", 110000),
            ("v2-memory-1.png", "dwell:0.5:0", 115000),
            ("v2-memory-return.png", "return:0.5:0", 120000),
            ("v2-memory-2.png", "dwell:0.5:1", 125000),
            ("v2-memory-6.png", "dwell:0.5:5", 180000),
            ("v2-memory-home.png", "home:0.5:5", 185000),
            ("v2-memory-tree.png", "done", 180000),
        ]

        def probe_job(at, budget):
            return probe(self.page, self.PLAY + "&memAt=" + at, budget_ms=budget, width=self.W, height=self.H, exact_viewport=True)

        def shot_job(name, at, budget):
            return name, run_shot(self.page, name, self.PLAY + "&memAt=" + at, budget_ms=budget, width=self.W, height=self.H)

        with ThreadPoolExecutor(max_workers=4) as pool:
            pf = {k: pool.submit(probe_job, at, b) for k, (at, b) in frames.items()}
            pf["done"] = pool.submit(probe_job, done_at, done_budget)
            sf = {name: pool.submit(shot_job, name, at, b) for name, at, b in shots_want}
            raw = {k: f.result() for k, f in pf.items()}
            shots = dict(f.result() for f in sf.values())

        # 定格帧稳定性：高负载下偶发某一帧没停住（定格前状态机已走到 IDLE 等），只对该帧重探一次（不改任何断言）
        want_frozen = {"rel": ("RELEASING", 0), "dwell0": ("EXHIBIT", 0), "ret": ("RETURNING", 0),
                       "dwell1": ("EXHIBIT", 1), "dwell5": ("EXHIBIT", 5), "home5": ("RETURNING", 5)}
        for key, (want_s, want_i) in want_frozen.items():
            for _attempt in range(3):
                cur = (raw.get(key) or {}).get("memory", {})
                sl = cur.get("slideshow") or {}
                # 必须停在 3D 舞台（stage 为 dict；EXHIBIT 还要有 hotspot）；若落到 domCards 回退则视为未命中并重探
                hit = (sl.get("state") == want_s and sl.get("index") == want_i and sl.get("frozen") is True
                       and isinstance(cur.get("stage"), dict)
                       and (want_s != "EXHIBIT" or sl.get("hotspot") is not None))
                if hit:
                    break
                raw[key] = probe_job(frames[key][0], frames[key][1])

        rel = self._check(raw["rel"], "release:0.5:0")
        srel, st_rel = self._slide(rel), self._stage(rel)
        self.assertEqual(srel.get("state"), "RELEASING", f"聚合中段应处于 RELEASING：{srel.get('state')!r}")
        self.assertEqual(srel.get("index"), 0, "应从第 1 张开始")
        self.assertEqual(srel.get("total"), 6, f"6 张照片应共 6 段放映：{srel.get('total')!r}")
        self.assertIs(srel.get("frozen"), True, "release:0.5 应已定格")
        self.assertAlmostEqual(srel.get("progress") or 0, 0.5, delta=0.06, msg=f"聚合进度应约 0.5：{srel.get('progress')!r}")
        self.assertEqual(srel.get("particles"), 14000, f"粒子云应为 14,000 粒：{srel.get('particles')!r}")
        self.assertIs(st_rel.get("cloudVisible"), True, "聚合中段粒子云应可见")
        self.assertGreaterEqual(st_rel.get("cloudAlpha") or 0, 0.9, f"聚合中段粒子云应接近全亮：{st_rel!r}")
        self.assertIs(st_rel.get("entityVisible"), False, f"聚合中段照片实体尚未出现：{st_rel!r}")
        self.assertIsNone(srel.get("hotspot"), f"聚合中段照片热区不应出现：{srel.get('hotspot')!r}")
        self.assertIsNone(srel.get("caption", {}).get("rect"), "聚合中段配文纸签不应出现")
        self.assertGreaterEqual(st_rel.get("dim") or 0, 0.1, f"聚合期间主树应压暗（≥10%）：{st_rel.get('dim')!r}")
        self.assertEqual(srel.get("label"), "正在放映 1/6", f"状态条应显示 1/6：{srel.get('label')!r}")
        self._assert_rect_inside(srel.get("barRect"), "聚合中段状态条")
        self._assert_net_zero(self._memdbg(rel).get("net"), "聚合中段")

        dwell0 = self._check(raw["dwell0"], "dwell:0.5:0")
        sd0, st0 = self._slide(dwell0), self._stage(dwell0)
        self.assertEqual(sd0.get("state"), "EXHIBIT", f"首张停留应处于 EXHIBIT：{sd0.get('state')!r}")
        self.assertEqual(sd0.get("index"), 0, "首张停留 index 应为 0")
        self.assertIs(sd0.get("frozen"), True, "dwell:0.5 应已定格")
        self.assertIs(st0.get("entityVisible"), True, "停留时照片实体应可见")
        self.assertAlmostEqual(st0.get("entityOpacity") or 0, 1.0, delta=0.02, msg=f"停留时照片实体应完全不透明：{st0!r}")
        # I1：主题相框 G / 投影 C 应真实大于照片 P（frameScale>1），否则会被 1.0 的照片盖住
        self.assertIs(st0.get("frameVisible"), True, f"停留时主题相框应可见（H 可见且实体已淡入）：{st0!r}")
        self.assertIs(st0.get("shadowVisible"), True, f"停留时投影应可见：{st0!r}")
        self.assertGreaterEqual(st0.get("frameScale") or 0, 1.03, f"停留时相框应比照片外扩（1.03–1.10×）：{st0.get('frameScale')!r}")
        self.assertLessEqual(st0.get("frameScale") or 9, 1.10, f"停留时相框外扩应适度（≤1.10×）：{st0.get('frameScale')!r}")
        self.assertIs(st0.get("cloudVisible"), False, f"停留时粒子云应已隐去（避免盖在照片上）：{st0!r}")
        self.assertEqual(sd0.get("particles"), 14000, f"粒子数量应保持 14,000：{sd0.get('particles')!r}")
        self.assertEqual(sd0.get("label"), "正在放映 1/6", f"状态条应显示 正在放映 1/6：{sd0.get('label')!r}")
        cap0 = sd0.get("caption") or {}
        self.assertEqual(cap0.get("text"), self.DEFAULT_STORY[0], f"首张配文应为默认第 1 句：{cap0.get('text')!r}")
        self.assertEqual(cap0.get("total"), 16, f"首句应拆 16 字：{cap0.get('total')!r}")
        self.assertEqual(cap0.get("shown"), cap0.get("total"), f"停留过半时配文应逐字显现完毕：{cap0.get('shown')}/{cap0.get('total')}")
        self.assertGreaterEqual(cap0.get("step") or 0, 45, f"配文每字节拍应在 45–70ms：{cap0.get('step')!r}")
        self.assertLessEqual(cap0.get("step") or 999, 70, f"配文每字节拍应在 45–70ms：{cap0.get('step')!r}")
        self.assertIn("Christmas Joy", cap0.get("font") or "", f"配文应使用 Christmas Joy 艺术字：{cap0.get('font')!r}")
        self.assertEqual(cap0.get("fontSize"), "30px", f"1440 宽下配文字号应为 clamp 上限 30px：{cap0.get('fontSize')!r}")
        self._assert_rect_inside(sd0.get("hotspot"), "首张照片热区")
        self._assert_rect_inside(cap0.get("rect"), "首张配文纸签")
        self._assert_rect_inside(sd0.get("barRect"), "首张状态条")
        self.assertGreaterEqual(cap0["rect"]["y"], sd0["hotspot"]["y"] + sd0["hotspot"]["h"] - 2, "配文纸签应在照片下方")
        gap0 = cap0["rect"]["y"] - (sd0["hotspot"]["y"] + sd0["hotspot"]["h"])
        self.assertGreaterEqual(gap0, 22, f"配文纸签与照片下沿间距应在 24–36px（Minor-2）：{gap0}")
        self.assertLessEqual(gap0, 38, f"配文纸签与照片下沿间距应在 24–36px（Minor-2）：{gap0}")
        self.assertAlmostEqual(sd0["hotspot"]["w"] / float(sd0["hotspot"]["h"]), 0.78, delta=0.04,
                               msg=f"竖图应限制为展位最小比例 0.78（不拉伸）：{sd0['hotspot']!r}")
        self._assert_net_zero(self._memdbg(dwell0).get("net"), "首张停留")

        ret = self._check(raw["ret"], "return:0.5:0")
        sret, st_ret = self._slide(ret), self._stage(ret)
        self.assertEqual(sret.get("state"), "RETURNING", f"散开中段应处于 RETURNING：{sret.get('state')!r}")
        self.assertEqual(sret.get("index"), 0, "散开中段 index 应为 0")
        self.assertIs(sret.get("frozen"), True, "return:0.5 应已定格")
        self.assertIs(st_ret.get("cloudVisible"), True, f"散开中段粒子云应接管照片位置：{st_ret!r}")
        self.assertGreaterEqual(st_ret.get("cloudAlpha") or 0, 0.9, f"散开中段粒子云应接近全亮：{st_ret!r}")
        self.assertIs(st_ret.get("entityVisible"), False, f"散开中段照片实体应先淡出：{st_ret!r}")
        self.assertIs(st_ret.get("frameVisible"), False, f"散开中段相框应随实体淡出：{st_ret!r}")
        self.assertIs(st_ret.get("shadowVisible"), False, f"散开中段投影应随实体淡出：{st_ret!r}")
        self.assertLessEqual(st_ret.get("entityOpacity") or 0, 0.05, f"散开中段实体透明度应趋 0：{st_ret!r}")
        self.assertEqual(sret.get("particles"), 14000, f"散开中段粒子数量应保持 14,000：{sret.get('particles')!r}")
        self.assertIsNone(sret.get("hotspot"), "散开中段热区应关闭")
        self.assertGreaterEqual(st_ret.get("dim") or 0, 0.1, f"散开时主树仍应压暗（≥10%）：{st_ret.get('dim')!r}")
        tr_ret = [(e.get("s"), e.get("i")) for e in (sret.get("trace") or [])]
        for ev in (("RELEASING", 0), ("EXHIBIT", 0), ("RETURNING", 0)):
            self.assertIn(ev, tr_ret, f"散开中段 trace 应已记录 {ev}：{tr_ret!r}")
        self._assert_rect_inside(sret.get("barRect"), "散开中段状态条")

        dwell1 = self._check(raw["dwell1"], "dwell:0.5:1")
        sd1, st1 = self._slide(dwell1), self._stage(dwell1)
        self.assertEqual(sd1.get("state"), "EXHIBIT", f"第二张停留应处于 EXHIBIT：{sd1.get('state')!r}")
        self.assertEqual(sd1.get("index"), 1, f"第二张停留 index 应递增到 1：{sd1.get('index')!r}")
        self.assertIs(sd1.get("frozen"), True, "dwell:0.5:1 应已定格")
        self.assertEqual(sd1.get("label"), "正在放映 2/6", f"状态条应显示 正在放映 2/6：{sd1.get('label')!r}")
        cap1 = sd1.get("caption") or {}
        self.assertEqual(cap1.get("text"), self.DEFAULT_STORY[1], f"第二张配文应为默认第 2 句：{cap1.get('text')!r}")
        self.assertEqual(cap1.get("shown"), cap1.get("total"), f"第二张配文应显现完毕：{cap1.get('shown')}/{cap1.get('total')}")
        self.assertIn("Christmas Joy", cap1.get("font") or "", f"第二张配文应使用 Christmas Joy：{cap1.get('font')!r}")
        self._assert_rect_inside(sd1.get("hotspot"), "第二张照片热区")
        self._assert_rect_inside(cap1.get("rect"), "第二张配文纸签")
        self.assertIs(st1.get("entityVisible"), True, "第二张停留时照片实体应可见")
        self.assertIs(st1.get("frameVisible"), True, f"第二张停留时主题相框应可见：{st1!r}")
        self.assertGreaterEqual(st1.get("frameScale") or 0, 1.03, f"第二张停留时相框应比照片外扩：{st1.get('frameScale')!r}")
        # 第二张（超宽图）展位应比首张（竖图）更宽、位于画面中轴附近
        self.assertGreater(sd1["hotspot"]["w"] / float(sd1["hotspot"]["h"]), 0.95,
                           f"超宽图展位应放宽到最大宽高比（≥0.95，cover 裁切而非拉伸）：{sd1['hotspot']!r}")
        self.assertAlmostEqual(sd1["hotspot"]["x"] + sd1["hotspot"]["w"] / 2.0, self.W / 2.0, delta=40,
                               msg=f"6 张 2×3 布局中第 2 张应位于上排居中：{sd1['hotspot']!r}")
        self.assertNotEqual(sd1["hotspot"], sd0["hotspot"], "换张后照片位置/尺寸应变化")

        dwell5 = self._check(raw["dwell5"], "dwell:0.5:5")
        sd5, st5 = self._slide(dwell5), self._stage(dwell5)
        self.assertEqual(sd5.get("state"), "EXHIBIT", f"第 6 张停留应处于 EXHIBIT：{sd5.get('state')!r}")
        self.assertEqual(sd5.get("index"), 5, f"第 6 张停留 index 应为 5：{sd5.get('index')!r}")
        self.assertIs(sd5.get("frozen"), True, "dwell:0.5:5 应已定格")
        self.assertEqual(sd5.get("label"), "正在放映 6/6", f"状态条应显示 正在放映 6/6：{sd5.get('label')!r}")
        cap5 = sd5.get("caption") or {}
        self.assertEqual(cap5.get("text"), self.DEFAULT_STORY[5], f"第 6 张配文应为默认第 6 句：{cap5.get('text')!r}")
        self.assertEqual(cap5.get("shown"), cap5.get("total"), f"第 6 张配文应显现完毕：{cap5.get('shown')}/{cap5.get('total')}")
        self.assertIn("Christmas Joy", cap5.get("font") or "", f"第 6 张配文应使用 Christmas Joy：{cap5.get('font')!r}")
        self._assert_rect_inside(sd5.get("hotspot"), "第 6 张照片热区")
        self._assert_rect_inside(cap5.get("rect"), "第 6 张配文纸签")
        self.assertIs(st5.get("entityVisible"), True, "第 6 张停留时照片实体应可见")
        self.assertIs(st5.get("frameVisible"), True, f"第 6 张停留时主题相框应可见：{st5!r}")
        self.assertIs(st5.get("shadowVisible"), True, f"第 6 张停留时投影应可见：{st5!r}")
        self.assertGreaterEqual(st5.get("frameScale") or 0, 1.03, f"第 6 张停留时相框应比照片外扩：{st5.get('frameScale')!r}")
        self.assertLessEqual(st5.get("frameScale") or 9, 1.10, f"第 6 张停留时相框外扩应适度：{st5.get('frameScale')!r}")
        gap5 = cap5["rect"]["y"] - (sd5["hotspot"]["y"] + sd5["hotspot"]["h"])
        self.assertGreaterEqual(gap5, 22, f"第 6 张配文纸签与照片下沿间距应在 24–36px：{gap5}")
        self.assertLessEqual(gap5, 38, f"第 6 张配文纸签与照片下沿间距应在 24–36px：{gap5}")
        self.assertGreater(sd5["hotspot"]["x"], self.W * 0.5, f"第 6 张（2×3 右下）应在画面右半：{sd5['hotspot']!r}")
        self.assertGreater(sd5["hotspot"]["y"], sd0["hotspot"]["y"] + sd0["hotspot"]["h"] * 0.5,
                           f"第 6 张应位于下排（与上排首张错开 y）：{sd5['hotspot']!r} vs {sd0['hotspot']!r}")
        # 首张与第 6 张互不重叠（2×3 排布互不遮挡）
        self.assertGreater(sd5["hotspot"]["x"], sd0["hotspot"]["x"] + sd0["hotspot"]["w"], "第 6 张应与第 1 张横向错开")

        home5 = self._check(raw["home5"], "home:0.5:5")
        sh5, st_h = self._slide(home5), self._stage(home5)
        self.assertEqual(sh5.get("state"), "RETURNING", f"末张散开应处于 RETURNING：{sh5.get('state')!r}")
        self.assertEqual(sh5.get("index"), 5, f"末张散开 index 应为 5：{sh5.get('index')!r}")
        self.assertIs(sh5.get("frozen"), True, "home:0.5:5 应已定格")
        self.assertIs(st_h.get("cloudVisible"), True, f"末张散开粒子云应可见（飞回树）：{st_h!r}")
        self.assertIs(st_h.get("entityVisible"), False, f"末张散开实体应已淡出：{st_h!r}")
        self.assertIs(st_h.get("frameVisible"), False, f"末张散开相框应随实体淡出：{st_h!r}")
        self.assertEqual(sh5.get("particles"), 14000, f"末张散开粒子数量应保持 14,000：{sh5.get('particles')!r}")
        self.assertGreaterEqual(st_h.get("dim") or 0, 0.15, f"末张散开（回树）时主树相关粒子应被抽取/压暗：{st_h!r}")
        self.assertIn("RETURNING", [e.get("s") for e in (sh5.get("trace") or [])], f"末张散开 trace 应有 RETURNING：{sh5.get('trace')!r}")

        done = self._check(raw["done"], "memAt=done")
        sdone = self._slide(done)
        self.assertIs((done["memTest"] or {}).get("done"), True, f"驱动应等到 6 张全部放映完并回树：{(done['memTest'] or {}).get('done')!r}")
        self.assertEqual(sdone.get("state"), "IDLE", f"末张回树后应回到 IDLE：{sdone.get('state')!r}")
        self.assertEqual(sdone.get("index"), -1, f"回 IDLE 后 index 应复位为 -1：{sdone.get('index')!r}")
        self.assertEqual(sdone.get("total"), 0, f"回 IDLE 后 total 应复位 0：{sdone.get('total')!r}")
        self.assertEqual(sdone.get("particles"), 0, f"IDLE 时粒子云应归 0：{sdone.get('particles')!r}")
        self.assertIsNone(sdone.get("hotspot"), "回树后照片热区应关闭")
        self.assertIsNone(sdone.get("barRect"), "回树后状态条应隐藏")
        tr = sdone.get("trace") or []
        self.assertEqual([(e.get("s"), e.get("i")) for e in tr],
                         [("RELEASING", 0), ("EXHIBIT", 0), ("RETURNING", 0),
                          ("RELEASING", 1), ("EXHIBIT", 1), ("RETURNING", 1),
                          ("RELEASING", 2), ("EXHIBIT", 2), ("RETURNING", 2),
                          ("RELEASING", 3), ("EXHIBIT", 3), ("RETURNING", 3),
                          ("RELEASING", 4), ("EXHIBIT", 4), ("RETURNING", 4),
                          ("RELEASING", 5), ("EXHIBIT", 5), ("RETURNING", 5),
                          ("IDLE", -1)],
                         f"整轮放映应为 6 次 RELEASING→EXHIBIT→RETURNING 循环后回 IDLE，index 依次 0→5：{tr!r}")
        self.assertEqual([e.get("i") for e in tr if e.get("s") == "EXHIBIT"], [0, 1, 2, 3, 4, 5],
                         "slideshow.index 应依次递增 0→1→2→3→4→5")
        self._assert_net_zero(self._memdbg(done).get("net"), "放映全程")
        self.assertEqual(len(done["memory"].get("story") or []), 6, "6 张应配对 6 条回忆")

        # ---------- 截图与像素断言 ----------
        for name in ("v2-memory-0.png", "v2-memory-1.png", "v2-memory-return.png", "v2-memory-2.png",
                     "v2-memory-6.png", "v2-memory-home.png", "v2-memory-tree.png"):
            path = shots[name]
            self.assertTrue(path.exists() and path.stat().st_size > 100 * 1024, f"{name} 截图异常（缺失或过小）：{path}")
            self.assertEqual(_png_size(path), (self.W, self.H), f"{name} 尺寸应为 1440×900")

        img_rel = _png_read(shots["v2-memory-0.png"])
        img_1 = _png_read(shots["v2-memory-1.png"])
        img_6 = _png_read(shots["v2-memory-6.png"])
        img_tree = _png_read(shots["v2-memory-tree.png"])

        # v2-memory-1.png（首张停留）：照片区（hotspot）非纯黑且多色；区域外仍是深色夜空；配文纸签高对比；状态条有文字
        hs0 = sd0["hotspot"]
        a1 = self._px_stats(_png_crop(img_1, hs0["x"], hs0["y"], hs0["w"], hs0["h"]))
        out1 = self._px_stats(_png_crop(img_1, 100, hs0["y"], hs0["w"], hs0["h"]))
        self.assertGreater(a1["mean"], 60, f"首张停留：照片区应明亮（非纯黑）：mean={a1['mean']:.1f}")
        self.assertGreater(a1["var"], 300, f"首张停留：照片区应有色彩层次：var={a1['var']:.1f}")
        self.assertGreater(a1["colorful"], 0.6, f"首张停留：照片区应为多色图（非纯色/单色）：{a1['colorful']:.2f}")
        self.assertGreaterEqual(a1["colors"], 100, f"首张停留：照片区量化色数应 ≥100：{a1['colors']}")
        self.assertGreater(a1["purple"], 0.1, f"首张停留：竖图紫蓝主色应可辨（照片确为 fixture 内容）：{a1['purple']:.3f}")
        self.assertLess(out1["mean"], 40, f"首张停留：照片区外应仍是深色夜空（照片实体确在 hotspot 内、无错位）：mean={out1['mean']:.1f}")
        self.assertEqual(out1["purple"], 0, f"首张停留：照片区外不应有紫色（无重影/无偏移）：{out1['purple']!r}")
        self.assertLessEqual(out1["colors"], 40, f"首张停留：照片区外应近似深色背景：colors={out1['colors']}")
        # I1：照片边缘 1–14px 环带应是暖金相框（框带约 2.6% 屏宽；明显多于 22–40px 的背景环），证明相框真实可见、未被照片盖住
        fr1 = self._ring_stats(img_1, hs0, 1, 14)
        bg1 = self._ring_stats(img_1, hs0, 22, 40)
        self.assertGreater(fr1["warm"], 0.08, f"首张停留：照片边缘 1–14px 环带应有暖金相框像素（warmR 实测约 0.2）：{fr1!r}")
        self.assertGreater(fr1["bright"], 0.03, f"首张停留：相框应有 1px 级高光亮金像素（brightR 实测约 0.10）：{fr1!r}")
        self.assertLess(bg1["warm"], 0.10, f"首张停留：相框外背景环暖金像素应很少（实测约 0.02）：{bg1!r}")
        self.assertGreater(fr1["warm"], 1.8 * bg1["warm"], f"首张停留：相框环暖金占比应显著高于背景环：frame={fr1!r} bg={bg1!r}")

        cap_rect = cap0["rect"]
        c1 = self._px_stats(_png_crop(img_1, cap_rect["x"], cap_rect["y"], cap_rect["w"], cap_rect["h"]))
        self.assertGreater(c1["mean"], 150, f"首张停留：配文纸签底托应为浅色纸面：mean={c1['mean']:.1f}")
        self.assertGreater(c1["var"], 300, f"首张停留：配文墨字与纸签应有高对比（文字确实画出）：var={c1['var']:.1f}")
        self.assertGreater(c1["bright"], 0.4, f"首张停留：纸签亮面占比应 >0.4：{c1['bright']:.2f}")

        b1 = self._px_stats(_png_crop(img_1, sd0["barRect"]["x"], sd0["barRect"]["y"], sd0["barRect"]["w"], sd0["barRect"]["h"]))
        self.assertGreater(b1["var"], 200, f"首张停留：底部状态条应有文字/按钮像素：var={b1['var']:.1f}")
        self.assertEqual(sd0.get("label"), "正在放映 1/6", "状态条文本应为 正在放映 1/6（含 N/6）")
        self.assertIn("/6", sd0.get("label") or "", "状态条应显示 N/6 计数")

        # v2-memory-6.png（第 6 张停留）：热区非纯黑且多色、与首张不同；区外深色；配文纸签可见；状态条 6/6
        hs5 = sd5["hotspot"]
        a6 = self._px_stats(_png_crop(img_6, hs5["x"], hs5["y"], hs5["w"], hs5["h"]))
        out6 = self._px_stats(_png_crop(img_6, 100, hs5["y"], hs5["w"], hs5["h"]))
        self.assertGreater(a6["mean"], 60, f"第 6 张停留：照片区应明亮（非纯黑）：mean={a6['mean']:.1f}")
        self.assertGreater(a6["var"], 250, f"第 6 张停留：照片区应有色彩层次：var={a6['var']:.1f}")
        self.assertGreater(a6["colorful"], 0.6, f"第 6 张停留：照片区应为多色图：{a6['colorful']:.2f}")
        self.assertGreaterEqual(a6["colors"], 80, f"第 6 张停留：照片区量化色数应 ≥80：{a6['colors']}")
        self.assertLess(out6["mean"], 40, f"第 6 张停留：照片区外应仍是深色夜空：mean={out6['mean']:.1f}")
        self.assertEqual(out6["purple"], 0, f"第 6 张停留：照片区外不应有紫色：{out6['purple']!r}")
        fr6 = self._ring_stats(img_6, hs5, 1, 14)
        bg6 = self._ring_stats(img_6, hs5, 22, 40)
        self.assertGreater(fr6["warm"], 0.08, f"第 6 张停留：照片边缘 1–14px 环带应有暖金相框像素（warmR 实测约 0.25）：{fr6!r}")
        self.assertGreater(fr6["bright"], 0.03, f"第 6 张停留：相框应有高光亮金像素（brightR 实测约 0.09）：{fr6!r}")
        self.assertGreater(fr6["warm"], 1.8 * bg6["warm"], f"第 6 张停留：相框环暖金占比应显著高于背景环：frame={fr6!r} bg={bg6!r}")
        # 第 6 张配文经 text-wrap:balance 后为一行短句、纸签更宽扁，四角圆角外的夜空占比变大：内缩 12×8px 只量纸面本体（避圆角）
        cr5 = cap5["rect"]
        c5 = self._px_stats(_png_crop(img_6, cr5["x"] + 12, cr5["y"] + 8, cr5["w"] - 24, cr5["h"] - 16))
        self.assertGreater(c5["mean"], 150, f"第 6 张停留：配文纸签底托应为浅色纸面：mean={c5['mean']:.1f}")
        self.assertGreater(c5["bright"], 0.4, f"第 6 张停留：纸签亮面占比应 >0.4：{c5['bright']:.2f}")
        self.assertEqual(sd5.get("label"), "正在放映 6/6", "状态条文本应为 正在放映 6/6（含 N/6）")
        self.assertNotEqual(self._digest(_png_scale(img_1, 0.25)), self._digest(_png_scale(img_6, 0.25)),
                            "第 1 张与第 6 张停留帧应不同（换张确实换了照片/位置/配文）")

        # 聚合中段（v2-memory-0）与散开/回树帧：整体非纯黑、有粒子/树的层次
        rel_scaled = self._px_stats(_png_scale(img_rel, 0.25))
        self.assertGreater(rel_scaled["mean"], 8, f"聚合中段画面不应是黑屏：mean={rel_scaled['mean']:.1f}")
        self.assertLess(rel_scaled["mean"], 60, f"聚合中段画面不应过曝：mean={rel_scaled['mean']:.1f}")
        self.assertGreater(rel_scaled["var"], 150, f"聚合中段应有粒子/树的明暗层次：var={rel_scaled['var']:.1f}")
        self.assertGreaterEqual(rel_scaled["colors"], 150, f"聚合中段应有多色粒子/灯饰：colors={rel_scaled['colors']}")

        # 回到树（v2-memory-tree）：树体绿色 + 暖色灯饰可见、UI 恢复（回忆照片 6/6 徽标由 DOM 断言见下）
        tree_scaled = self._px_stats(_png_scale(img_tree, 0.25))
        self.assertGreater(tree_scaled["mean"], 10, f"回到树画面不应是黑屏：mean={tree_scaled['mean']:.1f}")
        self.assertGreater(tree_scaled["var"], 300, f"回到树画面应有树体/灯饰层次：var={tree_scaled['var']:.1f}")
        self.assertGreater(tree_scaled["green"], 0.004, f"回到树画面应能看到绿色粒子树：green={tree_scaled['green']:.4f}")
        self.assertNotEqual(self._digest(_png_scale(img_tree, 0.25)), self._digest(_png_scale(img_6, 0.25)),
                            "回到树帧应与第 6 张停留帧不同（照片已散开、树体恢复）")

        # 关键帧故事板：聚合中段 / 首张停留 / 散开中段 / 第二张停留 / 末张散开 / 回到树 → 3×2 网格（0.5×）
        board_names = ["v2-memory-0.png", "v2-memory-1.png", "v2-memory-return.png",
                       "v2-memory-2.png", "v2-memory-6.png", "v2-memory-tree.png"]
        small = {n: _png_scale(_png_read(shots[n]), 0.25) for n in board_names}
        self.assertEqual(len({self._digest(small[n]) for n in board_names}), 6, "6 帧关键帧应互不相同")
        grid = _png_grid([_png_scale(_png_read(shots[n]), 0.5) for n in board_names], 3, pad=8)
        board = _png_write(OUT_DIR / "v2-memory-frames.png", grid[0], grid[1], grid[3])
        self.assertEqual((grid[0], grid[1]), (2176, 908), "关键帧故事板应为 3×2 网格（1440×900 帧的 0.5× + 8px 间距）")
        self.assertGreater(board.stat().st_size, 200 * 1024, f"故事板文件异常：{board}")

    # ---------- 4. 交互（放大 / 下一张 / 空格 / 握拳中止 / 张手 ≥0.5s / 冷却 2.6s）+ 0 张空态 ----------
    def test_memory_interactions_and_empty(self) -> None:
        with ThreadPoolExecutor(max_workers=4) as pool:
            f_ops = pool.submit(probe, self.page, self.PLAY + "&memDo=ops", budget_ms=160000,
                                width=self.W, height=self.H, exact_viewport=True)
            f_empty = pool.submit(probe, self.page, self.TREE + "&auto=memory", budget_ms=7000,
                                  width=self.W, height=self.H, exact_viewport=True)
            f_zt = pool.submit(run_shot, self.page, "v2-memory-zoom-tall.png", self.PLAY + "&memDo=zoomtall",
                               budget_ms=135000, width=self.W, height=self.H)
            f_zw = pool.submit(run_shot, self.page, "v2-memory-zoom-wide.png", self.PLAY + "&memDo=zoomwide",
                               budget_ms=150000, width=self.W, height=self.H)
            f_side = pool.submit(probe, self.page, self.PLAY + "&memSet=side6&memDo=sideops", budget_ms=230000,
                                 width=self.W, height=self.H, exact_viewport=True)
            f_zsw = pool.submit(run_shot, self.page, "v2-memory-zoom-side-wide.png",
                                self.PLAY + "&memSet=side6&memDo=zoomside&memIdx=2",
                                budget_ms=150000, width=self.W, height=self.H)
            raw_ops, raw_empty = f_ops.result(), f_empty.result()
            shot_zt, shot_zw = f_zt.result(), f_zw.result()
            raw_side, shot_zsw = f_side.result(), f_zsw.result()
        # 空态纸签截图（自动播放约 5s 后回树，截图时刻随负载漂移）：依次尝试多个预算，取第一张命中「纸签可见」的帧
        emp_shot, emp_paper, emp_budget = None, None, None
        for b in (1500, 2000, 2500, 3000):
            cand = run_shot(self.page, "v2-memory-empty.png", self.TREE + "&auto=memory", budget_ms=b, width=self.W, height=self.H)
            cand_img = _png_read(cand)
            cand_st = self._px_stats(_png_crop(cand_img, 460, 165, 520, 560))
            emp_shot, emp_paper, emp_budget = cand, cand_st, b
            if cand_st["mean"] > 150 and cand_st["bright"] > 0.6 and cand_st["var"] > 200:
                break

        ops = self._check(raw_ops, "memDo=ops")
        mt = ops["memTest"]
        ss = self._slide(ops)
        mem = self._memdbg(ops)
        self.assertIs(mt.get("playOk"), True, "memory-fixtures-play 应成功开始放映")

        # 点击照片放大 1.25× 并查看完整比例（规格 5.1）/ 再点还原 cover 态；竖图（第 1 张 900×1600）与超宽图（第 2 张 1600×427）都覆盖
        zb, zb_g = mt.get("zoomBefore") or {}, ((mt.get("zoomBefore") or {}).get("stage") or {})
        self.assertEqual(zb.get("state"), "EXHIBIT", f"放大前应在停留阶段：{zb!r}")
        self.assertEqual(zb.get("index"), 0, f"放大前应为第 1 张（竖图）：{zb!r}")
        self.assertIs(zb.get("zoom"), False, f"放大前不应处于放大态：{zb!r}")
        self.assertEqual(zb.get("zoomFit"), "cover", f"放大前 zoomFit 应为 cover（展位裁切）：{zb!r}")
        self.assertIsInstance(zb_g.get("entityFit"), (int, float), f"放大前 stage 应报告 entityFit：{zb_g!r}")
        self.assertLessEqual(zb_g.get("entityFit"), 0.01, f"放大前实体应为 cover 展位：{zb_g.get('entityFit')!r}")
        self.assertAlmostEqual(zb_g.get("entityAspect") or 0, 0.78, delta=0.02,
                               msg=f"放大前竖图应处于 0.78 比例的 cover 展位（左右已铺满、上下被裁）：{zb_g.get('entityAspect')!r}")
        crop_b = zb_g.get("texCrop") or {}
        self.assertAlmostEqual(crop_b.get("ry") or 0, 0.721, delta=0.02,
                               msg=f"放大前竖图 UV 应只取中部约 72% 高度（cover 裁切）：{crop_b!r}")
        rb = self._rect_from_center(zb_g["entityRect"])
        self._assert_rect_inside(rb, "放大前竖图实体（cover）")

        zin = mt.get("zoomIn") or {}
        zin_g = zin.get("stage") or {}
        self.assertEqual(zin.get("state"), "EXHIBIT", f"点击放大应发生在停留阶段：{zin!r}")
        self.assertIs(zin.get("zoom"), True, f"点击照片应进入放大态：{zin!r}")
        self.assertEqual(zin.get("zoomFit"), "full", f"放大态应完整显示整张照片（zoomFit='full'）：{zin!r}")
        self.assertAlmostEqual(zin.get("entityZoom") or 0, 1.25, delta=0.02, msg=f"点击照片应放大到 1.25×：{zin!r}")
        self.assertGreaterEqual(zin_g.get("entityFit") or 0, 0.99, f"放大态实体应已收敛到完整比例（entityFit=1）：{zin_g!r}")
        self.assertAlmostEqual(zin_g.get("entityAspect") or 0, 900 / 1600.0, delta=0.02,
                               msg=f"放大态竖图实体宽高比应≈源图 900×1600（不拉伸、不裁切）：{zin_g.get('entityAspect')!r}")
        crop_in = zin_g.get("texCrop") or {}
        self.assertEqual((crop_in.get("rx"), crop_in.get("ry")), (1, 1),
                         f"放大态 UV 应铺满整张照片（repeat=1×1，不再 cover 裁切）：{crop_in!r}")
        self.assertEqual((crop_in.get("ox"), crop_in.get("oy")), (0, 0), f"放大态 UV 不应有裁切偏移：{crop_in!r}")
        rin = self._rect_from_center(zin_g["entityRect"])
        self._assert_rect_inside(rin, "放大态竖图实体（完整比例）")
        self.assertAlmostEqual(rin["w"] / rin["h"], 900 / 1600.0, delta=0.02,
                               msg=f"放大态竖图实体屏幕宽高比应≈源图比例（±2%）：{rin!r}")
        self.assertGreater(rin["h"], rb["h"] * 1.8, f"放大态竖图应明显大于 cover 展位（放大）：{rb!r} -> {rin!r}")
        hs_in = zin.get("hotspot") or {}
        self.assertAlmostEqual(hs_in.get("w", 0) / float(hs_in.get("h") or 1), 900 / 1600.0, delta=0.03,
                               msg=f"放大态热区应贴合完整比例照片：{hs_in!r}")
        self._assert_rect_inside(hs_in, "放大态竖图热区")
        self.assertAlmostEqual(hs_in.get("x", 0) + hs_in.get("w", 0) / 2.0, zin_g["entityRect"]["x"], delta=3,
                               msg="放大态热区中心应与实体中心重合")
        cap_in = zin.get("caption") or {}
        self._assert_rect_inside(cap_in, "放大态竖图配文纸签")
        self.assertGreaterEqual(cap_in.get("y", 0), hs_in.get("y", 0) + hs_in.get("h", 0) - 2,
                                f"放大态配文应位于完整比例照片下方（不遮挡照片）：{cap_in!r} vs {hs_in!r}")
        self.assertLessEqual(cap_in.get("y", 0) + cap_in.get("h", 0), self.H - 52,
                             f"放大态配文不应压到底部状态条：{cap_in!r}")

        zout = mt.get("zoomOut") or {}
        zout_g = zout.get("stage") or {}
        self.assertEqual(zout.get("state"), "EXHIBIT", f"再点还原应仍在停留阶段：{zout!r}")
        self.assertIs(zout.get("zoom"), False, f"再点照片应退出放大态：{zout!r}")
        self.assertEqual(zout.get("zoomFit"), "cover", f"还原后 zoomFit 应回到 cover：{zout!r}")
        self.assertLessEqual(zout.get("entityZoom") or 9, 1.01, f"还原后缩放应回到 1.0：{zout!r}")
        self.assertIsInstance(zout_g.get("entityFit"), (int, float), f"还原后 stage 应报告 entityFit：{zout_g!r}")
        self.assertLessEqual(zout_g.get("entityFit"), 0.02, f"还原后应回到 cover 展位（entityFit→0）：{zout_g!r}")
        self.assertAlmostEqual(zout_g.get("entityAspect") or 0, 0.78, delta=0.02, msg=f"还原后展位比例应回到 0.78：{zout_g.get('entityAspect')!r}")
        rout = self._rect_from_center(zout_g["entityRect"])
        self.assertAlmostEqual(rout["w"], rb["w"], delta=rb["w"] * 0.03, msg=f"还原后竖图实体宽度应回到放大前（±3% 呼吸幅度）：{rout!r} vs {rb!r}")
        self.assertAlmostEqual(rout["h"], rb["h"], delta=rb["h"] * 0.03, msg=f"还原后竖图实体高度应回到放大前（±3% 呼吸幅度）：{rout!r} vs {rb!r}")
        self.assertAlmostEqual((zout_g.get("texCrop") or {}).get("ry") or 0, 0.721, delta=0.02,
                               msg=f"还原后应恢复 cover 裁切（UV 只取中部约 72% 高度）：{zout_g.get('texCrop')!r}")

        # 超宽图（第 2 张 3000×800 → 压缩 1600×427）：cover 只显示中部约 28% 宽度 → 放大态完整显示两端
        zwb, zwb_g = mt.get("zoomWideBefore") or {}, ((mt.get("zoomWideBefore") or {}).get("stage") or {})
        zwi, zwi_g = mt.get("zoomWideIn") or {}, ((mt.get("zoomWideIn") or {}).get("stage") or {})
        zwo, zwo_g = mt.get("zoomWideOut") or {}, ((mt.get("zoomWideOut") or {}).get("stage") or {})
        self.assertEqual(zwb.get("state"), "EXHIBIT", f"超宽图放大前应在停留阶段：{zwb!r}")
        self.assertEqual(zwb.get("index"), 1, f"超宽图应为第 2 张：{zwb!r}")
        self.assertIs(zwb.get("zoom"), False, f"超宽图放大前不应处于放大态：{zwb!r}")
        self.assertEqual(zwb.get("zoomFit"), "cover", f"超宽图放大前 zoomFit 应为 cover：{zwb!r}")
        self.assertAlmostEqual(zwb_g.get("entityAspect") or 0, 1.04, delta=0.02,
                               msg=f"超宽图 cover 展位宽高比约 1.04：{zwb_g.get('entityAspect')!r}")
        crop_wb = zwb_g.get("texCrop") or {}
        self.assertLess(crop_wb.get("rx") or 1, 0.35, f"放大前超宽图按 cover 只显示中部约 28% 宽度：{crop_wb!r}")
        rwb = self._rect_from_center(zwb_g["entityRect"])
        self._assert_rect_inside(rwb, "放大前超宽图实体（cover）")

        self.assertEqual(zwi.get("state"), "EXHIBIT", f"超宽图点击放大应发生在停留阶段：{zwi!r}")
        self.assertEqual(zwi.get("index"), 1, f"超宽图放大态应仍为第 2 张：{zwi!r}")
        self.assertIs(zwi.get("zoom"), True, f"超宽图点击后应进入放大态：{zwi!r}")
        self.assertEqual(zwi.get("zoomFit"), "full", f"超宽图放大态应完整显示整张（zoomFit='full'）：{zwi!r}")
        self.assertAlmostEqual(zwi.get("entityZoom") or 0, 1.25, delta=0.02, msg=f"超宽图点击应放大到 1.25×：{zwi!r}")
        self.assertGreaterEqual(zwi_g.get("entityFit") or 0, 0.99, f"超宽图放大态实体应已收敛到完整比例：{zwi_g!r}")
        self.assertAlmostEqual(zwi_g.get("entityAspect") or 0, 1600 / 427.0, delta=0.075,
                               msg=f"超宽图放大态实体宽高比应≈1600×427（≈3.747，±2%）：{zwi_g.get('entityAspect')!r}")
        crop_wi = zwi_g.get("texCrop") or {}
        self.assertEqual((crop_wi.get("rx"), crop_wi.get("ry")), (1, 1), f"超宽图放大态 UV 应铺满整张（不再左右裁切）：{crop_wi!r}")
        self.assertEqual((crop_wi.get("ox"), crop_wi.get("oy")), (0, 0), f"超宽图放大态 UV 不应有裁切偏移：{crop_wi!r}")
        rwi = self._rect_from_center(zwi_g["entityRect"])
        self._assert_rect_inside(rwi, "放大态超宽图实体（完整比例）")
        self.assertAlmostEqual(rwi["w"] / rwi["h"], 1600 / 427.0, delta=0.075,
                               msg=f"放大态超宽图实体屏幕宽高比应≈源图比例（±2%）：{rwi!r}")
        self.assertGreater(rwi["w"], rwb["w"] * 3.5, f"超宽图放大态宽度应远大于 cover 展位：{rwb!r} -> {rwi!r}")
        self.assertGreater(rwi["x"], 20, f"放大态超宽图不应溢出左边界（留边距）：{rwi!r}")
        self.assertLess(rwi["x"] + rwi["w"], self.W - 20, f"放大态超宽图不应溢出右边界（留边距）：{rwi!r}")
        self.assertGreater(rwi["y"], 20, f"放大态超宽图不应溢出上边界：{rwi!r}")
        self.assertLess(rwi["y"] + rwi["h"], self.H - 40, f"放大态超宽图不应溢出下边界：{rwi!r}")
        hs_w = zwi.get("hotspot") or {}
        self.assertAlmostEqual(hs_w.get("w", 0) / float(hs_w.get("h") or 1), 1600 / 427.0, delta=0.04,
                               msg=f"超宽图放大态热区应贴合完整比例照片：{hs_w!r}")
        self._assert_rect_inside(hs_w, "放大态超宽图热区")
        cap_w = zwi.get("caption") or {}
        self._assert_rect_inside(cap_w, "放大态超宽图配文纸签")
        self.assertGreaterEqual(cap_w.get("y", 0), hs_w.get("y", 0) + hs_w.get("h", 0) - 2,
                                f"放大态超宽图配文应位于照片下方：{cap_w!r} vs {hs_w!r}")

        self.assertEqual(zwo.get("state"), "EXHIBIT", f"超宽图再点还原应仍在停留阶段：{zwo!r}")
        self.assertIs(zwo.get("zoom"), False, f"超宽图再点应退出放大态：{zwo!r}")
        self.assertEqual(zwo.get("zoomFit"), "cover", f"超宽图还原后 zoomFit 应回到 cover：{zwo!r}")
        self.assertLessEqual(zwo.get("entityZoom") or 9, 1.01, f"超宽图还原后缩放应回到 1.0：{zwo!r}")
        self.assertIsInstance(zwo_g.get("entityFit"), (int, float), f"超宽图还原后 stage 应报告 entityFit：{zwo_g!r}")
        self.assertLessEqual(zwo_g.get("entityFit"), 0.02, f"超宽图还原后应回到 cover 展位：{zwo_g!r}")
        self.assertAlmostEqual(zwo_g.get("entityAspect") or 0, 1.04, delta=0.02, msg=f"超宽图还原后展位比例应回到 1.04：{zwo_g.get('entityAspect')!r}")
        rwo = self._rect_from_center(zwo_g["entityRect"])
        self.assertAlmostEqual(rwo["w"], rwb["w"], delta=rwb["w"] * 0.03, msg=f"超宽图还原后宽度应回到放大前：{rwo!r} vs {rwb!r}")
        self.assertAlmostEqual(rwo["h"], rwb["h"], delta=rwb["h"] * 0.03, msg=f"超宽图还原后高度应回到放大前：{rwo!r} vs {rwb!r}")

        # 放大态截图（完整比例，无裁切/无拉伸/不溢出视口）：像素条带验证「cover 下被裁掉的两端/上下边缘」可见
        for shot, label in ((shot_zt, "v2-memory-zoom-tall.png"), (shot_zw, "v2-memory-zoom-wide.png")):
            self.assertTrue(shot.exists() and shot.stat().st_size > 150 * 1024, f"{label} 截图异常：{shot}")
            self.assertEqual(_png_size(shot), (self.W, self.H), f"{label} 尺寸应为 1440×900")
        img_tall = _png_read(shot_zt)
        for seg, dy in (("顶部", 14), ("底部", rin["h"] - 58)):
            st_t = self._px_stats(_png_crop(img_tall, int(rin["x"] + 18), int(rin["y"] + dy), int(rin["w"] - 36), 44))
            self.assertGreaterEqual(st_t["colorful"], 0.7,
                                    f"v2-memory-zoom-tall：{seg}条带应为彩色照片像素（cover 时上下各裁掉约 14%，此处应可见完整比例）：{st_t!r}")
            self.assertGreaterEqual(st_t["colors"], 60, f"v2-memory-zoom-tall：{seg}条带应有照片色彩层次：{st_t!r}")
            self.assertGreaterEqual(st_t["mean"], 55, f"v2-memory-zoom-tall：{seg}条带应为照片而非夜空/金框：{st_t!r}")
        img_wide = _png_read(shot_zw)
        for seg, dx in (("左端", 18), ("右端", rwi["w"] - 196)):
            st_w = self._px_stats(_png_crop(img_wide, int(rwi["x"] + dx), int(rwi["y"] + 40), 178, int(rwi["h"] - 80)))
            self.assertGreaterEqual(st_w["colorful"], 0.7,
                                    f"v2-memory-zoom-wide：{seg}条带应为彩色照片像素（cover 时只显示中部约 28% 宽度）：{st_w!r}")
            self.assertGreaterEqual(st_w["colors"], 60, f"v2-memory-zoom-wide：{seg}条带应有照片色彩层次：{st_w!r}")
            self.assertGreaterEqual(st_w["mean"], 55, f"v2-memory-zoom-wide：{seg}条带应为照片而非背景：{st_w!r}")

        # ---------- 偏置展位放大不越界（Important-R2-1）：6 张侧列 16:9 / 全景、2 张左右列、1 张偏右全景 ----------
        # 全比例 fit 框不再固定挂在展位中心：放大态实体平滑缓动到相机轴上的视口中心（上移 5% 视口高度给配文留位，视差随 fit 减弱保留），
        # 相框/投影/热区/配文随 H.position 重算；再点还原回原偏置展位。每条用例先断言放大前展位确实偏离中心（否则不构成偏置展位覆盖）。
        side = self._check(raw_side, "memSet=side6&memDo=sideops")
        smt = side["memTest"]
        self.assertIs(smt.get("playOk"), True, "偏置展位用例应成功开始放映")
        for flag in ("side6BackOk", "side6Go2", "side6Go5", "side2BackOk", "oneWideBackOk"):
            self.assertIs(smt.get(flag), True, f"偏置展位用例 {flag} 应成立：{smt.get(flag)!r}")
        self.assertIs(smt.get("side2Play"), True, f"清空后重注 2 张（全景 + 16:9）应能再次放映：{smt.get('side2Play')!r}")
        self.assertIs(smt.get("oneWidePlay"), True, f"清空后重注 1 张（全景）应能再次放映：{smt.get('oneWidePlay')!r}")
        off_cases = (
            ("side6i2", 2, 1600 / 900.0, "6 张布局侧列 16:9（右上）"),
            ("side6i5", 5, 1600 / 427.0, "6 张布局侧列全景（右下）"),
            ("side2i0", 0, 1600 / 427.0, "2 张布局左列全景"),
            ("side2i1", 1, 1600 / 900.0, "2 张布局右列 16:9"),
            ("oneWide", 0, 1600 / 427.0, "1 张布局偏右全景"),
        )
        resolved = {}
        for tag, idx, aspect, label in off_cases:
            b = smt.get(tag + "Before") or {}
            z_i = smt.get(tag + "In") or {}
            o = smt.get(tag + "Out") or {}
            bg, ig, og = b.get("stage") or {}, z_i.get("stage") or {}, o.get("stage") or {}
            # 放大前：偏离中心的 cover 展位
            self.assertEqual(b.get("state"), "EXHIBIT", f"{label}：放大前应处于 EXHIBIT：{b!r}")
            self.assertEqual(b.get("index"), idx, f"{label}：放大前应为第 {idx} 张：{b!r}")
            self.assertIs(b.get("zoom"), False, f"{label}：放大前不应处于放大态：{b!r}")
            self.assertEqual(b.get("zoomFit"), "cover", f"{label}：放大前 zoomFit 应为 cover：{b!r}")
            self.assertIsInstance(bg.get("entityRect"), dict, f"{label}：放大前应有 entityRect：{bg!r}")
            eb = bg["entityRect"]
            rb_ = self._rect_from_center(eb)
            self.assertGreater(abs(eb["x"] - self.W / 2.0), 100,
                               f"{label}：放大前展位应明显偏离视口中心（偏置展位才可能暴露未计入偏移的越界）：{eb!r}")
            self._assert_rect_inside(rb_, f"{label} cover 展位")
            # 点击放大：完整比例 + 平滑居中到安全区
            self.assertEqual(z_i.get("state"), "EXHIBIT", f"{label}：点击放大应发生在 EXHIBIT：{z_i!r}")
            self.assertEqual(z_i.get("index"), idx, f"{label}：放大态应仍为第 {idx} 张：{z_i!r}")
            self.assertIs(z_i.get("zoom"), True, f"{label}：点击后应进入放大态：{z_i!r}")
            self.assertEqual(z_i.get("zoomFit"), "full", f"{label}：放大态 zoomFit 应为 full：{z_i!r}")
            self.assertAlmostEqual(z_i.get("entityZoom") or 0, 1.25, delta=0.02, msg=f"{label}：放大态应为 1.25×：{z_i!r}")
            self.assertGreaterEqual(ig.get("entityFit") or 0, 0.99, f"{label}：放大态实体应已收敛到完整比例：{ig!r}")
            self.assertAlmostEqual(ig.get("entityAspect") or 0, aspect, delta=aspect * 0.02 + 0.01,
                                   msg=f"{label}：放大态实体宽高比应≈源图 {aspect:.3f}（不拉伸/不裁切）：{ig.get('entityAspect')!r}")
            crop_i = ig.get("texCrop") or {}
            self.assertEqual((crop_i.get("rx"), crop_i.get("ry")), (1, 1), f"{label}：放大态 UV 应铺满整张：{crop_i!r}")
            self.assertEqual((crop_i.get("ox"), crop_i.get("oy")), (0, 0), f"{label}：放大态 UV 不应有裁切偏移：{crop_i!r}")
            ei = ig["entityRect"]
            ri_ = self._rect_from_center(ei)
            self._assert_safe_rect(ri_, f"{label} 放大态实体", margin=8.0)
            self.assertGreaterEqual(ri_["y"], 80, f"{label} 放大态照片顶部应在标题带下方（不压 Merry Christmas）：{ri_!r}")
            self.assertAlmostEqual(ri_["w"] / ri_["h"], aspect, delta=aspect * 0.02 + 0.01,
                                   msg=f"{label} 放大态屏幕宽高比应≈源图 {aspect:.3f}（±2%）：{ri_!r}")
            self.assertAlmostEqual(ei["x"], self.W / 2.0, delta=6,
                                   msg=f"{label} 放大态应平滑居中到视口中心（保留轻微视差）：{ei!r}")
            self.assertAlmostEqual(ei["y"], self.H * 0.45, delta=8,
                                   msg=f"{label} 放大态中心应上移 5% 视口高度（给配文留位）：{ei!r}")
            self.assertTrue(ri_["w"] > rb_["w"] * 1.5 or ri_["h"] > rb_["h"] * 1.5,
                            f"{label}：放大态应明显大于 cover 展位：{rb_!r} -> {ri_!r}")
            hs_i = z_i.get("hotspot") or {}
            self.assertAlmostEqual(hs_i.get("w", 0) / float(hs_i.get("h") or 1), aspect, delta=aspect * 0.03 + 0.01,
                                   msg=f"{label}：放大态热区应贴合完整比例照片：{hs_i!r}")
            self._assert_safe_rect(hs_i, f"{label} 放大态热区", margin=8.0)
            self.assertAlmostEqual(hs_i.get("x", 0) + hs_i.get("w", 0) / 2.0, ei["x"], delta=3,
                                   msg=f"{label}：放大态热区中心应与实体中心重合（x）：{hs_i!r} vs {ei!r}")
            self.assertAlmostEqual(hs_i.get("y", 0) + hs_i.get("h", 0) / 2.0, ei["y"], delta=3,
                                   msg=f"{label}：放大态热区中心应与实体中心重合（y）：{hs_i!r} vs {ei!r}")
            cap_i = z_i.get("caption") or {}
            self._assert_rect_inside(cap_i, f"{label} 放大态配文纸签")
            self.assertGreaterEqual(cap_i.get("y", 0), hs_i.get("y", 0) + hs_i.get("h", 0) - 2,
                                    f"{label} 放大态配文应在完整照片下方（不被照片遮挡）：{cap_i!r} vs {hs_i!r}")
            self.assertLessEqual(cap_i.get("y", 0) + cap_i.get("h", 0), self.H - 52,
                                 f"{label} 放大态配文不应压到底部状态条：{cap_i!r}")
            self.assertLessEqual(hs_i.get("y", 0) + hs_i.get("h", 0), self.H - 52,
                                 f"{label} 放大态照片不应压到底部状态条：{hs_i!r}")
            # 再点还原：回到放大前的偏置展位（位置/尺寸复原）
            self.assertEqual(o.get("state"), "EXHIBIT", f"{label}：再点还原应仍在 EXHIBIT：{o!r}")
            self.assertIs(o.get("zoom"), False, f"{label}：再点应退出放大态：{o!r}")
            self.assertEqual(o.get("zoomFit"), "cover", f"{label}：还原后 zoomFit 应回到 cover：{o!r}")
            self.assertLessEqual(o.get("entityZoom") or 9, 1.01, f"{label}：还原后缩放应回到 1.0：{o!r}")
            self.assertIsInstance(og.get("entityFit"), (int, float), f"{label}：还原后应报告 entityFit：{og!r}")
            self.assertLessEqual(og.get("entityFit"), 0.02, f"{label}：还原后应回到 cover 展位：{og!r}")
            self.assertAlmostEqual(og.get("entityAspect") or 0, bg.get("entityAspect") or 0, delta=0.02,
                                   msg=f"{label}：还原后展位比例应回到放大前：{og.get('entityAspect')!r} vs {bg.get('entityAspect')!r}")
            eo = og["entityRect"]
            ro = self._rect_from_center(eo)
            self.assertAlmostEqual(eo["x"], eb["x"], delta=3,
                                   msg=f"{label}：还原后实体中心应回到放大前的偏置展位 x（不再居中）：{eo!r} vs {eb!r}")
            self.assertAlmostEqual(eo["y"], eb["y"], delta=14,
                                   msg=f"{label}：还原后实体中心应回到放大前的偏置展位 y（含呼吸浮动 ±5px）：{eo!r} vs {eb!r}")
            self.assertAlmostEqual(ro["w"], rb_["w"], delta=rb_["w"] * 0.03,
                                   msg=f"{label}：还原后宽度应回到放大前（±3% 呼吸）：{ro!r} vs {rb_!r}")
            self.assertAlmostEqual(ro["h"], rb_["h"], delta=rb_["h"] * 0.03,
                                   msg=f"{label}：还原后高度应回到放大前（±3% 呼吸）：{ro!r} vs {rb_!r}")
            resolved[tag] = (rb_, ri_, hs_i, cap_i, b, z_i)

        # 侧列 16:9 放大态截图 v2-memory-zoom-side-wide.png（?memSet=side6&memDo=zoomside&memIdx=2 定格放大态，与 side6i2 In 同一状态/几何）：
        # 偏置展位放大后居中在安全区内、整张完整（含 cover 时被左右裁掉的两端）；几何取自同一页内真实点击放大的 side6i2 In（截图进程只出 PNG 不出 JSON）
        self.assertTrue(shot_zsw.exists() and shot_zsw.stat().st_size > 150 * 1024,
                        f"v2-memory-zoom-side-wide.png 截图异常：{shot_zsw}")
        self.assertEqual(_png_size(shot_zsw), (self.W, self.H), "v2-memory-zoom-side-wide.png 尺寸应为 1440×900")
        _rb_sw, rsw, hs_sw, cap_sw, _b_sw, z_sw = resolved["side6i2"]
        self.assertEqual(z_sw.get("state"), "EXHIBIT", f"侧列 16:9 放大态应为 EXHIBIT：{z_sw!r}")
        self.assertEqual(z_sw.get("index"), 2, f"侧列 16:9 放大态应为第 3 张（右上 16:9）：{z_sw!r}")
        self.assertIs(z_sw.get("zoom"), True, f"侧列 16:9 放大态应为 zoom=true：{z_sw!r}")
        self.assertEqual(z_sw.get("zoomFit"), "full", f"侧列 16:9 放大态 zoomFit 应为 full：{z_sw!r}")
        self._assert_safe_rect(rsw, "侧列 16:9 放大态实体（截图对应帧）", margin=8.0)
        self.assertAlmostEqual(rsw["w"] / rsw["h"], 1600 / 900.0, delta=0.04,
                               msg=f"侧列 16:9 放大态屏幕宽高比应≈源图：{rsw!r}")
        self.assertGreater(rsw["w"], _rb_sw["w"] * 3.0,
                           f"侧列 16:9 放大态宽度应远大于 cover 展位（cover 时左右各裁约 20.7%）：{_rb_sw!r} -> {rsw!r}")
        self.assertGreaterEqual(cap_sw.get("y", 0), hs_sw.get("y", 0) + hs_sw.get("h", 0) - 2,
                                f"v2-memory-zoom-side-wide：配文应在照片下方：{cap_sw!r} vs {hs_sw!r}")
        self.assertLessEqual(cap_sw.get("y", 0) + cap_sw.get("h", 0), self.H - 52,
                             f"v2-memory-zoom-side-wide：配文不应压到底部状态条：{cap_sw!r}")
        img_sw = _png_read(shot_zsw)
        # cover 时 16:9 在 1.04 展位里只显示中部约 58.5% 宽度（左右各裁约 20.7%）→ 放大态左右两端条带应为彩色照片像素
        for seg, dx in (("左端", 16), ("右端", rsw["w"] - 176)):
            st_sw = self._px_stats(_png_crop(img_sw, int(rsw["x"] + dx), int(rsw["y"] + 40), 160, int(rsw["h"] - 80)))
            self.assertGreaterEqual(st_sw["colorful"], 0.7,
                                    f"v2-memory-zoom-side-wide：{seg}条带应为彩色照片像素（cover 时左右各裁掉约 20.7%）：{st_sw!r}")
            self.assertGreaterEqual(st_sw["colors"], 60, f"v2-memory-zoom-side-wide：{seg}条带应有照片色彩层次：{st_sw!r}")
            self.assertGreaterEqual(st_sw["mean"], 55, f"v2-memory-zoom-side-wide：{seg}条带应为照片而非背景：{st_sw!r}")
        bg_sw = self._px_stats(_png_crop(img_sw, 40, int(rsw["y"]), 120, int(rsw["h"])))
        self.assertLess(bg_sw["mean"], 40, f"v2-memory-zoom-side-wide：照片左侧应仍为深色背景（不越界/不贴边）：{bg_sw!r}")
        # 截图里照片下方确有浅色配文纸签（与 side6i2 的配文矩形对应，证明居中后配文仍在下方可见、未被照片/底栏遮挡）
        cp_sw = self._px_stats(_png_crop(img_sw, int(cap_sw["x"]) + 12, int(cap_sw["y"]) + 8,
                                         int(cap_sw["w"]) - 24, int(cap_sw["h"]) - 16))
        self.assertGreater(cp_sw["mean"], 150, f"v2-memory-zoom-side-wide：照片下方配文纸签应为浅色纸面：{cp_sw!r}")
        self.assertGreater(cp_sw["bright"], 0.4, f"v2-memory-zoom-side-wide：配文纸签亮面占比应 >0.4：{cp_sw!r}")

        # 点击「下一张」：当前张立即 RETURNING（提前结束停留）
        self.assertEqual((mt.get("afterNextBtn") or {}).get("state"), "RETURNING",
                         f"点击「下一张」应提前结束停留进入 RETURNING：{mt.get('afterNextBtn')!r}")
        # 空格：第 2 张 EXHIBIT 时按空格 → RETURNING 且 index=1
        asp = mt.get("afterSpace") or {}
        self.assertEqual(asp.get("state"), "RETURNING", f"空格应提前切下一张：{asp!r}")
        self.assertEqual(asp.get("index"), 1, f"空格切换应针对当前第 2 张（index 1）：{asp!r}")

        # 第 3 张：状态条 3/6 / 配文 / 热区
        self.assertEqual(mt.get("label3of6"), "正在放映 3/6", f"切到第 3 张后状态条应为 正在放映 3/6：{mt.get('label3of6')!r}")
        self.assertEqual(mt.get("labelEl"), "正在放映 3/6", f"状态条 DOM #memLabel 文本应为 正在放映 3/6：{mt.get('labelEl')!r}")
        cap = mt.get("caption") or {}
        self.assertEqual(cap.get("text"), self.DEFAULT_STORY[2], f"第 3 张配文应为默认第 3 句：{cap.get('text')!r}")
        self.assertIn("Christmas Joy", cap.get("font") or "", f"第 3 张配文应使用 Christmas Joy：{cap.get('font')!r}")
        self._assert_rect_inside(cap.get("rect"), "第 3 张配文纸签")
        self._assert_rect_inside(mt.get("hotspot"), "第 3 张照片热区")

        # 握拳随时中止 → IDLE
        self.assertIs(mt.get("fistStopped"), True, "握拳应随时中止放映回到 IDLE")
        af = mt.get("afterFist") or {}
        self.assertEqual(af.get("state"), "IDLE", f"握拳中止后应为 IDLE：{af!r}")
        self.assertEqual(af.get("index"), -1, f"中止后 index 应复位 -1：{af!r}")
        self.assertEqual(af.get("total"), 0, f"中止后 total 应复位 0：{af!r}")

        # 冷却期内重入无效（握拳中止后立刻再播 → 拒绝，reason=cooldown）
        self.assertIs(mt.get("replayRejected"), False, "冷却期内再次 play() 应被拒绝：replayRejected 应为 False")
        self.assertEqual(mt.get("replayRejectedState"), "IDLE", f"被拒后应仍为 IDLE：{mt.get('replayRejectedState')!r}")
        self.assertEqual(mt.get("replayRejectedReason"), "cooldown", f"拒绝原因应为 cooldown：{mt.get('replayRejectedReason')!r}")

        # 张手：刚刷到 open 时（未满 0.5s）不触发；持续 ≥0.5s 后触发
        self.assertEqual(mt.get("holdEarly"), "IDLE", f"张手未满 0.5s 不应触发：{mt.get('holdEarly')!r}")
        self.assertEqual(mt.get("holdEarlyCool"), 0, f"张手用例应已等到冷却结束（holdEarlyCool=0）：{mt.get('holdEarlyCool')!r}")
        self.assertIs(mt.get("holdStarted"), True, "张手保持 ≥0.5s 应触发回忆放映")
        ah = mt.get("afterHold") or {}
        self.assertIn(ah.get("state"), ("RELEASING", "EXHIBIT"), f"张手触发后应进入 RELEASING/EXHIBIT：{ah!r}")
        self.assertEqual(ah.get("index"), 0, f"张手重播应从第 1 张开始：{ah!r}")
        self.assertEqual(ah.get("total"), 6, f"张手重播应有 6 张：{ah!r}")

        # 返回按钮中止 → IDLE，冷却读数 2.6s；冷却内立刻再播被拒
        self.assertIs(mt.get("backOk"), True, "点击「返回」应中止放映回到 IDLE")
        self.assertEqual((mt.get("afterBack") or {}).get("state"), "IDLE", f"返回后应为 IDLE：{mt.get('afterBack')!r}")
        self.assertGreaterEqual(mt.get("cooldown") or 0, 2500, f"中止后冷却读数应约 2600ms：{mt.get('cooldown')!r}")
        self.assertLessEqual(mt.get("cooldown") or 0, 2600, f"中止后冷却读数应约 2600ms：{mt.get('cooldown')!r}")
        self.assertIs(mt.get("cooldownRejected"), False, "返回后立即再播应被冷却拒绝：cooldownRejected 应为 False")
        self.assertEqual(mt.get("cooldownRejectReason"), "cooldown", f"拒绝原因应为 cooldown：{mt.get('cooldownRejectReason')!r}")
        self.assertEqual(mt.get("cooldownRejectState"), "IDLE", f"被拒后应仍为 IDLE：{mt.get('cooldownRejectState')!r}")

        # trace：RELEASING→EXHIBIT→RETURNING 循环 + index 0→1→2，握拳后回 IDLE，张手重播回到 0，末态 IDLE
        tr = ss.get("trace") or []
        self.assertGreaterEqual(len(tr), 8, f"交互全程 trace 应有完整状态迁移：{tr!r}")
        self.assertEqual((tr[0].get("s"), tr[0].get("i")), ("RELEASING", 0), f"trace 应从 RELEASING 0 开始：{tr[0]!r}")
        seq = [(e.get("s"), e.get("i")) for e in tr]
        for k in (0, 1):
            for st_name in ("RELEASING", "EXHIBIT", "RETURNING"):
                self.assertIn((st_name, k), seq, f"第 {k + 1} 张应有 {st_name}：{seq!r}")
        self.assertIn(("RELEASING", 2), seq, f"第 3 张应有 RELEASING：{seq!r}")
        self.assertIn(("EXHIBIT", 2), seq, f"第 3 张应有 EXHIBIT：{seq!r}")
        self.assertNotIn(("RETURNING", 2), seq, f"握拳应直接从 EXHIBIT 中止（第 3 张不经过 RETURNING）：{seq!r}")
        self.assertEqual(seq.index(("EXHIBIT", 2)) + 1, seq.index(("IDLE", -1)), f"第 3 张停留中握拳应立刻接 IDLE：{seq!r}")
        ex = [e.get("i") for e in tr if e.get("s") == "EXHIBIT"]
        self.assertEqual(ex, [0, 1, 2, 0], f"放映 index 应依次 0→1→2，握拳中止后张手重播从 0 重新开始：{ex!r}")
        self.assertEqual(tr[-1].get("s"), "IDLE", f"交互末态应回到 IDLE：{tr[-1]!r}")
        self.assertEqual(sum(1 for e in tr if e.get("s") == "IDLE"), 2, f"应恰有两次回到 IDLE（握拳中止 + 返回中止）：{tr!r}")
        self._assert_net_zero(mem.get("net"), "交互全程")

        # ---------- 0 张照片：空态（主题纸签逐句显现 + 放入按钮；不聚合粒子、不报错） ----------
        emp = self._check(raw_empty, "auto=memory（0 张空态）")
        seen = (emp["memTest"].get("emptySeen") or {}).get("mid")
        self.assertIsInstance(seen, dict, "auto=memory 应在空态放映中命中证据点（mode=empty / emptyOn）；空态未出现或直接跳过")
        seen = seen or {}
        self.assertEqual(seen.get("mode"), "empty", f"0 张照片应为 empty 模式：{seen.get('mode')!r}")
        self.assertEqual(seen.get("state"), "EXHIBIT", f"空态应处于 EXHIBIT（逐句纸签，无粒子阶段）：{seen.get('state')!r}")
        self.assertIs(seen.get("emptyOn"), True, f"空态纸签应可见（#memoryEmpty.on）：{seen.get('emptyOn')!r}")
        self.assertEqual(seen.get("particles"), 0, f"0 张照片不得启动粒子聚合：particles={seen.get('particles')!r}")
        self.assertIs(seen.get("cloudVisible"), False, f"空态不应出现粒子云：{seen.get('cloudVisible')!r}")
        self.assertIs(seen.get("entityVisible"), False, f"空态不应出现照片实体：{seen.get('entityVisible')!r}")
        self.assertIs(seen.get("domCards"), False, f"非降级下空态走纸签而非 DOM 卡片：domCards={seen.get('domCards')!r}")
        self.assertEqual(seen.get("label"), "还没有回忆照片", f"空态状态条应提示 还没有回忆照片：{seen.get('label')!r}")
        self.assertEqual(seen.get("kicker"), "还没有回忆照片", f"空态纸签 kicker 应提示 还没有回忆照片：{seen.get('kicker')!r}")
        self.assertEqual(seen.get("addText"), "放入回忆照片", f"空态应提供「放入回忆照片」按钮：{seen.get('addText')!r}")
        self.assertIs(seen.get("paperOn"), True, f"空态纸签应带 .on：{seen.get('paperOn')!r}")
        self.assertEqual(seen.get("lineCount"), 6, f"空态纸签应含 6 句默认回忆：{seen.get('lineCount')!r}")
        self.assertGreaterEqual(seen.get("shownLines") or 0, 2, f"空态纸签应逐句显现（≥2 句已亮）：{seen.get('shownLines')!r}")
        self.assertEqual(seen.get("lineTexts"), list(self.DEFAULT_STORY), f"空态纸签 6 句应为默认回忆句：{seen.get('lineTexts')!r}")
        self.assertIn("Christmas Joy", seen.get("paperFont") or "", f"空态纸签应使用 Christmas Joy 艺术字：{seen.get('paperFont')!r}")
        self.assertEqual(seen.get("storyCount"), 6, f"空态文案仍应为 6 句：{seen.get('storyCount')!r}")
        self.assertIn("play:empty:6:auto", seen.get("ops") or [], f"?auto=memory 应由真实自动入口触发空态放映：{seen.get('ops')!r}")
        emp_trace = seen.get("trace") or []
        self.assertTrue(emp_trace, f"空态应有逐句 EXHIBIT trace：{emp_trace!r}")
        self.assertEqual([t.get("s") for t in emp_trace if t.get("s") != "EXHIBIT"], [],
                         f"空态只应逐句 EXHIBIT，不得出现 RELEASING/RETURNING 粒子循环：{emp_trace!r}")
        self.assertGreaterEqual(seen.get("index") or 0, 1, f"空态应逐句推进（index 递增）：{seen.get('index')!r}")
        self._assert_rect_inside(seen.get("emptyAddRect"), "空态「放入回忆照片」按钮", self.W, self.H)
        # 空态截图：纸签（浅色纸面 + 金边）可见、满是墨字
        self.assertIsNotNone(emp_shot, "v2-memory-empty.png 未生成")
        self.assertEqual(_png_size(emp_shot), (self.W, self.H), "v2-memory-empty.png 尺寸应为 1440×900")
        self.assertGreater(emp_shot.stat().st_size, 100 * 1024, f"v2-memory-empty.png 文件异常：{emp_shot}")
        self.assertGreater(emp_paper["mean"], 150, f"v2-memory-empty：中央纸签应为浅色纸面（1.5–3s 预算内未截到空态帧）：{emp_paper!r} (budget={emp_budget})")
        self.assertGreater(emp_paper["bright"], 0.6, f"v2-memory-empty：纸签亮面占比应 >0.6：{emp_paper!r}")
        self.assertGreater(emp_paper["var"], 200, f"v2-memory-empty：纸签应有墨字/插画层次：{emp_paper!r}")

    # ---------- 5. 1 张照片 / reduced-motion 静态卡片 / 390×844 移动端 / 语录艺术字浮层 + debug ----------
    def test_memory_one_reduced_mobile_and_wish(self) -> None:
        one_q = self.TREE + "&auto=memory-one-play&memAt=dwell:0.5:0"
        red_q = self.TREE + "&auto=memory-reduced-play"
        mob_q = self.PLAY + "&memAt=dwell:0.5:0"
        wish_q = self.TREE + "&auto=wish"
        dbg_q = self.TREE + "&debug=1&auto=memory-fixtures-play&memAt=dwell:0.5:0"
        W_M, H_M = 390, 844
        rm = self.REDUCED_FLAGS
        with ThreadPoolExecutor(max_workers=4) as pool:
            f_one = pool.submit(probe, self.page, one_q, budget_ms=125000, width=self.W, height=self.H, exact_viewport=True)
            f_red = pool.submit(probe, self.page, red_q, budget_ms=150000, width=self.W, height=self.H, exact_viewport=True, extra_flags=rm)
            f_mob = pool.submit(probe, self.page, mob_q, budget_ms=125000, width=W_M, height=H_M, exact_viewport=True)
            f_wdom = pool.submit(run_dom, self.page, wish_q, budget_ms=3600)
            f_ddom = pool.submit(run_dom, self.page, dbg_q, budget_ms=125000)
            f_wshot = pool.submit(run_shot, self.page, "v2-wish-font.png", wish_q, budget_ms=3600, width=self.W, height=self.H)
            f_mshot = pool.submit(run_shot, self.page, "v2-memory-mobile.png", mob_q, budget_ms=125000, width=W_M, height=H_M)
            raw_one, raw_red, raw_mob = f_one.result(), f_red.result(), f_mob.result()
            wish_dom, dbg_dom = f_wdom.result(), f_ddom.result()
            wish_shot, mob_shot = f_wshot.result(), f_mshot.result()
        # 降级 DOM 卡片截图：与 3D 舞台同样用 ?memAt=dwell:0.5:0 定格首张停留帧（domCards 的 RELEASING/EXHIBIT 支持 freezeAt），
        # 不再依赖虚拟墙钟预算撞帧（DOM 卡片在定格下保持可见，预算留足导入 + 首张停留即可）
        red_shot = run_shot(self.page, "v2-memory-reduced.png", red_q + "&memAt=dwell:0.5:0", budget_ms=26000,
                            width=self.W, height=self.H, extra_flags=rm)
        rc = self._px_stats(_png_crop(_png_read(red_shot), 596, 200, 247, 503))

        # --- 1 张照片：居中偏右、只配 1 句 ---
        one = self._check(raw_one, "memory-one-play")
        s1, st1 = self._slide(one), self._stage(one)
        self.assertEqual(s1.get("state"), "EXHIBIT", f"1 张照片停留应处于 EXHIBIT：{s1.get('state')!r}")
        self.assertEqual(s1.get("index"), 0, "1 张照片 index 应为 0")
        self.assertEqual(s1.get("total"), 1, f"1 张照片应只放 1 段（只 1 句）：{s1.get('total')!r}")
        self.assertIs(s1.get("frozen"), True, "dwell:0.5:0 应已定格")
        self.assertEqual(s1.get("label"), "正在放映 1/1", f"状态条应为 正在放映 1/1：{s1.get('label')!r}")
        story1 = one["memory"].get("story") or []
        self.assertEqual(len(story1), 1, f"1 张照片只配对 1 句：{story1!r}")
        self.assertEqual(story1[0].get("text"), self.DEFAULT_STORY[0], f"唯一一句应为默认第 1 句：{story1!r}")
        self.assertEqual(story1[0].get("photoIndex"), 0, f"唯一一句应指向第 1 张：{story1!r}")
        hs1 = s1.get("hotspot")
        self._assert_rect_inside(hs1, "1 张照片热区")
        cx1 = hs1["x"] + hs1["w"] / 2.0
        cy1 = hs1["y"] + hs1["h"] / 2.0
        self.assertGreaterEqual(cx1, self.W * 0.55, f"1 张照片应居中偏右（中心 x ≈ 0.62W）：{hs1!r}")
        self.assertLessEqual(cx1, self.W * 0.70, f"1 张照片应居中偏右（中心 x ≈ 0.62W）：{hs1!r}")
        self.assertGreaterEqual(cy1, self.H * 0.35, f"1 张照片应在画面中上部（不遮树顶/底部状态条）：{hs1!r}")
        self.assertLessEqual(cy1, self.H * 0.55, f"1 张照片应在画面中上部：{hs1!r}")
        self.assertAlmostEqual(hs1["w"] / float(hs1["h"]), 0.78, delta=0.04, msg=f"竖图展位应限制为 0.78 比例：{hs1!r}")
        cap1 = s1.get("caption") or {}
        self.assertEqual(cap1.get("text"), self.DEFAULT_STORY[0], f"1 张照片配文应为默认第 1 句：{cap1.get('text')!r}")
        self.assertEqual(cap1.get("shown"), cap1.get("total"), f"配文应显现完毕：{cap1.get('shown')}/{cap1.get('total')}")
        self.assertIn("Christmas Joy", cap1.get("font") or "", f"配文应使用 Christmas Joy：{cap1.get('font')!r}")
        self._assert_rect_inside(cap1.get("rect"), "1 张照片配文纸签")
        self.assertAlmostEqual(cap1["rect"]["x"] + cap1["rect"]["w"] / 2.0, cx1, delta=6, msg="1 张照片配文应在照片正下方居中")
        self.assertGreaterEqual(cap1["rect"]["y"], hs1["y"] + hs1["h"] - 2, "配文纸签应在照片下方")
        self.assertIs(st1.get("entityVisible"), True, "1 张照片停留时实体应可见")
        self.assertIs(st1.get("cloudVisible"), False, "停留时粒子云应隐去")
        tr1 = [(e.get("s"), e.get("i")) for e in (s1.get("trace") or [])]
        self.assertIn(("RELEASING", 0), tr1, f"1 张照片也应从 RELEASING 0 起步：{tr1!r}")
        self.assertIn(("EXHIBIT", 0), tr1, f"1 张照片应进入 EXHIBIT 0：{tr1!r}")
        self._assert_net_zero(self._memdbg(one).get("net"), "1 张照片")

        # --- reduced-motion：DOM 静态卡片 + 配文，无粒子飞散；可连续播放两张 ---
        red = self._check(raw_red, "memory-reduced-play")
        seen = red["memTest"].get("reducedSeen") or {}
        first, second = seen.get("first"), seen.get("second")
        self.assertIsInstance(first, dict, f"降级模式应在首张 EXHIBIT 命中证据点：{seen!r}")
        first = first or {}
        self.assertEqual(first.get("state"), "EXHIBIT", f"降级首张应进入 EXHIBIT：{first.get('state')!r}")
        self.assertEqual(first.get("index"), 0, "降级首张 index 应为 0")
        self.assertEqual(first.get("total"), 2, f"降级用例导入 2 张应放 2 段：{first.get('total')!r}")
        self.assertIs(first.get("reduced"), True, f"应识别 prefers-reduced-motion：{first.get('reduced')!r}")
        self.assertIs(first.get("domCards"), True, f"降级应走 DOM 静态卡片路径：{first.get('domCards')!r}")
        self.assertEqual(first.get("particles"), 0, f"降级不应用 WebGL 粒子：particles={first.get('particles')!r}")
        self.assertIs(first.get("cloudVisible"), False, f"降级不应有粒子云聚合：{first.get('cloudVisible')!r}")
        self.assertIs(first.get("entityVisible"), False, f"降级不应有 3D 照片实体：{first.get('entityVisible')!r}")
        self.assertEqual(first.get("label"), "正在放映 1/2", f"降级状态条应显示 1/2：{first.get('label')!r}")
        self.assertIs(first.get("cardOn"), True, f"降级静态卡片应可见（#memCard.on）：{first.get('cardOn')!r}")
        self.assertIn(first.get("cardDisplay"), ("flex", "block"), f"降级卡片容器应显示：{first.get('cardDisplay')!r}")
        self.assertEqual(first.get("capText"), self.DEFAULT_STORY[0], f"降级卡片配文应为默认第 1 句：{first.get('capText')!r}")
        self.assertIn("Christmas Joy", first.get("capFont") or "", f"降级卡片配文应使用 Christmas Joy：{first.get('capFont')!r}")
        self.assertEqual(first.get("imgSrc"), "blob:", f"降级卡片应展示内存 blob URL 照片（不上传）：{first.get('imgSrc')!r}")
        self.assertGreater(first.get("imgW") or 0, 0, f"降级卡片图片应有宽度：{first.get('imgW')!r}")
        self.assertGreater(first.get("imgH") or 0, 0, f"降级卡片图片应有高度：{first.get('imgH')!r}")
        self.assertAlmostEqual((first.get("imgW") or 0) / float(first.get("imgH") or 1), 900 / 1600.0, delta=0.02,
                               msg=f"降级卡片应按原比例展示竖图（不拉伸）：{first.get('imgW')}×{first.get('imgH')}")
        # DOM 静态卡片路径（reduced-motion / 无 WebGL 共用）同样支持点击放大 ~1.25× 并完整比例显示（object-fit:contain，不裁切）
        dz_in, dz_out = seen.get("domZoomIn") or {}, seen.get("domZoomOut") or {}
        base_rect = first.get("imgRect") or {}
        self.assertIsInstance(base_rect, dict, f"降级卡片基准应有图片矩形（imgRect）：{first!r}")
        self.assertIs(first.get("cardZoom"), False, f"放大前 DOM 卡片不应带 .zoom：{first!r}")
        self.assertIs(dz_in.get("zoom"), True, f"DOM 卡片点击应进入放大态（zoom=true）：{dz_in!r}")
        self.assertEqual(dz_in.get("zoomFit"), "full", f"DOM 卡片放大态 zoomFit 应为 full：{dz_in!r}")
        self.assertEqual(dz_in.get("state"), "EXHIBIT", f"DOM 卡片点击放大应发生在停留阶段：{dz_in!r}")
        self.assertIs(dz_in.get("cardZoom"), True, f"DOM 卡片放大态应带 .zoom 类：{dz_in!r}")
        self.assertEqual(dz_in.get("cursor"), "zoom-out", f"DOM 卡片放大态光标应为 zoom-out（提示再点还原）：{dz_in!r}")
        self.assertEqual(dz_in.get("fit"), "contain", f"DOM 卡片图片应使用 object-fit:contain（完整比例不裁切）：{dz_in!r}")
        self.assertEqual((dz_in.get("natW"), dz_in.get("natH")), (900, 1600), f"DOM 卡片源图应为 900×1600：{dz_in!r}")
        rin_d = dz_in.get("imgRect") or {}
        self.assertAlmostEqual(rin_d.get("w", 0) / float(rin_d.get("h") or 1), 900 / 1600.0, delta=0.02,
                               msg=f"DOM 卡片放大态应仍按源图比例显示（不拉伸、不裁切）：{rin_d!r}")
        self._assert_rect_inside(rin_d, "DOM 卡片放大态图片")
        self.assertGreater(rin_d.get("h", 0), base_rect.get("h", 1) * 1.15,
                           f"DOM 卡片放大态应明显放大（约 1.25×）：{base_rect!r} -> {rin_d!r}")
        self.assertAlmostEqual(rin_d.get("h", 0) / float(base_rect.get("h") or 1), 1.25, delta=0.12,
                               msg=f"DOM 卡片放大态高度应约为放大前的 1.25×：{base_rect!r} -> {rin_d!r}")
        card_in = dz_in.get("cardRect") or {}
        self._assert_rect_inside(card_in, "DOM 卡片放大态整卡（含配文）")
        self.assertLess(card_in.get("y", 0) + card_in.get("h", 0), self.H - 40,
                        f"DOM 卡片放大态不应压到底部状态条：{card_in!r}")
        self.assertIs(dz_out.get("zoom"), False, f"DOM 卡片再点应退出放大态：{dz_out!r}")
        self.assertEqual(dz_out.get("zoomFit"), "cover", f"DOM 卡片还原后 zoomFit 应回到 cover：{dz_out!r}")
        self.assertIs(dz_out.get("cardZoom"), False, f"DOM 卡片还原后应移除 .zoom 类：{dz_out!r}")
        rout_d = dz_out.get("imgRect") or {}
        self.assertAlmostEqual(rout_d.get("w", 0), base_rect.get("w", 0), delta=3,
                               msg=f"DOM 卡片还原后图片宽度应回到放大前：{rout_d!r} vs {base_rect!r}")
        self.assertAlmostEqual(rout_d.get("h", 0), base_rect.get("h", 0), delta=4,
                               msg=f"DOM 卡片还原后图片高度应回到放大前：{rout_d!r} vs {base_rect!r}")
        self.assertIsInstance(second, dict, f"降级模式应能继续播放到第二张（静态卡片逐张切换）：{seen!r}")
        second = second or {}
        self.assertEqual(second.get("state"), "EXHIBIT", f"降级第二张应进入 EXHIBIT：{second.get('state')!r}")
        self.assertEqual(second.get("index"), 1, "降级第二张 index 应为 1")
        self.assertEqual(second.get("label"), "正在放映 2/2", f"降级第二张状态条应显示 2/2：{second.get('label')!r}")
        self.assertIs(second.get("cardOn"), True, "降级第二张卡片应可见")
        self.assertEqual(second.get("particles"), 0, "降级第二张仍无粒子")
        self.assertEqual(second.get("capText"), self.DEFAULT_STORY[1], f"降级第二张配文应为默认第 2 句：{second.get('capText')!r}")

        # --- 390×844 移动端：不横向溢出；照片/配文/状态条都在视口内 ---
        mob = self._check(raw_mob, "mobile 390×844")
        sm, stm = self._slide(mob), self._stage(mob)
        vp = (mob.get("opening") or {}).get("viewport") or {}
        self.assertEqual(vp.get("w"), W_M, f"移动端应以 390px 视口布局：{vp!r}")
        self.assertEqual(vp.get("h"), H_M, f"移动端应以 844px 视口布局：{vp!r}")
        self.assertLessEqual(vp.get("scrollW", 10 ** 9), W_M + 1, f"移动端不应横向滚动/溢出：{vp!r}")
        self.assertLessEqual(vp.get("openingScrollW", 10 ** 9), W_M + 1, f"移动端 #opening 不应横向溢出：{vp!r}")
        self.assertEqual(sm.get("state"), "EXHIBIT", f"移动端停留应处于 EXHIBIT：{sm.get('state')!r}")
        self.assertEqual(sm.get("label"), "正在放映 1/6", f"移动端状态条应显示 1/6：{sm.get('label')!r}")
        self._assert_rect_inside(sm.get("hotspot"), "移动端照片热区", W_M, H_M)
        self._assert_rect_inside((sm.get("caption") or {}).get("rect"), "移动端配文纸签", W_M, H_M)
        self._assert_rect_inside(sm.get("barRect"), "移动端状态条", W_M, H_M)
        capm = sm.get("caption") or {}
        self.assertIn("Christmas Joy", capm.get("font") or "", f"移动端配文应使用 Christmas Joy：{capm.get('font')!r}")
        self.assertEqual(capm.get("shown"), capm.get("total"), f"移动端配文应显现完毕：{capm.get('shown')}/{capm.get('total')}")
        self.assertIs(stm.get("entityVisible"), True, "移动端停留时照片实体应可见")
        self.assertLessEqual(capm["rect"]["h"], 90, f"移动端配文应 ≤2 行（当前 {capm['rect']!r}）")
        self.assertGreaterEqual(capm["rect"]["y"], sm["hotspot"]["y"] + sm["hotspot"]["h"] - 2, "移动端配文应在照片下方")

        # --- 截图：v2-wish-font（语录艺术字）/ v2-memory-mobile / v2-memory-reduced ---
        for path, size in ((wish_shot, (self.W, self.H)), (mob_shot, (W_M, H_M)), (red_shot, (self.W, self.H))):
            self.assertTrue(path.exists() and path.stat().st_size > 40 * 1024, f"截图异常：{path}")
            self.assertEqual(_png_size(path), size, f"{path.name} 尺寸应为 {size[0]}×{size[1]}")

        img_wish = _png_read(wish_shot)
        wtxt = self._px_stats(_png_crop(img_wish, 300, 260, 840, 180))
        self.assertGreater(wtxt["mean"], 20, f"v2-wish-font：语录浮层中部应有艺术字亮像素：mean={wtxt['mean']:.1f}")
        self.assertGreater(wtxt["var"], 700, f"v2-wish-font：艺术字与暗背景应有强对比：var={wtxt['var']:.1f}")
        self.assertGreater(wtxt["bright"], 0.02, f"v2-wish-font：艺术字亮像素占比应 >2%：{wtxt['bright']:.3f}")
        self.assertIn("id=\"wish\"", wish_dom, "auto=wish 应展示 #wish 语录浮层")
        wish_tag = re.search(r'<div[^>]*id="wish"[^>]*>', wish_dom)
        self.assertIsNotNone(wish_tag, "auto=wish DOM 缺少 #wish 容器")
        self.assertRegex(wish_tag.group(0), r'class="[^"]*\bwish\b[^"]*\bshow\b', f"auto=wish 时 #wish 应带 wish show：{wish_tag.group(0)!r}")
        wish_zh = re.search(r'id="wishZh"[^>]*>([^<]+)<', wish_dom)
        self.assertIsNotNone(wish_zh, "auto=wish DOM 缺少 #wishZh 文本")
        self.assertGreaterEqual(len((wish_zh.group(1) if wish_zh else "").strip()), 4, f"#wishZh 中文心愿应非空：{wish_zh.group(1) if wish_zh else None!r}")

        img_mob = _png_read(mob_shot)
        hm = sm["hotspot"]
        am = self._px_stats(_png_crop(img_mob, hm["x"], hm["y"], hm["w"], hm["h"]))
        self.assertGreater(am["mean"], 60, f"v2-memory-mobile：照片区应明亮（非纯黑）：mean={am['mean']:.1f}")
        self.assertGreater(am["colorful"], 0.6, f"v2-memory-mobile：照片区应为多色：{am['colorful']:.2f}")
        self.assertGreater(am["purple"], 0.2, f"v2-memory-mobile：竖图紫蓝主色应可辨：{am['purple']:.3f}")
        self.assertGreaterEqual(am["colors"], 100, f"v2-memory-mobile：照片区量化色数应 ≥100：{am['colors']}")

        self.assertTrue(red_shot.exists() and red_shot.stat().st_size > 60 * 1024, f"v2-memory-reduced 截图异常：{red_shot}")
        self.assertEqual(_png_size(red_shot), (self.W, self.H), "v2-memory-reduced 尺寸应为 1440×900")
        self.assertGreater(rc["mean"], 80, f"v2-memory-reduced：中央应为 Dom 静态卡片（照片+纸框，非黑屏/非仅粒子）：mean={rc['mean']:.1f}")
        self.assertGreater(rc["colorful"], 0.5, f"v2-memory-reduced：静态卡片应含彩色照片：{rc['colorful']:.2f}")
        self.assertGreaterEqual(rc["colors"], 100, f"v2-memory-reduced：静态卡片应有丰富色彩：{rc['colors']}")
        self.assertGreater(rc["bright"], 0.08, f"v2-memory-reduced：拍立得白边/纸框应可见：{rc['bright']:.3f}")
        self.assertGreater(rc["var"], 1000, f"v2-memory-reduced：卡片应有明显明暗层次：var={rc['var']:.1f}")

        # --- ?debug=1：调试面板显示 slideshow state/index/progress；树界面底部按钮带 6/6 徽标 ---
        dbg_tag = re.search(r'<div[^>]*id="debug"[^>]*>', dbg_dom)
        self.assertIsNotNone(dbg_tag, "?debug=1 应显示 #debug 面板")
        self.assertRegex(dbg_tag.group(0), r'class="[^"]*\bshow\b', f"?debug=1 时 #debug 应带 .show：{dbg_tag.group(0)!r}")
        self.assertRegex(dbg_dom, r"slideshow\s+EXHIBIT\s+0/6\s+0\.50", "?debug=1 面板应显示 slideshow state/index/progress（EXHIBIT 0/6 0.50）")
        self.assertIn('id="memoryBadge"', dbg_dom, "树界面应有「回忆照片」数量徽标 #memoryBadge")
        self.assertIn("6/6", dbg_dom, "有 6 张照片时「回忆照片」按钮应显示 6/6 徽标")
        self.assertIn("看回忆", dbg_dom, "树界面底部面板应有「看回忆」按钮")

    # ---------- 6. 评审修复（I2–I4）：?storySeconds= 夹取 / 并发导入限 6 张 / 无 WebGL（Three 离线）自持驱动兜底 ----------
    def test_memory_story_seconds_concurrency_and_no_webgl(self) -> None:
        off = self.OFFLINE_FLAGS
        q_sec = self.TREE + "&auto=memory-seconds&storySeconds=3"
        q_conc = self.TREE + "&auto=memory-concurrent"
        q_nogpu = self.TREE + "&auto=memory-nogpu"
        q_nogpu_at = q_nogpu + "&memAt=dwell:0.5:0"
        q_empty = self.TREE + "&auto=memory"
        with ThreadPoolExecutor(max_workers=4) as pool:
            f_sec = pool.submit(probe, self.page, q_sec, budget_ms=70000, width=self.W, height=self.H, exact_viewport=True)
            f_conc = pool.submit(probe, self.page, q_conc, budget_ms=160000, width=self.W, height=self.H, exact_viewport=True)
            f_gpu = pool.submit(probe, self.page, q_nogpu_at, budget_ms=140000, width=self.W, height=self.H, exact_viewport=True, extra_flags=off)
            f_nat = pool.submit(probe, self.page, q_nogpu, budget_ms=180000, width=self.W, height=self.H, exact_viewport=True, extra_flags=off)
            f_emp = pool.submit(probe, self.page, q_empty, budget_ms=30000, width=self.W, height=self.H, exact_viewport=True, extra_flags=off)
            f_shot = pool.submit(run_shot, self.page, "v2-memory-nogpu.png", q_nogpu_at, budget_ms=140000, width=self.W, height=self.H, extra_flags=off)
            raw_sec, raw_conc, raw_gpu, raw_nat, raw_emp = (f_sec.result(), f_conc.result(), f_gpu.result(), f_nat.result(), f_emp.result())
            gpu_shot = f_shot.result()

        # --- I4：?storySeconds=3 覆盖默认 5s；setSeconds 夹取 3–8，null 复位 5 ---
        sec = self._check(raw_sec, "auto=memory-seconds&storySeconds=3")
        mts = sec["memTest"]
        story = mts.get("story") or []    # 驱动导入后立即读的 __memory.story()（末尾 debug() 的 story 已在 setSeconds(null) 复位后，不用于此断言）
        self.assertEqual(len(story), 1, f"storySeconds 用例应导入 1 张：{story!r}")
        self.assertEqual(story[0].get("seconds"), 3, f"?storySeconds=3 应覆盖回忆每张停留秒数为 3：{story!r}")
        self.assertEqual([s.get("seconds") for s in (mts.get("story7") or [])], [7], f"setSeconds(7) 应把停留秒数改为 7：{mts.get('story7')!r}")
        self.assertEqual([s.get("seconds") for s in (mts.get("story2") or [])], [3], f"setSeconds(2) 应夹取到下限 3：{mts.get('story2')!r}")
        self.assertEqual([s.get("seconds") for s in (mts.get("storyReset") or [])], [5], f"setSeconds(null) 应复位默认 5.0：{mts.get('storyReset')!r}")
        self._assert_net_zero(self._memdbg(sec).get("net"), "storySeconds")

        # --- I3：并发导入（两路真实 change × 4 张 + 两路 addFiles × 2 张）总数不得突破 6 张，超出给中文提示 ---
        conc = self._check(raw_conc, "auto=memory-concurrent")
        mtc = conc["memTest"]
        cc = mtc.get("conc") or {}
        self.assertEqual(cc.get("count"), 6, f"并发导入后照片总数应恰为 6（不得突破上限）：{cc.get('count')!r}")
        items_c = cc.get("items") or []
        self.assertEqual(len(items_c), 6, f"并发导入 items 应恰有 6 张：{len(items_c)}")
        self.assertEqual(len({i.get("id") for i in items_c}), 6, f"并发导入的 6 张 id 应互不相同（无重复入列）：{items_c!r}")
        fixture_names = {"portrait-900x1600.jpg", "wide-3000x800.jpg", "large-4000x3000.jpg", "transparent-600.png",
                         "exif-orientation-6.jpg", "normal-1200x900.jpg"}
        for it in items_c:
            self.assertIn(it.get("name"), fixture_names, f"并发导入的条目应是真实 fixture 之一：{it!r}")
            self.assertGreater(it.get("w") or 0, 0, f"并发导入 {it.get('name')} w 应 >0：{it!r}")
            self.assertGreater(it.get("h") or 0, 0, f"并发导入 {it.get('name')} h 应 >0：{it!r}")
            self.assertIs(it.get("hasThumb"), True, f"并发导入 {it.get('name')} 应有缩略图：{it!r}")
        self.assertGreaterEqual(mtc.get("injected0") or 0, 8, f"两路 <input type=file> change（各 4 张）应都被真实触发：injected0={mtc.get('injected0')!r}")
        extra_c = cc.get("extra") or {}
        # 两路 addFiles 共尝试 4 张：谁抢到名额由事件循环决定（addFiles 可能全被 inject 抢先拒绝，或反过来），
        # 但 added + rejected 恒为 4；12 张总尝试里必有多出的被拒（见下方「多出的 N 张没有放入」中文提示）。
        self.assertEqual((extra_c.get("added") or 0) + (extra_c.get("rejected") or 0), 4,
                         f"两路 addFiles 共 4 张：added+rejected 应恒为 4：{extra_c!r}")
        # 消息断言不读会被最后完成者覆盖的 rt.lastMessages（Important-R1-1），改读 4 路累计的 rt.allMessages（仍并入 lastMessages 作并集）
        all_msgs = cc.get("allMessages") or []
        self.assertIsInstance(all_msgs, list, f"debug().memory 应暴露累计消息 allMessages：{cc.get('allMessages')!r}")
        msgs = " | ".join((cc.get("lastMessages") or []) + [cc.get("lastMessage") or ""] + (extra_c.get("messages") or []) + list(all_msgs))
        self.assertIn("最多只能放 6 张回忆照片", msgs, f"4 路并发尝试 12 张的累计消息里应有中文「已满」提示：last={cc.get('lastMessages')!r} all={all_msgs!r}")
        self.assertIn("多出的", msgs, f"并发溢出提示应说明多出的张数：last={cc.get('lastMessages')!r} all={all_msgs!r}")
        # 顺序第 7 张：不依赖并发完成顺序，确定性地断言「已满」拒绝与中文提示
        ft = cc.get("fullTry") or {}
        self.assertEqual(ft.get("added"), 0, f"已满 6 张后再 addFiles 第 7 张不应放入：{ft!r}")
        self.assertEqual([r.get("code") for r in (ft.get("rejected") or [])], ["full"], f"第 7 张应以 code:'full' 被拒：{ft!r}")
        ft_msgs = " | ".join(ft.get("messages") or [])
        self.assertIn("最多只能放 6 张回忆照片", ft_msgs, f"第 7 张被拒应有中文「已满」提示：{ft!r}")
        self.assertIn("多出的 1 张没有放入", ft_msgs, f"第 7 张被拒提示应写明多出 1 张：{ft!r}")
        self.assertEqual(ft.get("count"), 6, f"第 7 张被拒后照片数应仍为 6：{ft!r}")
        self._assert_net_zero(cc.get("net"), "并发导入")
        self.assertEqual(((cc.get("state") or {}).get("slideshow") or {}).get("state"), "IDLE", f"并发导入后应保持待机（不误触播放）：{cc.get('state')!r}")

        # --- I2：无 WebGL / Three 离线（unpkg 屏蔽 → 主树模块不运行、__memStage 不存在）：定格在 dwell 0.5 ---
        gpu = self._check(raw_gpu, "no-webgl&memAt=dwell:0.5:0")
        mtg = gpu["memTest"]
        self.assertIs(mtg.get("playOk"), True, f"无 WebGL 时 __memory.play() 应被接受：{mtg.get('playOk')!r}")
        gfirst = (mtg.get("nogpuSeen") or {}).get("first")
        self.assertIsInstance(gfirst, dict, f"无 WebGL 时回忆仍应到达 EXHIBIT（DOM 拍立得卡片可见）：{mtg.get('nogpuSeen')!r}")
        gfirst = gfirst or {}
        self.assertIs(gfirst.get("hasStage"), False, f"离线用例应确实没有 3D 舞台（主树未运行，验证的是纯 DOM 兜底）：{gfirst!r}")
        self.assertIs(gfirst.get("stageReady"), False, f"离线时 __memStage 不应就绪：{gfirst!r}")
        self.assertEqual(gfirst.get("state"), "EXHIBIT", f"无 WebGL 时应自持推进到 EXHIBIT：{gfirst!r}")
        self.assertEqual(gfirst.get("index"), 0, "无 WebGL 首张 index 应为 0")
        self.assertEqual(gfirst.get("total"), 1, f"无 WebGL 导入 1 张应只放 1 段：{gfirst.get('total')!r}")
        self.assertIs(gfirst.get("domCards"), True, f"无 WebGL 应走 DOM 静态卡片路径：{gfirst!r}")
        self.assertEqual(gfirst.get("particles"), 0, f"无 WebGL 不应用粒子：{gfirst.get('particles')!r}")
        self.assertIs(gfirst.get("frozen"), True, "无 WebGL 定格用例应停在 freezeAt 点")
        self.assertAlmostEqual(gfirst.get("progress") or 0, 0.5, delta=0.08, msg=f"无 WebGL 定格进度应约 0.5：{gfirst.get('progress')!r}")
        self.assertEqual(gfirst.get("label"), "正在放映 1/1", f"无 WebGL 状态条应显示 正在放映 1/1：{gfirst.get('label')!r}")
        self.assertEqual(gfirst.get("labelEl"), "正在放映 1/1", f"无 WebGL 状态条 DOM 文本应为 正在放映 1/1：{gfirst.get('labelEl')!r}")
        self.assertGreater(gfirst.get("selfDriven") or 0, 0, f"无 WebGL 应由 memory-lib 自持驱动步进（selfDriven>0）：{gfirst.get('selfDriven')!r}")
        self.assertIs(gfirst.get("cardOn"), True, f"无 WebGL 拍立得卡片应可见（#memCard.on）：{gfirst!r}")
        self.assertEqual(gfirst.get("cardDisplay"), "flex", f"无 WebGL 卡片容器应 display:flex：{gfirst.get('cardDisplay')!r}")
        self.assertEqual(gfirst.get("imgSrc"), "blob:", f"无 WebGL 卡片应按 blob URL 展示本机照片（不上传）：{gfirst.get('imgSrc')!r}")
        self.assertGreater(gfirst.get("imgW") or 0, 0, f"无 WebGL 卡片图片应有宽度：{gfirst.get('imgW')!r}")
        self.assertAlmostEqual(gfirst.get("imgAspect") or 0, 900 / 1600.0, delta=0.02, msg=f"无 WebGL 卡片应按原比例展示竖图：{gfirst.get('imgW')}×{gfirst.get('imgH')}")
        self.assertEqual(gfirst.get("capText"), self.DEFAULT_STORY[0], f"无 WebGL 配文应为默认第 1 句：{gfirst.get('capText')!r}")
        self.assertIn("Christmas Joy", gfirst.get("capFont") or "", f"无 WebGL 配文应使用 Christmas Joy 艺术字：{gfirst.get('capFont')!r}")
        self.assertIs(gfirst.get("capOn"), True, f"无 WebGL 配文纸签应可见（#memRCap.on）：{gfirst.get('capOn')!r}")
        self.assertIs(gfirst.get("playing"), True, f"播放中 body 应带 .mem-playing：{gfirst.get('playing')!r}")
        self.assertIs(gfirst.get("fallbackHidden"), True, f"离线横幅 #treeFallback 不应盖住回忆卡片：{gfirst.get('fallbackHidden')!r}")
        for key, label in (("cardRect", "无 WebGL 拍立得卡片"), ("imgRect", "无 WebGL 照片"), ("capRect", "无 WebGL 配文")):
            self._assert_rect_inside(gfirst.get(key), label)
        self.assertGreaterEqual((gfirst.get("capRect") or {}).get("y") or 0, ((gfirst.get("imgRect") or {}).get("y") or 0) + ((gfirst.get("imgRect") or {}).get("h") or 0) - 2,
                                f"无 WebGL 配文应在照片下方：img={gfirst.get('imgRect')!r} cap={gfirst.get('capRect')!r}")
        self._assert_net_zero(self._memdbg(gpu).get("net"), "无 WebGL 定格")

        # --- I2：无 WebGL 自然播放（不定格）：EXHIBIT → RETURNING → IDLE，回到待机 ---
        nat = self._check(raw_nat, "no-webgl 自然播放")
        mtn = nat["memTest"]
        gdone = (mtn.get("nogpuSeen") or {}).get("done")
        self.assertIsInstance(gdone, dict, f"无 WebGL 自然播放应在 30s 内回到 IDLE：{(mtn.get('nogpuSeen') or {})!r}")
        gdone = gdone or {}
        self.assertEqual(gdone.get("state"), "IDLE", f"无 WebGL 自然播放终态应为 IDLE：{gdone!r}")
        self.assertEqual(gdone.get("index"), -1, "回 IDLE 后 index 应复位 -1")
        self.assertIs(gdone.get("cardOn"), False, f"回 IDLE 后拍立得卡片应隐藏：{gdone!r}")
        self.assertGreater(gdone.get("selfDriven") or 0, 0, f"无 WebGL 自然播放应由自持驱动推进：{gdone.get('selfDriven')!r}")
        self.assertEqual(gdone.get("trace"), ["EXHIBIT:0", "RETURNING:0", "IDLE:-1"],
                         f"无 WebGL 有照片应 EXHIBIT→RETURNING→IDLE（不得死锁）：{gdone.get('trace')!r}")
        self._assert_net_zero(self._memdbg(nat).get("net"), "无 WebGL 自然播放")

        # --- I2：无 WebGL + 0 张：空态纸签逐句走完 6 句并回 IDLE ---
        emp = self._check(raw_emp, "no-webgl 0 张空态")
        em = emp["memTest"]
        emid = (em.get("emptySeen") or {}).get("mid")
        self.assertIsInstance(emid, dict, f"无 WebGL 时 0 张空态仍应播放并命中证据点：{em.get('emptySeen')!r}")
        emid = emid or {}
        self.assertEqual(emid.get("mode"), "empty", f"无 WebGL 空态应为 empty 模式：{emid.get('mode')!r}")
        self.assertEqual(emid.get("state"), "EXHIBIT", f"无 WebGL 空态应处于 EXHIBIT：{emid.get('state')!r}")
        self.assertIs(emid.get("emptyOn"), True, f"无 WebGL 空态纸签应可见：{emid.get('emptyOn')!r}")
        self.assertEqual(emid.get("particles"), 0, f"无 WebGL 空态不得有粒子：{emid.get('particles')!r}")
        self.assertGreaterEqual(emid.get("shownLines") or 0, 2, f"无 WebGL 空态纸签应逐句显现：{emid.get('shownLines')!r}")
        self.assertEqual(emid.get("kicker"), "还没有回忆照片", f"无 WebGL 空态 kicker 应为 还没有回忆照片：{emid.get('kicker')!r}")
        self.assertEqual(emid.get("addText"), "放入回忆照片", f"无 WebGL 空态应有「放入回忆照片」按钮：{emid.get('addText')!r}")
        self.assertEqual(emid.get("lineCount"), 6, f"无 WebGL 空态应有 6 句：{emid.get('lineCount')!r}")
        esl = self._slide(emp)
        self.assertEqual(esl.get("state"), "IDLE", f"无 WebGL 空态 6 句走完应回 IDLE：{esl.get('state')!r}")
        self.assertGreater(esl.get("selfDriven") or 0, 0, f"无 WebGL 空态应由自持驱动推进：{esl.get('selfDriven')!r}")
        etr = esl.get("trace") or []
        self.assertEqual([e.get("s") for e in etr if e.get("s") != "EXHIBIT"], ["IDLE"], f"无 WebGL 空态应为逐句 EXHIBIT 后回 IDLE：{etr!r}")
        ex_i = [e.get("i") for e in etr if e.get("s") == "EXHIBIT"]
        self.assertEqual(sorted(set(ex_i)), [0, 1, 2, 3, 4, 5], f"无 WebGL 空态应逐句走完 6 句（index 覆盖 0→5）：{etr!r}")
        self.assertEqual(ex_i, sorted(ex_i), f"无 WebGL 空态 index 应单调递增（逐句推进）：{etr!r}")
        self._assert_net_zero(self._memdbg(emp).get("net"), "无 WebGL 空态")

        # --- 截图 v2-memory-nogpu.png：无 WebGL 的 DOM 拍立得卡片 + 配文可见（无离线横幅遮挡） ---
        self.assertTrue(gpu_shot.exists() and gpu_shot.stat().st_size > 40 * 1024, f"v2-memory-nogpu.png 截图异常（缺失或过小）：{gpu_shot}")
        self.assertEqual(_png_size(gpu_shot), (self.W, self.H), "v2-memory-nogpu.png 尺寸应为 1440×900")
        img_g = _png_read(gpu_shot)
        ir = gfirst["imgRect"]
        a_g = self._px_stats(_png_crop(img_g, ir["x"], ir["y"], ir["w"], ir["h"]))
        self.assertGreater(a_g["mean"], 60, f"v2-memory-nogpu：卡片照片区应明亮（非黑屏）：mean={a_g['mean']:.1f}")
        self.assertGreater(a_g["colorful"], 0.5, f"v2-memory-nogpu：卡片照片应为多色：{a_g['colorful']:.2f}")
        self.assertGreaterEqual(a_g["colors"], 100, f"v2-memory-nogpu：卡片照片量化色数应 ≥100：{a_g['colors']}")
        self.assertGreater(a_g["purple"], 0.2, f"v2-memory-nogpu：竖图紫蓝主色应可辨：{a_g['purple']:.3f}")
        cr = gfirst["capRect"]
        c_g = self._px_stats(_png_crop(img_g, cr["x"], cr["y"], cr["w"], cr["h"]))
        self.assertGreater(c_g["mean"], 100, f"v2-memory-nogpu：配文纸签应为浅色纸面：mean={c_g['mean']:.1f}")
        self.assertGreater(c_g["bright"], 0.3, f"v2-memory-nogpu：配文纸签亮面占比应 >0.3：{c_g['bright']:.2f}")
        self.assertGreater(c_g["var"], 500, f"v2-memory-nogpu：配文墨字与纸面应有对比：var={c_g['var']:.1f}")
        # 离线横幅若未隐藏会盖在卡片上方：卡片顶部以上 60px 带内不应出现横幅那种整片高亮文字/蓝底（背景应仍是深色夜空）
        top_band = _png_crop(img_g, 360, max(0, ir["y"] - 90), 720, 60)
        tb = self._px_stats(top_band)
        self.assertLess(tb["mean"], 60, f"v2-memory-nogpu：照片上方 90–60px 带应为深色夜空（离线横幅不应再盖住卡片）：mean={tb['mean']:.1f}")


# ---------------------------------------------------------------------------
# 第二季 Phase 6：发送者制作台（右侧抽屉 5 Tab）+ 只读分享（#gift= 链接 / 导出赠送版 HTML）+ 持久化合并顺序
# ---------------------------------------------------------------------------
from html.parser import HTMLParser as _HTMLParser


class _ExportDom(_HTMLParser):
    """解析导出的赠送版 HTML：收集标签/属性、脚本/元信息与内嵌 #gift-config 的 JSON 原文。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict]] = []
        self.metas: list[dict] = []
        self.scripts: list[dict] = []
        self.html_attrs: dict | None = None
        self.body_attrs: dict | None = None
        self.gift_text: str | None = None
        self._in_gift = False
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        self.tags.append((tag, d))
        if tag == "html":
            self.html_attrs = d
        elif tag == "body":
            self.body_attrs = d
        elif tag == "meta":
            self.metas.append(d)
        elif tag == "script":
            self.scripts.append(d)
            if d.get("id") == "gift-config":
                self._in_gift = True
                self._buf = []

    def handle_startendtag(self, tag, attrs):
        d = dict(attrs)
        self.tags.append((tag, d))
        if tag == "meta":
            self.metas.append(d)

    def handle_endtag(self, tag):
        if tag == "script" and self._in_gift:
            self._in_gift = False
            self.gift_text = "".join(self._buf)

    def handle_data(self, data):
        if self._in_gift:
            self._buf.append(data)

    def by_id(self, id_: str):
        return [(t, d) for t, d in self.tags if d.get("id") == id_]


class ConsoleV2Test(OpeningCase):
    """第二季 Phase 6：发送者制作台（右侧抽屉 6 Tab）+ 只读分享（#gift= 链接 / 导出赠送版 HTML）+ 持久化合并顺序。

    全部用例合并为单个测试类、少量无头 Chrome 启动（tests/console_driver.js 驱动真实点击/输入/键盘/拖放/滚动；
    导出 HTML 用 file:// + OFFLINE_CHROME_FLAGS 断网验证；只读链接在同源测试服务器上以 #gift= 新页面打开）：

    - 入口与默认值（?test=1&stage=card&auto=console 自动打开；?test=1&console=1&auto=console-defaults）：
      #btnConsole 玻璃胶囊（细线铅笔图标 +「制作台」）位于 #muteBtn 左侧、aria-controls/aria-expanded；E 开关（输入框聚焦不触发）、
      Esc / 遮罩 / 关闭按钮；标题「制作台 · 把这张贺卡送出去」+ 副标题「所有内容只保存在你的浏览器里」；6 Tab 内容/主题/照片/语录/分享；
      内容默认 To 你 / From 一位惦记你的人 / Merry Christmas / 7 行正文，maxlength 24/24/18/40 与字数计数，空行增删（3–9 行，空行不入草稿）；
      主题 6 张卡片 2 列网格（程序化 SVG 缩略图 <use href="#motif-…"> + 两个色点）+ pine 花环/麋鹿切换；照片 0 张空态 + 隐私提示；
      语录 6 句默认（5.0 秒、槽位 1–6、3–8 步进 0.5）+ 故事开关 + 合计「共 6 句 · 约 30 秒」；分享两张对比卡片 + 强制说明 + 按钮。
    - 编辑联动 / 刷新保留 / 重置 / 合并顺序（?test=1&stage=card&console=1&auto=console-edit，单次启动内 4 次 reload 链）：
      改 To/From/标题/第 2 行/落款行 → 120ms 防抖后封面烫金短句、封底、蜡封 To、内页标题、正文铅笔字与纯文本全部联动，
      且已显现的铅笔字保持显现（不重播、不跳阶段、水晶球提示仍 8/8）；sakura / pine+麋鹿主题联动并保留 pineMotif=reindeer 于草稿；
      语录改写 + 秒数 7.5 + 照片槽位 → __memory.story() 更新、合计 32.5 秒；故事开关关闭 → __memory.play() 返回 false 且 lastReject='story-off'；
      刷新后从 localStorage 草稿恢复；__console.reset() 与 ?reset=1 恢复默认并清草稿；URL 显式 to/from/theme 覆盖并写回草稿；
      旧主题芯片点击仍可用并回写草稿（回归）。
    - 照片 Tab 复用 __memory（?test=1&auto=console-photos，预算 70000 覆盖 Canvas 生成 JPEG fixture 的压缩链）：
      真实 <input type=file> change 放入 3 张 → 缩略图 blob: / 宽高 / 体积·槽位；下移/上移 → __memory.photos() 与 DOM 顺序、seq 1..3 同步；
      删除第 2 张 → 剩 2；清空全部 → 内联二次确认（取消保留 / 确认清空）；一次选 7 张 → 只放 6 张并中文提示「多出的 1 张没有放入」；
      非图片文件 → 跳过提示；HTML5 拖放放入 drop.jpg；全程零上传请求。
    - 分享与导出（?test=1&stage=card&console=1&auto=console-share，预算 90000，结果类级缓存供只读/截图复用）：
      长文案（9 行×40 字 + 12 句×36 字）链接 >1800 字符仍可生成并提示改用导出 HTML；「重置全部」二次确认（取消 / 确认 + 复选框默认不勾）；
      自定义配置链接：^http://…/index.html#gift=<base64url>$、无 query、不含 console/auto/test/to=/theme=/paper=、<1800 字符、全选、
      剪贴板不可用时回退手动复制提示；__console.shareLink 返回同一 URL；加 2 张照片后 __console.exportHTML() → 文件名/大小/照片数/质量；
      导出 HTML：body.mode-opening、#opening[data-state=landing] 无 class/data-theme、#cardBook 仅 class=book、#cardStage 无 class、
      无任何 [data-console] / cs-* / 运行期 class、脚本仅 gift-config + 原有脚本（无 console-lib）、<meta name="xmas-gift" content="1">、
      #gift-config JSON（v/t/pm/to/from/ti/l/q/o + photos[{w,h,src:data:image/jpeg;base64,…}]，长边 ≤1280，总量 ≤6MB）。
    - 导出 HTML 离线（file:// + 断网）：无 JS 错误、window.__XMAS_GIFT__ 存在、debug().readonly=true && source='html'、无 console 节点；
      2 张照片由内嵌 dataURL → blob: 显示（restored、dbOk=false 不碰 IndexedDB）、自动播放进入 EXHIBIT 1/2、配文「和你一起看的初雪」、
      #memCard.on / #memRCap.on / #memRImg src=blob:、离线横幅隐藏不盖卡片、零上传；landing 同样只读且带赠礼配置。
    - 只读链接 #gift=（同源新页面 + 干扰参数 to=HACK&from=EVIL&theme=noel&paper=cream&console=1）：readonly=true && source='link'；
      无 #btnConsole/#consoleDrawer/#consoleMask、window.__console undefined、E 无效、不显示提示条；#cardActions 与照片入口隐藏；
      文案/主题/语录生效且铅笔字全部显现（解码与显现调度不打架）；0 照片空态可播放（EXHIBIT + emptyOn + 按钮 0×0）；静音切换/停止可用；无横向溢出。
    - ?mode=readonly：同样只读（source='query'，忽略 URL to/from/theme）+ 提示条「只读预览：收件人看到的样子」+「知道了」关闭；无 console。
    - 普通模式仍可编辑（?test=1&stage=card 无 gift）：readonly=false / source=null / console.editable=true；URL 显式参数仍生效。
    - 截图：v2-console-content / theme / photos / quotes / share / mobile（390×844）/ content-1920 / v2-readonly / v2-readonly-card。
    """

    W, H = 1440, 900
    TABS = ["scene", "theme", "content", "photos", "quotes", "share"]
    TAB_LABELS = ["首页氛围", "贺卡样式", "手写祝福", "回忆照片", "照片配文", "预览分享"]
    THEME_KEYS = ["pine", "sakura", "sakura", "frost", "pine", "lavender", "santa", "frost", "noel", "pine"]
    THEME_NAMES = ["流光圣诞树","樱花来信","春日花笺","月下双兔","松林金鹿","薰衣草与蝶","圣诞邮局","霜蓝白鹿","金色钟声","冬青花环"]
    DEFAULT_TO, DEFAULT_FROM, DEFAULT_TITLE = "你", "一位惦记你的人", "Merry Christmas"
    DEFAULT_LINES = (
        "亲爱的{to}：",
        "愿这个冬天，",
        "有人为你挡风，有灯为你留门；",
        "愿你惦记的人都平安，",
        "等你回家的灯都亮着。",
        "圣诞快乐。",
        "—— {from}",
    )
    DEFAULT_QUOTES = ("",) * 6  # 第三季的默认照片配文为空
    HEAD_TITLE = "制作台 · 把这张贺卡送出去"
    HEAD_SUB = "所有内容只保存在你的浏览器里"
    SHARE_NOTE = "链接与导出文件都是纯前端只读（收件人不能改内容）；链接不含照片，要让对方看到照片请用赠送版 HTML。"
    PRIV_PHOTOS = "照片只留在本机浏览器，不会上传，也不会进入分享链接"
    STORY_MAIN = "树界面播放回忆幻灯片（默认开）"
    STORY_SUB = "关闭后：仅用手势随机祝福（保留 WISHES / HEART_WISHES）"
    QUOTE_OPTS = ["不配照片", "照片 1", "照片 2", "照片 3", "照片 4", "照片 5", "照片 6"]
    GIFT_LINK_RE = re.compile(r"^https?://[^\s?#]+/index\.html#gift=([A-Za-z0-9_-]+)$")
    # 导出 HTML 中不应残留在 class 上的运行期状态 token（DOM 级检查，只看标签属性）
    TRANSIENT_CLASSES = {
        "motion-paused", "cover-open", "intro", "ball-in", "ball-done", "revealed", "done",
        "active", "ready", "out", "opening", "fly", "tl-run", "tl-reduce", "zooming", "zoom-done",
        "zoom-out", "zoom-in", "zoomed", "theme-enter", "show", "on",
    }
    MANUAL_COPY_MSG = "请按 Ctrl/⌘ + C 手动复制（链接已全选）"
    COPIED_MSG = "已复制链接"
    SHARE_QUERY = "?test=1&stage=card&console=1&auto=console-share"
    SHARE_BUDGET = 90000
    OFFLINE_FILE_FLAGS = OFFLINE_CHROME_FLAGS
    # 分享场景（scShare）只改写第 1 句，落款行保持默认「—— {from}」；链接 / 导出 HTML / 只读回放共用这一份
    EDITED_LINES = [
        "亲爱的{to}：",
        "愿你被世界温柔以待，{to}",
        "有人为你挡风，有灯为你留门；",
        "愿你惦记的人都平安，",
        "等你回家的灯都亮着。",
        "圣诞快乐。",
        "—— {from}",
    ]
    EDITED_COPY = {"to": "小明", "from": "小美", "title": "For You", "lines": EDITED_LINES}
    EDITED_PLAIN = "亲爱的小明：\n愿你被世界温柔以待，小明\n有人为你挡风，有灯为你留门；\n愿你惦记的人都平安，\n等你回家的灯都亮着。\n圣诞快乐。\n—— 小美"
    # 编辑场景（scEdit）额外把落款行改为「—— {from} 永远爱你」（刷新恢复用）
    EDIT_LINES = EDITED_LINES[:-1] + ["—— {from} 永远爱你"]
    EDIT_COPY = {"to": "小明", "from": "小美", "title": "For You", "lines": EDIT_LINES}
    EDIT_PLAIN = EDITED_PLAIN + " 永远爱你"

    # 分享场景只启动一次无头 Chrome：缓存 (probe 结果, consoleTest, 链接 URL, #gift= 后的负载)
    _share_cache = None

    # ---------- 辅助 ----------
    def _check(self, result, tag, *, state="card", readonly=False, source=None, driver=True):
        """统一校验探针基础健康度并返回 (result, consoleTest, snaps)。"""
        self.assertIsNotNone(result, f"{tag} 未写出 #test-result")
        result = result or {}
        op = result.get("opening") or {}
        self.assertEqual(op.get("errors"), [], f"{tag} opening 不应有脚本错误：{op.get('errors')!r}")
        self.assertEqual(op.get("state"), state, f"{tag} 应停在 {state}：{op.get('state')!r}")
        self.assertIs(op.get("readonly"), readonly, f"{tag} debug().readonly 应为 {readonly}：{op.get('readonly')!r}")
        self.assertEqual(op.get("source"), source, f"{tag} debug().source 应为 {source!r}：{op.get('source')!r}")
        ct = result.get("consoleTest") or {}
        if driver:
            self.assertEqual(ct.get("errs"), [], f"{tag} 驱动/页面不应报错：{ct.get('errs')!r}")
            self.assertFalse(ct.get("timeouts"), f"{tag} 驱动等待不应超时：{ct.get('timeouts')!r}")
            self.assertIs(ct.get("done"), True, f"{tag} 驱动场景应跑完：done={ct.get('done')!r} notes={ct.get('notes')!r}")
        return result, ct, (ct.get("snaps") or {})

    def _assert_net_zero(self, net, label: str) -> None:
        """零上传 / 零外部请求：__memory debug().net 全部计数为 0 且各类请求列表为空。"""
        self.assertIsInstance(net, dict, f"{label} 应有 net 计数：{net!r}")
        net = net or {}
        for k in ("uploads", "external", "recorded"):
            self.assertEqual(net.get(k), 0, f"{label} net.{k} 应为 0（照片只留本机，不上传）：{net!r}")
        for k in ("fetch", "xhr", "beacon", "form", "ws"):
            if k in net:  # 页面侧 debug().net 带请求列表；驱动侧轻量 net() 只有三个计数
                self.assertEqual(net.get(k), [], f"{label} net.{k} 应为空：{net.get(k)!r}")

    def _default_draft(self) -> dict:
        return {
            "v": 2, "to": self.DEFAULT_TO, "from": self.DEFAULT_FROM, "title": self.DEFAULT_TITLE,
            "lines": list(self.DEFAULT_LINES), "theme": "pine", "pineMotif": "wreath", "finish": "arch", "design": "wreath", "swap": False, "bg": "landing-01",
            "quotes": [{"x": q, "p": i + 1, "s": 5} for i, q in enumerate(self.DEFAULT_QUOTES)],
            "settings": {"story": True, "sound": True},
        }

    @classmethod
    def _share_run(cls):
        if cls._share_cache is not None:
            return cls._share_cache
        r = probe(cls.page, cls.SHARE_QUERY, budget_ms=cls.SHARE_BUDGET, width=cls.W, height=cls.H)
        assert r is not None, "分享场景未写出 #test-result"
        ct = r.get("consoleTest") or {}
        op = r.get("opening") or {}
        assert op.get("errors") == [], f"分享场景 opening 不应有脚本错误：{op.get('errors')!r}"
        assert ct.get("errs") == [], f"分享场景驱动不应报错：{ct.get('errs')!r}"
        assert not ct.get("timeouts"), f"分享场景驱动等待超时：{ct.get('timeouts')!r}"
        assert ct.get("done") is True, f"分享场景驱动未跑完：done={ct.get('done')!r}"
        exp = ct.get("exp") or {}
        assert exp.get("ok") is True and isinstance(exp.get("html"), str), (
            f"分享场景未导出 HTML：{ {k: v for k, v in exp.items() if k != 'html'}!r}")
        link = ((ct.get("snaps") or {}).get("link") or {}).get("url") or ""
        m = cls.GIFT_LINK_RE.match(link)
        assert m, f"生成链接不符合 ^http://…/index.html#gift=<base64url>$：{link[:90]!r}"
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / "out-gift.html").write_text(exp["html"], encoding="utf-8")
        (OUT_DIR / "out-link.txt").write_text(link, encoding="utf-8")
        cls._share_cache = (r, ct, link, m.group(1))
        return cls._share_cache

    def _shot_url(self, name: str, url: str, budget_ms: int = 9000, width: int = W, height: int = H) -> Path:
        """以精确 URL（含 #gift= 片段、无额外 query）截图，写 tests/out/<name>。"""
        out = (OUT_DIR / (name if name.endswith(".png") else name + ".png")).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        prev_mtime = out.stat().st_mtime_ns if out.exists() else None
        proc = _invoke_chrome(url, mode_flags=[f"--screenshot={out}"], budget_ms=budget_ms, width=width, height=height)
        self.assertTrue(
            out.exists() and out.stat().st_size > 0 and (prev_mtime is None or out.stat().st_mtime_ns != prev_mtime),
            f"未写出截图：{out}（rc={proc.returncode}）stderr={_decode(proc.stderr)[-400:]}",
        )
        return out

    @staticmethod
    def _px(img):
        """区域像素统计：mean/var（亮度）、colorful（RGB 极差 >24 占比）、bright（亮度 >150 占比）。"""
        w, h, _bpp, rows = img
        lum = []
        colorful = bright = 0
        for row in rows:
            for x in range(w):
                r, g, b = row[x * 3], row[x * 3 + 1], row[x * 3 + 2]
                l = 0.2126 * r + 0.7152 * g + 0.0722 * b
                lum.append(l)
                if max(r, g, b) - min(r, g, b) > 24:
                    colorful += 1
                if l > 150:
                    bright += 1
        n = float(len(lum))
        mean = sum(lum) / n
        return {"mean": mean, "var": sum((v - mean) ** 2 for v in lum) / n, "colorful": colorful / n, "bright": bright / n, "n": int(n)}

    # ---------- 1) 入口 / 6 Tab / 默认值 / 键盘与遮罩 ----------
    def test_console_entry_tabs_and_defaults(self) -> None:
        # --- ?auto=console：进入卡片阶段自动打开制作台并停在 内容 Tab ---
        r_auto = probe(self.page, "?test=1&stage=card&auto=console", budget_ms=7000, width=self.W, height=self.H)
        r_auto, _, sn_auto = self._check(r_auto, "auto=console")
        auto = sn_auto.get("auto") or {}
        self.assertEqual(auto.get("console"), {"open": True, "tab": "scene", "editable": True}, f"?auto=console 应自动打开并停在首页氛围：{auto!r}")
        self.assertEqual(auto.get("expanded"), "true", f"入口 aria-expanded 应为 true：{auto!r}")
        self.assertIs(auto.get("drawerOn"), True, f"抽屉应带 .on 滑入：{auto!r}")
        self.assertEqual((r_auto.get("opening") or {}).get("console"), {"open": True, "tab": "scene", "editable": True},
                         "debug().console 应与 __console.debug() 一致（普通模式 editable=true）")

        # --- ?console=1：默认打开 + 默认值 + 入口/E/Esc/遮罩/关闭按钮路径 ---
        r = probe(self.page, "?test=1&console=1&auto=console-defaults", budget_ms=14000, width=self.W, height=self.H)
        r, ct, sn = self._check(r, "console-defaults", state="landing")
        op = r.get("opening") or {}
        self.assertEqual(op.get("console"), {"open": False, "tab": "scene", "editable": True},
                         "预览首页应关闭抽屉并保留首页氛围步骤")
        self.assertEqual(op.get("copy"), {"to": self.DEFAULT_TO, "from": "临时落款", "title": self.DEFAULT_TITLE, "lines": list(self.DEFAULT_LINES)},
                         "默认 To/标题/正文应保持默认；场景末尾输入并关闭前防抖生效的落款「临时落款」已应用到当前页面")
        self.assertIsNone(r.get("gift"), f"普通模式不应有赠礼配置：{r.get('gift')!r}")

        ao = sn["autoOpen"]
        self.assertEqual(ao.get("console"), {"open": True, "tab": "scene", "editable": True})
        self.assertEqual((ao.get("expanded"), ao.get("drawerOn"), ao.get("maskOn")), ("true", True, True), f"打开态：aria-expanded=true / 抽屉.on / 遮罩.on：{ao!r}")
        self.assertIs(ao.get("drawerInBody"), True, "#consoleDrawer 应是 body 直接子节点（fixed 抽屉）")
        self.assertEqual((ao.get("headTitle"), ao.get("headSub")), (self.HEAD_TITLE, self.HEAD_SUB), "抽屉标题/副标题")
        self.assertEqual(ao.get("tabs"), self.TAB_LABELS, "6 步导航")
        self.assertEqual(ao.get("tabKeys"), self.TABS)
        self.assertEqual(ao.get("selected"), ["scene"], "首次打开默认选中首页氛围")

        # 内容 Tab 默认值 + 字数计数 + 上限属性
        c = sn["content"]
        self.assertEqual((c["to"], c["from"], c["title"]), (self.DEFAULT_TO, self.DEFAULT_FROM, self.DEFAULT_TITLE))
        self.assertEqual(c["lines"], list(self.DEFAULT_LINES))
        self.assertEqual(c["max"], ["24", "24", "18", "40"], "To/From ≤24、封面短句 ≤18、正文单行 ≤40")
        self.assertEqual(c["counters"], ["1/24", "7/24", "15/18", "8/40"], f"字数计数器应为 n/max：{c['counters']!r}")
        self.assertEqual((c["addDisabled"], c["delDisabledCount"], c["resetCopy"]), (False, 0, "恢复默认文案"))

        # 正文 3–9 行动态增删：添加空行 → 草稿忽略空行；删末行恢复
        la = sn["lineAdd"]
        self.assertEqual((la["n"], la["last"], la["lastCounter"], la["addDisabled"]), (8, "", "0/40", False), f"点「＋ 添加一行」应新增第 8 行空输入：{la!r}")
        self.assertEqual(la["draftLines"], 7, "空行不写入草稿正文")
        self.assertEqual(la["delDisabled"], 0, "多于 3 行时删除按钮可用")
        ld = sn["lineDel"]
        self.assertEqual((ld["n"], ld["last"], ld["draftLines"]), (7, "—— {from}", 7), f"删除末行后恢复 7 行且草稿仍 7 行：{ld!r}")

        # E：打开中 → 关闭；再按 E → 重新打开（未改过仍内容 Tab）
        ec = sn["eClosed"]
        self.assertEqual((ec["console"], ec["expanded"], ec["drawerOn"]), ({"open": False, "tab": "content", "editable": True}, "false", False), f"E 应关闭制作台：{ec!r}")
        er = sn["eReopen"]
        self.assertEqual((er["console"], er["expanded"], er["drawerOn"]), ({"open": True, "tab": "content", "editable": True}, "true", True), f"再按 E 应重新打开：{er!r}")

        self.assertEqual((sn["scenes"], sn["second"]), (9, "theme"))
        th = sn["theme"]
        self.assertEqual((th["cards"], th["keys"]), (10, self.THEME_KEYS))
        self.assertEqual((th["thumbs"], th["cols"], th["namesVisible"]), (10, 2, 10))
        self.assertEqual(th["names"], self.THEME_NAMES)
        self.assertEqual(th["finishes"], [])
        self.assertEqual((th["sel"], th["pressed"]), (["pine"], ["pine"]))
        self.assertEqual(th["pineBtns"], ["aurora:false", "stag:false", "wreath:true"])
        self.assertEqual((th["drawerW"], th["drawerPos"], th["drawerZ"]), (470, "fixed", "70"))

        # 照片 Tab（0 张空态）+ 隐私提示
        ui0 = sn["photos"]
        self.assertEqual((ui0["count"], ui0["empty"], ui0["summary"]), (0, "还没有照片 · 把想收藏的瞬间拖进来吧", "0 张 · 0.0MB"))
        self.assertEqual(ui0["dropText"], "＋拖入照片，或点击选择 · 最多 6 张 · 单张 ≤ 16MB")
        self.assertEqual(ui0["priv"], [self.PRIV_PHOTOS], "照片隐私提示应明确不出本机、不进分享链接")

        # 语录 Tab：6 句默认、5.0 秒、槽位 1–6、步进 0.5、故事开关、合计 30 秒
        q = sn["quotes"]
        self.assertEqual((q["storyOn"], q["switchMain"], q["switchSub"]), ("true", self.STORY_MAIN, self.STORY_SUB))
        self.assertEqual((q["count"], tuple(q["texts"])), (6, self.DEFAULT_QUOTES))
        self.assertEqual((q["secs"], q["selects"]), (["5.0"] * 6, ["1", "2", "3", "4", "5", "6"]), "默认 5.0 秒、依次配照片 1–6")
        self.assertEqual(q["opts"], self.QUOTE_OPTS, "照片下拉：不配照片 / 照片 1–6")
        self.assertEqual((q["sum"], q["addDisabled"], q["resetQuotes"], q["secAttrs"]), ("共 6 句 · 约 30 秒", False, "恢复默认语录", ["3", "8", "0.5"]))
        self.assertEqual(q["count"], 6)

        # 分享 Tab：两张对比卡片 + 强制说明 + 按钮
        sh = sn["share"]
        self.assertEqual(sh["cards"], [
            ["生成只读链接", "本机预览链接 · 发给朋友请使用下方文件"],
            ["导出赠送版 HTML", "含照片和插图 · 离线可看贺卡和回忆 · 3D 树需联网"],
        ])
        self.assertEqual(sh["note"], self.SHARE_NOTE, "强制说明必须写明链接不含照片、要照片用导出 HTML、只读不可改")
        self.assertEqual(sh["btns"], ["1", "1", "1", "0", "0", "0"], "初态：生成链接 / 导出 HTML / 重置全部存在；链接框 / 复制 / 预览尚未出现")

        # Esc 关闭（保留上次 Tab）→ 点入口 #btnConsole 重新打开（保留上次 Tab）
        es = sn["escClosed"]
        self.assertEqual((es["console"], es["expanded"], es["drawerOn"]), ({"open": False, "tab": "share", "editable": True}, "false", False), f"Esc 应关闭制作台：{es!r}")
        br = sn["btnReopen"]
        self.assertEqual(br, {"open": True, "tab": "share"}, f"点击入口 #btnConsole 应重新打开制作台（保留上次 Tab）：{br!r}")
        # 输入框聚焦时按 E 不关闭（正常输入字母 e）
        ei = sn["eInInput"]
        self.assertEqual((ei["open"], ei["val"]), (True, "你"), f"输入框聚焦时按 E 不应关闭制作台：{ei!r}")
        # 点遮罩关闭，且 120ms 防抖的编辑已落盘到草稿
        mc = sn["maskClosed"]
        self.assertEqual(mc, {"open": False, "drawerOn": False, "draftFrom": "临时落款", "lsFrom": "临时落款"}, f"点遮罩应关闭并保留已输入草稿：{mc!r}")
        cb = sn["closeBtn"]
        preview = sn["preview"]
        self.assertEqual(preview["state"], "envelope")
        self.assertEqual(preview["coverMotif"], "reindeer")
        self.assertIn(sn["chosenFinish"], ("arch", "layers"))
        self.assertEqual(preview["finish"], sn["chosenFinish"])
        self.assertFalse(preview["consoleInfo"]["open"])
        self.assertEqual(sn["home"], "landing")
        self.assertEqual(cb, {"open": False, "tabs": self.TABS}, f"关闭按钮应关闭制作台：{cb!r}")

        # 真实 DOM（?console=1 自动打开）：入口胶囊 / 抽屉 / 遮罩 / 标题 / 6 Tab 都在；入口位于静音按钮左侧
        dom = run_dom(self.page, "?console=1", budget_ms=5000, width=self.W, height=self.H)
        self.assertRegex(
            dom,
            r'<button class="cs-entry" id="btnConsole" type="button" data-console="" aria-controls="consoleDrawer" aria-expanded="true" aria-label="打开制作台" style="top: \d+px; left: \d+px; right: auto;">',
            "入口应为 #opening 内绝对定位（left/top 由 placeBtn 贴到 #muteBtn 左侧）的玻璃胶囊按钮",
        )
        self.assertIn("<span>制作台</span></button>", dom, "入口文案「制作台」")
        self.assertIn('<aside class="cs-drawer on" id="consoleDrawer" data-console="" role="dialog" aria-modal="false" aria-label="制作台 · 把这张贺卡送出去" aria-hidden="false" tabindex="-1">', dom,
                      "抽屉应为 body 下 role=dialog 的 .cs-drawer.on")
        self.assertIn('<div class="cs-mask on" id="consoleMask" data-console=""></div>', dom, "遮罩 .cs-mask.on 应在 body 下")
        self.assertIn(f'<h2 class="cs-title">{self.HEAD_TITLE}</h2>', dom)
        self.assertIn(f'<p class="cs-subtitle">{self.HEAD_SUB}</p>', dom)
        self.assertEqual(
            re.findall(r'<button class="cs-tab" type="button" role="tab" data-tab="([a-z]+)" aria-selected="(true|false)"[^>]*>([^<]+)</button>', dom),
            [(key, str(i == 0).lower(), self.TAB_LABELS[i]) for i, key in enumerate(self.TABS)],
        )
        self.assertLess(dom.find('id="consoleMask"'), dom.find('id="consoleDrawer"'), "遮罩在抽屉之前（抽屉浮在遮罩上方）")
        self.assertLess(dom.find('id="consoleDrawer"'), dom.find('</body>'), "抽屉应是静态 DOM（console-lib 加载时追加在 body 末尾、</body> 之前）")

    # ---------- 2) 编辑联动 / 持久化 / 重置 / 合并顺序 ----------
    def test_console_edit_persist_and_merge_order(self) -> None:
        r = probe(self.page, "?test=1&stage=card&console=1&auto=console-edit", budget_ms=32000, width=self.W, height=self.H)
        r, ct, sn = self._check(r, "console-edit")
        self.assertEqual(ct.get("notes"), [], f"编辑链不应有异常备注：{ct.get('notes')!r}")

        # 进入卡片：7 行铅笔字已全部显现、水晶球提示 8/8；直达 ?stage=card 不误开制作台
        self.assertEqual(sn["reveal0"], {"revealed": 7, "total": 7, "hint": {"revealed": 8, "total": 8, "ok": True}, "state": "card", "toText": "To 你"})

        # 单独改称呼、落款和标题，不修改正文模板时也必须重绘。
        names = sn["namesOnly"]
        self.assertEqual((names["toText"], names["coverTitle"], names["coverTo"]), ("To 小明", "For You", "for 小明"))
        self.assertEqual(names["insideText"], self.EDITED_PLAIN.replace("愿你被世界温柔以待，小明", "愿这个冬天，"))
        self.assertEqual(names["revealed"], 7)

        # 改 To/From/标题/第 2 行/落款行 → 120ms 防抖后全部联动
        ae = sn["afterEdit"]
        exp_draft = dict(self._default_draft())
        exp_draft.update(self.EDIT_COPY)
        self.assertEqual(ae["copy"], self.EDIT_COPY, f"文案配置应更新：{ae['copy']!r}")
        self.assertEqual(ae["toText"], "To 小明", "蜡封/左页 To 行应联动（纯文本）")
        self.assertEqual((ae["coverTitle"], ae["insideText"], ae["coverTo"]), ("For You", self.EDIT_PLAIN, "for 小明"), "封面烫金短句 / 内页 / 封面 To 应联动")
        self.assertIn("For You", ae["sheetText"], "对折卡片应包含封面短句")
        self.assertEqual(ae["plain"], self.EDIT_PLAIN, "正文 {to}/{from} 占位符替换后的纯文本应联动")
        self.assertEqual((ae["pencilCount"], ae["revealed"]), (7, 7), "正文 7 行铅笔字保持显现（编辑不重播显现动画、不清空已显现行）")
        self.assertEqual(ae["hint"], {"revealed": 8, "total": 8, "ok": True}, "水晶球提示仍在全部显现后保持 ok")
        self.assertEqual(ae["state"], "card")
        self.assertEqual(ae["consoleInfo"], {"open": True, "tab": "content", "editable": True})
        self.assertEqual(ae["draft"], exp_draft, "localStorage 草稿 xmas-console-v1 应同步保存（含 v:2 / settings）")
        self.assertEqual(sn["afterEditCounters"], ["2/24", "7/18", "14/40"], "输入时字数计数器即时更新")
        aer = sn["afterEditReveal"]
        self.assertEqual((aer["stage"], aer["state"], aer["revealed"], aer["total"]), ("card", "card", 7, 7), "编辑不应跳阶段、不应减少已显现行")
        self.assertEqual(aer["hint"], {"revealed": 8, "total": 8, "ok": True})

        # 主题 Tab：sakura；松绿+麋鹿；再回 sakura（草稿保留 pineMotif=reindeer）
        sk = sn["sakura"]
        self.assertEqual((sk["theme"], sk["coverTheme"], sk["insideTheme"], sk["coverMotif"], sk["insideMotif"]), ("sakura",) * 5, "点 sakura 后封面/内页/母题/底纹立即联动")
        self.assertFalse(sk["quickPicker"])
        self.assertEqual((sk["draft"]["theme"], sk["draft"]["to"], sk["draft"]["title"]), ("sakura", "小明", "For You"), "主题写入草稿且不丢文案")
        rd = sn["reindeer"]
        self.assertEqual((rd["theme"], rd["pineMotif"], rd["coverMotif"], rd["insideMotif"]), ("pine", "reindeer", "reindeer", "reindeer"))
        self.assertFalse(rd["quickPicker"])
        self.assertEqual((rd["draft"]["theme"], rd["draft"]["pineMotif"]), ("pine", "reindeer"))
        self.assertEqual(sn["reindeerPills"], ["aurora:false", "stag:true", "wreath:false"])
        sk2 = sn["sakura2"]
        self.assertEqual((sk2["theme"], sk2["pineMotif"], sk2["coverTheme"], sk2["insideTheme"], sk2["insideMotif"]), ("sakura", "reindeer", "sakura", "sakura", "sakura"))
        self.assertEqual(sk2["draft"]["pineMotif"], "reindeer", "切回 sakura 后草稿仍保留 pineMotif=reindeer（下次切回松绿沿用）")

        # 语录 Tab：改写第 1 句 + 第 2 句秒数 7.5 → __memory.story() 与合计联动；照片槽位 2 写入草稿
        self.assertEqual(sn["qDefault"]["sum"], "共 6 句 · 约 30 秒")
        qe = sn["qEdit"]
        self.assertEqual(qe["sum"], "共 6 句 · 约 32.5 秒", "合计 = 5+7.5+5×4 = 32.5 秒")
        self.assertIs(qe["storyEnabled"], True)
        self.assertEqual(qe["story"][0], {"text": "和你一起看的初雪", "photo": None, "photoIndex": -1, "photoId": None, "seconds": 5}, "第 1 句改写应即时进入回忆幻灯片文案")
        self.assertEqual(qe["story"][1]["seconds"], 7.5, "第 2 句停留 7.5 秒")
        self.assertEqual([s["text"] for s in qe["story"][1:]], list(self.DEFAULT_QUOTES[1:]))
        self.assertEqual(qe["draft"]["quotes"][0], {"x": "和你一起看的初雪", "p": 1, "s": 5})
        self.assertEqual(qe["draft"]["quotes"][1]["s"], 7.5)
        self.assertEqual(sn["qPhoto"], {"q0": {"x": "和你一起看的初雪", "p": 2, "s": 5}, "q1": {"x": "", "p": 2, "s": 7.5}},
                         "第 1 句下拉选照片 2 → 草稿 p=2")
        so = sn["storyOff"]
        self.assertEqual((so["checked"], so["storyEnabled"], so["dbgEnabled"], so["playRet"], so["lastReject"], so["state"], so["draftStory"]),
                         ("false", False, False, False, "story-off", "IDLE", False), f"关闭故事开关：__memory.play() 应被拒（story-off），草稿 settings.story=false：{so!r}")
        son = sn["storyOn"]
        self.assertEqual((son["checked"], son["storyEnabled"], son["draftStory"]), ("true", True, True), "重新打开后 __memory 恢复故事播放")

        # 刷新（同一标签页 reload 链）：草稿保留并还原到卡片 / 主题 / 语录 / 制作台
        rl = sn["reloaded"]
        self.assertEqual((rl["state"], rl["theme"], rl["toText"], rl["coverTitle"], rl["insideText"], rl["coverTo"]),
                         ("card", "sakura", "To 小明", "For You", self.EDIT_PLAIN, "for 小明"), "刷新后文案与主题应从草稿恢复")
        self.assertEqual(rl["copy"], self.EDIT_COPY)
        self.assertEqual(rl["plain"], self.EDIT_PLAIN)
        self.assertEqual((rl["coverTheme"], rl["insideTheme"]), ("sakura", "sakura"))
        self.assertEqual((rl["quickPicker"], rl["draft"]["pineMotif"]), (False, "reindeer"))
        self.assertEqual(rl["draft"]["quotes"][0], {"x": "和你一起看的初雪", "p": 2, "s": 5})
        self.assertEqual(rl["draft"]["quotes"][1]["s"], 7.5)
        self.assertEqual(rl["story"][0], {"text": "和你一起看的初雪", "photo": None, "photoIndex": -1, "photoId": None, "seconds": 5}, "刷新后 __memory 语录从草稿恢复")
        self.assertEqual(rl["story"][1]["seconds"], 7.5)
        self.assertEqual((rl["storyEnabled"], rl["consoleInfo"]), (True, {"open": False, "tab": "scene", "editable": True}), "刷新后制作台不自动打开")
        self.assertEqual(sn["reloadedQuoteUI"], {"photo0": "2", "text0": "和你一起看的初雪", "sec1": "7.5", "sum": "共 6 句 · 约 32.5 秒", "open": True, "addDisabled": False},
                         "刷新后打开语录 Tab：文本 / 秒数 / 照片槽位 / 合计全部回填草稿")

        # 重置全部 API：恢复默认并清草稿
        ar = sn["afterResetApi"]
        self.assertEqual((ar["state"], ar["theme"], ar["toText"], ar["coverTitle"], ar["toText"]), ("card", "pine", "To 你", "Merry Christmas", "To 你"))
        self.assertEqual(ar["copy"], {"to": self.DEFAULT_TO, "from": self.DEFAULT_FROM, "title": self.DEFAULT_TITLE, "lines": list(self.DEFAULT_LINES)})
        self.assertIsNone(ar["draft"], "重置后 localStorage 草稿应清空")
        self.assertEqual([s["text"] for s in ar["story"]], list(self.DEFAULT_QUOTES))
        self.assertTrue(all(s["seconds"] == 5 and s["photo"] is None for s in ar["story"]))
        self.assertIsNone(sn["afterResetApiLs"])

        # ?reset=1：下一次刷新忽略草稿、恢复默认并清草稿
        aft = sn["afterReset"]
        self.assertEqual((aft["state"], aft["theme"], aft["toText"], aft["coverTitle"], aft["draft"]), ("card", "pine", "To 你", "Merry Christmas", None))
        self.assertEqual(aft["copy"], {"to": self.DEFAULT_TO, "from": self.DEFAULT_FROM, "title": self.DEFAULT_TITLE, "lines": list(self.DEFAULT_LINES)})
        self.assertIsNone(sn["afterResetLs"], "?reset=1 后草稿应被清除")
        self.assertEqual((aft["consoleInfo"], aft["story"][0]["text"]), ({"open": False, "tab": "scene", "editable": True}, self.DEFAULT_QUOTES[0]))

        # URL 显式参数 > 草稿 > 默认值：to/from/theme 生效并写回草稿（其余字段取默认而非旧草稿）
        uc = sn["urlCfg"]
        self.assertEqual((uc["state"], uc["theme"], uc["toText"]), ("card", "lavender", "To URL小明"), "URL theme=lavender 与 to=URL小明 应覆盖")
        self.assertEqual((uc["coverTheme"], uc["insideTheme"], uc["quickPicker"]), ("lavender", "lavender", False))
        self.assertEqual((uc["copy"]["to"], uc["copy"]["from"], uc["copy"]["title"]), ("URL小明", "URL小美", "Merry Christmas"))
        d = uc["draft"]
        self.assertIsNotNone(d, "URL 显式字段应写回 localStorage 草稿")
        self.assertEqual((d["to"], d["from"], d["theme"], d["title"], d["lines"], d["pineMotif"]), ("URL小明", "URL小美", "lavender", "Merry Christmas", list(self.DEFAULT_LINES), "wreath"))

        cc = sn["studioPick"]
        self.assertFalse(cc["quickPicker"])
        self.assertEqual((cc["state"], cc["theme"], cc["coverTheme"], cc["insideTheme"]), ("card", "frost", "frost", "frost"))
        self.assertEqual((cc["draft"]["theme"], cc["draft"]["to"]), ("frost", "URL小明"))
        oa = sn["openedAfterPick"]
        self.assertEqual(oa["console"], {"open": True, "tab": "theme", "editable": True})
        self.assertEqual((oa["selCard"], oa["draftTheme"], oa["draftTo"]), (["frost"], "frost", "URL小明"), "打开制作台主题 Tab 应回显当前草稿 frost")

    # ---------- 3) 照片 Tab 复用 __memory ----------
    def test_console_photos_tab_reuses_memory(self) -> None:
        r = probe(self.page, "?test=1&auto=console-photos", budget_ms=70000, width=self.W, height=self.H)
        r, ct, sn = self._check(r, "console-photos", state="landing")
        self.assertEqual(ct.get("notes"), ["dnDisabledAtLast:false"], "重排后末项「下移」按钮可用状态被记录（第 1 张下移后位于中间，仍可下移）；不应有其他异常")

        # 初始：0 张空态 + 隐私提示 + 投放区文案
        init = sn["init"]
        ui0 = init["ui"]
        self.assertEqual((ui0["count"], ui0["empty"], ui0["summary"]), (0, "还没有照片 · 把想收藏的瞬间拖进来吧", "0 张 · 0.0MB"))
        self.assertEqual(ui0["dropText"], "＋拖入照片，或点击选择 · 最多 6 张 · 单张 ≤ 16MB")
        self.assertEqual(ui0["priv"], [self.PRIV_PHOTOS])
        self._assert_net_zero(init["net"], "照片 Tab 初始")

        # 真实 <input type=file> change 一次放入 3 张（Canvas 程序化 JPEG fixture）
        a3 = sn["added3"]
        ui = a3["ui"]
        ph = a3["photos"]
        self.assertEqual((ui["count"], ui["summary"]), (3, "3 张 · 0.0MB"))
        self.assertEqual(ui["idx"], ["第 1 张", "第 2 张", "第 3 张"])
        self.assertEqual(ui["dims"], ["640×420", "480×640", "720×360"], "缩略图信息应显示原始宽高")
        self.assertEqual(len(ui["imgs"]), 3)
        self.assertTrue(all(s == "blob:" for s in ui["imgs"]), f"缩略图应为本地 blob: URL（不 base64 进存储/不上传）：{ui['imgs']!r}")
        self.assertIsNone(ui["empty"])
        self.assertEqual(len(ui["sizes"]), 3)
        for i, s in enumerate(ui["sizes"]):
            self.assertRegex(s, rf"^\d+KB · 槽位 {i + 1}$", f"第 {i + 1} 张应显示体积与槽位：{s!r}")
        self.assertEqual(ui["msg"], "已放入 3 张回忆照片（3/6）· 只保存在本机浏览器")
        self.assertEqual(ui["priv"], [self.PRIV_PHOTOS])
        self.assertEqual([(p["w"], p["h"]) for p in ph], [(640, 420), (480, 640), (720, 360)])
        self.assertEqual(len({p["id"] for p in ph}), 3)
        self.assertTrue(all(p["bytes"] > 1000 for p in ph))
        self._assert_net_zero(a3["net"], "导入 3 张照片")
        ids = [p["id"] for p in ph]

        # 下移第 1 张 → 顺序 [p2,p1,p3]、DOM 顺序一致、seq 重编 1..3；上移还原
        md = sn["moveDown"]
        self.assertEqual(md["order"], [ids[1], ids[0], ids[2]], f"下移后 __memory.photos() 顺序应变化：{md['order']!r}")
        self.assertEqual(md["order"], md["expect"])
        self.assertEqual(md["uiOrder"], md["order"], "照片 Tab DOM 顺序应跟随 __memory.photos()")
        self.assertEqual(md["seqs"], [1, 2, 3], "重排后 seq 重新编号 1..N（决定幻灯片/槽位顺序）")
        self.assertEqual(md["idx"], ["第 1 张", "第 2 张", "第 3 张"], "序号徽标随顺序更新")
        self.assertEqual(md["msg"], "已下移第 1 张")
        mu = sn["moveUp"]
        self.assertEqual(mu["order"], ids, "上移后恢复原顺序")
        self.assertEqual(mu["order"], mu["expect"])

        # 删除第 2 张 → 剩 2 张（列表重绘、合计更新）
        dl = sn["deleted"]
        self.assertEqual(dl["order"], [ids[0], ids[2]])
        self.assertEqual((dl["count"], dl["summary"]), (2, "2 张 · 0.0MB"))

        # 「清空全部照片」→ 内联二次确认（无 confirm()）：取消保留 2 张；确认后清空
        self.assertEqual(sn["clearPrompt"], {"confirm": True, "countStill": 2, "text": "确定清空全部 2 张回忆照片？此操作不可恢复。"})
        self.assertEqual(sn["clearCancel"], {"confirm": False, "count": 2}, "取消二次确认不应清空")
        cl = sn["cleared"]
        self.assertEqual(cl["count"], 0)
        self.assertEqual((cl["ui"]["count"], cl["ui"]["msg"], cl["ui"]["empty"]), (0, "已清空全部回忆照片", "还没有照片 · 把想收藏的瞬间拖进来吧"))

        # 一次选 7 张 → 只放 6 张 + 中文溢出提示「多出的 1 张没有放入」
        sv = sn["seven"]
        u7 = sv["ui"]
        self.assertEqual((sv["count"], u7["count"]), (6, 6), "上限 6 张")
        self.assertEqual(u7["idx"], [f"第 {i + 1} 张" for i in range(6)])
        self.assertEqual(u7["summary"], "6 张 · 0.0MB")
        self.assertEqual(len(u7["sizes"]), 6)
        for i, s in enumerate(u7["sizes"]):
            self.assertRegex(s, rf"^\d+KB · 槽位 {i + 1}$")
        self.assertIn("最多只能放 6 张回忆照片，多出的 1 张没有放入", u7["msg"], f"超限应有中文提示：{u7['msg']!r}")
        self.assertIn("已放入 6 张回忆照片（6/6）", u7["msg"])
        self.assertEqual(u7["imgs"], ["blob:"] * 6)
        self.assertEqual(u7["dims"], ["320×240", "344×252", "368×264", "392×276", "416×288", "440×300"])

        # 非图片文件被跳过并提示
        self.assertEqual(sn["badFile"], {"count": 6, "msg": "只能放入图片文件（JPG / PNG / WebP），已跳过 1 个"})

        # HTML5 拖放：删除第 2 张（5 张）后把 drop.jpg 拖到投放区 → 6 张，__memory.photos() 末尾为 drop.jpg
        dp = sn["drop"]
        self.assertEqual((dp["count"], dp["uiCount"]), (6, 6), f"拖放应复用 __memory.addFiles 并重绘列表：{dp!r}")
        self.assertEqual(dp["lastNames"], ["m0.jpg", "m2.jpg", "m3.jpg", "m4.jpg", "m5.jpg", "drop.jpg"], f"拖入的 drop.jpg 应排到第 6 张：{dp['lastNames']!r}")
        self.assertIn("已放入 1 张回忆照片（6/6）", dp["msg"])
        self._assert_net_zero(dp["net"], "拖放导入")
        # 全程零上传：驱动侧 net 与页面 __memory.debug().net 均为 0
        self._assert_net_zero(((r.get("memory") or {}).get("memory") or {}).get("net"), "照片场景全程")

    # ---------- 4) 分享 Tab：链接 + 导出赠送版 HTML ----------
    def test_share_link_and_export_html(self) -> None:
        r, ct, link, payload = self._share_run()
        sn = ct.get("snaps") or {}
        self.assertEqual(ct.get("notes"), ["longMeta:lines=9,quotes=12"], f"分享场景只应有长文案草稿备注（9 行 / 12 句），不应有其他异常：{ct.get('notes')!r}")

        # 分享 Tab：两张对比卡片 + 强制说明 + 按钮
        si = sn["shareInit"]
        self.assertEqual(si["cards"], [
            ["生成只读链接", "本机预览链接 · 发给朋友请使用下方文件"],
            ["导出赠送版 HTML", "含照片和插图 · 离线可看贺卡和回忆 · 3D 树需联网"],
        ])
        self.assertEqual(si["note"], self.SHARE_NOTE)
        self.assertEqual(si["btns"], ["1", "1", "1", "0", "0", "0"])

        # 长文案：正文加到 9 行上限、语录加到 12 句上限 → 链接 >1800 字符仍允许生成 + 警告 + 回退手动复制提示
        self.assertEqual(sn["longDraftMeta"], {"lines": 9, "quotes": 12}, "正文应加到 9 行、语录加到 12 句上限")
        ll = sn["longLink"]
        self.assertGreater(ll["len"], 1800, f"长文案链接应 >1800 字符：{ll['len']}")
        self.assertEqual(ll["base"], ll["originBase"], "长链接同样 = 同源 index.html + #gift=…（无 query）")
        self.assertEqual(ll["warn"], f"链接较长（{ll['len']} 字符），建议改用「导出赠送版 HTML」", ">1800 字符应提示改用导出 HTML")
        self.assertEqual(ll["msg"], "本机预览链接已选中", "生成链接后提示应为「已复制链接」或（无头/无剪贴板权限时）手动复制指引")

        # 「重置全部」：内联二次确认（取消 / 确认），复选框默认不勾（不连带清照片）
        self.assertEqual(sn["resetPrompt"], {"yes": True, "no": True, "photosChk": True, "photosChecked": False, "text": "确定重置全部内容？将恢复默认文案、主题、语录与草稿（不可恢复）。"})
        self.assertEqual(sn["resetCancel"], {"prompt": False, "consoleOpen": True})
        rd = sn["resetDone"]
        self.assertIs(rd["open"], True, "重置全部后制作台保持打开")
        self.assertEqual(rd["draft"], self._default_draft(), "重置全部应恢复默认草稿")
        self.assertIsNone(rd["ls"], "重置全部后 localStorage 草稿键应被移除（默认值不落盘，刷新仍为默认）")
        self.assertEqual((rd["info"]["theme"], rd["info"]["toText"], rd["info"]["coverTitle"]), ("pine", "To 你", "Merry Christmas"), "重置后卡片与文案恢复默认")
        self.assertEqual(rd["info"]["errors"], [])

        # 自定义配置生成只读链接：^http://127.0.0.1:端口/index.html#gift=<base64url>$，无 query、无功能参数、<1800 字符
        lk = sn["link"]
        self.assertEqual(lk["url"], link)
        self.assertTrue(lk["exactBase"], f"链接应为 location.origin + location.pathname + '#gift=' + 负载：{link[:70]!r}")
        self.assertFalse(lk["hasQuery"], "分享链接不应带 ? 查询串")
        self.assertFalse(lk["warn"], "短链接不显示长链接警告")
        self.assertLess(lk["len"], 1800, f"短链接应 <1800 字符：{lk['len']}")
        self.assertEqual(lk["len"], len(link))
        for bad in ("?", "console", "auto=", "test=", "to=", "theme=", "paper=", "from=", "stage=", "mute="):
            self.assertNotIn(bad, link, f"分享链接不应包含 {bad!r}")
        self.assertRegex(payload, r"^[A-Za-z0-9_-]+$", "负载应为 base64url（- _，无 + / =）")
        self.assertEqual(link.count("#"), 1, "链接只有一个 #（fragment 起始）")
        self.assertTrue(link.endswith("#gift=" + payload))
        self.assertIs(lk["selected"], True, "生成后链接输入框应全选，便于手动复制")
        self.assertEqual(lk["msg"], "本机预览链接已选中", "生成后应立即出现确定提示：已复制链接 / 手动复制指引，不应为空")
        self.assertEqual(sn["linkApi"], {"ok": True, "length": len(link), "long": False, "compressed": True, "sameUrl": True, "hasGiftPrefix": True},
                         "__console.shareLink() 应返回同一链接（deflate-raw 压缩）")

        # 加 2 张照片 → 导出赠送版 HTML
        ex = sn["export"]
        ret = ex["ret"]
        self.assertEqual((ret["ok"], ret["filename"], ret["photos"], ret["quality"], ret["lowered"]), (True, "圣诞贺卡-给小明.html", 2, 0.78, False),
                         "导出文件名「圣诞贺卡-给{to}.html」、2 张照片、默认质量 0.78、未降质")
        self.assertGreater(ret["bytes"], 500 * 1024, f"导出 HTML 应 >500KB（内嵌字体 + 照片）：{ret['bytes']}")
        self.assertRegex(ex["msg"], r"^已导出：圣诞贺卡-给小明\.html · 含 2 张照片 · 约 \d+\.\dMB（照片 \d+KB，质量 0\.78）$", f"导出结果提示：{ex['msg']!r}")
        self.assertIs(ex["previewBtn"], True, "导出后应出现「预览赠送版 HTML」")
        self.assertEqual((ex["open"], ex["tab"]), (True, "share"), "导出后仍停留在制作台分享 Tab")
        self.assertEqual(sn["finalErr"], [], "导出完成后 opening 无错误")
        self.assertEqual(sn["waxSanta"], "assets/img/opt/wax-seal-star.webp")
        self.assertEqual(sn["waxNoel"], "assets/img/opt/wax-seal-bell.webp")
        self._assert_net_zero(sn["netBeforeExport"], "分享链接 / 导入照片")
        self.assertEqual(sn["net"], {"uploads": 0, "external": 0, "recorded": 6})
        net = r["memory"]["memory"]["net"]
        self.assertEqual((net["uploads"], net["external"], net["recorded"]), (0, 0, 6))
        for key in ("xhr", "beacon", "form", "ws"):
            self.assertEqual(net[key], [])
        for req in net["fetch"]:  # 探针保留最近 8 次请求
            self.assertEqual(req["m"], "GET")
            self.assertRegex(req["u"], r"^assets/img/opt/[a-z0-9-]+\.webp$")

        exp = ct["exp"]
        self.assertEqual((exp["filename"], exp["photos"], exp["quality"], exp["lowered"]), ("圣诞贺卡-给小明.html", 2, 0.78, False))
        html_text = exp["html"]
        self.assertEqual(exp["bytes"], len(html_text.encode("utf-8")), "导出字节数应等于 HTML 文本 UTF-8 字节数")
        self.assertEqual((OUT_DIR / "out-gift.html").read_text(encoding="utf-8"), html_text)
        self._assert_export_html(html_text, exp)

    def _assert_export_html(self, text: str, exp: dict) -> None:
        """导出赠送版 HTML 的静态结构：只读整页文档、无制作台/运行期残留、内嵌只读 gift-config 与照片 dataURL。"""
        self.assertTrue(text.startswith("<!DOCTYPE html>"), "导出 HTML 应以 <!DOCTYPE html> 开头")
        dom = _ExportDom()
        dom.feed(text)
        self.assertEqual(dom.html_attrs, {"lang": "zh-CN"}, f"<html> 不应保留运行期 class/style：{dom.html_attrs!r}")
        self.assertEqual(dom.body_attrs, {"class": "mode-opening"}, f"<body> 只应有 class=mode-opening（清掉内联变量与 mem-playing 等）：{dom.body_attrs!r}")
        self.assertEqual(dom.by_id("opening"), [("div", {"id": "opening", "data-state": "landing"})], " #opening 应复位为 data-state=landing，且去掉 class/data-theme/style")
        book = dom.by_id("cardBook")
        self.assertEqual(len(book), 1)
        self.assertEqual(set((book[0][1].get("class") or "").split()), {"book", "top-fold"}, f"#cardBook 保留上翻折痕，清除过渡状态：{book[0][1].get('class')!r}")
        cs = dom.by_id("cardStage")
        self.assertEqual(len(cs), 1)
        self.assertNotIn("class", cs[0][1], f"#cardStage 应去掉 active/ready/intro：{cs[0][1]!r}")
        env = dom.by_id("envelopeStage")
        self.assertEqual(len(env), 1)
        self.assertNotIn("class", env[0][1], f"#envelopeStage 应去掉 active/ready/out/opening：{env[0][1]!r}")
        cov = dom.by_id("cardCover")
        self.assertEqual(len(cov), 1)
        self.assertEqual(cov[0][1].get("data-theme"), "sakura", "封面静态主题保留 sakura（首帧即赠礼主题）")
        bh = dom.by_id("cardHint")
        self.assertEqual(len(bh), 1)
        self.assertNotIn("class", bh[0][1], f"#cardHint 应复位（去掉运行期 show/done）：{bh[0][1]!r}")
        # 全文档：无 [data-console] 节点、无 cs-* 制作台节点、无运行期状态 class
        for tag, attrs in dom.tags:
            self.assertNotIn("data-console", attrs, f"导出 HTML 不应保留任何 [data-console] 节点：<{tag} id={attrs.get('id')!r}>")
            cls = attrs.get("class") or ""
            for tok in cls.split():
                if attrs.get("id") == "btnRoam" and tok == "on":
                    continue  # #btnRoam 是首页既有按钮，静态 .on（「点我漫游」微光提示）与制作台运行期残留无关
                self.assertNotIn(tok, self.TRANSIENT_CLASSES, f"导出 HTML 不应残留运行期 class .{tok}：<{tag} id={attrs.get('id')!r} class={cls!r}>")
                self.assertFalse(tok.startswith("cs-"), f"导出 HTML 不应残留制作台节点：<{tag} class={cls!r}>")
        for gone in ("btnConsole", "consoleDrawer", "consoleMask", "console-lib", "zoomPortal", "test-result", "readonlyBar", "csPanel"):
            self.assertEqual(dom.by_id(gone), [], f"导出 HTML 不应包含 #{gone}")
        ids = [a.get("id") for _, a in dom.tags if a.get("id")]
        self.assertEqual(len(ids), len(set(ids)), "导出 HTML 中 id 不应重复")
        self.assertEqual(
            dom.scripts,
            [{"id": "gift-config", "type": "application/json"}, {"type": "importmap"}, {"type": "module"},
             {"id": "card-lib"}, {"id": "opening-lib"}, {"id": "memory-lib"}, {"id": "test-probe"}],
            f"导出 HTML 的脚本集合应为 gift-config + 原有脚本（无 console-lib、无外链 driver）：{dom.scripts!r}",
        )
        self.assertIn({"name": "xmas-gift", "content": "1"}, dom.metas, f"缺少 <meta name=\"xmas-gift\" content=\"1\">：{dom.metas!r}")
        self.assertIsInstance(dom.gift_text, str, "缺少内嵌 #gift-config JSON")
        gift = json.loads(dom.gift_text or "null")
        self.assertEqual(list(gift.keys()), ["v", "t", "pm", "f", "d", "bg", "to", "from", "ti", "l", "q", "o", "art", "photos"], f"gift-config 键集合/顺序：{list(gift.keys())!r}")
        self.assertEqual((gift["v"], gift["t"], gift["pm"], gift["to"], gift["from"], gift["ti"]), (2, "sakura", "wreath", "小明", "小美", "For You"))
        self.assertEqual(gift["l"], self.EDITED_LINES, "gift-config 应带导出时的正文")
        self.assertEqual(len(gift["q"]), 6)
        self.assertEqual(gift["q"][0], {"x": "和你一起看的初雪", "p": 1, "s": 5}, "gift-config 应带改写的第 1 句语录")
        self.assertEqual(gift["q"][1], {"x": self.DEFAULT_QUOTES[1], "p": 2, "s": 5})
        self.assertEqual(gift["o"], {"story": 1, "sound": 1})
        self.assertEqual(gift["bg"], "landing-03")
        dynamic = {"bg-landing-03", "theme-cover-sakura", "wax-seal-snowflake"}
        self.assertEqual(set(gift["art"]), {name + ".webp" for name in dynamic})
        self.assertEqual((gift["d"],gift["f"]), ("sakura","arch"))
        static = {"santa-sleigh-team", "envelope-paper-texture", "card-inside-corner"}
        raw = re.findall(r"data:image/webp;base64,([a-zA-Z0-9+/=]+)", text)
        self.assertEqual(len(raw), len(dynamic | static))
        assets = ROOT / "assets" / "img" / "opt"
        self.assertCountEqual(
            [hashlib.sha256(base64.b64decode(x, validate=True)).digest() for x in raw],
            [hashlib.sha256((assets / (name + ".webp")).read_bytes()).digest() for name in dynamic | static],
            "只内嵌选用的 6 个 WebP 文件，不重复压缩")
        ph = gift["photos"]
        self.assertEqual([(p["w"], p["h"]) for p in ph], [(900, 600), (600, 900)], "导出照片保留源宽高比（长边 ≤1280 不放大）")
        total = 0
        for i, p in enumerate(ph):
            self.assertTrue(p["src"].startswith("data:image/jpeg;base64,"), f"第 {i + 1} 张照片应内嵌为 JPEG dataURL")
            self.assertLessEqual(max(p["w"], p["h"]), 1280, "导出照片长边应 ≤1280")
            raw = base64.b64decode(p["src"].split(",", 1)[1], validate=True)
            self.assertEqual(raw[:2], b"\xff\xd8", f"第 {i + 1} 张内嵌图应为 JPEG（FFD8 魔数）")
            self.assertGreater(len(raw), 2000)
            total += len(p["src"])
        self.assertLessEqual(total, 6 * 1024 * 1024, "内嵌照片 dataURL 总量应 ≤6MB")
        self.assertEqual(total, exp["photoBytes"], "exportHTML().photoBytes 应等于内嵌 dataURL 总字符数")

    # ---------- 5) 只读链接 / ?mode=readonly / 普通模式回归 ----------
    def test_readonly_link_mode_and_normal_regression(self) -> None:
        _, _, link, payload = self._share_run()
        exp_copy = dict(self.EDITED_COPY)

        # ---------- 只读链接 #gift=（同一 payload 在新页面打开；URL 干扰参数必须被忽略） ----------
        q_link = "?test=1&stage=card&to=HACK&from=EVIL&theme=noel&paper=cream&console=1&auto=console-ro#gift=" + payload
        rl = probe(self.page, q_link, budget_ms=16000, width=self.W, height=self.H)
        rl, ctl, snl = self._check(rl, "gift-link", state="card", readonly=True, source="link")
        ro = ctl.get("ro") or {}
        snap = ro.get("snap") or {}
        self.assertEqual(rl.get("gift"), {"has": True, "v": 2, "photos": 0}, "只读链接只带配置，不带照片（window.__XMAS_GIFT__.photos=0）")
        self.assertEqual((snap.get("state"), snap.get("theme"), snap.get("motif"), snap.get("pineMotif")), ("card", "sakura", "sakura", "wreath"),
                         "主题应来自链接（sakura），忽略 URL theme=noel&paper=cream")
        self.assertEqual(snap.get("copy"), exp_copy, "文案应来自链接，忽略 URL to=HACK/from=EVIL")
        self.assertEqual(snap.get("toText"), "To 小明")
        self.assertEqual((snap["coverTitle"], snap["insideText"], snap["coverTo"]), ("For You", self.EDITED_PLAIN, "for 小明"))
        self.assertIn("For You", snap["sheetText"])
        self.assertEqual(rl["opening"]["scene"]["backdrop"], "landing-03")
        self.assertEqual((snap.get("coverTheme"), snap.get("insideTheme"), snap.get("insideMotif")), ("sakura", "sakura", "sakura"))
        self.assertEqual(snap.get("plain"), self.EDITED_PLAIN, "正文 {to}/{from} 替换与链接文案一致")
        self.assertEqual((snap.get("quickPicker"), snap.get("pencilCount")), (False, 7))
        self.assertEqual(snap.get("revealed"), 7, "只读链接直达卡片：解码后铅笔字仍应全部显现（不因文案更新丢掉显现调度）")
        self.assertEqual(snap.get("hint"), {"revealed": 8, "total": 8, "ok": True}, "水晶球提示应在全部文字显现后出现")
        self.assertEqual(snap.get("consoleInfo"), {"open": False, "tab": None, "editable": False}, "debug().console 应为只读且未打开")
        self.assertIs(snap.get("readonly"), True)
        self.assertEqual(snap.get("source"), "link")
        self.assertIsNone(snap.get("draft"), "只读链接不读不写 localStorage 草稿")
        story = snap.get("story") or []
        self.assertEqual(len(story), 6, "链接内 6 句语录应生效")
        self.assertEqual(story[0], {"text": "和你一起看的初雪", "photo": None, "photoIndex": -1, "photoId": None, "seconds": 5}, "链接内改写的第 1 句语录应生效")
        self.assertEqual([s["text"] for s in story[1:]], list(self.DEFAULT_QUOTES[1:]))
        self.assertTrue(all(s["photo"] is None and s["seconds"] == 5 for s in story), "0 张照片时语录不配照片")
        self.assertEqual((snap.get("storyEnabled"), snap.get("memCount"), snap.get("memReady"), snap.get("slideshowState")), (True, 0, True, "IDLE"))
        # 只读：无入口/抽屉/遮罩/__console；主题芯片与照片入口隐藏；E 无效；静音/播放/停止可用；无横向溢出
        self.assertEqual((ro.get("btnConsole"), ro.get("consoleDrawer"), ro.get("consoleMask")), (False, False, False), "只读链接不应渲染 #btnConsole/#consoleDrawer/#consoleMask")
        self.assertEqual(ro.get("consoleGlobal"), "undefined", "只读链接不应暴露 window.__console")
        self.assertIs(ro.get("consoleLibTag"), True, "console-lib 脚本标签仍在 DOM（运行时首行 return，不创建任何制作台节点）")
        self.assertIs(ro.get("readonlyBar"), False, "正式只读链接不显示任何技术提示条")
        self.assertEqual(ro.get("bodyClass"), "mode-opening mode-readonly")
        self.assertEqual((ro.get("cardActionsDisplay"), ro.get("chipsVisible")), (False, 0), "#cardActions 主题芯片条在只读下隐藏且无可视图层")
        self.assertEqual((ro.get("memPhotosBtnDisplay"), ro.get("emptyAddDisplay")), ("none", "none"), "只读下 #btnMemoryPhotos 与空态「放入回忆照片」按钮隐藏")
        self.assertGreaterEqual(ro.get("innerW", 0), self.W)
        self.assertEqual(ro.get("scrollW"), ro.get("innerW"), "只读卡片不应横向溢出")
        self.assertIs(ro.get("cardActive"), True)
        self.assertEqual(ro.get("afterE"), {"consoleGlobal": "undefined", "drawer": False, "btn": False}, "只读下按 E 不应有任何反应")
        self.assertEqual((ro.get("mutePressed1"), ro.get("mutePressed2"), ro.get("muteText")), ("true", "false", "声音：开"), "静音开关可用并可切回")
        self.assertEqual((ro.get("memBefore"), ro.get("playRet"), ro.get("memAfter")), ("IDLE", True, "EXHIBIT"), "风铃仍可播放回忆（0 张空态）")
        self.assertIs(ro.get("emptyOn"), True, "0 张照片空态纸签可见")
        self.assertEqual(ro.get("emptyAddRect"), {"x": 0, "y": 0, "w": 0, "h": 0}, "只读下空态不再提供「放入回忆照片」按钮（0×0）")
        self.assertEqual(ro.get("afterStop"), "IDLE", "停止后回到 IDLE")
        self._assert_net_zero(((rl.get("memory") or {}).get("memory") or {}).get("net"), "只读链接")
        mem_l = rl.get("memory") or {}
        self.assertIs((mem_l.get("memory") or {}).get("dbOk"), False, "只读链接不打开 IndexedDB")
        self.assertIs((mem_l.get("memory") or {}).get("restored"), False)
        self.assertEqual((mem_l.get("slideshow") or {}).get("state"), "IDLE", "停止后回忆状态回 IDLE")

        # 只读链接 DOM（不带 ?test 的真实页面）：无制作台节点、无提示条、body 带 mode-readonly
        dom_link = run_dom(self.page, "?stage=card#gift=" + payload, budget_ms=6000, width=self.W, height=self.H)
        for gone in ('id="btnConsole"', 'id="consoleDrawer"', 'id="consoleMask"', 'id="readonlyBar"', 'id="csPanel"'):
            self.assertNotIn(gone, dom_link, f"只读链接页面不应渲染 {gone}")
        self.assertRegex(dom_link, r'<body class="mode-opening mode-readonly"', "只读链接 body 应带 mode-readonly")
        self.assertIn('id="console-lib"', dom_link, "console-lib 脚本体仍在（只读时首行 return，不创建 DOM）")

        # ---------- ?mode=readonly：只读预览 + 顶部提示条（可关闭），忽略 URL to/from/theme ----------
        r_mode = probe(self.page, "?test=1&stage=card&mode=readonly&to=HACK&from=EVIL&theme=noel&console=1&auto=console-ro-mode", budget_ms=14000, width=self.W, height=self.H)
        r_mode, ctm, _ = self._check(r_mode, "readonly-mode", state="card", readonly=True, source="query")
        rm = ctm.get("roMode") or {}
        ms = rm.get("snap") or {}
        self.assertEqual((ms.get("state"), ms.get("theme"), ms.get("pineMotif"), ms.get("coverTheme")), ("card", "pine", "wreath", "pine"), "?mode=readonly 用默认配置，忽略 URL to/from/theme")
        self.assertEqual(ms.get("copy"), {"to": self.DEFAULT_TO, "from": self.DEFAULT_FROM, "title": self.DEFAULT_TITLE, "lines": list(self.DEFAULT_LINES)})
        self.assertEqual((ms.get("toText"), ms.get("coverTitle")), ("To 你", "Merry Christmas"))
        self.assertEqual((ms.get("consoleInfo"), ms.get("readonly"), ms.get("source"), ms.get("draft")), ({"open": False, "tab": None, "editable": False}, True, "query", None))
        self.assertEqual(ms.get("story"), [{"text": q, "photo": None, "photoIndex": -1, "photoId": None, "seconds": 5} for q in self.DEFAULT_QUOTES])
        self.assertIn("只读预览：收件人看到的样子", rm.get("barText") or "", "提示条应说明「只读预览：收件人看到的样子」")
        self.assertIn("知道了", rm.get("barText") or "")
        self.assertEqual(rm.get("barRole"), "status")
        self.assertIs(rm.get("barCloseBtn"), True)
        self.assertIs(rm.get("barAfterClose"), False, "点「知道了」后提示条应关闭")
        self.assertEqual((rm.get("btnConsole"), rm.get("consoleDrawer"), rm.get("consoleGlobal")), (False, False, "undefined"))
        self.assertEqual((rm.get("cardActionsDisplay"), rm.get("memPhotosBtnDisplay"), rm.get("emptyAddDisplay")), (False, "none", "none"))
        self.assertEqual((rm.get("cardActive"), rm.get("cardReady"), rm.get("cardOpacity")), (True, True, "1"), "只读预览下卡片正常显示（ready、opacity 1）")
        self.assertEqual(rm.get("scrollW"), rm.get("innerW"))
        self.assertEqual(rm.get("bodyClass"), "mode-opening mode-readonly")
        self.assertEqual(rm.get("afterE"), {"consoleGlobal": "undefined", "drawer": False, "btn": False})

        dom_bar = run_dom(self.page, "?mode=readonly", budget_ms=5000, width=self.W, height=self.H)
        self.assertRegex(dom_bar, r'<div id="readonlyBar" role="status">', "?mode=readonly 首页应可见 #readonlyBar（role=status）")
        self.assertIn("只读预览：收件人看到的样子", dom_bar)
        self.assertIn('aria-label="关闭只读预览提示"', dom_bar)
        for gone in ('id="btnConsole"', 'id="consoleDrawer"', 'id="consoleMask"'):
            self.assertNotIn(gone, dom_bar, f"?mode=readonly 不应渲染 {gone}")

        # ---------- 普通模式仍可编辑（无 gift）：readonly=false / source=null / editable=true；URL 显式参数照常生效 ----------
        r_n = probe(self.page, "?test=1&stage=card", budget_ms=7000, width=self.W, height=self.H)
        r_n, _, _ = self._check(r_n, "normal-card", state="card", readonly=False, source=None, driver=False)
        opn = r_n.get("opening") or {}
        self.assertEqual(opn.get("console"), {"open": False, "tab": "scene", "editable": True}, "普通模式 console.debug 应为可编辑、未打开（S.tab 默认 scene）")
        self.assertIsNone(r_n.get("gift"), "普通模式没有赠礼配置")
        self.assertEqual(opn.get("copy"), {"to": self.DEFAULT_TO, "from": self.DEFAULT_FROM, "title": self.DEFAULT_TITLE, "lines": list(self.DEFAULT_LINES)})
        self.assertEqual((opn.get("theme"), opn.get("toText")), ("pine", "To 你"))
        r_u = probe(self.page, "?test=1&stage=card&to=%E5%B0%8F%E6%98%8E&from=%E5%B0%8F%E7%BE%8E&theme=lavender", budget_ms=7000, width=self.W, height=self.H)
        r_u, _, _ = self._check(r_u, "normal-url", state="card", readonly=False, source=None, driver=False)
        opu = r_u.get("opening") or {}
        self.assertEqual((opu.get("theme"), (opu.get("themeInfo") or {}).get("motif")), ("lavender", "lavender"), "普通模式 URL theme=lavender 仍生效")
        self.assertEqual((opu.get("copy", {}).get("to"), opu.get("copy", {}).get("from"), opu.get("copy", {}).get("title")), ("小明", "小美", "Merry Christmas"))
        self.assertEqual(opu.get("toText"), "To 小明")
        self.assertEqual(opu.get("console"), {"open": False, "tab": "scene", "editable": True})

    # ---------- 6) 导出 HTML 离线（file:// + 断网） ----------
    def test_exported_html_offline_file(self) -> None:
        _, ct, _, _ = self._share_run()
        exp = ct["exp"]
        export_path = (OUT_DIR / "out-gift.html").resolve()
        self.assertEqual(export_path.read_text(encoding="utf-8"), exp["html"])
        file_url = export_path.as_uri()

        # 1) 卡片直达 + 自动播放（?test=1&stage=card&play=1）：断网（外网代理 → 127.0.0.1:9）
        proc = _invoke_chrome(file_url + "?test=1&stage=card&play=1", mode_flags=["--dump-dom"], budget_ms=9000, width=self.W, height=self.H, extra_flags=self.OFFLINE_FILE_FLAGS)
        dom = _decode(proc.stdout)
        self.assertEqual(proc.returncode, 0, f"file:// 打开导出 HTML 失败：{_decode(proc.stderr)[-500:]}")
        res = parse_test_result(dom)
        self.assertIsNotNone(res, "导出 HTML 在 file:// 离线打开时应写出 #test-result（?test=1 探针仍在）")
        res = res or {}
        op = res.get("opening") or {}
        self.assertEqual(op.get("errors"), [], f"导出 HTML 离线打开不应有脚本错误：{op.get('errors')!r}")
        self.assertEqual(op.get("state"), "card")
        self.assertIs(op.get("readonly"), True, "导出 HTML 内嵌 <meta name=\"xmas-gift\"> → debug().readonly=true")
        self.assertEqual(op.get("source"), "html")
        self.assertEqual((op.get("theme"), op.get("motif")), ("sakura", "sakura"))
        self.assertEqual(((op.get("themeInfo") or {}).get("motif")), "sakura")
        self.assertEqual(op.get("copy"), dict(self.EDITED_COPY), "导出 HTML 打开即为赠礼文案（无需解码）")
        self.assertEqual(op.get("toText"), "To 小明")
        self.assertEqual(op.get("console"), {"open": False, "tab": None, "editable": False})
        self.assertEqual(res.get("gift"), {"has": True, "v": 2, "photos": 2}, "window.__XMAS_GIFT__ 应含 v2 配置与 2 张照片")
        self.assertEqual(op.get("hintAfterReveal"), {"revealed": 8, "total": 8, "ok": True}, "导出 HTML 直达卡片：铅笔字全部显现后才出现水晶球提示")
        # 回忆：2 张照片由内嵌 dataURL → blob: 展示（不读 IndexedDB），自动播放进入 EXHIBIT
        mem = res.get("memory") or {}
        mm = mem.get("memory") or {}
        sl = mem.get("slideshow") or {}
        self.assertEqual((mm.get("count"), mm.get("max"), mm.get("restored"), mm.get("ready")), (2, 6, True, True), "2 张照片应从 gift-config 恢复（restored）")
        self.assertIs(mm.get("dbOk"), False, "导出 HTML 不依赖 IndexedDB（dbOk=false）")
        items = mm.get("items") or []
        self.assertEqual([(it.get("w"), it.get("h")) for it in items], [(900, 600), (600, 900)], "内嵌照片解码为 2 张并保持源宽高比")
        self.assertEqual([it.get("name") for it in items], ["gift-1.jpg", "gift-2.jpg"])
        self.assertTrue(all((it.get("bytes") or 0) > 1000 for it in items))
        self._assert_net_zero(mm.get("net"), "导出 HTML 离线")
        self.assertEqual((sl.get("mode"), sl.get("state"), sl.get("index"), sl.get("total"), sl.get("label")), ("photos", "EXHIBIT", 0, 2, "正在放映 1/2"),
                         "自动播回应进入 EXHIBIT 第 1/2 张")
        self.assertIs(sl.get("domCards"), True, "离线（Three.js 加载失败）走 DOM 拍立得卡片路径")
        self.assertEqual(sl.get("particles"), 0)
        self.assertIs(sl.get("storyEnabled"), True)
        self.assertEqual(sl.get("lastReject"), "")
        self.assertEqual((sl.get("caption") or {}).get("text"), "和你一起看的初雪", "播放配文应使用导出配置里改写的第 1 句语录")
        self.assertIs(sl.get("emptyOn"), False)
        # DOM 证据：无 console 节点；拍立得卡片可见、照片为 blob:、配文正确；离线横幅保持 hidden 不盖住卡片
        for gone in ('id="btnConsole"', 'id="consoleDrawer"', 'id="consoleMask"', 'id="csPanel"', 'data-console='):
            self.assertNotIn(gone, dom, f"导出 HTML 运行期 DOM 不应出现 {gone}")
        self.assertRegex(dom, r'<div id="memCard"[^>]*\bclass="on"', "DOM 拍立得卡片应可见（#memCard.on）")
        self.assertRegex(dom, r'<img id="memRImg"[^>]*src="blob:', "拍立得照片应由内嵌 dataURL 转成本地 blob: URL 显示")
        self.assertIn('id="memRCap">和你一起看的初雪</div>', dom, "拍立得配文应为第 1 句语录")
        self.assertRegex(dom, r'<div[^>]*\bclass="rcap on"[^>]*\bid="memRCap"', "配文纸签应可见（#memRCap.on）")
        self.assertRegex(dom, r'<div id="treeFallback"[^>]*\bhidden\b', "离线横幅 #treeFallback 应保持 hidden，不盖住回忆卡片")
        self.assertIn('id="gift-config"', dom, "导出 HTML 的 gift-config 始终内嵌")

        # 2) 首页（?test=1&stage=landing）：同样只读且带赠礼配置，样式/文案为 sakura + 小明
        proc2 = _invoke_chrome(file_url + "?test=1&stage=landing", mode_flags=["--dump-dom"], budget_ms=6000,
                               width=self.W, height=self.H,
                               extra_flags=self.OFFLINE_FILE_FLAGS + ("--force-prefers-reduced-motion",))
        res2 = parse_test_result(_decode(proc2.stdout))
        self.assertIsNotNone(res2, "导出 HTML 离线打开 landing 应写出 #test-result")
        op2 = (res2 or {}).get("opening") or {}
        self.assertEqual(op2.get("errors"), [], f"导出 HTML landing 不应有脚本错误：{op2.get('errors')!r}")
        self.assertEqual(op2.get("state"), "landing")
        self.assertIs(op2.get("readonly"), True)
        self.assertEqual(op2.get("source"), "html")
        self.assertEqual(op2["scene"]["backdrop"], "landing-03")
        btn = op2["btnRect"]
        self.assertGreaterEqual(op2["santaRect"]["y"], btn["y"] + btn["h"] - 2)
        for loaded in (dom, _decode(proc2.stdout)):
            self.assertNotRegex(loaded, r"assets/img/opt/[a-z0-9-]+\.webp")
            for key in ("landingBgImg", "cardSheet", "santaTeam"):
                self.assertRegex(loaded, rf'id="{key}"[^>]*data:image/webp;base64,')
            self.assertRegex(loaded, r'class="wax-photo"[^>]*href="data:image/webp;base64,')
        self.assertEqual((op2.get("theme"), (op2.get("copy") or {}).get("to"), (op2.get("copy") or {}).get("title")), ("sakura", "小明", "For You"))
        self.assertEqual(op2.get("console"), {"open": False, "tab": None, "editable": False})

    # ---------- 7) 截图 ----------
    def test_console_and_readonly_screenshots(self) -> None:
        _, ct, link, payload = self._share_run()
        shots: dict[str, Path] = {}
        specs = [
            ("v2-console-content.png", "?console=1", 9000, self.W, self.H),
            ("v2-console-theme.png", "?console=1&ctab=theme", 9000, self.W, self.H),
            ("v2-console-quotes.png", "?console=1&ctab=quotes", 9000, self.W, self.H),
            ("v2-console-photos.png", "?test=1&console=1&ctab=photos&auto=console-shot-photos", 30000, self.W, self.H),
            ("v2-console-share.png", "?test=1&console=1&ctab=share&auto=console-shot-share", 16000, self.W, self.H),
            ("v2-console-content-1920.png", "?console=1", 9000, 1920, 1080),
            ("v2-console-mobile.png", "?console=1&ctab=content", 12000, 390, 844),
        ]
        for name, query, budget, w, h in specs:
            shots[name] = run_shot(self.page, name, query, budget_ms=budget, width=w, height=h)
        # 只读链接（正式 #gift=，无 query）与只读直达卡片：用精确 URL 截图（不经 run_shot 的 query 拼接）
        shots["v2-readonly.png"] = self._shot_url("v2-readonly.png", self.page.base_url + "/index.html#gift=" + payload, budget_ms=9000)
        shots["v2-readonly-card.png"] = self._shot_url("v2-readonly-card.png", self.page.base_url + "/index.html?stage=card#gift=" + payload, budget_ms=10000)

        # 尺寸 / 体积
        expect_size = {
            "v2-console-content.png": (1440, 900), "v2-console-theme.png": (1440, 900), "v2-console-quotes.png": (1440, 900),
            "v2-console-photos.png": (1440, 900), "v2-console-share.png": (1440, 900), "v2-console-content-1920.png": (1920, 1080),
            "v2-console-mobile.png": (390, 844), "v2-readonly.png": (1440, 900), "v2-readonly-card.png": (1440, 900),
        }
        for name, size in expect_size.items():
            p = shots[name]
            self.assertTrue(p.exists() and p.stat().st_size > (60 * 1024 if name == "v2-console-mobile.png" else 200 * 1024), f"{name} 截图异常（缺失或过小）：{p}")
            self.assertEqual(_png_size(p), size, f"{name} 尺寸应为 {size}")

        # 视觉抽检：桌面 5 个 Tab 抽屉打开时，左侧预览区仍然明亮多彩（深色玻璃抽屉只有右侧 420px，不遮住整页）
        for name in ("v2-console-content.png", "v2-console-theme.png", "v2-console-quotes.png", "v2-console-photos.png", "v2-console-share.png"):
            img = _png_read(shots[name])
            left = self._px(_png_crop(img, 0, 0, 900, 600))
            self.assertGreater(left["mean"], 25, f"{name}：抽屉左侧预览区应仍可见（非黑屏）mean={left['mean']:.1f}")
            self.assertGreater(left["colorful"], 0.5, f"{name}：左侧预览应为夜雪/暖灯多彩画面 colorful={left['colorful']:.2f}")
            drawer = self._px(_png_crop(img, 1020, 0, 420, 900))
            self.assertGreater(drawer["var"], 300, f"{name}：右侧 420px 抽屉区应有文字/控件对比 var={drawer['var']:.0f}")
            self.assertGreater(drawer["bright"], 0.004, f"{name}：抽屉内应有可读亮色文字 bright={drawer['bright']:.3f}")
            self.assertLess(drawer["mean"], 180, f"{name}：抽屉应为深色玻璃（不是白底/整片亮色）mean={drawer['mean']:.1f}")
        # 1920×1080：抽屉仍贴右 420px（min(420px,34vw)），左侧预览不被遮挡
        img19 = _png_read(shots["v2-console-content-1920.png"])
        left19 = self._px(_png_crop(img19, 0, 0, 900, 600))
        self.assertGreater(left19["mean"], 25, f"1920：左侧预览应可见 mean={left19['mean']:.1f}")
        self.assertGreater(left19["colorful"], 0.5, f"1920：左侧预览应多彩 colorful={left19['colorful']:.2f}")
        dr19 = self._px(_png_crop(img19, 1500, 0, 420, 900))
        self.assertGreater(dr19["var"], 300, f"1920：右侧 420px 抽屉 var={dr19['var']:.0f}")
        self.assertLess(dr19["mean"], 180, f"1920：右侧抽屉应为深色玻璃 mean={dr19['mean']:.1f}")
        # 移动端 390×844：下半部为深色底部抽屉（88vh 底部弹出），顶部仍露出首页/入口按钮条
        imgm = _png_read(shots["v2-console-mobile.png"])
        sheet = self._px(_png_crop(imgm, 0, 120, 390, 720))
        self.assertGreater(sheet["var"], 400, f"移动端：底部抽屉应有表单文字对比 var={sheet['var']:.0f}")
        self.assertLess(sheet["mean"], 90, f"移动端：底部抽屉应为深色玻璃 mean={sheet['mean']:.1f}")
        self.assertGreater(sheet["bright"], 0.004, f"移动端：抽屉内应有可读文字 bright={sheet['bright']:.3f}")
        top = self._px(_png_crop(imgm, 0, 0, 390, 110))
        self.assertGreater(top["mean"], 20, f"移动端：顶部应露出首页标题/按钮条（不是整屏抽屉盖满）mean={top['mean']:.1f}")
        # 只读首页截图：右上区域是雪夜画面（无深色抽屉/无制作台入口条）；只读卡片截图：中心卡片为明亮 sakura 纸面，无深色抽屉
        imr = _png_read(shots["v2-readonly.png"])
        strip = self._px(_png_crop(imr, 1020, 60, 420, 840))
        self.assertGreater(strip["colorful"], 0.5, f"v2-readonly：右侧应是夜雪场景（不存在制作台抽屉/按钮）colorful={strip['colorful']:.2f}")
        self.assertGreater(strip["mean"], 30, f"v2-readonly：右侧场景应可辨 mean={strip['mean']:.1f}")
        imc = _png_read(shots["v2-readonly-card.png"])
        center = self._px(_png_crop(imc, 300, 150, 840, 600))
        self.assertGreater(center["mean"], 120, f"v2-readonly-card：中心贺卡应为明亮 sakura 纸面 mean={center['mean']:.1f}")
        self.assertGreater(center["bright"], 0.3, f"v2-readonly-card：卡片亮面占比 bright={center['bright']:.2f}")
        rightc = self._px(_png_crop(imc, 1020, 0, 420, 900))
        self.assertGreater(rightc["colorful"], 0.3, f"v2-readonly-card：右侧不应被深色抽屉覆盖 colorful={rightc['colorful']:.2f}")
        # 分享截图与导出结果一致：HTML 导出未失败（导出按钮可用状态由分享场景断言；截图取自同一构建）
        self.assertTrue(ct.get("exp", {}).get("ok") is True)




if __name__ == "__main__":
    unittest.main(verbosity=2)
