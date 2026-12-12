"""
Pure-Python Power BI Visual SVG Renderer (zero external binary deps).
Generates crisp Power BI Executive Theme vector graphics directly from
live Django ORM aggregates (`_compute_financial_kpis()`), so every Add,
Modify, or Delete immediately updates all BI pages without <canvas>.
"""
from html import escape
import math


PALETTE = [
    '#30CF75',  # Pulse Emerald
    '#374649',  # Pulse Deep Slate
    '#0BC3E2',  # Pulse Cyan
    '#F3727D',  # Pulse Coral Rose
    '#FFCF66',  # Pulse Soft Amber
    '#D4A0E8',  # Pulse Soft Violet
    '#5F6B6D',  # Pulse Muted Gray
]


def _smooth_path(pts):
    """Build a smooth SVG cubic Bezier curve through (x, y) points (Pulse smooth line)."""
    if not pts:
        return ''
    if len(pts) == 1:
        return f'M {pts[0][0]:.1f},{pts[0][1]:.1f}'
    if len(pts) == 2:
        return f'M {pts[0][0]:.1f},{pts[0][1]:.1f} L {pts[1][0]:.1f},{pts[1][1]:.1f}'
    d = [f'M {pts[0][0]:.1f},{pts[0][1]:.1f}']
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else pts[i + 1]
        cp1x = p1[0] + (p2[0] - p0[0]) / 6.0
        cp1y = p1[1] + (p2[1] - p0[1]) / 6.0
        cp2x = p2[0] - (p3[0] - p1[0]) / 6.0
        cp2y = p2[1] - (p3[1] - p1[1]) / 6.0
        d.append(f'C {cp1x:.1f},{cp1y:.1f} {cp2x:.1f},{cp2y:.1f} {p2[0]:.1f},{p2[1]:.1f}')
    return ' '.join(d)

# Simplified metropolitan France outline (lon, lat) clockwise
FRANCE_OUTLINE_LON_LAT = [
    (-4.8, 48.4), (-3.1, 48.8), (-1.9, 48.6), (-1.5, 49.7), (0.1, 49.5),
    (1.6, 50.9), (2.5, 51.1), (4.2, 50.0), (5.8, 49.6), (6.4, 49.4),
    (8.2, 49.0), (7.6, 47.6), (6.1, 46.5), (6.9, 45.9), (6.7, 45.1),
    (7.1, 44.3), (7.6, 43.8), (6.5, 43.1), (5.3, 43.3), (3.5, 43.3),
    (3.1, 42.4), (1.7, 42.5), (-0.4, 42.8), (-1.8, 43.4), (-1.3, 44.6),
    (-1.2, 45.6), (-2.1, 47.1), (-3.6, 47.7), (-4.8, 48.4),
]

MONTH_LABELS = {
    '01': 'janv.', '02': 'févr.', '03': 'mars', '04': 'avr.',
    '05': 'mai', '06': 'juin', '07': 'juil.', '08': 'août',
    '09': 'sept.', '10': 'oct.', '11': 'nov.', '12': 'déc.',
}


def _fmt_num(v: float) -> str:
    av = abs(v)
    sign = '-' if v < 0 else ''
    if av >= 1_000_000:
        return f"{sign}{av / 1_000_000:.2f} M"
    if av >= 1_000:
        return f"{sign}{av / 1_000:.1f} K"
    if av >= 10:
        return f"{sign}{av:.0f}"
    return f"{sign}{av:.1f}"


def _fmt_month(ym: str) -> str:
    if '-' in ym:
        y, m = ym.split('-', 1)
        return f"{MONTH_LABELS.get(m, m)} {y[2:]}"
    return ym


def _trunc(text: str, max_len: int = 26) -> str:
    s = str(text or '').strip()
    return s if len(s) <= max_len else s[: max_len - 1] + '…'


def _nice_max(val: float, default: float = 100.0) -> float:
    if val <= 0:
        return default
    exp = math.floor(math.log10(val))
    base = 10 ** exp
    frac = val / base
    if frac <= 1.2:
        nice = 1.2
    elif frac <= 1.5:
        nice = 1.5
    elif frac <= 2:
        nice = 2.0
    elif frac <= 2.5:
        nice = 2.5
    elif frac <= 3:
        nice = 3.0
    elif frac <= 4:
        nice = 4.0
    elif frac <= 5:
        nice = 5.0
    elif frac <= 6:
        nice = 6.0
    elif frac <= 8:
        nice = 8.0
    else:
        nice = 10.0
    return nice * base


