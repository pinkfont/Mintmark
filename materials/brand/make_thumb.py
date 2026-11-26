import io, sys
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
import uharfbuzz as hb

BASE = "/tmp/claude-0/-home-claude/83459862-a2c0-5b22-82e2-e0ba0e212482/scratchpad/thumb"
FRAUNCES = f"{BASE}/fontsource-fraunces-5.3.0/package/files/fraunces-latin-600-normal.woff2"
INTER = f"{BASE}/fontsource-inter-5.3.0/package/files/inter-latin-400-normal.woff2"


def load(path):
    f = TTFont(path)
    buf = io.BytesIO()
    f.flavor = None
    f.save(buf)
    data = buf.getvalue()
    return TTFont(io.BytesIO(data)), data


def text_path(path, text, size, x, y):
    """Return (svg path d, width) for text drawn with baseline at y, starting at x."""
    font, data = load(path)
    upm = font["head"].unitsPerEm
    face = hb.Face(data)
    hbfont = hb.Font(face)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hbfont, buf, {"kern": True, "liga": True})
    gs = font.getGlyphSet()
    order = font.getGlyphOrder()
    scale = size / upm
    pen = SVGPathPen(gs)
    cx = 0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        name = order[info.codepoint]
        t = TransformPen(pen, (scale, 0, 0, -scale, x + (cx + pos.x_offset) * scale, y - pos.y_offset * scale))
        gs[name].draw(t)
        cx += pos.x_advance
    return pen.getCommands(), cx * scale


def coin(cx, cy, d):
    s = d / 248.0
    tx = cx - 128 * s
    ty = cy - 128 * s
    return f'''<g transform="translate({tx:.2f} {ty:.2f}) scale({s:.4f})">
    <circle cx="128" cy="128" r="124" fill="#3E5C39"/>
    <circle cx="128" cy="128" r="111" fill="none" stroke="#F3EEE3" stroke-width="7" stroke-linecap="round" stroke-dasharray="0.1 13.848"/>
    <circle cx="128" cy="128" r="98" fill="none" stroke="#F3EEE3" stroke-opacity="0.55" stroke-width="2"/>
    <g fill="#F3EEE3">
      <path d="M76 176 V82 H99 L128 140 L157 82 H180 V176 H159 V121 L134 169 H122 L97 121 V176 Z"/>
      <rect x="66" y="172" width="42" height="9" rx="1.5"/>
      <rect x="148" y="172" width="42" height="9" rx="1.5"/>
      <rect x="66" y="77" width="36" height="9" rx="1.5"/>
      <rect x="154" y="77" width="36" height="9" rx="1.5"/>
    </g>
  </g>'''


W, H = 1920, 1080
COIN_D = 400
GAP = 80
WORD_SIZE = 232
TAG_SIZE = 50

# measure first
_, word_w = text_path(FRAUNCES, "Mintmark", WORD_SIZE, 0, 0)
_, tag_w = text_path(INTER, "Every reply, checked before it's sent.", TAG_SIZE, 0, 0)
block_w = max(word_w, tag_w)
total_w = COIN_D + GAP + block_w
left = (W - total_w) / 2
coin_cx = left + COIN_D / 2
cy = H / 2
text_x = left + COIN_D + GAP
word_baseline = cy + 30
tag_baseline = word_baseline + 100

word_d, _ = text_path(FRAUNCES, "Mintmark", WORD_SIZE, text_x, word_baseline)
tag_d, _ = text_path(INTER, "Every reply, checked before it's sent.", TAG_SIZE, text_x + 6, tag_baseline)

svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  <defs>
    <radialGradient id="wash" cx="0.3" cy="0.5" r="0.75">
      <stop offset="0" stop-color="#A9BCA4" stop-opacity="0.28"/>
      <stop offset="1" stop-color="#A9BCA4" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <rect width="{W}" height="{H}" fill="#FAF6EE"/>
  <rect width="{W}" height="{H}" fill="url(#wash)"/>
  {coin(coin_cx, cy, COIN_D)}
  <path d="{word_d}" fill="#3E5C39"/>
  <path d="{tag_d}" fill="#4A5248"/>
</svg>
'''
open(f"{BASE}/Mintmark-thumbnail.svg", "w").write(svg)
print("word_w", round(word_w), "tag_w", round(tag_w), "total", round(total_w), "left", round(left))
