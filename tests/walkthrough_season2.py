#!/usr/bin/env python3
"""第二季 v2.0 收尾 · 1920×1080 全流程走查。

按开场流程逐段（首页 → 信封 → 拆信中段 → 贺卡 × 6 主题 → 水晶球四幕 → 粒子树 →
树面板 → 回忆空态 → 制作台 → 只读预览 → 只读赠礼链接）以真实 1920×1080 CSS 视口
（同源 iframe 包装）打开页面，读取 `#test-result` 探针并保存走查截图到 `tests/out/walkthrough/`：

- 每段断言：目标阶段/就绪标志、主题与墨迹对比度、`errors == []`、无横向溢出等；
- 截图命名 `w2-01-landing.png` … `w2-12-gift-link.png`；
- 结果汇总写入 `tests/out/walkthrough/report.json`，全部通过时退出码 0。

用法：
    python3 tests/walkthrough_season2.py            # 全流程走查
    python3 tests/walkthrough_season2.py -k gift    # 只跑名字包含 gift 的段（调试用）
"""

from __future__ import annotations

import base64
import json
import sys
import time
import zlib
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_opening as vo  # noqa: E402

W, H = 1920, 1080
OUT = Path(__file__).resolve().parent / "out" / "walkthrough"

DEFAULT_LINES = [
    "亲爱的{to}：",
    "愿这个冬天，",
    "有人为你挡风，有灯为你留门；",
    "愿你惦记的人都平安，",
    "等你回家的灯都亮着。",
    "圣诞快乐。",
    "—— {from}",
]
DEFAULT_QUOTES = [
    "那天的风很轻，你笑起来比雪还亮。",
    "我们把普通的傍晚，过成了会发光的回忆。",
    "谢谢你，让这个冬天一点也不冷。",
    "每一次并肩，都是我想收藏的风景。",
    "愿以后每个圣诞，身边都还是你。",
    "圣诞快乐，我最想惦记的人。",
]
THEMES = ["pine", "santa", "sakura", "lavender", "frost", "noel"]