def _svg_wrap(w: int, h: int, body: str, subtitle: str = '') -> str:
    sub_el = (
        f'<text x="16" y="20" font-size="11" font-weight="600" fill="#64748B">{escape(subtitle)}</text>'
        if subtitle else ''
    )
    defs = (
        '<defs>'
        '<linearGradient id="pulseGreenGrad" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#30CF75" stop-opacity="0.28"/>'
        '<stop offset="100%" stop-color="#30CF75" stop-opacity="0.02"/>'
        '</linearGradient>'
        '<linearGradient id="pulseCyanGrad" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#0BC3E2" stop-opacity="0.24"/>'
        '<stop offset="100%" stop-color="#0BC3E2" stop-opacity="0.02"/>'
        '</linearGradient>'
        '<linearGradient id="pulseBarGreen" x1="0" y1="0" x2="1" y2="0">'
        '<stop offset="0%" stop-color="#1FB564"/>'
        '<stop offset="100%" stop-color="#30CF75"/>'
        '</linearGradient>'
        '<filter id="pulseDrop" x="-10%" y="-10%" width="120%" height="120%">'
        '<feDropShadow dx="0" dy="3" stdDeviation="4" flood-color="#0F172A" flood-opacity="0.08"/>'
        '</filter>'
        '</defs>'
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'width="100%" height="100%" style="font-family:\'Segoe UI\',Inter,system-ui,sans-serif;background:#FFFFFF;">'
        f'{defs}<rect x="0" y="0" width="{w}" height="{h}" rx="10" fill="#FFFFFF"/>'
        f'{sub_el}{body}</svg>'
    )


def _legend(items, x0: int = 16, y: int = 18) -> str:
    parts = []
    cx = x0
    for label, color, kind in items:
        if kind == 'line':
            parts.append(
                f'<line x1="{cx}" y1="{y-4}" x2="{cx+14}" y2="{y-4}" stroke="{color}" stroke-width="2.5" stroke-linecap="round"/>'
                f'<circle cx="{cx+7}" cy="{y-4}" r="3" fill="{color}"/>'
            )
        else:
            parts.append(f'<rect x="{cx}" y="{y-9}" width="10" height="10" rx="2.5" fill="{color}"/>')
        parts.append(f'<text x="{cx+18}" y="{y}" font-size="11" font-weight="600" fill="#334155">{escape(label)}</text>')
        cx += 26 + len(label) * 6.4
    return ''.join(parts)


def _render_dual_line(months):
    w, h = 640, 310
    pad_l, pad_r, pad_t, pad_b = 58, 22, 42, 42
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    if not months:
        return _svg_wrap(w, h, '<text x="320" y="155" text-anchor="middle" fill="#64748B">Aucune donnée mensuelle</text>')
    max_v = _nice_max(max(max(m['revenue_ttc'], m['payments']) for m in months) * 1.12)

    parts = [
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" rx="8" fill="#F8FAFC" fill-opacity="0.74"/>',
        _legend([('CA Facturé TTC', '#30CF75', 'line'), ('Paiements Reçus', '#0BC3E2', 'line')], pad_l, 22),
    ]
    for i in range(5):
        frac = i / 4
        y = pad_t + ph * (1 - frac)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w-pad_r}" y2="{y:.1f}" stroke="#E2E8F0" stroke-dasharray="3 3"/>')
        parts.append(f'<text x="{pad_l-8}" y="{y+4:.1f}" text-anchor="end" font-size="10" fill="#64748B">{_fmt_num(max_v * frac)}</text>')

    n = len(months)
    xs = [pad_l + (pw * i / max(1, n - 1)) if n > 1 else pad_l + pw / 2 for i in range(n)]
    pts_rev = [(xs[i], pad_t + ph * (1 - months[i]['revenue_ttc'] / max_v)) for i in range(n)]
    pts_pay = [(xs[i], pad_t + ph * (1 - months[i]['payments'] / max_v)) for i in range(n)]

    rev_curve = _smooth_path(pts_rev)
    pay_curve = _smooth_path(pts_pay)
    area_rev = f'{rev_curve} L {pts_rev[-1][0]:.1f},{pad_t+ph:.1f} L {pts_rev[0][0]:.1f},{pad_t+ph:.1f} Z'
    area_pay = f'{pay_curve} L {pts_pay[-1][0]:.1f},{pad_t+ph:.1f} L {pts_pay[0][0]:.1f},{pad_t+ph:.1f} Z'
    parts.append(f'<path d="{area_rev}" fill="url(#pulseGreenGrad)"/>')
    parts.append(f'<path d="{area_pay}" fill="url(#pulseCyanGrad)"/>')
    parts.append(f'<path d="{rev_curve}" fill="none" stroke="#30CF75" stroke-width="2.8" stroke-linecap="round"/>')
    parts.append(f'<path d="{pay_curve}" fill="none" stroke="#0BC3E2" stroke-width="2.5" stroke-linecap="round"/>')

    for i, m in enumerate(months):
        rx, ry = pts_rev[i]
        px, py = pts_pay[i]
        parts.append(f'<circle cx="{rx:.1f}" cy="{ry:.1f}" r="4.2" fill="#FFFFFF" stroke="#30CF75" stroke-width="2.3"><title>{escape(m["month"])} · CA: {_fmt_num(m["revenue_ttc"])}</title></circle>')
        parts.append(f'<text x="{rx:.1f}" y="{ry-9:.1f}" text-anchor="middle" font-size="9" font-weight="700" fill="#1FB564">{_fmt_num(m["revenue_ttc"])}</text>')
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.8" fill="#FFFFFF" stroke="#0BC3E2" stroke-width="2.2"><title>{escape(m["month"])} · Paiements: {_fmt_num(m["payments"])}</title></circle>')
        parts.append(f'<text x="{xs[i]:.1f}" y="{h-16}" text-anchor="middle" font-size="10" fill="#475569">{escape(_fmt_month(m["month"]))}</text>')

    return _svg_wrap(w, h, ''.join(parts))


