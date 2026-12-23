#!/usr/bin/env python3
"""把 Long Cang 手写字体（SIL OFL 1.1）按字符子集化为 woff2 并 base64 内嵌进 index.html。

用法：
    python3 scripts/embed_pencil_font.py            # 子集化并写入 index.html 的标记区块
    python3 scripts/embed_pencil_font.py --check    # 仅校验 index.html 中已内嵌的字体区块

标记区块（保留标记行本身，只替换两行标记之间的内容）：
    /*PENCIL_FONT_BEGIN*/
    @font-face{font-family:"Christmas Pencil";src:url(data:font/woff2;base64,...) format("woff2");...}
    /*PENCIL_FONT_END*/

约束：
  - 字符表 > 200 个唯一码点、或字体/字符表/目标文件不可读 → 立即报错退出（非 0）。
  - 子集 woff2 超过 --max-bytes（默认 80KB）→ 退出码 1，不写入。
  - 输出确定：同一输入重复运行，index.html 字节一致（内容未变时不重写文件）。
  - 字体缺失时自动从 Google Fonts 的 GitHub 仓库下载到 --font 路径（完整 TTF 不入库）。
"""

from __future__ import annotations

import argparse
import base64
import io
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/longcang/LongCang-Regular.ttf"
BEGIN = "/*PENCIL_FONT_BEGIN*/"
END = "/*PENCIL_FONT_END*/"
MAX_UNIQUE_CHARS = 200
DEFAULT_MAX_BYTES = 80 * 1024
BASE64_RE = re.compile(r"base64,([A-Za-z0-9+/=]+)")
FONT_FACE_TEMPLATE = (
    '@font-face{{font-family:"Christmas Pencil";src:url(data:font/woff2;base64,{b64}) '
    'format("woff2");font-style:normal;font-weight:400;font-display:block}}'
)


class EmbedError(Exception):
    """可预期的失败：带清晰中文说明，main() 转成非 0 退出码。"""

    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.code = code


