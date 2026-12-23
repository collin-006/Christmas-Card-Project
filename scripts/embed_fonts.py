#!/usr/bin/env python3
"""统一管理第二季开场字体的子集化与内嵌（woff2 base64 写入 index.html）。

字体（全部 SIL OFL 1.1，许可文件放 assets/fonts/）：
  flow   = Zhi Mang Xing（志莽行书） 家族名 "Christmas Flow"  首页艺术字标题   子集上限 20KB
  joy    = ZCOOL KuaiLe（站酷快乐体）家族名 "Christmas Joy"   语录 / 祝福配文  子集上限 80KB
  pencil = Long Cang（龙藏体）       家族名 "Christmas Pencil" 贺卡手写正文     子集上限 80KB

用法：
    python3 scripts/embed_fonts.py                      # 子集化并写入（默认 --face all：flow + pencil，joy 待字符表就绪后自动纳入）
    python3 scripts/embed_fonts.py --face flow          # 只处理首页标题字体
    python3 scripts/embed_fonts.py --face joy           # 只处理语录字体（需先准备 assets/fonts/subset-chars-joy.txt）
    python3 scripts/embed_fonts.py --face pencil        # 只处理贺卡铅笔字体（与 embed_pencil_font.py 等价）
    python3 scripts/embed_fonts.py --check              # 仅校验 index.html 中已内嵌的字体区块（默认 --face all）
    python3 scripts/embed_fonts.py --face flow --check  # 只校验某一款
    python3 scripts/embed_fonts.py --face flow --font X.ttf --chars-file Y.txt --target Z.html --max-bytes 20480

标记区块：
  - flow / joy 写入 /*FONTS_V2_BEGIN*/ … /*FONTS_V2_END*/（同一个区块内按家族名各占一行）；
  - pencil 写入 /*PENCIL_FONT_BEGIN*/ … /*PENCIL_FONT_END*/（与 embed_pencil_font.py 完全一致，两个脚本可互换）。

约束：
  - 字符表超过该字体的唯一码点上限（flow / pencil 200，joy 450）→ 退出码 1。
  - 子集 woff2 超过上限（--max-bytes 未显式指定时用该字体默认上限）→ 退出码 1，不写入。
  - 输出确定：同一输入重复运行，index.html 字节一致（内容未变时不重写文件）。
  - 字体缺失时依次尝试 GitHub raw 与 jsDelivr 镜像下载到 --font 路径（完整 TTF 不入库，已被 .gitignore 忽略）。
"""

from __future__ import annotations