def _render_grouped_bars(labels, s1_vals, s2_vals, l1, c1, l2, c2):
    w, h = 640, 310
    pad_l, pad_r, pad_t, pad_b = 58, 22, 46, 46
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    if not labels:
        return _svg_wrap(w, h, '<text x="320" y="155" text-anchor="middle" fill="#64748B">Aucune donnée</text>')
    max_v = _nice_max(max(max(s1_vals, default=0), max(s2_vals, default=0)) * 1.14)
    parts = [
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" rx="8" fill="#F8FAFC" fill-opacity="0.74"/>',
        _legend([(l1, c1, 'rect'), (l2, c2, 'rect')], pad_l, 22),
    ]

    for i in range(5):
        frac = i / 4
        y = pad_t + ph * (1 - frac)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w-pad_r}" y2="{y:.1f}" stroke="#E2E8F0" stroke-dasharray="3 3"/>')
        parts.append(f'<text x="{pad_l-8}" y="{y+4:.1f}" text-anchor="end" font-size="10" fill="#64748B">{_fmt_num(max_v * frac)}</text>')

    n = len(labels)
    slot = pw / max(1, n)
    bw = min(22.0, slot * 0.34)
    for i, lbl in enumerate(labels):
        cx = pad_l + slot * (i + 0.5)
        v1, v2 = s1_vals[i], s2_vals[i]
        h1 = (v1 / max_v) * ph
        h2 = (v2 / max_v) * ph
        y1 = pad_t + ph - h1
        y2 = pad_t + ph - h2
        parts.append(f'<rect x="{cx-bw-2:.1f}" y="{y1:.1f}" width="{bw:.1f}" height="{max(2.0, h1):.1f}" rx="4" fill="{c1}" fill-opacity="0.92"><title>{escape(lbl)} · {escape(l1)}: {_fmt_num(v1)}</title></rect>')
        parts.append(f'<rect x="{cx+2:.1f}" y="{y2:.1f}" width="{bw:.1f}" height="{max(2.0, h2):.1f}" rx="4" fill="{c2}" fill-opacity="0.9"><title>{escape(lbl)} · {escape(l2)}: {_fmt_num(v2)}</title></rect>')
        if n <= 9:
            parts.append(f'<text x="{cx-bw/2-2:.1f}" y="{y1-5:.1f}" text-anchor="middle" font-size="9" font-weight="700" fill="{c1}">{_fmt_num(v1)}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{h-16}" text-anchor="middle" font-size="10" fill="#475569">{escape(_trunc(lbl, 11))}</text>')
    return _svg_wrap(w, h, ''.join(parts))