def gift_payload() -> str:
    """构造与 CardLib.encodeGift 相同的 deflate-raw + base64url 负载。"""
    cfg = {
        "v": 2,
        "t": "sakura",
        "pm": "wreath",
        "to": "小明",
        "from": "小红",
        "ti": "Merry Christmas",
        "l": DEFAULT_LINES,
        "q": [{"x": q, "p": i + 1, "s": 5} for i, q in enumerate(DEFAULT_QUOTES)],
        "o": {"story": 1, "sound": 1},
    }
    raw = json.dumps(cfg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    packed = co.compress(raw) + co.flush()
    return base64.urlsafe_b64encode(packed).decode("ascii").rstrip("=")


def _probe_url(page: vo.Page, url: str, query_budget_ms: int) -> dict:
    """对任意完整 URL（含 #gift= 片段）以 1920×1080 精确视口取 #test-result。"""
    wrapper = vo._viewport_wrapper(url, W, H, page.root / "tests" / "out")
    proc = vo._invoke_chrome(
        wrapper,
        mode_flags=["--dump-dom"],
        budget_ms=query_budget_ms,
        width=W,
        height=H,
        extra_flags=(),
    )
    dom = vo._decode(proc.stdout)
    data = vo.parse_test_result(dom)
    if data is None:
        raise RuntimeError(f"未读到 #test-result：{url}\nstderr={vo._decode(proc.stderr)[-500:]}")
    return data.get("opening") or {}


def _shot_url(page: vo.Page, name: str, url: str, budget_ms: int, exact: bool = True) -> Path:
    if exact:
        url = vo._viewport_wrapper(url, W, H, page.root / "tests" / "out")
    out_path = (OUT / f"{name}.png").resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prev = out_path.stat().st_mtime_ns if out_path.exists() else None
    proc = vo._invoke_chrome(
        url,
        mode_flags=[f"--screenshot={out_path}"],
        budget_ms=budget_ms,
        width=W,
        height=H,
        extra_flags=(),
    )
    if not out_path.exists() or out_path.stat().st_size == 0 or (
        prev is not None and out_path.stat().st_mtime_ns == prev
    ):
        raise RuntimeError(f"截图失败：{out_path}\n{vo._decode(proc.stderr)[-400:]}")
    return out_path


def common(d: dict, expect_state: str | None) -> list[str]:
    errs = []
    if d.get("errors"):
        errs.append(f"errors={d['errors']!r}")
    vp = d.get("viewport") or {}
    if vp.get("scrollW", 0) > vp.get("w", 0) + 1:
        errs.append(f"横向溢出 scrollW={vp.get('scrollW')} > {vp.get('w')}")
    if expect_state is not None and d.get("state") != expect_state:
        errs.append(f"state={d.get('state')!r} 期望 {expect_state!r}")
    return errs


def stage_defs(page: vo.Page):
    base = page.base_url + "/index.html"

    def q(query: str, expect: str | None, check, budget=6000, shot_budget=6000):
        def run(name: str):
            raw = vo.probe(page, query, budget_ms=budget, width=W, height=H, exact_viewport=True)
            d = raw.get("opening") or {}
            errs = common(d, expect)
            try:
                got = check(d)
                if isinstance(got, list):
                    errs.extend(got)
            except Exception as exc:  # noqa: BLE001
                errs.append(f"断言异常: {exc}")
            return d, errs, page.url(query), shot_budget

        return run

    def gift():
        url = page.url("?test=1#gift=" + gift_payload())

        def run(name: str):
            d = _probe_url(page, url, 6500)
            errs = common(d, "landing")
            if d.get("readonly") is not True:
                errs.append(f"readonly={d.get('readonly')}")
            if d.get("source") != "link":
                errs.append(f"source={d.get('source')}")
            if d.get("theme") != "sakura":
                errs.append(f"theme={d.get('theme')}")
            c = d.get("copy") or {}
            if c.get("to") != "小明" or c.get("from") != "小红":
                errs.append(f"copy={c.get('to')}/{c.get('from')}")
            con = d.get("console") or {}
            if con.get("editable") is not False:
                errs.append(f"console.editable={con.get('editable')}")
            return d, errs, url, 6500

        return run

    def card_theme(key):
        return q(
            f"?stage=card&theme={key}&test=1",
            "card",
            lambda d: [
                *( [f"cardReady!=True"] if not d.get("cardReady") else [] ),
                *( [f"theme={d.get('theme')}"] if d.get("theme") != key else [] ),
                *( [f"contrast={d.get('contrast')}"] if (d.get("contrast") or 0) < 7 else [] ),
            ],
            budget=7500,
            shot_budget=7500,
        )

    return [
        ("01-landing", q(
            "?stage=landing&test=1", "landing",
            lambda d: [
                *( [f"stars={d['scene'].get('stars')}"] if (d.get("scene") or {}).get("stars", 0) < 220 else [] ),
                *( [f"snow={d['scene'].get('snowCount')}"] if (d.get("scene") or {}).get("snowCount") != 520 else [] ),
                *( [f"fonts.flowFalse"] if (d.get("fonts") or {}).get("flow") is not True else [] ),
            ],
        )),
        ("02-envelope", q(
            "?stage=envelope&test=1", "envelope",
            lambda d: ([f"envelopeActive!=True"] if not d.get("envelopeActive") else []),
        )),
        ("03-unseal-mid", q(
            "?stage=envelope&waxAt=1900&test=1", None,
            lambda d: [],
        )),
        ("04-card-pine", card_theme("pine")),
        ("05-card-santa", card_theme("santa")),
        ("06-card-sakura", card_theme("sakura")),
        ("07-card-lavender", card_theme("lavender")),
        ("08-card-frost", card_theme("frost")),
        ("09-card-noel", card_theme("noel")),
        ("10-zoom-act2", q(
            "?stage=card&zoomAt=1100&test=1", "card",
            lambda d: ([f"zoomAct={d.get('zoomAct')}"] if d.get("zoomAct") != 2 else []),
            budget=3800, shot_budget=3800,
        )),
        ("11-zoom-act3", q(
            "?stage=card&zoomAt=2000&test=1", "card",
            lambda d: ([f"zoomAct={d.get('zoomAct')}"] if d.get("zoomAct") != 3 else []),
            budget=3800, shot_budget=3800,
        )),
        ("12-tree-arrival", q(
            "?stage=card&zoomAt=3300&test=1", "tree",
            lambda d: [
                *( [f"zoomDone={d.get('zoomDone')}"] if d.get("zoomDone") is not True else [] ),
                *( [f"zooming={d.get('zooming')}"] if d.get("zooming") is not False else [] ),
                *( [f"portalNodes={d.get('portalNodes')}"] if d.get("portalNodes") != 0 else [] ),
            ],
            budget=5200, shot_budget=5200,
        )),
        ("13-tree-panel", q(
            "?stage=tree&test=1", "tree",
            lambda d: [],
            budget=5200, shot_budget=5200,
        )),
        ("14-memory-empty", q(
            "?stage=tree&test=1&auto=memory", "tree",
            lambda d: [
                *([] if (d.get("slideshow") or {}).get("mode") == "empty" else [f"slideshow.mode={(d.get('slideshow') or {}).get('mode')}"]),
            ],
            budget=2400, shot_budget=2400,
        )),
        ("15-console-content", q(
            "?console=1&test=1", "landing",
            lambda d: [
                *([] if (d.get("console") or {}).get("open") is True else [f"console.open={(d.get('console') or {}).get('open')}"]),
                *([] if (d.get("console") or {}).get("tab") == "content" else [f"console.tab={(d.get('console') or {}).get('tab')}"]),
                *([] if d.get("readonly") is False else [f"readonly={d.get('readonly')}"]),
            ],
            budget=5200, shot_budget=5200,
        )),
        ("16-readonly-preview", q(
            "?mode=readonly&test=1", "landing",
            lambda d: [
                *([] if d.get("readonly") is True else [f"readonly={d.get('readonly')}"]),
                *([] if d.get("source") == "query" else [f"source={d.get('source')}"]),
                *([] if (d.get("console") or {}).get("editable") is False else [f"console.editable={(d.get('console') or {}).get('editable')}"]),
            ],
            budget=5200, shot_budget=5200,
        )),
        ("17-gift-link", gift()),
    ]


def main(argv: list[str]) -> int:
    filt = None
    if "-k" in argv:
        filt = argv[argv.index("-k") + 1]
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    report = {"viewport": [W, H], "at": time.strftime("%Y-%m-%d %H:%M:%S"), "stages": []}
    failed = 0
    with vo.Page() as page:
        for name, run in stage_defs(page):
            if filt and filt not in name:
                continue
            st = time.time()
            d, errs, url, shot_budget = run(name)
            shot = _shot_url(page, "w2-" + name, url, shot_budget)
            ok = not errs
            failed += 0 if ok else 1
            row = {
                "name": name,
                "ok": ok,
                "errors": errs,
                "state": d.get("state"),
                "theme": d.get("theme"),
                "shot": str(shot),
                "elapsed_s": round(time.time() - st, 1),
            }
            report["stages"].append(row)
            print(f"[{'OK' if ok else 'FAIL'}] {name} — state={d.get('state')} theme={d.get('theme')} "
                  f"({row['elapsed_s']}s)" + (f" errors={errs}" if errs else ""))
    report["ok"] = failed == 0
    report["elapsed_s"] = round(time.time() - t0, 1)
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n走查{'全部通过' if failed == 0 else f'有 {failed} 段失败'} — {len(report['stages'])} 段 / {report['elapsed_s']}s，报告：{OUT / 'report.json'}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
