"""Draws the WealthFlow icons: blue circle with the white trend arrow (same as the in-app logo)."""
import pathlib
import cairocffi as cairo, math
BLUE = (0/255, 117/255, 235/255)

def arrow(ctx, cx, cy, size, width):
    # path from the logo: M4 17 l5-5 4 4 7-8  +  M15 8 h5 v5   (24x24 viewBox, centred)
    s = size / 24.0
    ox, oy = cx - 12 * s, cy - 12.5 * s
    ctx.set_source_rgb(1, 1, 1)
    ctx.set_line_width(width * s)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    pts = [(4, 17), (9, 12), (13, 16), (20, 8)]
    ctx.move_to(ox + pts[0][0] * s, oy + pts[0][1] * s)
    for x, y in pts[1:]:
        ctx.line_to(ox + x * s, oy + y * s)
    ctx.stroke()
    ctx.move_to(ox + 15 * s, oy + 8 * s); ctx.line_to(ox + 20 * s, oy + 8 * s); ctx.line_to(ox + 20 * s, oy + 13 * s)
    ctx.stroke()

def icon(path, px, maskable=False, bg=None):
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, px, px)
    ctx = cairo.Context(surf)
    if maskable or bg:
        ctx.set_source_rgb(*(bg or BLUE)); ctx.rectangle(0, 0, px, px); ctx.fill()
        if bg:
            ctx.set_source_rgb(*BLUE); ctx.arc(px / 2, px / 2, px * 0.42, 0, 2 * math.pi); ctx.fill()
        arrow(ctx, px / 2, px / 2, px * (0.5 if maskable else 0.48), 2.4)
    else:
        ctx.set_source_rgb(*BLUE); ctx.arc(px / 2, px / 2, px / 2, 0, 2 * math.pi); ctx.fill()
        arrow(ctx, px / 2, px / 2, px * 0.56, 2.4)
    surf.write_to_png(path)

def shortcut(path, kind):
    px = 96
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, px, px)
    ctx = cairo.Context(surf)
    ctx.set_source_rgb(*BLUE); ctx.arc(48, 48, 48, 0, 2 * math.pi); ctx.fill()
    ctx.set_source_rgb(1, 1, 1); ctx.set_line_width(7); ctx.set_line_cap(cairo.LINE_CAP_ROUND); ctx.set_line_join(cairo.LINE_JOIN_ROUND)
    if kind == 'expense':      # arrow up
        ctx.move_to(48, 70); ctx.line_to(48, 28); ctx.stroke(); ctx.move_to(32, 43); ctx.line_to(48, 27); ctx.line_to(64, 43); ctx.stroke()
    elif kind == 'income':     # arrow down
        ctx.move_to(48, 26); ctx.line_to(48, 68); ctx.stroke(); ctx.move_to(32, 53); ctx.line_to(48, 69); ctx.line_to(64, 53); ctx.stroke()
    else:                      # transfer: two arrows
        ctx.move_to(28, 38); ctx.line_to(66, 38); ctx.stroke(); ctx.move_to(57, 29); ctx.line_to(67, 38); ctx.line_to(57, 47); ctx.stroke()
        ctx.move_to(68, 60); ctx.line_to(30, 60); ctx.stroke(); ctx.move_to(39, 51); ctx.line_to(29, 60); ctx.line_to(39, 69); ctx.stroke()
    surf.write_to_png(path)

OUT = pathlib.Path(__file__).resolve().parents[1] / 'pwa' / 'icons'
OUT.mkdir(parents=True, exist_ok=True)
icon(str(OUT / 'icon-192.png'), 192)
icon(str(OUT / 'icon-512.png'), 512)
icon(str(OUT / 'maskable-512.png'), 512, maskable=True)
icon(str(OUT / 'apple-touch-icon.png'), 180, bg=(1, 1, 1))
icon(str(OUT / 'favicon-32.png'), 32)
for k in ('expense', 'income', 'transfer'):
    shortcut(str(OUT / f'shortcut-{k}.png'), k)
print('icons written to', OUT)