def _render_hbar(items, color='#30CF75', value_is_int=False, empty_msg='Aucune donnée disponible'):
    w, h = 640, 320
    pad_l, pad_r, pad_t, pad_b = 205, 76, 18, 18
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    if not items:
        return _svg_wrap(w, h, f'<text x="320" y="160" text-anchor="middle" font-size="13" font-weight="600" fill="#1FB564">{escape(empty_msg)}</text>')
    max_v = _nice_max(max(abs(it['val']) for it in items) * 1.1)
    n = len(items)
    row_h = ph / max(1, n)
    bh = min(20.0, row_h * 0.62)
    parts = [f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+ph}" stroke="#CBD5E1"/>']

    for i, it in enumerate(items):
        cy = pad_t + row_h * (i + 0.5)
        bw = (abs(it['val']) / max_v) * pw
        c = it.get('color', color)
        fill_attr = 'url(#pulseBarGreen)' if c in ('#30CF75', '#059669') else c
        val_txt = f"{int(round(it['val']))}" if value_is_int else _fmt_num(it['val'])
        parts.append(
            f'<rect x="10" y="{cy-9:.1f}" width="20" height="18" rx="6" fill="#ECFDF5"/>'
            f'<text x="20" y="{cy+4:.1f}" text-anchor="middle" font-size="9.5" font-weight="800" fill="#047857">{i+1}</text>'
            f'<text x="{pad_l-10}" y="{cy+4:.1f}" text-anchor="end" font-size="10.8" font-weight="600" fill="#1E293B">{escape(_trunc(it["label"], 25))}</text>'
            f'<rect x="{pad_l}" y="{cy-bh/2:.1f}" width="{pw:.1f}" height="{bh:.1f}" rx="6" fill="#F1F5F9"/>'
            f'<rect x="{pad_l}" y="{cy-bh/2:.1f}" width="{max(6.0, bw):.1f}" height="{bh:.1f}" rx="6" fill="{fill_attr}">'
            f'<title>{escape(it["label"])}: {val_txt}</title></rect>'
            f'<text x="{pad_l+max(6.0, bw)+8:.1f}" y="{cy+4:.1f}" font-size="10.5" font-weight="700" fill="#0F172A">{val_txt}</text>'
        )
    return _svg_wrap(w, h, ''.join(parts))


def _render_france_map(geo_points):
    w, h = 640, 340
    lon_min, lon_max = -5.6, 8.8
    lat_min, lat_max = 42.0, 51.4

    map_h = 278.0
    map_w = 312.0
    ox = 38.0
    oy = 36.0

    def proj(lon: float, lat: float):
        x = ox + ((lon - lon_min) / (lon_max - lon_min)) * map_w
        y = oy + ((lat_max - lat) / (lat_max - lat_min)) * map_h
        return x, y

    poly_pts = ' '.join(f'{proj(lo, la)[0]:.1f},{proj(lo, la)[1]:.1f}' for lo, la in FRANCE_OUTLINE_LON_LAT)
    parts = [
        '<rect x="14" y="14" width="360" height="312" rx="12" fill="#F8FAFC" stroke="#E2E8F0"/>',
        f'<polygon points="{poly_pts}" fill="#E6F9EF" stroke="#30CF75" stroke-width="2" stroke-linejoin="round" filter="url(#pulseDrop)"/>',
        '<text x="26" y="34" font-size="11" font-weight="700" fill="#0F4C3A">Réseau Clients France · CA TTC</text>',
    ]

    pts = [g for g in geo_points if g.get('rev_ttc', 0) > 0 or g.get('clients', 0) > 0]
    max_rev = max((g['rev_ttc'] for g in pts), default=1.0) or 1.0

    for g in pts:
        cx, cy = proj(g['lon'], g['lat'])
        r = 6.0 + 17.0 * math.sqrt(max(0.0, g['rev_ttc']) / max_rev)
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r+4:.1f}" fill="#30CF75" fill-opacity="0.16"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="#30CF75" fill-opacity="0.52" stroke="#1FB564" stroke-width="1.8">'
            f'<title>{escape(g["ville"])} ({escape(g["region"])}) · {_fmt_num(g["rev_ttc"])} · {g["clients"]} cl.</title></circle>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.8" fill="#064E3B"/>'
        )
        if g['rev_ttc'] >= max_rev * 0.12:
            parts.append(
                f'<text x="{cx:.1f}" y="{cy-r-4:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#0F172A" style="paint-order:stroke;stroke:#FFFFFF;stroke-width:3px;">{escape(g["ville"])}</text>'
            )

    parts.append('<text x="394" y="32" font-size="11.5" font-weight="700" fill="#0F172A">Classement Régional</text>')
    total_geo = sum(g['rev_ttc'] for g in pts) or 1.0
    for idx, g in enumerate(pts[:8]):
        ry = 54 + idx * 33
        share = g['rev_ttc'] / total_geo * 100.0
        parts.append(
            f'<rect x="392" y="{ry-14}" width="234" height="27" rx="7" fill="#F8FAFC" stroke="#E2E8F0"/>'
            f'<circle cx="406" cy="{ry-1}" r="5" fill="{PALETTE[idx % len(PALETTE)]}"/>'
            f'<text x="418" y="{ry+3}" font-size="10.5" font-weight="700" fill="#0F172A">{escape(_trunc(g["ville"], 12))}</text>'
            f'<text x="506" y="{ry+3}" font-size="9.5" fill="#64748B">{g["clients"]} cl.</text>'
            f'<text x="618" y="{ry+3}" text-anchor="end" font-size="10.5" font-weight="700" fill="#059669">{_fmt_num(g["rev_ttc"])} ({share:.0f}%)</text>'
        )

    return _svg_wrap(w, h, ''.join(parts))