import argparse
import base64
import io
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE64_RE = re.compile(r"base64,([A-Za-z0-9+/=]+)")
TTF_MAGICS = (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf")
V2_BEGIN = "/*FONTS_V2_BEGIN*/"
V2_END = "/*FONTS_V2_END*/"
PENCIL_BEGIN = "/*PENCIL_FONT_BEGIN*/"
PENCIL_END = "/*PENCIL_FONT_END*/"
FONT_FACE_TEMPLATE = (
    '@font-face{{font-family:"{family}";src:url(data:font/woff2;base64,{b64}) '
    'format("woff2");font-style:normal;font-weight:400;font-display:block}}'
)

RAW_BASE = "https://raw.githubusercontent.com/google/fonts/main/"
JSD_BASE = "https://cdn.jsdelivr.net/gh/google/fonts@main/"

FACES: dict[str, dict] = {
    "flow": {
        "family": "Christmas Flow",
        "source_name": "Zhi Mang Xing",
        "font": "assets/fonts/ZhiMangXing-Regular.ttf",
        "chars_file": "assets/fonts/subset-chars-flow.txt",
        "license": "assets/fonts/OFL-ZhiMangXing.txt",
        "google_dir": "ofl/zhimangxing/",
        "font_name": "ZhiMangXing-Regular.ttf",
        "max_bytes": 20 * 1024,
        "max_unique_chars": 200,
        "block": "v2",
        "optional": False,
    },
    "joy": {
        "family": "Christmas Joy",
        "source_name": "ZCOOL KuaiLe",
        "font": "assets/fonts/ZCOOLKuaiLe-Regular.ttf",
        "chars_file": "assets/fonts/subset-chars-joy.txt",
        "license": "assets/fonts/OFL-ZCOOLKuaiLe.txt",
        "google_dir": "ofl/zcoolkuaile/",
        "font_name": "ZCOOLKuaiLe-Regular.ttf",
        "max_bytes": 80 * 1024,
        "max_unique_chars": 450,
        "block": "v2",
        "optional": True,
    },
    "pencil": {
        "family": "Christmas Pencil",
        "source_name": "Long Cang",
        "font": "assets/fonts/LongCang-Regular.ttf",
        "chars_file": "assets/fonts/subset-chars.txt",
        "license": "assets/fonts/OFL.txt",
        "google_dir": "ofl/longcang/",
        "font_name": "LongCang-Regular.ttf",
        "max_bytes": 80 * 1024,
        "max_unique_chars": 200,
        "block": "pencil",
        "optional": False,
    },
}
FACE_ORDER = ("flow", "joy", "pencil")


class EmbedError(Exception):
    """可预期的失败：带清晰中文说明，main() 转成非 0 退出码。"""

    def __init__(self, message: str, code: int = 2):
        super().__init__(message)
        self.code = code


def log(message: str) -> None:
    print(f"[embed_fonts] {message}", file=sys.stderr)


def resolve_path(raw: str) -> Path:
    path = Path(raw).expanduser()
    return path if path.is_absolute() else (ROOT / path)


def read_text(path: Path, what: str) -> str:
    if not path.is_file():
        raise EmbedError(f"{what}不存在：{path}")
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EmbedError(f"{what}不可读：{path}（{exc}）") from exc


def load_chars(path: Path, max_unique: int) -> list[str]:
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
    if len(unique) > max_unique:
        raise EmbedError(
            f"字符表唯一码点数 {len(unique)} 超过上限 {max_unique}：{path}",
            code=1,
        )
    return unique


def _valid_ttf(data: bytes) -> bool:
    return len(data) >= 50_000 and data[:4] in TTF_MAGICS and not data.lstrip()[:1] == b"<"


def _download(url: str, dest: Path, what: str) -> bytes:
    """用 curl（优先，支持断点续传与慢网）或 urllib 下载；失败返回空 bytes。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    if tmp.exists():
        tmp.unlink()
    curl = shutil.which("curl")
    try:
        if curl:
            proc = subprocess.run(
                [curl, "-L", "--max-time", "300", "-sS", "-o", str(tmp), url],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )
            if proc.returncode == 0 and tmp.is_file():
                data = tmp.read_bytes()
                if _valid_ttf(data) or (what == "许可文件" and b"SIL Open Font License" in data):
                    return data
        else:
            req = urllib.request.Request(url, headers={"User-Agent": "embed-fonts/2.0"})
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = resp.read()
            if _valid_ttf(data) or (what == "许可文件" and b"SIL Open Font License" in data):
                return data
    except Exception as exc:  # noqa: BLE001 - 网络错误统一转成清晰提示
        log(f"下载{what}失败：{url}（{exc}）")
    finally:
        if tmp.exists():
            tmp.unlink()
    return b""


def ensure_font(font_path: Path, face: dict) -> None:
    """字体缺失时依次从 GitHub raw / jsDelivr 下载；失败给出清晰错误。"""
    if font_path.is_file() and font_path.stat().st_size > 0:
        data = font_path.read_bytes()
        if _valid_ttf(data):
            return
        raise EmbedError(f"本地字体缓存无效（非 TTF 或过小，{len(data)} bytes）：{font_path}；请删除后重试")
    urls = [RAW_BASE + face["google_dir"] + face["font_name"], JSD_BASE + face["google_dir"] + face["font_name"]]
    for url in urls:
        log(f"本地缺少字体，开始下载：{url}")
        data = _download(url, font_path, "字体")
        if data:
            font_path.write_bytes(data)
            log(f"已缓存字体：{font_path}（{len(data)} bytes）")
            return
    raise EmbedError(f"下载字体失败（已尝试 GitHub raw 与 jsDelivr）；可手动放置 TTF 到 {font_path}")


def ensure_license(license_path: Path, face: dict) -> None:
    """OFL 许可文件缺失时下载（仅文本，已入库；缺失时才触发）。"""
    if license_path.is_file() and license_path.stat().st_size > 1000:
        return
    urls = [RAW_BASE + face["google_dir"] + "OFL.txt", JSD_BASE + face["google_dir"] + "OFL.txt"]
    for url in urls:
        data = _download(url, license_path, "许可文件")
        if data:
            license_path.write_bytes(data)
            log(f"已缓存许可：{license_path}（{len(data)} bytes）")
            return
    log(f"警告：未能下载 OFL 许可，请手动放置到 {license_path}")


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


def locate_markers(text: str, target: Path, begin: str, end: str) -> tuple[int, int, str]:
    """定位唯一的 BEGIN/END 标记；返回 (begin_start, end_start, 行首缩进)。"""
    nb, ne = text.count(begin), text.count(end)
    if nb != 1 or ne != 1:
        raise EmbedError(f"{target} 中字体标记数量异常：{begin}={nb} {end}={ne}（各应为 1）")
    b = text.find(begin)
    e = text.find(end)
    if e < b:
        raise EmbedError(f"{target} 中 {end} 出现在 {begin} 之前")
    line_start = text.rfind("\n", 0, b) + 1
    indent = text[line_start:b]
    if indent.strip():
        indent = ""
    return b, e, indent


def face_line_re(family: str) -> re.Pattern[str]:
    return re.compile(r'^[ \t]*@font-face\{font-family:"' + re.escape(family) + r'";')


def upsert_v2_face(text: str, family: str, font_line: str, target: Path) -> str:
    """在 FONTS_V2 区块内写入/替换指定家族的 @font-face 行（保持其它家族行与行尾风格）。"""
    b, e, indent = locate_markers(text, target, V2_BEGIN, V2_END)
    eol = "\r\n" if "\r\n" in text else "\n"
    block = text[b + len(V2_BEGIN) : e]
    raw_lines = [ln for ln in block.replace("\r\n", "\n").split("\n")]
    while raw_lines and not raw_lines[0].strip():
        raw_lines.pop(0)
    while raw_lines and not raw_lines[-1].strip():
        raw_lines.pop()
    lines = [ln.strip() for ln in raw_lines if ln.strip()]
    pattern = face_line_re(family)
    replaced = False
    for i, ln in enumerate(lines):
        if pattern.match(ln):
            lines[i] = font_line
            replaced = True
            break
    if not replaced:
        lines.append(font_line)
    body = "".join(eol + indent + ln for ln in lines) + eol + indent
    return text[: b + len(V2_BEGIN)] + body + text[e:]


def replace_pencil_face(text: str, font_line: str, target: Path) -> str:
    """PENCIL 区块整体替换为单行（与 embed_pencil_font.py 字节一致）。"""
    b, e, indent = locate_markers(text, target, PENCIL_BEGIN, PENCIL_END)
    eol = "\r\n" if "\r\n" in text else "\n"
    return text[: b + len(PENCIL_BEGIN)] + eol + indent + font_line + eol + indent + text[e:]


def selected_faces(face_arg: str) -> list[str]:
    if face_arg == "all":
        out: list[str] = []
        for key in FACE_ORDER:
            cfg = FACES[key]
            if cfg["optional"] and not resolve_path(cfg["chars_file"]).is_file():
                log(f"跳过 {key}：字符表 {cfg['chars_file']} 尚未就绪（Phase 5 使用）")
                continue
            out.append(key)
        return out
    return [face_arg]


def embed_face(key: str, args: argparse.Namespace) -> None:
    cfg = FACES[key]
    family = cfg["family"]
    font_path = resolve_path(args.font if args.font else cfg["font"])
    chars_path = resolve_path(args.chars_file if args.chars_file else cfg["chars_file"])
    target = resolve_path(args.target if args.target else "index.html")
    max_bytes = args.max_bytes if args.max_bytes is not None else cfg["max_bytes"]

    chars = load_chars(chars_path, cfg["max_unique_chars"])
    target_text = read_text(target, "目标文件")
    ensure_font(font_path, cfg)
    ensure_license(resolve_path(cfg["license"]), cfg)

    woff2, covered, cmap_size = subset_woff2(font_path, chars)
    if len(woff2) > max_bytes:
        raise EmbedError(
            f"[{family}] 子集 woff2 {len(woff2)} bytes 超过上限 {max_bytes} bytes（字符数 {len(chars)}）",
            code=1,
        )
    b64 = base64.b64encode(woff2).decode("ascii")
    font_line = FONT_FACE_TEMPLATE.format(family=family, b64=b64)
    if cfg["block"] == "v2":
        new_text = upsert_v2_face(target_text, family, font_line, target)
    else:
        new_text = replace_pencil_face(target_text, font_line, target)

    changed = new_text != target_text
    if changed:
        target.write_bytes(new_text.encode("utf-8"))
    missing = len(chars) - covered
    print(
        f"[embed_fonts] face={key} family=\"{family}\" chars={len(chars)} (cmap covered={covered}, "
        f"missing={missing}, font cmap={cmap_size}) woff2={len(woff2)}B base64={len(b64)}B "
        f"max={max_bytes}B target={'updated' if changed else 'unchanged'} {target}"
    )


def check_face(key: str, args: argparse.Namespace) -> None:
    cfg = FACES[key]
    family = cfg["family"]
    target = resolve_path(args.target if args.target else "index.html")
    max_bytes = args.max_bytes if args.max_bytes is not None else cfg["max_bytes"]
    text = read_text(target, "目标文件")
    begin, end = (V2_BEGIN, V2_END) if cfg["block"] == "v2" else (PENCIL_BEGIN, PENCIL_END)
    b, e, _indent = locate_markers(text, target, begin, end)
    block = text[b + len(begin) : e]
    if not block.strip():
        raise EmbedError(f"{target} 的字体区块为空（尚未执行嵌入脚本）", code=1)

    lines = [ln.strip() for ln in block.replace("\r\n", "\n").split("\n") if ln.strip()]
    pattern = face_line_re(family)
    matched = [ln for ln in lines if pattern.match(ln)]
    if not matched:
        raise EmbedError(f'{target} 的字体区块缺少 @font-face "{family}"', code=1)
    if len(matched) > 1:
        raise EmbedError(f'{target} 的字体区块出现多个 "{family}" @font-face', code=1)
    line = matched[0]
    if "@font-face" not in line or "format(\"woff2\")" not in line:
        raise EmbedError(f"{target} 的 {family} 规则缺少 woff2 声明", code=1)
    m = BASE64_RE.search(line)
    if not m:
        raise EmbedError(f"{target} 的 {family} 缺少 base64 数据", code=1)
    if len(BASE64_RE.findall(line)) != 1:
        raise EmbedError(f"{target} 的 {family} 出现多余 base64 数据", code=1)
    payload = m.group(1)
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise EmbedError(f"{target} 的 {family} base64 无法解码：{exc}", code=1) from exc
    if len(raw) < 12 or raw[:4] != b"wOF2":
        raise EmbedError(f"{target} 的 {family} 数据不是 woff2（头部 {raw[:4]!r}）", code=1)
    declared = int.from_bytes(raw[8:12], "big")
    if declared != len(raw):
        raise EmbedError(f"{target} 的 {family} woff2 长度头不匹配：header={declared} actual={len(raw)}", code=1)
    if len(raw) > max_bytes:
        raise EmbedError(
            f"{target} 的 {family} woff2 {len(raw)} bytes 超过上限 {max_bytes} bytes", code=1
        )
    # 名称表校验：内嵌子集的 family 必须是该家族（防止写错字体文件）
    try:
        from fontTools.ttLib import TTFont

        font = TTFont(io.BytesIO(raw), lazy=True)
        names = {str(rec.toUnicode()) for rec in font["name"].names if rec.nameID in (1, 4, 16)}
        font.close()
        source = cfg.get("source_name", "")
        if source and not any(source in n for n in names):
            raise EmbedError(
                f"{target} 的 {family} 子集来源字体应为 {source}（名称表实际：{sorted(names)[:4]}）", code=1
            )
    except EmbedError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise EmbedError(f"{target} 的 {family} woff2 无法解析：{exc}", code=1) from exc
    print(
        f"[embed_fonts] check OK: face={key} family=\"{family}\" woff2={len(raw)}B "
        f"base64={len(payload)}B max={max_bytes}B target={target}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="子集化并内嵌第二季开场字体（Christmas Flow / Joy / Pencil，woff2 base64）到 index.html"
    )
    parser.add_argument("--face", choices=("flow", "joy", "pencil", "all"), default="all",
                        help="要处理的字体（默认 all：flow + pencil，joy 待字符表就绪后自动纳入）")
    parser.add_argument("--font", default=None, help="覆盖完整 TTF 路径（仅单 face 时可用）")
    parser.add_argument("--chars-file", default=None, help="覆盖字符表文件（仅单 face 时可用）")
    parser.add_argument("--target", default=None, help="被写入/校验的 HTML 文件（默认 index.html）")
    parser.add_argument("--max-bytes", type=int, default=None, help="覆盖 woff2 大小上限（仅单 face 时可用）")
    parser.add_argument("--check", action="store_true", help="仅校验已嵌入的字体区块是否完整有效")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        overrides = [bool(args.font), bool(args.chars_file), args.max_bytes is not None]
        if args.face == "all" and any(overrides):
            raise EmbedError("--font / --chars-file / --max-bytes 只能与单个 --face 一起使用", code=2)
        faces = selected_faces(args.face)
        if not faces:
            raise EmbedError("没有可处理的字体", code=2)
        for key in faces:
            if args.check:
                check_face(key, args)
            else:
                embed_face(key, args)
        return 0
    except EmbedError as exc:
        print(f"[embed_fonts] 错误：{exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
