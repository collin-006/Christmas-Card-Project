"""Assemble the double-click studio download. No third-party dependencies."""
from base64 import b64encode
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import json
import re

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / 'assets/img'
DEST = ROOT / 'tests/out/Christmas-Card-Studio.zip'
STUDIO = ROOT / 'Christmas-Card-Studio.html'


def single_file(art):
    # Inline the static CSS and image URLs once. The remaining images belong to
    # the editor only. cleanClone removes its data-console script from gifts.
    doc = (ROOT / 'index.html').read_text(encoding='utf-8')
    static = re.compile(r'assets/img/opt/([a-z0-9-]+\.webp)')
    fixed = set(static.findall(doc))
    doc = static.sub(lambda match: art[match[1]], doc)
    dynamic = {name: data for name, data in art.items() if name not in fixed}
    data = json.dumps(dynamic, separators=(',', ':')).replace('<', r'\u003c')
    script = '<script data-console>window.__localCardArt=' + data + ';</script>'
    if doc.count('</head>') != 1:
        raise ValueError('Studio needs a single HTML head')
    STUDIO.write_text(doc.replace('</head>', script + '\n</head>'), encoding='utf-8')
    print(STUDIO)


def pack():
    files = [IMG / 'opt' / a['file'] for a in json.loads((IMG / 'opt/manifest.json').read_text())['assets']]
    art = {p.name: 'data:image/webp;base64,' + b64encode(p.read_bytes()).decode() for p in files}
    single_file(art)
    bundle = IMG / 'local-art.js'
    bundle.write_text('window.__localCardArt=' + json.dumps(art, separators=(',', ':')) + ';\n', encoding='utf-8')
    DEST.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(DEST, 'w', compression=ZIP_DEFLATED) as archive:
        for file in [ROOT / 'index.html', ROOT / 'LICENSE', bundle, *files, *sorted((ROOT / 'assets/fonts').glob('OFL*.txt'))]:
            archive.write(file, file.relative_to(ROOT))
        archive.writestr('打开说明.txt', '请先完整解压，双击 index.html，在浏览器里按 E 进入制作台。\n'
                         '发照片请选择导出赠送版 HTML。请用浏览器打开收到的文件。\n'
                         '3D 树和可选手势需要联网。本地链接仅限本机，请勿发送给朋友。\n')
    print(DEST)


if __name__ == '__main__':
    pack()