def _render_donut(families, total_rev):
    w, h = 640, 320
    if not families:
        return _svg_wrap(w, h, '<text x="320" y="160" text-anchor="middle" fill="#64748B">Aucune catégorie active</text>')

    top = families[:6]
    other_rev = sum(f['rev'] for f in families[6:])
    slices = list(top)
    if other_rev > 0:
        slices.append({'name': 'Autres familles', 'rev': other_rev, 'color': '#94A3B8'})

    total = sum(s['rev'] for s in slices) or 1.0
    cx, cy, r_out, r_in = 165.0, 162.0, 108.0, 62.0
    angle = -math.pi / 2
    parts = [f'<circle cx="{cx}" cy="{cy}" r="{r_out+4}" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="1"/>']

    for i, s in enumerate(slices):
        frac = s['rev'] / total
        da = frac * 2 * math.pi
        a1, a2 = angle, angle + da
        angle = a2
        color = s.get('color') or PALETTE[i % len(PALETTE)]
        large = 1 if da > math.pi else 0

        if frac >= 0.999:
            parts.append(
                f'<circle cx="{cx}" cy="{cy}" r="{(r_out+r_in)/2:.1f}" fill="none" stroke="{color}" stroke-width="{r_out-r_in:.1f}"/>'
            )
        else:
            x1, y1 = cx + r_out * math.cos(a1), cy + r_out * math.sin(a1)
            x2, y2 = cx + r_out * math.cos(a2), cy + r_out * math.sin(a2)
            x3, y3 = cx + r_in * math.cos(a2), cy + r_in * math.sin(a2)
            x4, y4 = cx + r_in * math.cos(a1), cy + r_in * math.sin(a1)
            d = f'M {x1:.2f},{y1:.2f} A {r_out},{r_out} 0 {large},1 {x2:.2f},{y2:.2f} L {x3:.2f},{y3:.2f} A {r_in},{r_in} 0 {large},0 {x4:.2f},{y4:.2f} Z'
            parts.append(f'<path d="{d}" fill="{color}" stroke="#FFFFFF" stroke-width="2.5"><title>{escape(s["name"])}: {_fmt_num(s["rev"])} ({frac*100:.1f}%)</title></path>')

    parts.append(
        f'<circle cx="{cx}" cy="{cy}" r="{r_in-4}" fill="#FFFFFF" filter="url(#pulseDrop)"/>'
        f'<text x="{cx}" y="{cy-3}" text-anchor="middle" font-size="17" font-weight="800" fill="#0F172A">{_fmt_num(total_rev or total)}</text>'
        f'<text x="{cx}" y="{cy+15}" text-anchor="middle" font-size="10" font-weight="600" fill="#64748B">CA Total TTC</text>'
    )

    for i, s in enumerate(slices):
        ry = 48 + i * 36
        color = s.get('color') or PALETTE[i % len(PALETTE)]
        pct = s['rev'] / total * 100.0
        parts.append(
            f'<rect x="316" y="{ry-14}" width="308" height="28" rx="7" fill="#F8FAFC" stroke="#E2E8F0"/>'
            f'<rect x="326" y="{ry-6}" width="12" height="12" rx="3.5" fill="{color}"/>'
            f'<text x="346" y="{ry+4}" font-size="10.8" font-weight="600" fill="#1E293B">{escape(_trunc(s["name"], 22))}</text>'
            f'<text x="614" y="{ry+4}" text-anchor="end" font-size="10.8" font-weight="700" fill="#0F172A">{_fmt_num(s["rev"])} ({pct:.1f}%)</text>'
        )

    return _svg_wrap(w, h, ''.join(parts))