def resolve_path(raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (ROOT / path)


def load_chars(path: Path) -> list[str]:
    """读取字符表：忽略换行/制表符，保留空格，去重后按码点排序。"""
    if not path.is_file():
        raise EmbedError(f"字符表不存在：{path}")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EmbedError(f"字符表不可读：{path}（{exc}）") from exc
    unique = sorted({ch for ch in text if ch not in "\r\n\t"})
    if not unique:
        raise EmbedError(f"字符表为空：{path}")
    if len(unique) > MAX_UNIQUE_CHARS:
        raise EmbedError(
            f"字符表唯一码点数 {len(unique)} 超过上限 {MAX_UNIQUE_CHARS}：{path}",
            code=1,
        )
    return unique


def ensure_font(font_path: Path) -> None:
    """字体缺失时从 GitHub raw 下载；失败给出清晰错误。"""
    if font_path.is_file() and font_path.stat().st_size > 0:
        return
    font_path.parent.mkdir(parents=True, exist_ok=True)
    print(f"[embed_pencil_font] 本地缺少字体，开始下载：{FONT_URL}", file=sys.stderr)
    try:
        req = urllib.request.Request(FONT_URL, headers={"User-Agent": "embed-pencil-font/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = resp.read()
    except Exception as exc:  # noqa: BLE001 - 网络错误统一转成清晰提示
        raise EmbedError(f"下载字体失败：{FONT_URL}（{exc}）；可手动放置 TTF 到 {font_path}") from exc
    if len(data) < 50_000 or data[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"):
        raise EmbedError(f"下载内容不是有效 TTF（{len(data)} bytes）：{FONT_URL}")
    font_path.write_bytes(data)
    print(f"[embed_pencil_font] 已缓存字体：{font_path}（{len(data)} bytes）", file=sys.stderr)


def subset_woff2(font_path: Path, chars: list[str]) -> tuple[bytes, int, int]:
    """用 fontTools.subset 生成 woff2 子集；返回 (woff2 bytes, 覆盖字符数, 字体总码点数)。"""
    try:
        from fontTools import subset
        from fontTools.ttLib import TTFont
    except Exception as exc:  # noqa: BLE001
        raise EmbedError(f"缺少 fontTools（pip install fonttools brotli）：{exc}") from exc

    try:
        probe = TTFont(str(font_path), lazy=True)
        cmap = set(probe.getBestCmap().keys()) if probe.getBestCmap() else set()
        probe.close()
    except Exception as exc:  # noqa: BLE001
        raise EmbedError(f"字体文件不可读或损坏：{font_path}（{exc}）") from exc

    covered = sum(1 for ch in chars if ord(ch) in cmap)

    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["*"]
    options.recalc_timestamp = False
    options.name_IDs = ["*"]
    options.notdef_outline = True

    text = "".join(chars)
    try:
        font = subset.load_font(str(font_path), options)
        subsetter = subset.Subsetter(options=options)
        subsetter.populate(text=text)
        subsetter.subset(font)
        buf = io.BytesIO()
        subset.save_font(font, buf, options)
        font.close()
    except Exception as exc:  # noqa: BLE001
        raise EmbedError(f"字体子集化失败：{exc}") from exc

    data = buf.getvalue()
    if not data.startswith(b"wOF2"):
        raise EmbedError("子集化结果不是 woff2（缺少 wOF2 头）")
    return data, covered, len(cmap)


def locate_markers(text: str, target: Path) -> tuple[int, int, str]:
    """定位唯一的 BEGIN/END 标记；返回 (begin_start, end_start, 行首缩进)。"""
    nb, ne = text.count(BEGIN), text.count(END)
    if nb != 1 or ne != 1:
        raise EmbedError(f"{target} 中字体标记数量异常：BEGIN={nb} END={ne}（各应为 1）")
    b = text.find(BEGIN)
    e = text.find(END)
    if e < b:
        raise EmbedError(f"{target} 中 {END} 出现在 {BEGIN} 之前")
    line_start = text.rfind("\n", 0, b) + 1
    indent = text[line_start:b]
    if indent.strip():
        indent = ""
    return b, e, indent


def read_text(path: Path, what: str) -> str:
    if not path.is_file():
        raise EmbedError(f"{what}不存在：{path}")
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EmbedError(f"{what}不可读：{path}（{exc}）") from exc


def embed(args: argparse.Namespace) -> int:
    font_path = resolve_path(args.font)
    chars_path = resolve_path(args.chars_file)
    target = resolve_path(args.target)

    chars = load_chars(chars_path)
    target_text = read_text(target, "目标文件")
    b, e, indent = locate_markers(target_text, target)
    ensure_font(font_path)

    woff2, covered, cmap_size = subset_woff2(font_path, chars)
    if len(woff2) > args.max_bytes:
        raise EmbedError(
            f"子集 woff2 {len(woff2)} bytes 超过上限 {args.max_bytes} bytes（字符数 {len(chars)}）",
            code=1,
        )
    b64 = base64.b64encode(woff2).decode("ascii")
    font_line = FONT_FACE_TEMPLATE.format(b64=b64)
    eol = "\r\n" if "\r\n" in target_text else "\n"   # 沿用目标文件换行风格，避免混合行尾
    new_text = target_text[: b + len(BEGIN)] + eol + indent + font_line + eol + indent + target_text[e:]

    changed = new_text != target_text
    if changed:
        target.write_bytes(new_text.encode("utf-8"))
    missing = len(chars) - covered
    print(
        f"[embed_pencil_font] chars={len(chars)} (cmap covered={covered}, missing={missing}, font cmap={cmap_size}) "
        f"woff2={len(woff2)}B base64={len(b64)}B max={args.max_bytes}B "
        f"target={'updated' if changed else 'unchanged'} {target}"
    )
    return 0


def check(args: argparse.Namespace) -> int:
    target = resolve_path(args.target)
    text = read_text(target, "目标文件")
    b, e, _indent = locate_markers(text, target)
    block = text[b + len(BEGIN) : e]
    if not block.strip():
        raise EmbedError(f"{target} 的字体区块为空（尚未执行嵌入脚本）", code=1)
    if "@font-face" not in block:
        raise EmbedError(f"{target} 的字体区块缺少 @font-face 规则", code=1)
    if "Christmas Pencil" not in block:
        raise EmbedError(f'{target} 的字体区块 @font-face 未声明 "Christmas Pencil"', code=1)
    m = BASE64_RE.search(block)
    if not m:
        raise EmbedError(f"{target} 的字体区块缺少 base64 数据", code=1)
    payload = m.group(1)
    if len(BASE64_RE.findall(block)) != 1:
        raise EmbedError(f"{target} 的字体区块出现多余 base64 数据", code=1)
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise EmbedError(f"{target} 的字体 base64 无法解码：{exc}", code=1) from exc
    if len(raw) < 12 or raw[:4] != b"wOF2":
        raise EmbedError(f"{target} 的字体数据不是 woff2（头部 {raw[:4]!r}）", code=1)
    declared = int.from_bytes(raw[8:12], "big")
    if declared != len(raw):
        raise EmbedError(f"{target} 的 woff2 长度头不匹配：header={declared} actual={len(raw)}", code=1)
    print(f"[embed_pencil_font] check OK: woff2={len(raw)}B base64={len(payload)}B target={target}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="子集化并内嵌 Long Cang 铅笔手写字体（woff2 base64）到 index.html")
    parser.add_argument("--font", default="assets/fonts/LongCang-Regular.ttf", help="完整 TTF 路径（默认 assets/fonts/LongCang-Regular.ttf，不入库）")
    parser.add_argument("--chars-file", default="assets/fonts/subset-chars.txt", help="字符表文件（默认 assets/fonts/subset-chars.txt）")
    parser.add_argument("--target", default="index.html", help="被写入/校验的 HTML 文件（默认 index.html）")
    parser.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES, help=f"woff2 大小上限（默认 {DEFAULT_MAX_BYTES}）")
    parser.add_argument("--check", action="store_true", help="仅校验已嵌入的字体区块是否完整有效")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return check(args) if args.check else embed(args)
    except EmbedError as exc:
        print(f"[embed_pencil_font] 错误：{exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
