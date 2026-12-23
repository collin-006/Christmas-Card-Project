// Task 7 单测：CardLib 色板 / 换色推导 / 参数清洗（node --test tests/test_card_lib.mjs）
// 从 index.html 抽取 <script id="card-lib"> 在 vm 中执行，断言 window.CardLib 的纯逻辑。
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import vm from 'node:vm';

const HERE = dirname(fileURLToPath(import.meta.url));
const HTML_PATH = join(HERE, '..', 'index.html');
const html = readFileSync(HTML_PATH, 'utf8');
const match = /<script id="card-lib">([\s\S]*?)<\/script>/.exec(html);
assert.ok(match, 'index.html 缺少 <script id="card-lib"> 区块');

// Phase 6 起 gift 编解码用到 TextEncoder / btoa / CompressionStream 等 Web 标准全局，一并注入沙箱
const sandbox = { window: {}, TextEncoder, TextDecoder, btoa, atob, CompressionStream, DecompressionStream };
vm.runInNewContext(match[1], sandbox, { filename: 'card-lib.js' });
const CardLib = sandbox.window.CardLib;
assert.ok(CardLib && typeof CardLib === 'object', 'card-lib 应挂载 window.CardLib');

const {
  PAPER_PRESETS, DEFAULT_CARD, normalizeHex, hexToRgb, rgbToHsl, hslToHex,
  deriveTheme, sanitizeText, resolveParams, resolvePaper,
} = CardLib;

function hueDiff(a, b) {
  const d = Math.abs(a - b) % 360;
  return d > 180 ? 360 - d : d;
}
function pencilHsl(theme) {
  return rgbToHsl(hexToRgb(theme.pencil));
}
// vm 新 context 里创建的对象/数组原型与宿主不同，assert.deepEqual（strict）比较前先转成宿主普通值
function plain(v) {
  return JSON.parse(JSON.stringify(v));
}

test('导出接口齐全', () => {
  for (const fn of [
    'normalizeHex', 'hexToRgb', 'rgbToHsl', 'hslToHex',
    'deriveTheme', 'sanitizeText', 'resolveParams', 'resolvePaper',
  ]) {
    assert.equal(typeof CardLib[fn], 'function', `CardLib.${fn} 应为函数`);
  }
});

test('PAPER_PRESETS 与 DEFAULT_CARD', () => {
  assert.equal(PAPER_PRESETS.length, 5);
  assert.deepEqual(
    plain(PAPER_PRESETS.map((p) => [p.key, p.name, p.hex])),
    [
      ['ivory', '象牙米白', '#F4ECDD'],
      ['cream', '暖杏奶油', '#F6E4C4'],
      ['sage', '雾松绿', '#E2EADF'],
      ['blush', '藕粉', '#F1DFDC'],
      ['mist', '月白蓝', '#DCE7EE'],
    ],
  );
  assert.equal(PAPER_PRESETS[0].hex, '#F4ECDD');
  assert.equal(DEFAULT_CARD.to, '你');
  assert.equal(DEFAULT_CARD.from, '一位惦记你的人');
  assert.equal(DEFAULT_CARD.lines.length, 7);
  assert.equal(DEFAULT_CARD.lines[0], '亲爱的{to}：');
  assert.equal(DEFAULT_CARD.lines[6], '—— {from}');
});

test('normalizeHex / hexToRgb / rgbToHsl / hslToHex 基础换算', () => {
  assert.equal(normalizeHex('#abc'), '#AABBCC');
  assert.equal(normalizeHex('abc'), '#AABBCC');
  assert.equal(normalizeHex('#E7d9F2'), '#E7D9F2');
  assert.equal(normalizeHex('  E7D9F2  '), '#E7D9F2');
  assert.equal(normalizeHex('#xyz'), null);
  assert.equal(normalizeHex('zzz'), null);
  assert.equal(normalizeHex(''), null);
  assert.equal(normalizeHex(null), null);
  assert.equal(normalizeHex(undefined), null);
  assert.equal(normalizeHex('#12345'), null);

  assert.deepEqual(plain(hexToRgb('#FF8000')), { r: 255, g: 128, b: 0 });
  assert.deepEqual(plain(hexToRgb('#abc')), { r: 170, g: 187, b: 204 });
  assert.equal(hexToRgb('nope'), null);

  const red = rgbToHsl({ r: 255, g: 0, b: 0 });
  assert.ok(Math.abs(red.h - 0) < 1e-6);
  assert.ok(Math.abs(red.s - 1) < 1e-6);
  assert.ok(Math.abs(red.l - 0.5) < 1e-6);
  const gray = rgbToHsl({ r: 128, g: 128, b: 128 });
  assert.equal(gray.h, 0);
  assert.equal(gray.s, 0);
  assert.ok(Math.abs(gray.l - 128 / 255) < 1e-6);
  const blue = rgbToHsl({ r: 0, g: 0, b: 255 });
  assert.ok(Math.abs(blue.h - 240) < 1e-6);

  assert.equal(hslToHex(0, 1, 0.5), '#FF0000');
  assert.equal(hslToHex(120, 1, 0.5), '#00FF00');
  assert.equal(hslToHex(240, 1, 0.5), '#0000FF');
  assert.equal(hslToHex(0, 0, 1), '#FFFFFF');
  assert.equal(hslToHex(0, 0, 0), '#000000');
  // 往返：preset hex -> hsl -> hex 误差 ≤ 1/255
  for (const p of PAPER_PRESETS) {
    const h = rgbToHsl(hexToRgb(p.hex));
    const back = hexToRgb(hslToHex(h.h, h.s, h.l));
    const orig = hexToRgb(p.hex);
    for (const c of ['r', 'g', 'b']) {
      assert.ok(Math.abs(back[c] - orig[c]) <= 1, `${p.key}.${c} 往返误差过大：${back[c]} vs ${orig[c]}`);
    }
  }
});