def _render_waterfall(months):
    w, h = 640, 315
    pad_l, pad_r, pad_t, pad_b = 58, 20, 42, 42
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    if not months:
        return _svg_wrap(w, h, '<text x="320" y="155" text-anchor="middle" fill="#64748B">Aucune donnée trésorerie</text>')

    bars = []
    running = 0.0
    for m in months:
        start = running
        end = running + m['net_cash']
        running = end
        bars.append((_fmt_month(m['month']), start, end, m['net_cash'], False))
    bars.append(('Cumul Net', 0.0, running, running, True))

    hi = max(max(abs(b[1]), abs(b[2])) for b in bars)
    lo = min(0.0, min(min(b[1], b[2]) for b in bars))
    max_v = _nice_max(hi * 1.15)
    min_v = -_nice_max(abs(lo) * 1.15) if lo < 0 else 0.0
    span = (max_v - min_v) or 1.0

    def y_of(v: float) -> float:
        return pad_t + ph * (1.0 - (v - min_v) / span)

    parts = [
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" rx="8" fill="#F8FAFC" fill-opacity="0.74"/>',
        _legend([('Flux +', '#30CF75', 'rect'), ('Flux -', '#F3727D', 'rect'), ('Cumul Net', '#0BC3E2', 'rect')], pad_l, 22),
    ]
    for i in range(5):
        val = min_v + span * (i / 4)
        gy = y_of(val)
        parts.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w-pad_r}" y2="{gy:.1f}" stroke="#E2E8F0" stroke-dasharray="3 3"/>')
        parts.append(f'<text x="{pad_l-8}" y="{gy+4:.1f}" text-anchor="end" font-size="10" fill="#64748B">{_fmt_num(val)}</text>')

    y0 = y_of(0.0)
    parts.append(f'<line x1="{pad_l}" y1="{y0:.1f}" x2="{w-pad_r}" y2="{y0:.1f}" stroke="#94A3B8" stroke-width="1.2"/>')

    n = len(bars)
    slot = pw / n
    bw = min(38.0, slot * 0.58)
    for i, (lbl, s, e, delta, is_tot) in enumerate(bars):
        x = pad_l + slot * (i + 0.5) - bw / 2
        yt = y_of(max(s, e))
        yb = y_of(min(s, e))
        bh = max(3.0, yb - yt)
        c = '#0BC3E2' if is_tot else ('#30CF75' if delta >= 0 else '#F3727D')
        parts.append(
            f'<rect x="{x:.1f}" y="{yt:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3.5" fill="{c}">'
            f'<title>{escape(lbl)}: {_fmt_num(delta)}</title></rect>'
            f'<text x="{x+bw/2:.1f}" y="{yt-5:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" fill="{c}">{"+" if delta > 0 and not is_tot else ""}{_fmt_num(delta)}</text>'
            f'<text x="{x+bw/2:.1f}" y="{h-16}" text-anchor="middle" font-size="10" font-weight="{"700" if is_tot else "500"}" fill="#334155">{escape(lbl)}</text>'
        )
        if i < n - 2:
            nx = pad_l + slot * (i + 1.5) - bw / 2
            ye = y_of(e)
            parts.append(f'<line x1="{x+bw:.1f}" y1="{ye:.1f}" x2="{nx:.1f}" y2="{ye:.1f}" stroke="#94A3B8" stroke-dasharray="2 2"/>')

    return _svg_wrap(w, h, ''.join(parts))


def _render_collection_combo(months):
    w, h = 640, 315
    pad_l, pad_r, pad_t, pad_b = 58, 46, 42, 42
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    if not months:
        return _svg_wrap(w, h, '<text x="320" y="155" text-anchor="middle" fill="#64748B">Aucune donnée mensuelle</text>')

    max_rev = _nice_max(max(m['revenue_ttc'] for m in months) * 1.15)
    max_pct = max(110.0, max((m['collection_rate'] for m in months), default=100.0) * 1.12)
    parts = [
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" rx="8" fill="#F8FAFC" fill-opacity="0.74"/>',
        _legend([('CA TTC', '#30CF75', 'rect'), ('Recouvrement (%)', '#F3727D', 'line')], pad_l, 22),
    ]

    for i in range(5):
        frac = i / 4
        y = pad_t + ph * (1 - frac)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w-pad_r}" y2="{y:.1f}" stroke="#E2E8F0" stroke-dasharray="3 3"/>')
        parts.append(f'<text x="{pad_l-8}" y="{y+4:.1f}" text-anchor="end" font-size="10" fill="#64748B">{_fmt_num(max_rev * frac)}</text>')
        parts.append(f'<text x="{w-pad_r+6}" y="{y+4:.1f}" font-size="10" fill="#F3727D">{int(round(max_pct * frac))}%</text>')

    n = len(months)
    slot = pw / n
    bw = min(34.0, slot * 0.54)
    line_pts = []
    for i, m in enumerate(months):
        cx = pad_l + slot * (i + 0.5)
        bh = (m['revenue_ttc'] / max_rev) * ph
        by = pad_t + ph - bh
        parts.append(f'<rect x="{cx-bw/2:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{max(2.0, bh):.1f}" rx="4.5" fill="#30CF75" fill-opacity="0.86"><title>{escape(m["month"])} · CA: {_fmt_num(m["revenue_ttc"])}</title></rect>')
        py = pad_t + ph * (1.0 - min(max_pct, m['collection_rate']) / max_pct)
        line_pts.append((cx, py, m))
        parts.append(f'<text x="{cx:.1f}" y="{h-16}" text-anchor="middle" font-size="10" fill="#475569">{escape(_fmt_month(m["month"]))}</text>')

    smooth_d = _smooth_path([(x, y) for x, y, _ in line_pts])
    parts.append(f'<path d="{smooth_d}" fill="none" stroke="#F3727D" stroke-width="2.8" stroke-linecap="round"/>')
    for x, y, m in line_pts:
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="#FFFFFF" stroke="#F3727D" stroke-width="2.2"/>'
            f'<text x="{x:.1f}" y="{y-8:.1f}" text-anchor="middle" font-size="9" font-weight="700" fill="#E11D48">{m["collection_rate"]:.0f}%</text>'
        )
    return _svg_wrap(w, h, ''.join(parts))


def _render_area_line(months):
    w, h = 640, 310
    pad_l, pad_r, pad_t, pad_b = 58, 22, 36, 42
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    if not months:
        return _svg_wrap(w, h, '<text x="320" y="155" text-anchor="middle" fill="#64748B">Aucune donnée</text>')

    max_v = _nice_max(max(m['cum_cash'] for m in months) * 1.15)
    min_v = min(0.0, min(m['cum_cash'] for m in months) * 1.15)
    span = (max_v - min_v) or 1.0
    parts = [
        f'<rect x="{pad_l}" y="{pad_t}" width="{pw}" height="{ph}" rx="8" fill="#F8FAFC" fill-opacity="0.74"/>',
        _legend([('Trésorerie Cumulée Nette', '#0BC3E2', 'line')], pad_l, 20),
    ]

    for i in range(5):
        val = min_v + span * (i / 4)
        y = pad_t + ph * (1 - (val - min_v) / span)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w-pad_r}" y2="{y:.1f}" stroke="#E2E8F0" stroke-dasharray="3 3"/>')
        parts.append(f'<text x="{pad_l-8}" y="{y+4:.1f}" text-anchor="end" font-size="10" fill="#64748B">{_fmt_num(val)}</text>')

    n = len(months)
    pts = [
        (pad_l + (pw * i / max(1, n - 1)) if n > 1 else pad_l + pw / 2,
         pad_t + ph * (1 - (months[i]['cum_cash'] - min_v) / span))
        for i in range(n)
    ]
    base_y = pad_t + ph * (1 - (0.0 - min_v) / span)
    smooth_c = _smooth_path(pts)
    area = f'{smooth_c} L {pts[-1][0]:.1f},{base_y:.1f} L {pts[0][0]:.1f},{base_y:.1f} Z'
    parts.append(f'<path d="{area}" fill="url(#pulseCyanGrad)"/>')
    parts.append(f'<path d="{smooth_c}" fill="none" stroke="#0BC3E2" stroke-width="3" stroke-linecap="round"/>')
    for i, (x, y) in enumerate(pts):
        m = months[i]
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="#FFFFFF" stroke="#0BC3E2" stroke-width="2.4"><title>{escape(m["month"])}: {_fmt_num(m["cum_cash"])}</title></circle>'
            f'<text x="{x:.1f}" y="{y-9:.1f}" text-anchor="middle" font-size="9" font-weight="700" fill="#0891B2">{_fmt_num(m["cum_cash"])}</text>'
            f'<text x="{x:.1f}" y="{h-16}" text-anchor="middle" font-size="10" fill="#475569">{escape(_fmt_month(m["month"]))}</text>'
        )
    return _svg_wrap(w, h, ''.join(parts))


def _render_pareto(families):
    w, h = 640, 315
    pad_l, pad_r, pad_t, pad_b = 58, 44, 38, 48
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
    items = families[:8]
    if not items:
        return _svg_wrap(w, h, '<text x="320" y="155" text-anchor="middle" fill="#64748B">Aucune famille</text>')

    max_v = _nice_max(max(f['rev'] for f in items) * 1.15)
    parts = [_legend([('CA Famille', '#059669', 'rect'), ('Cumul % (Pareto)', '#E11D48', 'line')], pad_l, 20)]

    for i in range(5):
        frac = i / 4
        y = pad_t + ph * (1 - frac)
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{w-pad_r}" y2="{y:.1f}" stroke="#E2E8F0" stroke-dasharray="3 3"/>')
        parts.append(f'<text x="{pad_l-8}" y="{y+4:.1f}" text-anchor="end" font-size="10" fill="#64748B">{_fmt_num(max_v * frac)}</text>')
        parts.append(f'<text x="{w-pad_r+6}" y="{y+4:.1f}" font-size="10" fill="#E11D48">{int(round(100 * frac))}%</text>')

    # 80% Pareto threshold line
    y80 = pad_t + ph * 0.2
    parts.append(f'<line x1="{pad_l}" y1="{y80:.1f}" x2="{w-pad_r}" y2="{y80:.1f}" stroke="#D97706" stroke-dasharray="5 3"/>')

    n = len(items)
    slot = pw / n
    bw = min(38.0, slot * 0.56)
    line_pts = []
    for i, f in enumerate(items):
        cx = pad_l + slot * (i + 0.5)
        bh = (f['rev'] / max_v) * ph
        by = pad_t + ph - bh
        parts.append(f'<rect x="{cx-bw/2:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{max(2.0, bh):.1f}" rx="3.5" fill="#059669" fill-opacity="0.86"><title>{escape(f["name"])}: {_fmt_num(f["rev"])}</title></rect>')
        py = pad_t + ph * (1.0 - min(100.0, f.get('cum_pct', 0.0)) / 100.0)
        line_pts.append((cx, py, f))
        parts.append(f'<text x="{cx:.1f}" y="{h-16}" text-anchor="middle" font-size="9.5" fill="#475569">{escape(_trunc(f["name"], 11))}</text>')

    parts.append('<polyline fill="none" stroke="#E11D48" stroke-width="2.6" points="' + ' '.join(f'{x:.1f},{y:.1f}' for x, y, _ in line_pts) + '"/>')
    for x, y, f in line_pts:
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.8" fill="#FFFFFF" stroke="#E11D48" stroke-width="2.2"/>'
            f'<text x="{x:.1f}" y="{y-8:.1f}" text-anchor="middle" font-size="9" font-weight="700" fill="#BE123C">{f.get("cum_pct", 0):.0f}%</text>'
        )
    return _svg_wrap(w, h, ''.join(parts))