test('deriveTheme：预设铅笔色低饱和、低对比、色相跟随', () => {
  for (const p of PAPER_PRESETS) {
    const t = deriveTheme(p.hex);
    assert.equal(t.paper, p.hex);
    const paper = rgbToHsl(hexToRgb(p.hex));
    const pencil = pencilHsl(t);
    assert.equal(t.pencil, t.pencil.toUpperCase(), `${p.key} pencil 应大写十六进制`);
    assert.match(t.pencil, /^#[0-9A-F]{6}$/);
    assert.ok(pencil.s <= 0.16, `${p.key} pencil 饱和度应 ≤0.16：${pencil.s}`);
    assert.ok(pencil.l >= 0.34 && pencil.l <= 0.56, `${p.key} pencil 亮度应在 0.34–0.56：${pencil.l}`);
    assert.ok(pencil.l < paper.l * 0.62, `${p.key} pencil 应明显暗于纸色：${pencil.l} vs ${paper.l}`);
    assert.ok(t.pencilAlpha >= 0.6 && t.pencilAlpha <= 0.75, `${p.key} pencilAlpha 应在 0.6–0.75：${t.pencilAlpha}`);
    if (paper.s >= 0.08) {
      assert.ok(
        hueDiff(pencil.h, paper.h) <= 12,
        `${p.key} pencil 色相应跟随纸色（差 ≤12°）：${pencil.h} vs ${paper.h}`,
      );
    }
    // 派生字段
    assert.ok(Math.abs(t.hsl.h - paper.h) < 1e-6);
    assert.ok(Math.abs(t.hsl.s - paper.s) < 1e-6);
    assert.ok(Math.abs(t.hsl.l - paper.l) < 1e-6);
    assert.match(t.grooveShadow, /^rgba\(\d{1,3},\d{1,3},\d{1,3},0\.32\)$/);
    assert.match(t.grooveHighlight, /^rgba\(\d{1,3},\d{1,3},\d{1,3},0\.6\)$/);
  }
});

test('deriveTheme：色相跟随方向（sage 偏绿 / blush 偏红 / mist 偏蓝）', () => {
  const sage = hexToRgb(deriveTheme('#E2EADF').pencil);
  assert.ok(sage.g > sage.r, `sage 铅笔应 g>r：${JSON.stringify(sage)}`);
  const blush = hexToRgb(deriveTheme('#F1DFDC').pencil);
  assert.ok(blush.r > blush.b, `blush 铅笔应 r>b：${JSON.stringify(blush)}`);
  const mist = hexToRgb(deriveTheme('#DCE7EE').pencil);
  assert.ok(mist.b > mist.r, `mist 铅笔应 b>r：${JSON.stringify(mist)}`);
});

test('deriveTheme：自选色 #E7D9F2 铅笔偏紫灰（b 最大且 r>g）', () => {
  const t = deriveTheme('#E7D9F2');
  assert.equal(t.paper, '#E7D9F2');
  const paper = rgbToHsl(hexToRgb(t.paper));
  const pencil = pencilHsl(t);
  assert.ok(pencil.s <= 0.16, `自定义色 pencil 饱和度应 ≤0.16：${pencil.s}`);
  assert.ok(pencil.l >= 0.34 && pencil.l <= 0.56, `自定义色 pencil 亮度应在 0.34–0.56：${pencil.l}`);
  assert.ok(hueDiff(pencil.h, paper.h) <= 12, `自定义色 pencil 色相应跟随：${pencil.h} vs ${paper.h}`);
  const rgb = hexToRgb(t.pencil);
  assert.ok(rgb.b > rgb.r && rgb.r > rgb.g, `#E7D9F2 铅笔应 b>r>g：${JSON.stringify(rgb)}`);
});

test('deriveTheme：非法输入回退象牙米白', () => {
  const fallback = deriveTheme('#F4ECDD');
  assert.deepEqual(deriveTheme('not-a-color'), fallback);
  assert.deepEqual(deriveTheme(''), fallback);
  assert.deepEqual(deriveTheme(null), fallback);
  assert.deepEqual(deriveTheme(undefined), fallback);
  assert.deepEqual(deriveTheme('#E7D9F2'), deriveTheme('E7D9F2'));
});

test('resolvePaper：预设 / 十六进制 / 非法回退', () => {
  const rp = (v) => plain(resolvePaper(v));
  assert.deepEqual(rp('sage'), { key: 'sage', hex: '#E2EADF', preset: true });
  assert.deepEqual(rp('#E2EADF'), { key: 'sage', hex: '#E2EADF', preset: true });
  assert.deepEqual(rp('#e2eadf'), { key: 'sage', hex: '#E2EADF', preset: true });
  assert.deepEqual(rp('#E7D9F2'), { key: 'custom', hex: '#E7D9F2', preset: false });
  assert.deepEqual(rp('e7d9f2'), { key: 'custom', hex: '#E7D9F2', preset: false });
  assert.deepEqual(rp('#abc'), { key: 'custom', hex: '#AABBCC', preset: false });
  assert.deepEqual(rp('zzz'), { key: 'ivory', hex: '#F4ECDD', preset: true });
  assert.deepEqual(rp(''), { key: 'ivory', hex: '#F4ECDD', preset: true });
  assert.deepEqual(rp(null), { key: 'ivory', hex: '#F4ECDD', preset: true });
  assert.deepEqual(rp(undefined), { key: 'ivory', hex: '#F4ECDD', preset: true });
  assert.deepEqual(rp('ivory'), { key: 'ivory', hex: '#F4ECDD', preset: true });
});

test('sanitizeText：保留纯文本、去控制符、折叠空白、按码点截断 24 字', () => {
  assert.equal(sanitizeText('a<b>c', 'x'), 'a<b>c');
  // 纯文本保留标签字符（不会被当作 HTML 执行），但同样受 24 字上限截断
  const longTag = sanitizeText('<img src=x onerror=alert(1)>', 'x');
  assert.equal(longTag.length, 24);
  assert.ok(longTag.startsWith('<img src=x onerror='));
  assert.equal(sanitizeText('x'.repeat(40), 'y').length, 24);
  assert.equal(sanitizeText('   ', 'y'), 'y');
  assert.equal(sanitizeText('\u0000\u0001\t\n', 'y'), 'y');
  assert.equal(sanitizeText(null, 'y'), 'y');
  assert.equal(sanitizeText(undefined, 'y'), 'y');
  assert.equal(sanitizeText('a\u0000b\u0007c', 'y'), 'a b c');
  assert.equal(sanitizeText('a   b\n\t c', 'y'), 'a b c');
  assert.equal(sanitizeText('小明', 'y'), '小明');
  assert.equal(sanitizeText(' 小明 ', 'y'), '小明');
  // 按码点截断：30 个 emoji → 24 个码点（而不是 12 个代理对）
  assert.equal(Array.from(sanitizeText('😀'.repeat(30), 'y')).length, 24);
  assert.equal(sanitizeText('abcdef', 'y', 3), 'abc');
});

test('resolveParams：URL 参数清洗与默认值', () => {
  const q = '?to=%20%E5%B0%8F%E6%98%8E%20&from=阿婆&paper=zzz&stage=zoom&mute=1';
  const p = resolveParams(q);
  assert.equal(p.to, '小明');
  assert.equal(p.from, '阿婆');
  assert.equal(p.stage, 'card');
  assert.equal(p.paper, 'ivory');
  assert.equal(p.mute, true);
  assert.equal(p.test, false);
  assert.ok(p.auto === null || p.auto === undefined || p.auto === '');

  const d = resolveParams('');
  assert.equal(d.stage, 'landing');
  assert.equal(d.to, '你');
  assert.equal(d.from, '一位惦记你的人');
  assert.equal(d.paper, 'ivory');
  assert.equal(d.mute, false);
  assert.equal(d.test, false);

  const custom = resolveParams('?stage=envelope&paper=%23E7D9F2&mute=true&test=1&auto=swatch-sage');
  assert.equal(custom.stage, 'envelope');
  assert.equal(custom.paper, '#E7D9F2');
  assert.equal(custom.mute, true);
  assert.equal(custom.test, true);
  assert.equal(custom.auto, 'swatch-sage');

  assert.equal(resolveParams('?stage=tree').stage, 'tree');
  assert.equal(resolveParams('?stage=landing').stage, 'landing');
  assert.equal(resolveParams('?stage=bogus').stage, 'landing');
  assert.equal(resolveParams('?stage=').stage, 'landing');

  assert.equal(resolveParams('?paper=sage').paper, 'sage');
  assert.equal(resolveParams('?paper=%23e2eadf').paper, 'sage');
  assert.equal(resolveParams('?paper=cream').paper, 'cream');
  assert.equal(resolveParams('?paper=%23E7D9F2').paper, '#E7D9F2');
  assert.equal(resolveParams('?paper=#E7D9F2').paper, 'ivory');   // 裸 # 起 fragment，不属于 query
  assert.equal(resolveParams('?paper=%23abc').paper, '#AABBCC');
  assert.equal(resolveParams('?paper=nope').paper, 'ivory');

  for (const v of ['1', 'true', 'TRUE', 'on', 'YES', 'yes']) {
    assert.equal(resolveParams('?mute=' + v).mute, true, `mute=${v} 应为 true`);
  }
  for (const v of ['0', 'false', 'off', 'no', '']) {
    assert.equal(resolveParams('?mute=' + v).mute, false, `mute=${v} 应为 false`);
  }
  assert.equal(resolveParams('?mute').mute, false);

  // to/from 经 sanitizeText：超长截断 24、控制符清理、空值回退默认
  const dirty = resolveParams('?to=' + encodeURIComponent('  <b>' + 'x'.repeat(40) + '</b>  ') + '&from=' + encodeURIComponent('   '));
  assert.equal(dirty.to.length, 24);
  assert.ok(dirty.to.startsWith('<b>'));
  assert.equal(dirty.from, '一位惦记你的人');
  assert.equal(
    resolveParams('?to=' + encodeURIComponent('<img src=x onerror=alert(1)>')).to,
    '<img src=x onerror=alert',
  );
  assert.equal(resolveParams('?auto=').auto, '');
});

// ---------------------------------------------------------------------------
// 第二季 Phase 3：主题系统（ThemePack / contrastRatio / deriveInk / resolveTheme / 新参数 / 截断边界）
// ---------------------------------------------------------------------------
const ThemePack = sandbox.window.ThemePack;
const THEME_KEYS = CardLib.THEME_KEYS;
const HEX_RE = /^#[0-9A-F]{6}$/;

function relLumRef(hex) {
  const c = hexToRgb(hex);
  const f = (v) => {
    const x = v / 255;
    return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
}
function contrastRef(a, b) {
  const la = relLumRef(a);
  const lb = relLumRef(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

test('ThemePack：6 套主题字段完整、hex 合法、与规范表一致', () => {
  assert.ok(ThemePack && typeof ThemePack === 'object', 'window.ThemePack 应存在');
  assert.equal(CardLib.ThemePack, ThemePack, 'CardLib.ThemePack 应与 window.ThemePack 同一对象');
  assert.deepEqual(plain(THEME_KEYS), ['pine', 'santa', 'sakura', 'lavender', 'frost', 'noel']);
  assert.deepEqual(plain(Object.keys(ThemePack)), plain(THEME_KEYS));

  const expect = {
    pine: { paper: '#E3EFE4', ink: '#163A26', inkSoft: '#2F5240', accent: '#1F6B43', accent2: '#B23A2E', gold: '#C9A253', motif: 'wreath', pattern: 'holly-dots', border: 'ribbon-stars', sealImprint: 'snowflake' },
    santa: { paper: '#F7E6DD', ink: '#521A15', inkSoft: '#7A1712', accent: '#B3261E', accent2: '#2F6B47', gold: '#D9A857', motif: 'santa', pattern: 'snow-star', border: 'fur-candy', sealImprint: 'star' },
    sakura: { paper: '#FBE7EC', ink: '#5A2338', inkSoft: '#7C3E58', accent: '#C9537A', accent2: '#F6B8CB', gold: '#D2A25E', motif: 'sakura', pattern: 'sakura-paper', border: 'vine-petals', sealImprint: 'sakura' },
    lavender: { paper: '#EEE7F8', ink: '#33215A', inkSoft: '#4B327A', accent: '#6A4AA8', accent2: '#B9A2E3', gold: '#CDAE6B', motif: 'lavender', pattern: 'lavender-sprig', border: 'sprig-stars', sealImprint: 'lavender' },
    frost: { paper: '#E2ECF5', ink: '#17324D', inkSoft: '#2F4E6C', accent: '#2C5C8A', accent2: '#C7D8EA', gold: '#D9B46A', motif: 'reindeer', pattern: 'frost-crystal', border: 'frost-snow', sealImprint: 'reindeer' },
    noel: { paper: '#FBF0D8', ink: '#46310F', inkSoft: '#6B4E20', accent: '#9A6B1F', accent2: '#A8322A', gold: '#C9A253', motif: 'noel', pattern: 'noel-stars', border: 'noel-bells', sealImprint: 'bell' },
  };
  for (const key of THEME_KEYS) {
    const t = ThemePack[key];
    assert.ok(t && typeof t === 'object', `ThemePack.${key} 应存在`);
    assert.equal(t.key, key, `${key}.key 应为自身 key`);
    for (const f of ['name', 'en', 'motif', 'pattern', 'border', 'sealImprint']) {
      assert.equal(typeof t[f], 'string', `${key}.${f} 应为字符串`);
      assert.ok(t[f].length > 0, `${key}.${f} 不应为空`);
    }
    for (const f of ['paper', 'paperEdge', 'paperDeep', 'ink', 'inkSoft', 'accent', 'accent2', 'gold', 'highlight']) {
      assert.match(t[f], HEX_RE, `${key}.${f} 应为大写 #RRGGBB：${t[f]}`);
    }
    assert.ok(Array.isArray(t.giftPalette) && t.giftPalette.length >= 3 && t.giftPalette.length <= 5, `${key}.giftPalette 应 3–5 色`);
    for (const g of t.giftPalette) assert.match(g, HEX_RE, `${key}.giftPalette 颜色应为 hex：${g}`);
    for (const [f, v] of Object.entries(expect[key])) {
      assert.equal(t[f], v, `${key}.${f} 应为 ${v}（规范表）`);
    }
  }
  const patterns = new Set(THEME_KEYS.map((k) => ThemePack[k].pattern));
  assert.equal(patterns.size, 6, '6 套主题底纹 key 应互不相同');
  assert.equal(ThemePack.pine.motif, 'wreath', 'pine 默认母题应为花环');
  assert.equal(ThemePack.frost.motif, 'reindeer', 'frost 母题应为回首麋鹿');
  assert.deepEqual(plain(ThemePack.pine.giftPalette), ['#F4ECDD', '#B23A2E', '#1F6B43']);
});

test('contrastRatio：WCAG 相对亮度 / 对称性 / 边界 / 与参考公式一致', () => {
  const cr = (a, b) => CardLib.contrastRatio(a, b);
  assert.equal(cr('#000000', '#FFFFFF'), 21);
  assert.equal(cr('#FFFFFF', '#000000'), 21);
  assert.equal(cr('#E3EFE4', '#E3EFE4'), 1);
  assert.equal(cr('#777777', '#777777'), 1);
  assert.equal(cr('not-a-color', '#FFFFFF'), 1, '非法输入回退 1');
  assert.equal(cr('#FFFFFF', null), 1);
  assert.equal(cr('#fff', '#000'), 21, '支持简写 hex');
  const pairs = [
    ['#163A26', '#E3EFE4'], ['#521A15', '#F7E6DD'], ['#5A2338', '#FBE7EC'], ['#33215A', '#EEE7F8'],
    ['#17324D', '#E2ECF5'], ['#46310F', '#FBF0D8'], ['#2F5240', '#E3EFE4'], ['#767676', '#FFFFFF'],
    ['#1F6B43', '#B23A2E'], ['#E7D9F2', '#573671'], ['#123456', '#ABCDEF'],
  ];
  for (const [a, b] of pairs) {
    const got = cr(a, b);
    const ref = contrastRef(a, b);
    assert.ok(Math.abs(got - ref) <= 0.006, `contrastRatio(${a},${b})=${got} 应≈${ref.toFixed(2)}`);
    assert.equal(got, cr(b, a), `contrastRatio 应对称：${a}/${b}`);
    assert.ok(got >= 1 && got <= 21, `contrastRatio 应在 1–21：${got}`);
  }
  assert.ok(cr('#163A26', '#E3EFE4') >= 10.5, '松绿主题墨色对比度应 ≈10.6:1');
});

test('deriveInk / 6 主题对比度：ink ≥ 7:1、inkSoft ≥ 4.5:1', () => {
  for (const key of THEME_KEYS) {
    const t = ThemePack[key];
    const inkRatio = CardLib.contrastRatio(t.ink, t.paper);
    const softRatio = CardLib.contrastRatio(t.inkSoft, t.paper);
    assert.ok(inkRatio >= 7, `${key} ink 对比度应 ≥7：${inkRatio}`);
    assert.ok(softRatio >= 4.5, `${key} inkSoft 对比度应 ≥4.5：${softRatio}`);
    const pair = CardLib.deriveInk(t);
    assert.equal(pair.ink, t.ink, `${key} deriveInk 不应改动已达标 ink`);
    assert.equal(pair.inkSoft, t.inkSoft, `${key} deriveInk 不应改动已达标 inkSoft`);
    assert.deepEqual(plain(CardLib.deriveInk(t)), plain(pair), 'deriveInk 结果确定');
  }
  // 不达标时以 5% 明度步长修正：给一个贴近纸色的浅墨
  const fixed = CardLib.deriveInk({ paper: '#E3EFE4', ink: '#DCEBE0', inkSoft: '#CFE1D3' });
  assert.notEqual(fixed.ink, '#DCEBE0');
  assert.notEqual(fixed.inkSoft, '#CFE1D3');
  assert.ok(CardLib.contrastRatio(fixed.ink, '#E3EFE4') >= 7, `修正后 ink 应 ≥7：${CardLib.contrastRatio(fixed.ink, '#E3EFE4')}`);
  assert.ok(CardLib.contrastRatio(fixed.inkSoft, '#E3EFE4') >= 4.5, `修正后 inkSoft 应 ≥4.5：${CardLib.contrastRatio(fixed.inkSoft, '#E3EFE4')}`);
  // 深色纸：应朝提亮方向修正
  const dark = CardLib.deriveInk({ paper: '#1A1A1A', ink: '#222222', inkSoft: '#2E2E2E' });
  assert.ok(CardLib.contrastRatio(dark.ink, '#1A1A1A') >= 7, '深色纸上 ink 应被提亮到 ≥7');
  assert.ok(CardLib.contrastRatio(dark.inkSoft, '#1A1A1A') >= 4.5, '深色纸上 inkSoft 应被提亮到 ≥4.5');
  assert.ok(relLumRef(dark.ink) > relLumRef('#1A1A1A'), '深色纸上 ink 应比纸更亮');
  // 未给 ink：按纸色色相自动推导
  const auto = CardLib.deriveInk({ paper: '#E7D9F2' });
  assert.match(auto.ink, HEX_RE);
  assert.match(auto.inkSoft, HEX_RE);
  assert.ok(CardLib.contrastRatio(auto.ink, '#E7D9F2') >= 7);
  assert.ok(CardLib.contrastRatio(auto.inkSoft, '#E7D9F2') >= 4.5);
});

test('resolveTheme：pine 双母题 / frost 麋鹿 / 其它主题忽略麋鹿参数', () => {
  const pine = CardLib.resolveTheme('pine');
  assert.equal(pine.key, 'pine');
  assert.equal(pine.motif, 'wreath');
  assert.equal(pine.pattern, 'holly-dots');
  assert.equal(pine.swatch, 'pine');
  assert.equal(pine.customPaper, false);
  assert.equal(CardLib.resolveTheme({ theme: 'pine', motif: 'reindeer' }).motif, 'reindeer');
  assert.equal(CardLib.resolveTheme({ theme: 'pine', pineMotif: 'reindeer' }).motif, 'reindeer');
  assert.equal(CardLib.resolveTheme({ theme: 'pine', motif: 'wreath' }).motif, 'wreath');
  assert.equal(CardLib.resolveTheme({ theme: 'pine', motif: 'bogus' }).motif, 'wreath');
  assert.equal(CardLib.resolveTheme('frost').motif, 'reindeer', 'frost 固定为回首麋鹿');
  assert.equal(CardLib.resolveTheme('frost').key, 'frost');
  for (const key of ['santa', 'sakura', 'lavender', 'noel']) {
    const t = CardLib.resolveTheme({ theme: key, motif: 'reindeer' });
    assert.equal(t.motif, ThemePack[key].motif, `${key} 不应被 pine 的麋鹿参数改写母题`);
    assert.equal(t.pattern, ThemePack[key].pattern);
    assert.equal(t.key, key);
  }
  // 返回对象包含 pack 全字段 + 派生字段
  const t = CardLib.resolveTheme('noel');
  assert.equal(t.paper, '#FBF0D8');
  assert.equal(t.ink, '#46310F');
  assert.equal(t.border, 'noel-bells');
  assert.equal(t.sealImprint, 'bell');
  assert.ok(t.contrast >= 7 && t.inkSoftContrast >= 4.5);
});

test('resolveTheme：旧 ?paper= 映射（ivory/cream/sage/blush/mist）与 theme 优先于 paper', () => {
  const map = { ivory: 'pine', cream: 'noel', sage: 'pine', blush: 'sakura', mist: 'frost' };
  for (const [paper, key] of Object.entries(map)) {
    const t = CardLib.resolveTheme({ paper });
    assert.equal(t.key, key, `paper=${paper} 应映射到主题 ${key}`);
    assert.equal(t.paper, ThemePack[key].paper);
    assert.equal(t.swatch, key);
    assert.equal(t.customPaper, false);
  }
  assert.equal(CardLib.resolveTheme({ paper: '#E2EADF' }).paper, '#E2EADF', '预设纸色 hex 作为纸色覆盖（非主题纸色）');
  assert.equal(CardLib.resolveTheme({ paper: '#E2EADF' }).swatch, 'custom');
  // ?theme= 优先于 ?paper=
  const p1 = CardLib.resolveTheme({ theme: 'lavender', paper: 'cream' });
  assert.equal(p1.key, 'lavender');
  assert.equal(p1.paper, '#EEE7F8');
  const p2 = CardLib.resolveTheme({ theme: 'santa', paper: '#E7D9F2' });
  assert.equal(p2.key, 'santa');
  assert.equal(p2.paper, '#F7E6DD');
  assert.equal(p2.customPaper, false);
  // 非法值回退 pine / wreath
  const bad = CardLib.resolveTheme({ theme: 'nope', paper: 'zzz' });
  assert.equal(bad.key, 'pine');
  assert.equal(bad.swatch, 'pine');
  assert.equal(bad.motif, 'wreath');
  assert.equal(bad.paper, '#E3EFE4');
  assert.equal(CardLib.resolveTheme('').key, 'pine');
  assert.equal(CardLib.resolveTheme(null).key, 'pine');
  assert.equal(CardLib.resolveTheme({}).key, 'pine');
});

test('resolveTheme：自定义 #RRGGBB 纸色覆盖 → 自动推导 ink（≥7:1）与 inkSoft（≥4.5:1）', () => {
  const t = CardLib.resolveTheme({ paper: '#E7D9F2' });
  assert.equal(t.paper, '#E7D9F2');
  assert.equal(t.swatch, 'custom');
  assert.equal(t.customPaper, true);
  assert.equal(t.key, 'pine');
  assert.equal(t.motif, 'wreath');
  assert.notEqual(t.ink, ThemePack.pine.ink, '自定义纸色应重新推导墨色');
  assert.ok(CardLib.contrastRatio(t.ink, '#E7D9F2') >= 7, `自定义纸色 ink 对比度应 ≥7：${t.contrast}`);
  assert.ok(CardLib.contrastRatio(t.inkSoft, '#E7D9F2') >= 4.5, `自定义纸色 inkSoft 对比度应 ≥4.5：${t.inkSoftContrast}`);
  const rgb = hexToRgb(t.ink);
  assert.ok(rgb.b > rgb.r && rgb.r > rgb.g, `#E7D9F2 墨色应偏紫（b>r>g）：${JSON.stringify(rgb)}`);
  assert.ok(relLumRef(t.paperEdge) < relLumRef(t.paper), 'paperEdge 应略暗于 paper');
  assert.ok(relLumRef(t.paperDeep) < relLumRef(t.paper), 'paperDeep 应略暗于 paper');
  assert.ok(relLumRef(t.paperDeep) > relLumRef(t.paperEdge), 'paperDeep 应比 paperEdge 浅');
  // 小写 / 简写 hex 同样生效
  const low = CardLib.resolveTheme({ paper: '#e7d9f2' });
  assert.equal(low.paper, '#E7D9F2');
  assert.equal(low.ink, t.ink);
  // 深色自定义纸：墨色自动提亮
  const dark = CardLib.resolveTheme({ paper: '#22303A' });
  assert.equal(dark.swatch, 'custom');
  assert.ok(CardLib.contrastRatio(dark.ink, '#22303A') >= 7, '深色自定义纸 ink 应 ≥7');
  assert.ok(relLumRef(dark.ink) > relLumRef('#22303A'), '深色纸墨色应比纸亮');
  // 恰好等于某主题纸色的自定义 hex 由 resolveTheme 视作自定义（页面层再归回该主题）
  const eq = CardLib.resolveTheme({ paper: '#FBE7EC' });
  assert.equal(eq.customPaper, true);
  assert.equal(eq.paper, '#FBE7EC');
});

test('resolveParams：新增 theme / motif / mode / console / reset / debug 字段', () => {
  const d = resolveParams('');
  assert.equal(d.theme, null);
  assert.equal(d.motif, null);
  assert.equal(d.mode, null);
  assert.equal(d.console, false);
  assert.equal(d.reset, false);
  assert.equal(d.debug, false);

  assert.equal(resolveParams('?theme=lavender').theme, 'lavender');
  assert.equal(resolveParams('?theme=Sakura').theme, 'sakura');
  assert.equal(resolveParams('?theme=bogus').theme, null);
  assert.equal(resolveParams('?theme=').theme, null);

  assert.equal(resolveParams('?theme=pine&motif=reindeer').motif, 'reindeer');
  assert.equal(resolveParams('?motif=REINDEER').motif, 'reindeer');
  assert.equal(resolveParams('?motif=wreath').motif, null);
  assert.equal(resolveParams('?motif=zzz').motif, null);

  assert.equal(resolveParams('?mode=readonly').mode, 'readonly');
  assert.equal(resolveParams('?mode=edit').mode, null);

  for (const v of ['1', 'true', 'on', 'yes']) {
    const p = resolveParams(`?console=${v}&reset=${v}&debug=${v}`);
    assert.equal(p.console, true, `console=${v}`);
    assert.equal(p.reset, true, `reset=${v}`);
    assert.equal(p.debug, true, `debug=${v}`);
  }
  const off = resolveParams('?console=0&reset=no&debug=off');
  assert.equal(off.console, false);
  assert.equal(off.reset, false);
  assert.equal(off.debug, false);

  // 新旧参数共存：theme + paper + stage + auto 同时出现时各自解析（生效优先级由页面 resolveTheme 决定）
  const mix = resolveParams('?stage=envelope&theme=lavender&paper=cream&auto=theme-noel&mute=1');
  assert.equal(mix.stage, 'envelope');
  assert.equal(mix.theme, 'lavender');
  assert.equal(mix.paper, 'cream');
  assert.equal(mix.auto, 'theme-noel');
  assert.equal(mix.mute, true);
  assert.equal(CardLib.resolveTheme({ theme: mix.theme, paper: mix.paper }).key, 'lavender');
  const legacy = resolveParams('?paper=sage&auto=swatch-sage');
  assert.equal(legacy.theme, null);
  assert.equal(legacy.paper, 'sage');
  assert.equal(CardLib.resolveTheme({ theme: legacy.theme, paper: legacy.paper }).key, 'pine');
});

test('sanitizeText：24 / 36 / 40 字截断边界与码点安全', () => {
  // 默认 24
  assert.equal(sanitizeText('x'.repeat(24), 'y'), 'x'.repeat(24));
  assert.equal(sanitizeText('x'.repeat(25), 'y'), 'x'.repeat(24));
  assert.equal(sanitizeText('x'.repeat(40), 'y').length, 24);
  // 显式上限 36：36 保留、37 与 40 截到 36
  assert.equal(sanitizeText('x'.repeat(36), 'y', 36), 'x'.repeat(36));
  assert.equal(sanitizeText('x'.repeat(37), 'y', 36), 'x'.repeat(36));
  assert.equal(sanitizeText('x'.repeat(40), 'y', 36), 'x'.repeat(36));
  // 含代理对的 emoji：按码点截断，不产生半个代理对
  const emoji36 = sanitizeText('🎄'.repeat(40), 'y', 36);
  assert.equal(Array.from(emoji36).length, 36);
  assert.equal(emoji36, '🎄'.repeat(36));
  assert.ok(!/[\uD800-\uDFFF](?![\uDC00-\uDFFF])/.test(emoji36.replace(/[\uD800-\uDBFF][\uDC00-\uDFFF]/g, '')), '不应残留孤立代理项');
  // 中文按码点截断：40 个汉字 → 24 + 36 上限
  assert.equal(sanitizeText('圣'.repeat(40), 'y'), '圣'.repeat(24));
  assert.equal(sanitizeText('圣'.repeat(40), 'y', 36), '圣'.repeat(36));
  // 截断后再 trim：第 24 位是空白时尾部空白被去掉
  assert.equal(sanitizeText('a'.repeat(23) + ' ' + 'b'.repeat(5), 'y'), 'a'.repeat(23));
  assert.equal(sanitizeText('a'.repeat(35) + ' ' + 'b'.repeat(5), 'y', 36), 'a'.repeat(35));
  // 非法上限回退 24；上限 0/负数不作为“不截断”
  assert.equal(sanitizeText('x'.repeat(40), 'y', 0).length, 24);
  assert.equal(sanitizeText('x'.repeat(40), 'y', -5).length, 24);
  assert.equal(sanitizeText('x'.repeat(40), 'y', NaN).length, 24);
  assert.equal(sanitizeText('x'.repeat(40), 'y', Infinity).length, 24);
  assert.equal(sanitizeText('x'.repeat(40), 'y', 36.9).length, 36, '非整数上限向下取整');
  // 控制符 / 空白清理在截断前生效
  assert.equal(sanitizeText('\u0001' + 'x'.repeat(23) + '\u0002', 'y'), 'x'.repeat(23));
  assert.equal(sanitizeText('', 'fallback', 36), 'fallback');
});

test('十种纸艺由款式决定，链接、草稿、文件共用同一个设计编号', async () => {
  const ids=new Set(CardLib.DESIGNS.map(d=>d.id));
  assert.equal(ids.size,10);
  for(const d of CardLib.DESIGNS){
    const cfg=CardLib.mergeConfig({url:CardLib.readUrlConfig('?design='+d.id)});
    assert.equal(cfg.design,d.id);
    assert.equal(cfg.theme,d.theme);
    assert.equal(CardLib.designFor(cfg).finish,d.finish);
    const gift=CardLib.toGift(cfg);
    assert.equal(CardLib.normalizeGift(gift).design,d.id);
    const link=await CardLib.encodeGift(cfg);
    assert.equal((await CardLib.decodeGift(link.payload)).cfg.design,d.id);
  }
  assert.equal(CardLib.normalizeGift({t:'pine',pm:'reindeer'}).design,'stag');
  assert.equal(CardLib.normalizeGift({t:'sakura',d:'not-a-card'}).design,'sakura');
  assert.equal(CardLib.normalizeGift({t:'frost',d:'aurora'}).design,'frost');
});

test('制作台随机配对不重复，选中后重新加载、生成链接和文件都保留同一纸型', async () => {
  const menu=CardLib.studioDesigns({theme:'sakura'},()=>0);
  assert.equal(menu.length,10);
  assert.equal(new Set(menu.map(d=>d.shape)).size,10);
  assert.equal(menu.filter(d=>d.id!==d.shape).length,8);
  for (const d of menu) {
    const cfg=CardLib.normalizeDraft({theme:d.theme, design:d.id, pineMotif:d.motif,
      swap:d.shape!==d.id, finish:d.finish});
    const url=await CardLib.encodeGift(cfg);
    for(const copy of [CardLib.mergeConfig({draft:cfg}),CardLib.normalizeGift(CardLib.toGift(cfg)),(await CardLib.decodeGift(url.payload)).cfg]){
      assert.equal(CardLib.designFor(copy).shape,d.shape);
      assert.equal(CardLib.studioDesigns(copy,()=>1).find(x=>x.id===d.id).shape,d.shape);
    }
  }
});

test('主树配方生成可复现的几何结构与灯珠色板', () => {
  const PAL = plain(CardLib.TREE_RECIPE_PALETTE);
  assert.deepEqual([PAL.deep, PAL.pine, PAL.leaf, PAL.hi], [0x0B3D2E, 0x1E7A46, 0x37B36B, 0x5FD98A], '配方色板应与主树 THEME 一致');
  assert.deepEqual(PAL.beads, [0xFFD27A, 0xFFC857, 0xFFE8A3], '暖黄灯珠色板应与主树 THEME 一致');
  assert.equal(PAL.ribbon, 0xFFD98A);
  assert.equal(PAL.beadShare, 0.20, '灯珠抽取比例应与主树 THEME.BEAD_SHARE 一致');
  assert.deepEqual([PAL.h, PAL.bottom, PAL.radius, PAL.tiers, PAL.ornaments], [9.6, -4.8, 4.5, 9, 44], '树几何常量应与主树一致');
  const mkR = () => { let a = 1; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; };
  const recA = CardLib.treeRecipe({ R: mkR(), mini: true });
  const recB = CardLib.treeRecipe({ R: mkR(), mini: true });
  assert.equal(recA.ORNAMENTS.length, 44, '彩球球心 44 个（与主树同公式同随机顺序）');
  for (let i = 0; i < 40; i++) {
    const pa = recA.spiralTreePoint(), pb = recB.spiralTreePoint();
    assert.equal(pa.x, pb.x, '同一随机源应复现同一点');
    assert.ok(pa.x >= -6 && pa.x <= 6 && pa.y >= -7 && pa.y <= 5.2, '配方点应在树体范围内');
    assert.ok(pa.c === undefined || (pa.c.length === 3 && pa.c.every((v) => v >= 0 && v <= 1)), '颜色为线性工作空间三色组');
  }
  const sv = recA.starVerts(0.66, 0.30);
  assert.equal(sv.length, 10, '五角星轮廓 10 顶点（外 0.66 / 内 0.30）');
  assert.equal(recA.starContains(sv, 0, 0), true, '星心在五角星内');
  assert.equal(recA.starContains(sv, 0.65, 0.65), false, '星外角落不在五角星内');
  assert.equal(recA.toSRGB(0), 0);
  assert.ok(Math.abs(recA.toSRGB(1) - 1) < 1e-6, '线性→sRGB 端点');
  // 主树只传 THEME 色板（不含几何常量）：缺省项应与 TREE_RECIPE_PALETTE 合并，全部坐标有限、无 NaN（曾因 tiers 缺省 NaN 导致主树配色统计崩坏）
  const recT = CardLib.treeRecipe({ R: mkR(), palette: { deep: 0x0B3D2E, pine: 0x1E7A46, leaf: 0x37B36B, hi: 0x5FD98A, beads: [0xFFD27A, 0xFFC857, 0xFFE8A3], ribbon: 0xFFD98A, beadShare: 0.20 } });
  assert.deepEqual([recT.TREE_H, recT.TREE_BOTTOM, recT.TREE_R, recT.TIERS], [9.6, -4.8, 4.5, 9], '只传颜色时几何常量沿用默认配方');
  assert.equal(recT.mini, false, '主树非微缩');
  let finite = true, colored = 0, recWarm = 0, recGreen = 0;
  const toS = recT.toSRGB;
  for (let i = 0; i < 3000; i++) {
    const p = recT.spiralTreePoint();
    if (![p.x, p.y, p.z].every(Number.isFinite) || (p.c && !p.c.every(Number.isFinite))) finite = false;
    const c = p.c || recT.treeColor(p.t ?? Math.max(0, Math.min(1, (p.y + 4.8) / 9.6)), p.u);
    if (c) colored++;
    const sr = toS(c[0]), sg = toS(c[1]), sb = toS(c[2]);
    const w = sr > 0.88 && sg > 0.62 && sb < 0.78 && (sr - sb) > 0.22;
    if (w) recWarm++; else if (sg > sr * 1.12 && sg > sb * 1.03) recGreen++;
  }
  assert.equal(finite, true, '配方所有点坐标 / 颜色应为有限数');
  assert.equal(colored, 3000);
  assert.ok(recWarm / 3000 >= 0.20 && recWarm / 3000 <= 0.30, `主树配方暖黄灯珠占比应 ≈25%，实测 ${recWarm / 3000}`);
  assert.ok(recGreen / 3000 >= 0.55, `主树配方绿色树体应为主体，实测 ${recGreen / 3000}`);
});

/* ============================================================
   第二季 Phase 5：回忆语录 / 照片展位 / 粒子采样纯逻辑
   ============================================================ */

test('Phase 5：MEMORY_LIMITS 与默认 6 句回忆文案', () => {
  const L = plain(CardLib.MEMORY_LIMITS);
  assert.equal(L.maxPhotos, 6, '最多 6 张');
  assert.equal(L.maxFileBytes, 16 * 1024 * 1024, '单张原始 ≤ 16MB');
  assert.equal(L.maxSide, 1600, '长边 ≤ 1600');
  assert.equal(L.thumbSide, 128, '缩略图 128px');
  assert.equal(L.jpegQuality, 0.82, 'JPEG 质量 0.82');
  assert.equal(L.jpegQualityLow, 0.78, '超 600KB 降 0.78 重试');
  assert.equal(L.jpegRetryBytes, 600 * 1024, '600KB 阈值（614400B）');
  assert.equal(L.thumbQuality, 0.75, '缩略图质量 0.75');
  assert.equal(L.bgHex, '#F7F3EA', 'PNG 透明铺底 #F7F3EA');
  assert.equal(L.maxText, 36, '语录 ≤ 36 字');
  assert.equal(L.defaultSeconds, 5, '默认停留 5.0s');
  assert.equal(L.minSeconds, 3, '最短 3s');
  assert.equal(L.maxSeconds, 8, '最长 8s');
  assert.equal(L.cooldownMs, 2600, '冷却 ≥ 2.6s');
  assert.equal(L.particles, 14000, '粒子数 14,000（12k–16k）');
  assert.ok(L.uniformRatio >= 0.25, '均匀采样比例设置应 ≥ 25%');
  assert.equal(L.edgeRatio, 0.08, '边缘 8% 暖金轮廓');
  assert.equal(L.colorBoost, 1.12, '颜色 ×1.12 提亮');
  assert.deepEqual(plain(CardLib.DEFAULT_MEMORY_STORY), [
    '那天的风很轻，你笑起来比雪还亮。',
    '我们把普通的傍晚，过成了会发光的回忆。',
    '谢谢你，让这个冬天一点也不冷。',
    '每一次并肩，都是我想收藏的风景。',
    '愿以后每个圣诞，身边都还是你。',
    '圣诞快乐，我最想惦记的人。',
  ], '默认 6 句应与规格原文一致');
});

test('Phase 5：storyText 截断 36 字 / 回退 + clampSeconds 夹 3–8', () => {
  const { storyText, clampSeconds } = CardLib;
  assert.equal(storyText('短句'), '短句');
  assert.equal(storyText('  前后空白  '), '前后空白', '去除首尾空白');
  const long = '雪'.repeat(40);
  const cut = storyText(long);
  assert.equal(Array.from(cut).length, 36, '超过 36 字按码点截断到 36');
  assert.equal(cut, '雪'.repeat(36));
  // 含代理对的字符（emoji / 生僻扩展区）按码点计数，不劈半
  const emoji = '🎄'.repeat(40);
  const cutEmoji = storyText(emoji);
  assert.equal(Array.from(cutEmoji).length, 36, '代理对按码点截断');
  assert.equal(cutEmoji, '🎄'.repeat(36));
  assert.equal(storyText('', '回退句'), '回退句', '空文本回退默认句');
  assert.equal(storyText('   ', '回退句'), '回退句');
  assert.equal(storyText(null, '回退句'), '回退句');
  assert.equal(storyText(12345), '12345', '非字符串转纯文本');
  assert.equal(storyText('a\u0000b\n\tc'), 'a b c', '控制字符清洗为空白（沿用 sanitizeText）');
  // 36 字整不截断
  assert.equal(storyText('字'.repeat(36)), '字'.repeat(36));

  assert.equal(clampSeconds(undefined), 5, '缺省 5.0');
  assert.equal(clampSeconds(null), 5);
  assert.equal(clampSeconds('abc'), 5);
  assert.equal(clampSeconds(0), 5, '非正数回退默认');
  assert.equal(clampSeconds(-3), 5);
  assert.equal(clampSeconds(1), 3, '下夹 3');
  assert.equal(clampSeconds(2.999), 3);
  assert.equal(clampSeconds(9), 8, '上夹 8');
  assert.equal(clampSeconds(100), 8);
  assert.equal(clampSeconds(5.04), 5, '步进 0.1 取整');
  assert.equal(clampSeconds('6.5'), 6.5);
  assert.equal(clampSeconds(7.26), 7.3);
});

test('Phase 5：buildStory 照片按序配对（0/1/3/6 张）与自定义语录', () => {
  const { buildStory, DEFAULT_MEMORY_STORY } = CardLib;
  const P = (id) => ({ id, w: 900, h: 1200 });
  // 0 张照片：不配照片、逐句显现（photoIndex -1），默认 6 句
  const zero = plain(buildStory(null, [], null));
  assert.equal(zero.length, 6, '0 张照片仍输出默认 6 句空态');
  zero.forEach((e, i) => {
    assert.equal(e.text, DEFAULT_MEMORY_STORY[i]);
    assert.equal(e.photo, null);
    assert.equal(e.photoIndex, -1);
    assert.equal(e.photoId, null);
    assert.equal(e.seconds, 5);
  });
  // 1 张照片：只放 1 句
  const one = plain(buildStory(null, [P('a')], null));
  assert.equal(one.length, 1, '1 张照片只放 1 句');
  assert.equal(one[0].text, DEFAULT_MEMORY_STORY[0]);
  assert.equal(one[0].photo, 1);
  assert.equal(one[0].photoIndex, 0);
  assert.equal(one[0].photoId, 'a');
  assert.equal(one[0].seconds, 5);
  // 3 张照片：按序一一配对
  const three = plain(buildStory(null, [P('a'), P('b'), P('c')], null));
  assert.deepEqual(three.map((e) => [e.text, e.photo, e.photoIndex, e.photoId]), [
    [DEFAULT_MEMORY_STORY[0], 1, 0, 'a'],
    [DEFAULT_MEMORY_STORY[1], 2, 1, 'b'],
    [DEFAULT_MEMORY_STORY[2], 3, 2, 'c'],
  ]);
  // 6 张照片：最多 6 条
  const six = plain(buildStory(null, [P('a'), P('b'), P('c'), P('d'), P('e'), P('f')], null));
  assert.equal(six.length, 6);
  assert.deepEqual(six.map((e) => e.photoId), ['a', 'b', 'c', 'd', 'e', 'f']);
  // 自定义 8 句 + 6 张：仍只取 6 条；photo 指定槽位（1 基）；seconds 夹 3–8；文本截断 36 字
  const photos = [P('a'), P('b'), P('c'), P('d'), P('e'), P('f')];
  const custom = [
    { text: '第一句' + '长'.repeat(50), photo: 2, seconds: 7 },
    { text: '第二句', photo: 1, seconds: 2 },
    { text: '第三句', photo: 99, seconds: 12 },
    { text: '第四句', photo: null, seconds: undefined },
    { text: '第五句', photo: 4, seconds: 4.5 },
    { text: '第六句', photo: 5, seconds: 6 },
    { text: '第七句', photo: 6, seconds: 5 },
    { text: '第八句', photo: 1, seconds: 5 },
  ];
  const built = plain(buildStory(custom, photos, null));
  assert.equal(built.length, 6, '最多 6 条（对应 6 个槽位）');
  assert.equal(Array.from(built[0].text).length, 36, '自定义文本截断 36 字');
  assert.equal(built[0].photoIndex, 1, 'photo:2 → 第 2 张（索引 1）');
  assert.equal(built[0].photoId, 'b');
  assert.equal(built[0].seconds, 7);
  assert.equal(built[1].photoIndex, 0);
  assert.equal(built[1].seconds, 3, 'seconds:2 下夹到 3');
  assert.equal(built[2].photoIndex, 2, 'photo 越界回退顺序槽位（索引 2）');
  assert.equal(built[2].seconds, 8, 'seconds:12 上夹到 8');
  assert.equal(built[3].photoIndex, 3, 'photo:null 按序槽位');
  assert.equal(built[3].seconds, 5, '未填 seconds 用默认 5.0');
  assert.equal(built[4].photoIndex, 3, 'photo:4 → 索引 3');
  assert.equal(built[4].seconds, 4.5);
  // 2 句自定义但 3 张照片：长度跟随照片数，循环取句
  const two = plain(buildStory([{ text: '甲', photo: 1, seconds: 5 }, { text: '乙', photo: 2, seconds: 5 }], [P('a'), P('b'), P('c')], null));
  assert.equal(two.length, 3, '3 张照片 → 3 条');
  assert.equal(two[2].text, '甲', '语录不够时循环复用');
  // Season-3 G.2：显式给出的空配文保持为空（照片语录默认全空，只显示照片不显示配文）
  const emptyText = plain(buildStory([{ text: '   ', photo: 1, seconds: 5 }], [P('a')], null));
  assert.equal(emptyText[0].text, '', '显式空配文不回填默认句');
  assert.equal(emptyText[0].photoIndex, 0, '空配文仍保留照片槽位');
  const allEmpty = plain(buildStory(CardLib.DEFAULT_QUOTES.map(q => ({ text: q.x, photo: q.p, seconds: q.s })), [P('a'), P('b')], null));
  assert.equal(allEmpty.length, 2, '默认空语录按照片数配对');
  assert.ok(allEmpty.every(e => e.text === ''), '默认语录全部为空');
  // 未提供任何 story（null）时仍回退默认回忆文本（0 张照片的空态）
});

test('Phase 5：fitLongSide 长边 ≤1600 与 memoryFrameAspect 相框比例', () => {
  const { fitLongSide, memoryFrameAspect } = CardLib;
  assert.deepEqual(plain(fitLongSide(900, 1600)), { w: 900, h: 1600, scale: 1 }, '长边正好 1600 不放大');
  assert.deepEqual(plain(fitLongSide(4000, 3000)), { w: 1600, h: 1200, scale: 0.4 }, '大图按长边缩到 1600×1200');
  assert.deepEqual(plain(fitLongSide(3000, 800)), { w: 1600, h: 427, scale: 1600 / 3000 }, '超宽图 3000×800 → 1600×427');
  assert.deepEqual(plain(fitLongSide(800, 3000)), { w: 427, h: 1600, scale: 1600 / 3000 }, '超长竖图 → 427×1600');
  assert.deepEqual(plain(fitLongSide(600, 600)), { w: 600, h: 600, scale: 1 }, '小图不放大');
  assert.deepEqual(plain(fitLongSide(4000, 100)), { w: 1600, h: 40, scale: 0.4 }, '极端长条保持 ≥1px 高');
  assert.deepEqual(plain(fitLongSide(100, 4000)), { w: 40, h: 1600, scale: 0.4 });
  assert.deepEqual(plain(fitLongSide(1600, 1200, 128)), { w: 128, h: 96, scale: 0.08 }, '缩略图长边 ≤128');
  assert.deepEqual(plain(fitLongSide(900, 1600, 128)), { w: 72, h: 128, scale: 0.08 }, '竖图缩略图 72×128');
  assert.deepEqual(plain(fitLongSide(1601, 900)), { w: 1600, h: 899, scale: 1600 / 1601 }, '超出 1px 即缩');
  assert.deepEqual(plain(fitLongSide(0, 0)), { w: 1, h: 1, scale: 1 }, '非法 0 尺寸回退 1×1');
  // 相框比例：竖图下限 0.78；≤3 张横向上限 1.6；4–6 张上限 1.04
  assert.equal(memoryFrameAspect(900, 1600, 1), 0.78, '竖图最大宽 = 高 × 0.78');
  assert.equal(memoryFrameAspect(800, 1000, 6), 0.8, '不太窄的竖图保留原比例');
  assert.equal(memoryFrameAspect(4000, 3000, 1), 4 / 3, '≤3 张 4:3 保留');
  assert.equal(memoryFrameAspect(3000, 800, 1), 1.6, '≤3 张超宽夹到 1.6');
  assert.equal(memoryFrameAspect(3000, 800, 6), 1.04, '4–6 张超宽夹到 1.04');
  assert.equal(memoryFrameAspect(600, 600, 6), 1, '方图 1:1');
});

test('Phase 5：memoryLayout 1/2/3/4/5/6 张构图与移动端收拢', () => {
  const { memoryLayout } = CardLib;
  const one = plain(memoryLayout(1, 1.6));
  assert.equal(one.length, 1);
  assert.deepEqual([one[0].x, one[0].y, one[0].z], [1.6, 0.3, 8.6], '1 张：居中偏右 x≈+1.6, y≈+0.3, z≈8.6');
  assert.equal(one[0].hFrac, 0.34, '1 张放大到 34% 视口高');
  const two = plain(memoryLayout(2, 1.6));
  assert.deepEqual(two.map((s) => s.x), [-1.9, 1.9], '2 张 x≈±1.9');
  assert.deepEqual(two.map((s) => s.y), [0.3, 0.3]);
  two.forEach((s) => { assert.ok(s.hFrac >= 0.28 && s.hFrac <= 0.34, '照片高在视口 28%–34%'); });
  const three = plain(memoryLayout(3, 1.6));
  assert.deepEqual(three.map((s) => s.x), [-2.6, 0, 2.6], '3 张弧线 -2.6 / 0 / +2.6');
  three.forEach((s) => {
    assert.ok(s.z >= 8.2 && s.z <= 9.2, `展位在最前 z≈8.2–9.2：${s.z}`);
    assert.ok(s.hFrac >= 0.28 && s.hFrac <= 0.34);
  });
  assert.ok(three[1].z < three[0].z, '弧线中间靠后、两侧靠前');
  const sag = 7.6 - (three[0].z - 8.5);
  assert.ok(Math.abs(sag * sag + 2.6 * 2.6 - 7.6 * 7.6) < 0.05, 'Season-3 G.3：3 张弧线半径 6.8 → 7.6（z = 8.5 + r − √(r²−x²)）');
  for (const n of [4, 5, 6]) {
    const slots = plain(memoryLayout(n, 1.6));
    assert.equal(slots.length, n, `${n} 张应输出 ${n} 个展位`);
    const top = Math.ceil(n / 2), ys = Array(n).fill(0).map((_, i) => (i < top ? 1.1 : -1.0));
    assert.deepEqual(slots.map((s) => s.y), ys, `${n} 张：y 两档 +1.1 / -1.0`);
    slots.forEach((s) => {
      assert.ok(s.hFrac >= 0.28 && s.hFrac <= 0.34, `${n} 张照片高 28%–34%`);
      assert.ok(Math.abs(s.x) <= 2.6 + 1e-9, '横向不超过 ±2.6');
      assert.ok(s.z >= 8.2 && s.z <= 9.2, `z 在 8.2–9.2：${s.z}`);
      assert.equal(s.maxAspect, 1.04, '4–6 张相框最大宽高比 1.04（互不遮挡）');
      const inArc = Math.pow(s.x, 2) + Math.pow(s.z - (s.y > 0 ? 8.55 : 8.2), 2);
      assert.ok(inArc <= 7.8 * 7.8 + 1e-6, 'Season-3 G.3：2×3 弧形半径 6.4–7.2 → 7.4–8.0（取 7.8）');
    });
  }
  const four = plain(memoryLayout(4, 1.6));
  assert.deepEqual(four.map((s) => s.x), [-2, 2, -2, 2], '4 张 2×2');
  const five = plain(memoryLayout(5, 1.6));
  assert.deepEqual(five.map((s) => s.x), [-2.6, 0, 2.6, -1.3, 1.3], '5 张上 3 下 2');
  const six = plain(memoryLayout(6, 1.6));
  assert.deepEqual(six.map((s) => s.x), [-2.6, 0, 2.6, -2.6, 0, 2.6], '6 张 2×3');
  // 最多 6 张；非法数量按 1 张
  assert.equal(memoryLayout(9, 1.6).length, 6, '超过 6 张按 6 个展位');
  assert.equal(memoryLayout(0, 1.6).length, 1, '0/非法按 1 个展位');
  // 竖屏（宽高比 0.5）横向收拢，避免出画
  const mobile6 = plain(memoryLayout(6, 0.5));
  mobile6.forEach((s) => assert.ok(Math.abs(s.x) <= 2.6 * 0.3, `竖屏 x 收拢：${s.x}`));
  assert.equal(mobile6[0].maxAspect, 0.88, '竖屏相框上限收窄到 0.88');
  assert.ok(mobile6.every((s) => Number.isFinite(s.x) && Number.isFinite(s.z)));
});

test('Phase 5：samplePhotoTargets 固定种子 / 均匀采样 ≥25% / 边缘 8% 暖金 / ×1.12 提亮', () => {
  const { samplePhotoTargets, mulberry32 } = CardLib;
  // mulberry32 确定性
  const r1 = mulberry32(42), r2 = mulberry32(42), r3 = mulberry32(43);
  const seq1 = Array.from({ length: 6 }, () => r1());
  const seq2 = Array.from({ length: 6 }, () => r2());
  assert.deepEqual(seq1, seq2, '同种子同序列');
  assert.notDeepEqual(seq1, Array.from({ length: 6 }, () => r3()), '不同种子序列不同');
  seq1.forEach((v) => assert.ok(v >= 0 && v < 1, 'mulberry32 ∈ [0,1)'));
  assert.equal(mulberry32(0)() >= 0, true);

  // 32×32 纯色图（200,100,50,255）：所有非边缘像素颜色一致，边缘像素为暖金 #FFE9B0
  const W = 32, H = 32;
  const px = new Uint8ClampedArray(W * H * 4);
  for (let i = 0; i < W * H; i++) {
    px[i * 4] = 200; px[i * 4 + 1] = 100; px[i * 4 + 2] = 50; px[i * 4 + 3] = 255;
  }
  const N = 14000;
  const a = samplePhotoTargets(px, W, H, N, 20261217);
  const b = samplePhotoTargets(px, W, H, N, 20261217);
  const c = samplePhotoTargets(px, W, H, N, 20261218);
  assert.equal(a.count, N, '默认 14,000 粒');
  assert.equal(a.u.length, N); assert.equal(a.v.length, N); assert.equal(a.color.length, N * 3); assert.equal(a.edge.length, N);
  assert.deepEqual(Array.from(a.u), Array.from(b.u), '同种子 u 一致（H11 确定性）');
  assert.deepEqual(Array.from(a.v), Array.from(b.v), '同种子 v 一致');
  assert.deepEqual(Array.from(a.color), Array.from(b.color), '同种子颜色一致');
  assert.notDeepEqual(Array.from(a.u), Array.from(c.u), '不同种子采样不同');
  const meta = a.meta;
  assert.equal(meta.width, W); assert.equal(meta.height, H); assert.equal(meta.seed, (20261217 >>> 0));
  assert.ok(meta.edgeRatio >= 0.06 && meta.edgeRatio <= 0.10, `边缘 8% 暖金轮廓（实测 ${(meta.edgeRatio * 100).toFixed(1)}%）`);
  assert.ok(meta.uniformRatio >= 0.25, `均匀采样占比 ≥25%（实测 ${(meta.uniformRatio * 100).toFixed(1)}%）`);
  assert.ok(meta.uniformRatio <= 0.42, `均匀采样不应喧宾夺主（实测 ${(meta.uniformRatio * 100).toFixed(1)}%）`);
  assert.ok(meta.importanceCount > 0 && meta.uniformCount > 0, '重要性采样与均匀采样都实际发生');
  assert.equal(meta.uniformCount + meta.importanceCount + meta.edgeCount, N, '三路采样总数 = N');
  const expR = Math.min(1, (200 / 255) * 1.12), expG = Math.min(1, (100 / 255) * 1.12), expB = Math.min(1, (50 / 255) * 1.12);
  let edgeN = 0;
  for (let i = 0; i < N; i++) {
    assert.ok(a.u[i] >= 0 && a.u[i] <= 1, 'u 归一化 0–1');
    assert.ok(a.v[i] >= 0 && a.v[i] <= 1, 'v 归一化 0–1');
    const r = a.color[i * 3], g = a.color[i * 3 + 1], bl = a.color[i * 3 + 2];
    assert.ok(r <= 1 && g <= 1 && bl <= 1, '颜色夹到 1.0');
    if (a.edge[i]) {
      edgeN++;
      assert.ok(Math.abs(r - 1) < 1e-5 && Math.abs(g - 233 / 255) < 1e-5 && Math.abs(bl - 176 / 255) < 1e-5, '边缘粒子染暖金 #FFE9B0');
    } else {
      assert.ok(Math.abs(r - expR) < 1e-5 && Math.abs(g - expG) < 1e-5 && Math.abs(bl - expB) < 1e-5, '非边缘像素 sRGB ×1.12 提亮并夹 1.0');
    }
  }
  assert.equal(edgeN, meta.edgeCount, 'edge 标记数与 meta.edgeCount 一致');
  // 亮部概率高、暗部低：构造左暗右亮图，右半采样应明显多于左半（重要性采样生效）
  const gp = new Uint8ClampedArray(32 * 32 * 4);
  for (let y = 0; y < 32; y++) for (let x = 0; x < 32; x++) {
    const i = (y * 32 + x) * 4;
    const v = x < 16 ? 10 : 240;
    gp[i] = v; gp[i + 1] = v; gp[i + 2] = v; gp[i + 3] = 255;
  }
  const g = samplePhotoTargets(gp, 32, 32, 14000, 7);
  let right = 0;
  for (let i = 0; i < 14000; i++) if (g.u[i] > 0.5) right++;
  assert.ok(right / 14000 > 0.62, `亮部采样概率应明显更高（右半占比 ${(right / 14000 * 100).toFixed(1)}%）`);
  // 全透明图不崩：不产生边缘像素但仍有均匀样本
  const ap = new Uint8ClampedArray(8 * 8 * 4);
  const al = samplePhotoTargets(ap, 8, 8, 200, 5);
  assert.equal(al.count, 200);
  assert.equal(al.meta.edgePixels, 0, '全透明无边缘像素');
  assert.ok(al.meta.uniformRatio >= 0.25, '全透明时仍有 ≥25% 均匀采样');
  al.u.forEach((v) => assert.ok(Number.isFinite(v)));
});

/* ==================== 第二季 Phase 6：制作台草稿 / 只读分享配置 ==================== */

const GIFT_SRC = {
  to: '小明', from: '小美', title: 'For You',
  lines: ['亲爱的{to}：', '愿这个冬天，有人为你挡风', '圣诞快乐。', '—— {from}'],
  theme: 'sakura', pineMotif: 'reindeer',
  quotes: [{ x: '和你一起看的初雪', p: 2, s: 7.5 }, { x: '第二句', p: null, s: 4 }],
  settings: { story: true, sound: false },
};

test('Phase 6：制作台导出接口 / DEFAULT_DRAFT 与 DEFAULT_QUOTES 默认形状', () => {
  for (const k of ['DEFAULT_QUOTES', 'DEFAULT_DRAFT', 'normalizeDraft', 'normalizeLines', 'normalizeQuotes', 'normalizeGift', 'toGift', 'mergeConfig', 'readUrlConfig', 'encodeGift', 'decodeGift']) {
    assert.ok(k in CardLib, `CardLib.${k} 应导出`);
  }
  for (const fn of ['normalizeDraft', 'normalizeLines', 'normalizeQuotes', 'normalizeGift', 'toGift', 'mergeConfig', 'readUrlConfig', 'encodeGift', 'decodeGift']) {
    assert.equal(typeof CardLib[fn], 'function', `CardLib.${fn} 应为函数`);
  }
  const d = plain(CardLib.DEFAULT_DRAFT);
  assert.equal(d.v, 2);
  assert.equal(d.to, '你'); assert.equal(d.from, '一位惦记你的人'); assert.equal(d.title, 'Merry Christmas');
  assert.deepEqual(d.lines, plain(CardLib.DEFAULT_CARD.lines));
  assert.equal(d.theme, 'pine'); assert.equal(d.pineMotif, 'wreath');
  assert.deepEqual(d.settings, { story: true, sound: true });
  const qs = plain(CardLib.DEFAULT_QUOTES);
  assert.equal(qs.length, 6, '默认 6 条回忆语录（对应 6 个照片槽位）');
  qs.forEach((q, i) => {
    assert.equal(q.p, i + 1, `默认语录对应照片槽位 ${i + 1}`);
    assert.equal(q.s, 5, '默认 5 秒');
    assert.equal(q.x, '', 'Season-3 G.2：照片语录默认全部为空（全局非空默认的唯一例外）');
  });
  assert.deepEqual(plain(CardLib.DEFAULT_DRAFT.quotes), qs);
  // 清空 / 空格 / null 均允许为空，不再回填默认句
  const cleared = plain(CardLib.normalizeQuotes([{ x: '', p: 1, s: 5 }, { x: '   ', p: 2, s: 5 }, { p: 3 }]));
  assert.deepEqual(cleared.map(q => q.x), ['', '', '']);
  // 其余字段仍不可为空：空 To/From/标题/正文回退默认
  const dEmpty = plain(CardLib.normalizeDraft({ to: '  ', from: '', title: '', lines: [] }));
  assert.equal(dEmpty.to, '你'); assert.equal(dEmpty.from, '一位惦记你的人'); assert.equal(dEmpty.title, 'Merry Christmas');
  assert.equal(dEmpty.lines.length, 7);
  assert.deepEqual(dEmpty.quotes, qs);
});

test('Phase 6：normalizeDraft 截断 / 空行 / 非法回退', () => {
  const { normalizeDraft, DEFAULT_DRAFT } = CardLib;
  const long = '啊'.repeat(60);
  const n = plain(normalizeDraft({
    to: long, from: long, title: long,
    lines: ['  第一行  ', '', '   ', '第二行{to}', long, 3, 4, 5, 6, 7, 8, 9],
    theme: 'SAKURA', pineMotif: 'reindeer',
    quotes: Array.from({ length: 20 }, (_, i) => ({ x: long, p: i, s: 99 })),
    settings: { story: false },
  }));
  assert.equal(n.v, 2);
  assert.equal([...n.to].length, 24, 'To ≤24 字');
  assert.equal([...n.from].length, 24, 'From ≤24 字');
  assert.equal([...n.title].length, 18, '标题 ≤18 字');
  assert.equal(n.lines.length, 9, '正文最多 9 行');
  assert.equal(n.lines[0], '第一行', '首尾空白裁剪');
  assert.equal(n.lines[1], '第二行{to}', '保留 {to} 占位符');
  assert.equal([...n.lines[2]].length, 40, '单行 ≤40 字');
  assert.equal(n.theme, 'sakura'); assert.equal(n.pineMotif, 'reindeer');
  assert.equal(n.quotes.length, 12, '语录最多 12 条');
  assert.ok(n.quotes.every((q) => [...q.x].length === 36 && q.s === 8), '语录 ≤36 字、秒数夹到 8');
  assert.deepEqual(n.quotes.map((q) => q.p).slice(0, 7), [null, 1, 2, 3, 4, 5, 6], '槽位 0 → 不配照片，1–6 保留');
  assert.deepEqual(n.settings, { story: false, sound: true }, '缺省 sound 为 true');
  // 全空 / 非法 → 整体默认
  const empty = plain(normalizeDraft({ to: '', from: '   ', title: '', lines: ['', '  '], theme: 'nope', pineMotif: 'x', quotes: 'bad', settings: null }));
  assert.deepEqual(empty, plain(DEFAULT_DRAFT), '非法草稿整体回退默认');
  assert.deepEqual(plain(normalizeDraft(null)), plain(DEFAULT_DRAFT));
  // 少于 3 行由默认补齐，不覆盖已有行
  const two = plain(normalizeDraft({ lines: ['只有一行', '第二行'] }));
  assert.equal(two.lines.length, 3);
  assert.deepEqual(two.lines.slice(0, 2), ['只有一行', '第二行']);
  assert.equal(two.lines[2], DEFAULT_DRAFT.lines[2]);
  // 单行内换行折叠为空格
  assert.equal(plain(normalizeDraft({ lines: ['甲\n乙', '丙', '丁'] })).lines[0], '甲 乙');
});

test('Phase 6：normalizeQuotes 秒数 3–8 步进 0.5 / 照片号 1–6 / 空文本回退', () => {
  const { normalizeQuotes, DEFAULT_QUOTES } = CardLib;
  const qs = plain(normalizeQuotes([
    { x: '短句一', p: 3, s: 4.3 }, { x: '短句二', p: '6', s: '6.5' }, { x: '', p: 0, s: 1 },
    { x: '第四句', p: 7, s: 100 }, { x: '第五句', p: -1, s: NaN }, { x: 'a\nb', s: 3.24 },
  ]));
  assert.deepEqual(qs, [
    { x: '短句一', p: 3, s: 4.5 },
    { x: '短句二', p: 6, s: 6.5 },
    { x: DEFAULT_QUOTES[2].x, p: null, s: 3 },
    { x: '第四句', p: null, s: 8 },
    { x: '第五句', p: null, s: 5 },
    { x: 'a b', p: null, s: 3 },
  ]);
  const def = plain(normalizeQuotes('oops'));
  assert.equal(def.length, 6, '非数组回退默认 6 条');
  assert.equal(def[0].p, 1);
  assert.deepEqual(def, plain(DEFAULT_QUOTES));
});

test('Phase 6：mergeConfig 合并顺序 gift 只读 > URL 显式参数 > 草稿 > 默认值', () => {
  const { mergeConfig, DEFAULT_DRAFT } = CardLib;
  const draft = {
    v: 2, to: '草稿小明', from: '草稿小美', title: '草稿标题', lines: ['草稿第一行', '草稿第二行', '草稿第三行'],
    theme: 'sakura', pineMotif: 'reindeer', quotes: [{ x: '草稿语录', p: 2, s: 7 }],
    settings: { story: false, sound: false },
  };
  const url = { to: 'URL小明', from: '', theme: 'frost' };
  const m = plain(mergeConfig({ url, draft }));
  assert.equal(m.to, 'URL小明', 'URL 显式字段覆盖草稿');
  assert.equal(m.from, '草稿小美', 'URL 空串不覆盖草稿');
  assert.equal(m.title, '草稿标题', 'URL 未传字段用草稿');
  assert.equal(m.theme, 'frost');
  assert.deepEqual(m.lines, draft.lines);
  assert.equal(m.pineMotif, 'reindeer');
  assert.deepEqual(m.quotes, [{ x: '草稿语录', p: 2, s: 7 }]);
  assert.deepEqual(m.settings, { story: false, sound: false }, 'settings 逐键继承草稿');
  const m2 = plain(mergeConfig({ url: { settings: { sound: true } }, draft }));
  assert.deepEqual(m2.settings, { story: false, sound: true }, 'URL 只覆盖 sound，story 仍继承草稿');
  // 无 URL、无草稿 → 默认
  assert.deepEqual(plain(mergeConfig({})), plain(DEFAULT_DRAFT));
  assert.deepEqual(plain(mergeConfig({ url: {}, draft: null })), plain(DEFAULT_DRAFT));
  // gift 只读优先于 URL 与草稿（URL 的 to/theme 全部忽略）
  const gift = { v: 2, t: 'sakura', pm: 'reindeer', to: '赠礼小明', from: '赠礼小美', ti: 'For You', l: ['礼物第一行', '礼物第二行', '礼物第三行'], q: [{ x: '礼物语录', p: 1, s: 6 }], o: { story: 0, sound: 1 } };
  const g = plain(mergeConfig({ gift, url, draft }));
  assert.equal(g.to, '赠礼小明'); assert.equal(g.from, '赠礼小美'); assert.equal(g.title, 'For You');
  assert.equal(g.theme, 'sakura'); assert.equal(g.pineMotif, 'reindeer');
  assert.deepEqual(g.lines, ['礼物第一行', '礼物第二行', '礼物第三行']);
  assert.deepEqual(g.quotes, [{ x: '礼物语录', p: 1, s: 6 }]);
  assert.deepEqual(g.settings, { story: false, sound: true }, 'gift 的 story=0 关闭回忆幻灯片');
  // gift 也接受内部结构（含 theme/lines 字段），缺省字段走默认而不是草稿/URL
  const g2 = plain(mergeConfig({ gift: { theme: 'noel', to: '内部结构', lines: ['甲', '乙', '丙'], settings: { story: true, sound: false } }, url, draft }));
  assert.equal(g2.to, '内部结构'); assert.equal(g2.theme, 'noel'); assert.equal(g2.pineMotif, 'wreath');
  assert.equal(g2.from, '一位惦记你的人', 'gift 缺省 from 不被草稿/URL 填充');
  assert.deepEqual(g2.settings, { story: true, sound: false });
});

test('Phase 6：readUrlConfig 只取显式参数 to/from/theme/motif/paper', () => {
  const { readUrlConfig } = CardLib;
  assert.deepEqual(plain(readUrlConfig('')), {}, '无参数不注入任何字段');
  assert.deepEqual(plain(readUrlConfig('?auto=theme-lavender&console=1&test=1&stage=card&mute=1')), {}, '无关参数不产生覆盖');
  assert.deepEqual(plain(readUrlConfig('?to=%E5%B0%8F%E6%98%8E&from=%E5%B0%8F%E7%BE%8E&theme=Sakura&motif=reindeer')), { to: '小明', from: '小美', theme: 'sakura', pineMotif: 'reindeer' });
  assert.deepEqual(plain(readUrlConfig('?theme=nope&to=%20%20')), {}, '非法主题 / 空白 to 忽略');
  assert.deepEqual(plain(readUrlConfig('?paper=cream')), { theme: 'noel' }, '预设纸张映射到主题（cream → noel）');
  assert.deepEqual(plain(readUrlConfig('?paper=blush')), { theme: 'sakura' }, 'blush → sakura');
  assert.deepEqual(plain(readUrlConfig('?motif=wreath')), {}, '只有 reindeer 才显式覆盖（wreath 为默认）');
  const custom = plain(readUrlConfig('?paper=%23AABBCC'));
  assert.equal(custom.customPaper, '#AABBCC'); assert.equal(custom.theme, undefined, '自定义纸色只作首屏预览，不覆盖主题');
  assert.deepEqual(plain(readUrlConfig('?paper=cream&theme=frost')), { theme: 'frost' }, '显式 theme 优先于 paper 预设');
});

test('Phase 6：toGift / normalizeGift compact 往返与 1/0 标志位', () => {
  const { toGift, normalizeGift, normalizeDraft, DEFAULT_DRAFT } = CardLib;
  const cfg = normalizeDraft(GIFT_SRC);
  const g = plain(toGift(cfg));
  assert.deepEqual(Object.keys(g), ['v', 't', 'pm', 'f', 'd', 'bg', 'to', 'from', 'ti', 'l', 'q', 'o'], 'compact 键顺序/集合');
  assert.equal(g.bg, 'landing-01', 'Phase A：礼物负载携带首页氛围 bg');
  assert.equal(g.v, 2); assert.equal(g.t, 'sakura'); assert.equal(g.pm, 'reindeer'); assert.equal(g.ti, 'For You');
  assert.equal(g.to, '小明'); assert.equal(g.from, '小美');
  assert.deepEqual(g.l, GIFT_SRC.lines);
  assert.deepEqual(g.q, GIFT_SRC.quotes);
  assert.deepEqual(g.o, { story: 1, sound: 0 }, '布尔开关压成 1/0');
  assert.deepEqual(plain(normalizeGift(g)), plain(cfg), 'normalizeGift(toGift(cfg)) 往返一致');
  // 缺省标志位默认开启；0 / '0' / false / 'false' / '' 才算关闭
  const d = plain(normalizeGift({ v: 2, to: '甲' }));
  assert.equal(d.theme, 'pine'); assert.equal(d.pineMotif, 'wreath');
  assert.deepEqual(d.settings, { story: true, sound: true });
  assert.deepEqual(plain(normalizeGift({ o: { story: '0', sound: '' } })).settings, { story: false, sound: false });
  assert.deepEqual(plain(normalizeGift({ o: { story: false, sound: 'false' } })).settings, { story: false, sound: false });
  assert.deepEqual(plain(normalizeGift({ o: { story: '1', sound: 1 } })).settings, { story: true, sound: true });
  // 缺字段 / 非法输入不崩
  assert.deepEqual(plain(normalizeGift(null)), plain(DEFAULT_DRAFT));
  assert.deepEqual(plain(normalizeGift([])), plain(DEFAULT_DRAFT));
  const bad = plain(normalizeGift({ t: 'evil', q: [{ x: '缺照片' }, '纯字符串', { x: '零号照片', p: 0, s: 99 }] }));
  assert.equal(bad.theme, 'pine', '未知主题回退 pine');
  assert.deepEqual(bad.quotes.slice(0, 3), [{ x: '缺照片', p: null, s: 5 }, { x: '纯字符串', p: null, s: 5 }, { x: '零号照片', p: null, s: 8 }]);
});

test('Phase 6：encodeGift / decodeGift 压缩往返（#gift= 链接负载）', async () => {
  const { encodeGift, decodeGift, normalizeDraft } = CardLib;
  const enc = await encodeGift(GIFT_SRC);
  assert.equal(enc.ok, true);
  assert.equal(enc.compressed, true, 'Node 22 具备 CompressionStream，默认 deflate-raw 压缩');
  assert.match(enc.payload, /^[A-Za-z0-9_-]+$/, 'base64url 不含 + / =');
  assert.equal(JSON.parse(enc.json).v, 2);
  const dec = await decodeGift(enc.payload);
  assert.equal(dec.ok, true); assert.equal(dec.compressed, true);
  assert.deepEqual(plain(dec.cfg), plain(normalizeDraft(GIFT_SRC)), '往返后配置一致');
  // 接受 #gift= / gift= 前缀与首尾空白
  assert.equal((await decodeGift('#gift=' + enc.payload)).ok, true);
  assert.equal((await decodeGift('gift=' + enc.payload)).ok, true);
  assert.equal((await decodeGift('  #gift=' + enc.payload + '&x=1  ')).ok, true);
  // 相同输入结果确定（同 payload）
  assert.equal((await encodeGift(GIFT_SRC)).payload, enc.payload);
  // 长文案（9 行 ×40 字 + 12 条语录）压缩才有明显收益
  const big = normalizeDraft({
    to: '小明', from: '小美', title: '圣诞快乐',
    lines: Array.from({ length: 9 }, (_, i) => `第${i + 1}行：愿这个冬天的每一盏灯，都为你亮着，${'平安喜乐'.repeat(5)}`.slice(0, 40)),
    quotes: Array.from({ length: 12 }, (_, i) => ({ x: `第${i + 1}句：谢谢你陪我走过这一年的风风雨雨，${'圣诞快乐'.repeat(5)}`.slice(0, 36), p: (i % 6) + 1, s: 5.5 })),
  });
  const bigEnc = await encodeGift(big);
  const bigRaw = await encodeGift(big, { compress: false });
  assert.equal(bigEnc.compressed, true);
  assert.ok(bigEnc.payload.length < bigRaw.payload.length * 0.75, `长文案压缩后明显更短（${bigEnc.payload.length} vs 无压缩 ${bigRaw.payload.length}）`);
  assert.deepEqual(plain((await decodeGift(bigEnc.payload)).cfg), plain(big), '长文案往返一致');
  // 默认草稿也能编解码
  const d0 = await decodeGift((await encodeGift(normalizeDraft({}))).payload);
  assert.equal(d0.ok, true);
  assert.deepEqual(plain(d0.cfg), plain(normalizeDraft({})));
});

test('Phase 6：无压缩回退 / 截断与非法负载安全失败', async () => {
  const { encodeGift, decodeGift, normalizeDraft } = CardLib;
  const raw = await encodeGift(GIFT_SRC, { compress: false });
  assert.equal(raw.ok, true); assert.equal(raw.compressed, false);
  assert.match(raw.payload, /^eyJ2Ijoy/, '无压缩负载 = UTF-8 JSON 的 base64url（以 {"v":2 开头）');
  const d1 = await decodeGift(raw.payload);
  assert.equal(d1.ok, true); assert.equal(d1.compressed, false);
  assert.deepEqual(plain(d1.cfg), plain(normalizeDraft(GIFT_SRC)));
  // 压缩负载被截断 / 任意垃圾 / 空串 / 版本不符
  const enc = await encodeGift(GIFT_SRC);
  const cut = await decodeGift(enc.payload.slice(0, Math.floor(enc.payload.length * 0.6)));
  assert.equal(cut.ok, false); assert.equal(typeof cut.error, 'string');
  for (const bad of ['', '#gift=', 'gift=', '!!!', 'AAAA', '12345']) {
    const r = await decodeGift(bad);
    assert.equal(r.ok, false, `非法负载安全失败：${JSON.stringify(bad)}`);
    assert.equal(typeof r.error, 'string');
  }
  assert.equal((await decodeGift('')).error, 'empty');
  assert.equal((await decodeGift('#gift=')).error, 'empty');
  const v3 = await decodeGift(btoa(JSON.stringify({ v: 3, to: 'x' })).replace(/=+$/, ''));
  assert.equal(v3.ok, false); assert.equal(v3.error, 'format', '版本不是 2 拒绝');
  // 极端：非字符串入参
  assert.equal((await decodeGift(null)).ok, false);
  assert.equal((await decodeGift(12345)).ok, false);
});

test('Phase 6：缺少 CompressionStream 的环境里 encodeGift 回退无压缩且可解码', async () => {
  // 仅注入基础 Web 全局，不注入 CompressionStream / DecompressionStream（模拟旧浏览器）
  const bare = { window: {}, TextEncoder, TextDecoder, btoa, atob };
  vm.runInNewContext(match[1], bare, { filename: 'card-lib-bare.js' });
  const L = bare.window.CardLib;
  assert.equal(typeof L.encodeGift, 'function');
  const enc = await L.encodeGift(GIFT_SRC);
  assert.equal(enc.ok, true);
  assert.equal(enc.compressed, false, '缺少 CompressionStream 时自动回退无压缩');
  assert.match(enc.payload, /^eyJ2Ijoy/);
  const dec = await L.decodeGift(enc.payload);
  assert.equal(dec.ok, true); assert.equal(dec.compressed, false);
  assert.equal(dec.cfg.to, '小明'); assert.equal(dec.cfg.theme, 'sakura');
  assert.equal(dec.cfg.settings.sound, false);
  const r = await L.decodeGift('AAAA');
  assert.equal(r.ok, false, '无 DecompressionStream 时安全失败而不是抛错');
  assert.equal(r.error, 'inflate');
});

test('三种纸艺在草稿、链接和离线配置中往返，旧版默认拱窗', async () => {
  for (const finish of ['arch', 'layers', 'cameo']) {
    const draft = CardLib.mergeConfig({url: CardLib.readUrlConfig('?finish=' + finish)});
    assert.equal(draft.finish, finish);
    assert.equal(CardLib.normalizeGift(CardLib.toGift(draft)).finish, finish);
    const gift = await CardLib.encodeGift(draft);
    assert.equal((await CardLib.decodeGift(gift.payload)).cfg.finish, finish);
  }
  assert.equal(CardLib.normalizeGift({t: 'pine'}).finish, 'arch');
  assert.equal(CardLib.normalizeDraft({finish: 'other'}).finish, 'arch');
});