def render_bi_svg(chart_id: str, kpis: dict) -> str:
    months = kpis.get('months', [])
    families = kpis.get('families', [])
    geo_points = kpis.get('geo_points', [])
    top_products = kpis.get('top_products', [])
    top_customers = kpis.get('top_customers', [])
    caisse_io = kpis.get('caisse_io', [])
    audit_counts = kpis.get('audit_counts', {})

    if chart_id == 'p01_rev_vs_pay':
        return _render_dual_line(months)
    if chart_id == 'p01_cash_io':
        return _render_grouped_bars(
            [_fmt_month(m['month']) for m in months],
            [m['inflows'] for m in months],
            [m['outflows'] for m in months],
            'Encaissements', '#30CF75', 'Décaissements', '#374649',
        )
    if chart_id == 'p01_top8_prods':
        return _render_hbar(
            [{'label': p['name'], 'val': p['rev'], 'color': '#30CF75'} for p in top_products[:8]]
        )
    if chart_id in ('p01_france_map', 'p03_france_map'):
        return _render_france_map(geo_points)
    if chart_id == 'p01_families_donut':
        return _render_donut(families, kpis.get('total_rev_ttc', 0.0))
    if chart_id == 'p05_waterfall':
        return _render_waterfall(months)
    if chart_id == 'p05_collection_combo':
        return _render_collection_combo(months)
    if chart_id == 'p04_caisse_io':
        return _render_grouped_bars(
            [c['caisse'] for c in caisse_io[:7]],
            [c['inflows'] for c in caisse_io[:7]],
            [c['outflows'] for c in caisse_io[:7]],
            'Entrées', '#059669', 'Sorties', '#E11D48',
        )
    if chart_id == 'p04_cash_trend':
        return _render_area_line(months)
    if chart_id == 'p04_audit_rules':
        color_map = {
            'Annulé / Supprimé': '#E11D48',
            'Montant Élevé (>= 5 000)': '#D97706',
            'Micro-mouvement (< 1)': '#0891B2',
        }
        items = [
            {'label': k, 'val': v, 'color': color_map.get(k, '#64748B')}
            for k, v in sorted(audit_counts.items(), key=lambda kv: -kv[1])
            if k != 'Normal' and v > 0
        ]
        return _render_hbar(items, value_is_int=True, empty_msg='Aucune anomalie de trésorerie active')
    if chart_id == 'p02_top10_rev':
        return _render_hbar(
            [{'label': p['name'], 'val': p['rev'], 'color': '#30CF75'} for p in top_products[:10]]
        )
    if chart_id == 'p02_families_bar':
        return _render_hbar(
            [{'label': f['name'], 'val': f['rev'], 'color': f.get('color') or '#0BC3E2'} for f in families[:8]]
        )
    if chart_id == 'p02_pareto':
        return _render_pareto(families)
    if chart_id == 'p03_top10_cust':
        return _render_hbar(
            [{'label': f"{c['name']} ({c['ville']})", 'val': c['rev'], 'color': '#0BC3E2'} for c in top_customers[:10]]
        )
    if chart_id == 'p03_city_bar':
        return _render_hbar(
            [{'label': f"{g['ville']} ({g['clients']} cl.)", 'val': g['rev_ttc'], 'color': '#30CF75'} for g in geo_points[:8]]
        )

    return _svg_wrap(480, 200, f'<text x="240" y="100" text-anchor="middle" fill="#64748B">Visuel BI inconnu : {escape(chart_id)}</text>')
