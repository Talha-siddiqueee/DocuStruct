"""Editorial SVG data visualizations for DocuStruct UI sections.

All charts are rendered deterministically in pure Python + SVG using DocuStruct's
warm-paper/ink/terracotta palette so they require zero external JS/CDN assets.
"""

from __future__ import annotations

import html
import math
from typing import Any, Dict, List, Sequence, Tuple


PALETTE = (
    "#E8472B",  # terracotta accent
    "#16140F",  # ink
    "#2F6B4F",  # forest ok
    "#3B5B92",  # slate blue
    "#D99B00",  # ochre
    "#7B3E8C",  # plum
    "#6E6859",  # muted stone
)


def _esc(val: Any) -> str:
    return html.escape(str(val), quote=True)


def donut_chart_svg(counts: Dict[str, int], *, center_label: str = "TOTAL") -> str:
    """Render an editorial SVG donut chart with legend and hover tooltips."""
    clean = [(k, int(v)) for k, v in counts.items() if int(v) > 0]
    if not clean:
        return '<div class="card-box">No categorical distribution data available yet.</div>'

    total = sum(v for _, v in clean)
    cx, cy, r = 95.0, 95.0, 66.0
    circumference = 2.0 * math.pi * r
    offset = 0.0
    arcs: List[str] = []
    legend: List[str] = []

    for idx, (label, val) in enumerate(sorted(clean, key=lambda kv: kv[1], reverse=True)):
        color = PALETTE[idx % len(PALETTE)]
        frac = val / max(1, total)
        dash = frac * circumference
        arcs.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" '
            f'stroke-width="24" stroke-dasharray="{dash:.2f} {circumference:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {cx} {cy})">'
            f'<title>{_esc(label)}: {val} ({frac * 100:.1f}%)</title></circle>'
        )
        offset += dash
        nice = label.replace("_", " ")
        legend.append(
            f'<div style="display:flex;align-items:center;gap:8px;margin-bottom:5px;font-size:12px;">'
            f'<span style="width:10px;height:10px;border-radius:2px;background:{color};display:inline-block;flex-shrink:0;"></span>'
            f'<span style="flex:1;color:#16140F;">{_esc(nice)}</span>'
            f'<span style="font-family:var(--mono);color:#6E6859;">{val} ({frac * 100:.0f}%)</span>'
            f'</div>'
        )

    return (
        '<div class="card-box" style="display:flex;align-items:center;gap:18px;flex-wrap:wrap;">'
        '<svg width="190" height="190" viewBox="0 0 190 190" role="img" aria-label="Distribution donut chart">'
        '<circle cx="95" cy="95" r="66" fill="none" stroke="#E9E2D0" stroke-width="24"/>'
        f'{"".join(arcs)}'
        f'<text x="{cx}" y="{cy - 4}" text-anchor="middle" font-family="Bricolage Grotesque, sans-serif" font-size="24" font-weight="700" fill="#16140F">{total}</text>'
        f'<text x="{cx}" y="{cy + 14}" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="9" letter-spacing="1.4" fill="#6E6859">{_esc(center_label)}</text>'
        '</svg>'
        f'<div style="flex:1;min-width:150px;">{"".join(legend[:7])}</div>'
        '</div>'
    )


def horizontal_bar_chart_svg(
    items: Sequence[Tuple[str, float, str]],
    *,
    bar_color: str = "#E8472B",
    empty_msg: str = "No metric values recorded.",
) -> str:
    """Render a crisp horizontal SVG bar chart for counts or scores."""
    valid = [(lbl, float(val), disp) for lbl, val, disp in items if float(val) > 0]
    if not valid:
        return f'<div class="card-box">{_esc(empty_msg)}</div>'

    max_v = max(v for _, v, _ in valid) or 1.0
    row_h = 28
    pad_top = 10
    w = 520
    h = pad_top + len(valid) * row_h + 8
    label_w = 155
    bar_area_w = 275

    rows_svg: List[str] = []
    for idx, (lbl, val, disp) in enumerate(valid):
        y = pad_top + idx * row_h
        bw = max(4.0, (val / max_v) * bar_area_w)
        short_lbl = lbl if len(lbl) <= 22 else lbl[:20] + "…"
        rows_svg.append(
            f'<g>'
            f'<text x="{label_w - 8}" y="{y + 16}" text-anchor="end" font-family="IBM Plex Sans, sans-serif" font-size="11.5" fill="#16140F">{_esc(short_lbl)}</text>'
            f'<rect x="{label_w}" y="{y + 5}" width="{bar_area_w}" height="14" rx="3" fill="#E9E2D0"/>'
            f'<rect x="{label_w}" y="{y + 5}" width="{bw:.1f}" height="14" rx="3" fill="{bar_color}">'
            f'<title>{_esc(lbl)}: {_esc(disp)}</title></rect>'
            f'<text x="{label_w + bar_area_w + 8}" y="{y + 16}" font-family="IBM Plex Mono, monospace" font-size="11" fill="#4A453B">{_esc(disp)}</text>'
            f'</g>'
        )

    return (
        f'<div class="card-box"><svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;" role="img" aria-label="Horizontal bar chart">'
        f'{"".join(rows_svg)}</svg></div>'
    )


def radar_chart_svg(axes: Sequence[Tuple[str, float]]) -> str:
    """Render a 4-axis (or N-axis) radar polygon chart in [0, 1]."""
    if len(axes) < 3:
        return '<div class="card-box">Insufficient dimensions for radar visualization.</div>'

    w, h = 340, 270
    cx, cy, max_r = 170.0, 138.0, 86.0
    n = len(axes)

    rings = []
    for frac in (0.25, 0.5, 0.75, 1.0):
        pts = []
        for i in range(n):
            ang = (2.0 * math.pi * i / n) - math.pi / 2.0
            pts.append(f"{cx + max_r * frac * math.cos(ang):.1f},{cy + max_r * frac * math.sin(ang):.1f}")
        rings.append(f'<polygon points="{" ".join(pts)}" fill="none" stroke="#16140F" stroke-opacity="0.14" stroke-width="1"/>')

    spokes = []
    poly_pts = []
    dots = []
    labels = []
    for i, (name, raw_val) in enumerate(axes):
        val = min(1.0, max(0.0, float(raw_val)))
        ang = (2.0 * math.pi * i / n) - math.pi / 2.0
        ox, oy = cx + max_r * math.cos(ang), cy + max_r * math.sin(ang)
        spokes.append(f'<line x1="{cx}" y1="{cy}" x2="{ox:.1f}" y2="{oy:.1f}" stroke="#16140F" stroke-opacity="0.18" stroke-width="1"/>')

        px, py = cx + max_r * val * math.cos(ang), cy + max_r * val * math.sin(ang)
        poly_pts.append(f"{px:.1f},{py:.1f}")
        dots.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.2" fill="#E8472B" stroke="#16140F" stroke-width="1.3">'
            f'<title>{_esc(name)}: {val:.3f}</title></circle>'
        )
        lx, ly = cx + (max_r + 24) * math.cos(ang), cy + (max_r + 18) * math.sin(ang)
        anchor = "middle" if abs(math.cos(ang)) < 0.2 else ("start" if math.cos(ang) > 0 else "end")
        labels.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" font-family="IBM Plex Mono, monospace" font-size="10" font-weight="600" fill="#16140F">'
            f'{_esc(name)} ({val:.2f})</text>'
        )

    return (
        f'<div class="card-box"><svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;" role="img" aria-label="Fidelity radar chart">'
        f'{"".join(rings)}{"".join(spokes)}'
        f'<polygon points="{" ".join(poly_pts)}" fill="#E8472B" fill-opacity="0.22" stroke="#E8472B" stroke-width="2"/>'
        f'{"".join(dots)}{"".join(labels)}</svg></div>'
    )


def stacked_strip_svg(segments: Sequence[Tuple[str, float, str]]) -> str:
    """Render a proportional stacked horizontal strip with legend."""
    clean = [(lbl, max(0.0, float(val)), color) for lbl, val, color in segments if float(val) > 0]
    total = sum(v for _, v, _ in clean)
    if total <= 0:
        return '<div class="card-box">No proportional data available.</div>'

    w, bar_h = 520, 22
    x = 0.0
    rects = []
    leg = []
    for lbl, val, color in clean:
        frac = val / total
        seg_w = frac * w
        rects.append(
            f'<rect x="{x:.1f}" y="2" width="{max(2.0, seg_w):.1f}" height="{bar_h}" fill="{color}">'
            f'<title>{_esc(lbl)}: {frac * 100:.1f}%</title></rect>'
        )
        x += seg_w
        leg.append(
            f'<span style="display:inline-flex;align-items:center;gap:5px;margin-right:12px;font-size:11.5px;">'
            f'<i style="width:9px;height:9px;border-radius:2px;background:{color};display:inline-block;"></i>'
            f'{_esc(lbl)} <b style="font-family:var(--mono);">{frac * 100:.1f}%</b></span>'
        )

    return (
        f'<div class="card-box">'
        f'<svg viewBox="0 0 {w} 26" style="width:100%;height:24px;border-radius:4px;overflow:hidden;" role="img" aria-label="Proportional breakdown">{"".join(rects)}</svg>'
        f'<div style="margin-top:8px;display:flex;flex-wrap:wrap;gap:4px 0;">{"".join(leg)}</div>'
        f'</div>'
    )


def polarity_gauge_svg(polarity: float, subjectivity: float) -> str:
    """Render a diverging [-1, +1] sentiment polarity gauge and subjectivity meter."""
    pol = min(1.0, max(-1.0, float(polarity)))
    sub = min(1.0, max(0.0, float(subjectivity)))
    w, h = 440, 86
    track_x, track_w = 30.0, 380.0
    mid_x = track_x + track_w / 2.0
    marker_x = mid_x + pol * (track_w / 2.0)
    fill_x = min(mid_x, marker_x)
    fill_w = abs(marker_x - mid_x)
    pol_color = "#2F6B4F" if pol >= 0.15 else ("#E8472B" if pol <= -0.15 else "#D99B00")

    return (
        f'<div class="card-box"><svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;" role="img" aria-label="Sentiment polarity gauge">'
        f'<text x="{track_x}" y="14" font-family="IBM Plex Mono, monospace" font-size="10" fill="#6E6859">NEGATIVE (-1)</text>'
        f'<text x="{mid_x}" y="14" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="10" fill="#16140F">NEUTRAL (0)</text>'
        f'<text x="{track_x + track_w}" y="14" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="10" fill="#6E6859">POSITIVE (+1)</text>'
        f'<rect x="{track_x}" y="22" width="{track_w}" height="12" rx="6" fill="#E9E2D0"/>'
        f'<rect x="{fill_x:.1f}" y="22" width="{max(3.0, fill_w):.1f}" height="12" rx="4" fill="{pol_color}"/>'
        f'<line x1="{mid_x}" y1="19" x2="{mid_x}" y2="37" stroke="#16140F" stroke-width="1.4"/>'
        f'<circle cx="{marker_x:.1f}" cy="28" r="6" fill="{pol_color}" stroke="#16140F" stroke-width="1.5"/>'
        f'<text x="{track_x}" y="58" font-family="IBM Plex Mono, monospace" font-size="10.5" fill="#16140F">SUBJECTIVITY ({sub:.2f})</text>'
        f'<rect x="{track_x}" y="64" width="{track_w}" height="9" rx="4.5" fill="#E9E2D0"/>'
        f'<rect x="{track_x}" y="64" width="{max(3.0, sub * track_w):.1f}" height="9" rx="4.5" fill="#3B5B92"/>'
        f'</svg></div>'
    )


def box_whisker_svg(col_name: str, profile: Dict[str, Any]) -> str:
    """Render a compact min/Q25/median/Q75/max + mean box-and-whisker plot for a numeric column."""
    lo = float(profile.get("min", 0.0))
    hi = float(profile.get("max", 0.0))
    q25 = float(profile.get("q25", lo))
    med = float(profile.get("median", (lo + hi) / 2.0))
    q75 = float(profile.get("q75", hi))
    mean = float(profile.get("mean", med))
    span = max(hi - lo, 1e-9)

    x0, x1 = 28.0, 352.0
    scale = lambda v: x0 + ((v - lo) / span) * (x1 - x0)

    sx_min, sx_q25, sx_med, sx_q75, sx_max, sx_mean = (
        scale(lo), scale(q25), scale(med), scale(q75), scale(hi), scale(mean)
    )
    box_w = max(4.0, sx_q75 - sx_q25)

    return (
        f'<div class="card-box" style="padding:10px 14px;">'
        f'<div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:4px;">'
        f'<b>{_esc(col_name)}</b>'
        f'<span style="font-family:var(--mono);color:#6E6859;">mean={mean:.2f} · med={med:.2f} · std={profile.get("std", 0):.2f}</span>'
        f'</div>'
        f'<svg viewBox="0 0 380 46" style="width:100%;height:42px;" role="img" aria-label="Box plot for {_esc(col_name)}">'
        f'<line x1="{sx_min:.1f}" y1="18" x2="{sx_max:.1f}" y2="18" stroke="#16140F" stroke-width="1.5"/>'
        f'<line x1="{sx_min:.1f}" y1="11" x2="{sx_min:.1f}" y2="25" stroke="#16140F" stroke-width="1.5"/>'
        f'<line x1="{sx_max:.1f}" y1="11" x2="{sx_max:.1f}" y2="25" stroke="#16140F" stroke-width="1.5"/>'
        f'<rect x="{sx_q25:.1f}" y="8" width="{box_w:.1f}" height="20" rx="2" fill="#F5D547" stroke="#16140F" stroke-width="1.5"/>'
        f'<line x1="{sx_med:.1f}" y1="8" x2="{sx_med:.1f}" y2="28" stroke="#E8472B" stroke-width="2.4"/>'
        f'<circle cx="{sx_mean:.1f}" cy="18" r="3.2" fill="#3B5B92" stroke="#FAF7EF" stroke-width="1"/>'
        f'<text x="{x0}" y="41" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">{lo:.2f}</text>'
        f'<text x="{x1}" y="41" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">{hi:.2f}</text>'
        f'</svg></div>'
    )


def chunk_histogram_svg(chunks: Sequence[Dict[str, Any]], target_tokens: int = 220) -> str:
    """Render a vertical bar chart of RAG chunk token sizes vs target token budget."""
    shown = list(chunks[:36])
    if not shown:
        return '<div class="card-box">No semantic chunks generated.</div>'

    w, h = 640, 170
    pad_l, pad_r, pad_t, pad_b = 38, 16, 16, 28
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    max_tok = max([int(c.get("estimated_tokens", 1)) for c in shown] + [target_tokens, 20])
    step = plot_w / len(shown)
    bw = max(4.0, step * 0.72)

    bars = []
    for i, chk in enumerate(shown):
        tok = int(chk.get("estimated_tokens", 1))
        bh = max(3.0, (tok / max_tok) * plot_h)
        bx = pad_l + i * step + (step - bw) / 2.0
        by = pad_t + plot_h - bh
        ctype = chk.get("chunk_type", "prose")
        color = "#2F6B4F" if ctype == "table" else "#E8472B"
        bars.append(
            f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{color}">'
            f'<title>{_esc(chk.get("chunk_id"))} ({ctype}): {tok} tokens</title></rect>'
        )

    ty = pad_t + plot_h - (target_tokens / max_tok) * plot_h
    return (
        f'<div class="card-box">'
        f'<svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;" role="img" aria-label="RAG chunk token distribution">'
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#16140F" stroke-opacity="0.35"/>'
        f'<line x1="{pad_l}" y1="{ty:.1f}" x2="{w - pad_r}" y2="{ty:.1f}" stroke="#3B5B92" stroke-width="1.4" stroke-dasharray="4 4"/>'
        f'<text x="{w - pad_r}" y="{max(12.0, ty - 4):.1f}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#3B5B92">target {target_tokens} tok</text>'
        f'<text x="{pad_l - 6}" y="{pad_t + 8}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">{max_tok}</text>'
        f'<text x="{pad_l - 6}" y="{pad_t + plot_h}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">0</text>'
        f'{"".join(bars)}'
        f'<text x="{pad_l}" y="{h - 6}" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">Chunks 1–{len(shown)} (red = prose, green = table)</text>'
        f'</svg></div>'
    )


def corpus_scatter_svg(docs: Sequence[Dict[str, Any]]) -> str:
    """Plot Extraction Fidelity Score (y) vs Processing Time ms (x) across documents."""
    if not docs:
        return '<div class="card-box">No corpus filings available to plot.</div>'

    w, h = 540, 210
    pad_l, pad_r, pad_t, pad_b = 46, 18, 18, 32
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    times = [max(0.1, float(d.get("processing_time_ms", d.get("time_ms", 1.0)))) for d in docs]
    max_t = max(times) * 1.1 or 10.0

    grade_colors = {"A": "#2F6B4F", "B": "#3B5B92", "C": "#D99B00", "D": "#E8472B"}
    dots = []
    for d, tm in zip(docs, times):
        fid = min(1.0, max(0.0, float(d.get("fidelity_score", 0.0))))
        x = pad_l + (tm / max_t) * plot_w
        y = pad_t + (1.0 - fid) * plot_h
        grade = d.get("fidelity_grade", "B")
        col = grade_colors.get(grade, "#E8472B")
        dots.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="{col}" fill-opacity="0.85" stroke="#16140F" stroke-width="1.3">'
            f'<title>{_esc(d.get("file_name"))}: fidelity {fid:.3f} (Grade {grade}) · {tm:.1f} ms</title></circle>'
        )

    return (
        f'<div class="card-box">'
        f'<svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;" role="img" aria-label="Fidelity vs latency scatter plot">'
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#16140F" stroke-opacity="0.35"/>'
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#16140F" stroke-opacity="0.35"/>'
        f'<text x="{pad_l - 6}" y="{pad_t + 8}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">1.0</text>'
        f'<text x="{pad_l - 6}" y="{pad_t + plot_h}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">0.0</text>'
        f'<text x="{w - pad_r}" y="{h - 6}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">Latency (max {max_t:.0f} ms) →</text>'
        f'<text x="{pad_l}" y="{h - 6}" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">Grade: A(green) · B(blue) · C(ochre) · D(red)</text>'
        f'{"".join(dots)}</svg></div>'
    )


def cluster_bubble_svg(clustering: Dict[str, Any]) -> str:
    """Render Spherical K-Means clusters as connected hub bubbles with document satellites."""
    clusters = clustering.get("clusters", [])
    if not clusters:
        return '<div class="card-box">No topic clusters available yet.</div>'

    w, h = 680, 260
    n = len(clusters)
    step = w / max(1, n)
    elems: List[str] = []

    for idx, cl in enumerate(clusters):
        cx = step * (idx + 0.5)
        cy = h / 2.0 - 10.0
        color = PALETTE[idx % len(PALETTE)]
        hub_r = min(38.0, 20.0 + 3.5 * cl.get("size", 1))
        docs = cl.get("documents", [])[:8]

        for d_i, doc_m in enumerate(docs):
            ang = (2.0 * math.pi * d_i / max(1, len(docs))) - math.pi / 2.0
            dist = hub_r + 28.0
            dx = cx + dist * math.cos(ang)
            dy = cy + dist * math.sin(ang)
            elems.append(
                f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{dx:.1f}" y2="{dy:.1f}" stroke="{color}" stroke-opacity="0.45" stroke-width="1.4"/>'
                f'<circle cx="{dx:.1f}" cy="{dy:.1f}" r="5.5" fill="#FAF7EF" stroke="{color}" stroke-width="1.8">'
                f'<title>{_esc(doc_m.get("file_name"))} (sim={doc_m.get("centroid_similarity")})</title></circle>'
            )

        lbl = cl.get("label", f"cluster_{idx}")
        short_lbl = lbl if len(lbl) <= 24 else lbl[:22] + "…"
        elems.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{hub_r:.1f}" fill="{color}" stroke="#16140F" stroke-width="1.6"/>'
            f'<text x="{cx:.1f}" y="{cy + 4:.1f}" text-anchor="middle" font-family="Bricolage Grotesque, sans-serif" font-size="14" font-weight="700" fill="#FAF7EF">C{cl.get("cluster_id")} ({cl.get("size")})</text>'
            f'<text x="{cx:.1f}" y="{h - 14}" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="10" fill="#16140F">{_esc(short_lbl)}</text>'
        )

    return (
        f'<div class="graph-box"><svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;" role="img" aria-label="Topic cluster map">'
        f'{"".join(elems)}</svg></div>'
    )


def line_area_chart_svg(
    points: Sequence[Tuple[str, float]],
    *,
    y_label: str = "Value",
    line_color: str = "#E8472B",
    y_min: float | None = None,
    y_max: float | None = None,
) -> str:
    """Render a smooth trend line + shaded area chart with point markers."""
    if not points:
        return '<div class="card-box">No sequential trend data available.</div>'

    w, h = 580, 210
    pad_l, pad_r, pad_t, pad_b = 48, 20, 20, 36
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    vals = [float(v) for _, v in points]
    lo = min(vals) if y_min is None else float(y_min)
    hi = max(vals) if y_max is None else float(y_max)
    if abs(hi - lo) < 1e-9:
        hi = lo + 1.0

    coords: List[Tuple[float, float, str, float]] = []
    n = len(points)
    for i, (lbl, v) in enumerate(points):
        fv = float(v)
        x = pad_l + (plot_w * 0.5 if n == 1 else (i / (n - 1)) * plot_w)
        y = pad_t + (1.0 - (fv - lo) / (hi - lo)) * plot_h
        coords.append((x, y, lbl, fv))

    line_d = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y, _, _) in enumerate(coords))
    area_d = f"{line_d} L{coords[-1][0]:.1f},{pad_t + plot_h:.1f} L{coords[0][0]:.1f},{pad_t + plot_h:.1f} Z"

    dots = []
    x_labels = []
    step_lbl = max(1, n // 6)
    for i, (x, y, lbl, fv) in enumerate(coords):
        dots.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="{line_color}" stroke="#FAF7EF" stroke-width="1.4">'
            f'<title>{_esc(lbl)}: {fv:.3f}</title></circle>'
        )
        if i % step_lbl == 0 or i == n - 1:
            short = lbl if len(lbl) <= 10 else lbl[:9] + "…"
            x_labels.append(
                f'<text x="{x:.1f}" y="{h - 10}" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="9" fill="#6E6859">{_esc(short)}</text>'
            )

    return (
        f'<div class="card-box">'
        f'<svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;" role="img" aria-label="Trend area chart">'
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#16140F" stroke-opacity="0.3"/>'
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#16140F" stroke-opacity="0.3"/>'
        f'<path d="{area_d}" fill="{line_color}" fill-opacity="0.16"/>'
        f'<path d="{line_d}" fill="none" stroke="{line_color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>'
        f'{"".join(dots)}{"".join(x_labels)}'
        f'<text x="{pad_l - 6}" y="{pad_t + 8}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">{hi:.2f}</text>'
        f'<text x="{pad_l - 6}" y="{pad_t + plot_h}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">{lo:.2f}</text>'
        f'<text x="{pad_l + 6}" y="{pad_t + 10}" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#4A453B">{_esc(y_label)}</text>'
        f'</svg></div>'
    )


def grouped_bar_chart_svg(
    categories: Sequence[str],
    series: Sequence[Tuple[str, Sequence[float], str]],
) -> str:
    """Render a multi-series vertical grouped bar chart with legend."""
    if not categories or not series:
        return '<div class="card-box">No multi-series comparison data available.</div>'

    n_cat = len(categories)
    n_ser = len(series)
    w, h = 620, 225
    pad_l, pad_r, pad_t, pad_b = 42, 16, 20, 44
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    all_vals = [float(v) for _, vals, _ in series for v in vals]
    max_v = max(all_vals) if all_vals else 1.0
    if max_v <= 0:
        max_v = 1.0

    group_w = plot_w / max(1, n_cat)
    inner_w = group_w * 0.74
    bar_w = max(4.0, inner_w / max(1, n_ser))

    rects = []
    x_lbls = []
    for c_i, cat in enumerate(categories):
        gx = pad_l + c_i * group_w + (group_w - inner_w) / 2.0
        for s_i, (s_name, vals, color) in enumerate(series):
            val = float(vals[c_i]) if c_i < len(vals) else 0.0
            bh = max(2.0, (val / max_v) * plot_h) if val > 0 else 0.0
            bx = gx + s_i * bar_w
            by = pad_t + plot_h - bh
            if bh > 0:
                rects.append(
                    f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(3.0, bar_w - 1.5):.1f}" height="{bh:.1f}" rx="2" fill="{color}">'
                    f'<title>{_esc(cat)} · {_esc(s_name)}: {val:g}</title></rect>'
                )
        short = cat if len(cat) <= 11 else cat[:10] + "…"
        x_lbls.append(
            f'<text x="{pad_l + (c_i + 0.5) * group_w:.1f}" y="{pad_t + plot_h + 15}" text-anchor="middle" '
            f'font-family="IBM Plex Mono, monospace" font-size="9" fill="#16140F">{_esc(short)}</text>'
        )

    leg = "".join(
        f'<span style="display:inline-flex;align-items:center;gap:5px;margin-right:14px;font-size:11.5px;">'
        f'<i style="width:9px;height:9px;border-radius:2px;background:{col};display:inline-block;"></i>{_esc(nm)}</span>'
        for nm, _, col in series
    )

    return (
        f'<div class="card-box">'
        f'<svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;" role="img" aria-label="Grouped bar chart">'
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#16140F" stroke-opacity="0.3"/>'
        f'<text x="{pad_l - 6}" y="{pad_t + 8}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">{max_v:g}</text>'
        f'<text x="{pad_l - 6}" y="{pad_t + plot_h}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">0</text>'
        f'{"".join(rects)}{"".join(x_lbls)}'
        f'</svg>'
        f'<div style="margin-top:6px;">{leg}</div>'
        f'</div>'
    )


def heatmap_matrix_svg(labels: Sequence[str], matrix: Sequence[Sequence[float]]) -> str:
    """Render an N x N similarity or correlation heatmap matrix in [0, 1]."""
    n = len(labels)
    if n == 0 or not matrix:
        return '<div class="card-box">Need at least 2 documents to render similarity heatmap.</div>'

    cell = min(44, max(24, int(280 / max(1, n))))
    pad_l = 120
    pad_t = 70
    w = pad_l + n * cell + 20
    h = pad_t + n * cell + 20

    cells = []
    hdrs = []
    for i, lbl in enumerate(labels):
        short = lbl if len(lbl) <= 14 else lbl[:12] + "…"
        hdrs.append(
            f'<text x="{pad_l - 6}" y="{pad_t + i * cell + cell * 0.65:.1f}" text-anchor="end" '
            f'font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#16140F">{_esc(short)}</text>'
            f'<text x="{pad_l + i * cell + cell * 0.5:.1f}" y="{pad_t - 6}" text-anchor="start" '
            f'transform="rotate(-35 {pad_l + i * cell + cell * 0.5:.1f} {pad_t - 6})" '
            f'font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#16140F">{_esc(short)}</text>'
        )
        for j in range(n):
            val = min(1.0, max(0.0, float(matrix[i][j])))
            # Interpolate warm paper (#FAF7EF) to terracotta (#E8472B)
            r = int(250 + (232 - 250) * val)
            g = int(247 + (71 - 247) * val)
            b = int(239 + (43 - 239) * val)
            txt_col = "#FAF7EF" if val >= 0.58 else "#16140F"
            cells.append(
                f'<rect x="{pad_l + j * cell}" y="{pad_t + i * cell}" width="{cell - 2}" height="{cell - 2}" rx="3" fill="rgb({r},{g},{b})">'
                f'<title>{_esc(lbl)} × {_esc(labels[j])}: {val:.3f}</title></rect>'
                f'<text x="{pad_l + j * cell + (cell - 2) / 2:.1f}" y="{pad_t + i * cell + (cell + 6) / 2:.1f}" '
                f'text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="8.5" fill="{txt_col}">{val:.2f}</text>'
            )

    return (
        f'<div class="card-box"><svg viewBox="0 0 {w} {h}" style="width:100%;max-width:620px;height:auto;" role="img" aria-label="Similarity heatmap">'
        f'{"".join(hdrs)}{"".join(cells)}</svg></div>'
    )


def lollipop_chart_svg(items: Sequence[Tuple[str, float, str]], *, color: str = "#E8472B") -> str:
    """Render a horizontal lollipop stem-and-dot chart for ranked keyphrases or weights."""
    valid = [(lbl, float(v), disp) for lbl, v, disp in items if float(v) > 0]
    if not valid:
        return '<div class="card-box">No ranked values to display.</div>'

    max_v = max(v for _, v, _ in valid) or 1.0
    row_h = 26
    w = 520
    h = 16 + len(valid) * row_h
    label_w = 165
    track_w = 260

    elems = []
    for idx, (lbl, val, disp) in enumerate(valid):
        y = 12 + idx * row_h + 10
        x_end = label_w + max(6.0, (val / max_v) * track_w)
        short = lbl if len(lbl) <= 22 else lbl[:20] + "…"
        elems.append(
            f'<text x="{label_w - 8}" y="{y + 4}" text-anchor="end" font-family="IBM Plex Sans, sans-serif" font-size="11.5" fill="#16140F">{_esc(short)}</text>'
            f'<line x1="{label_w}" y1="{y}" x2="{label_w + track_w}" y2="{y}" stroke="#E9E2D0" stroke-width="2"/>'
            f'<line x1="{label_w}" y1="{y}" x2="{x_end:.1f}" y2="{y}" stroke="{color}" stroke-width="2.4"/>'
            f'<circle cx="{x_end:.1f}" cy="{y}" r="5" fill="{color}" stroke="#16140F" stroke-width="1.2">'
            f'<title>{_esc(lbl)}: {_esc(disp)}</title></circle>'
            f'<text x="{label_w + track_w + 10}" y="{y + 4}" font-family="IBM Plex Mono, monospace" font-size="10.5" fill="#4A453B">{_esc(disp)}</text>'
        )

    return (
        f'<div class="card-box"><svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;" role="img" aria-label="Lollipop chart">'
        f'{"".join(elems)}</svg></div>'
    )


def reading_order_strip_svg(blocks: Sequence[Dict[str, Any]]) -> str:
    """Visualize the reading-order sequence of DocumentBlocks as a color-coded structural ribbon."""
    shown = list(blocks[:120])
    if not shown:
        return '<div class="card-box">No semantic blocks recorded.</div>'

    type_colors = {
        "title": "#E8472B",
        "heading": "#16140F",
        "paragraph": "#6E6859",
        "list_item": "#3B5B92",
        "table": "#2F6B4F",
        "code": "#7B3E8C",
        "caption": "#D99B00",
        "header": "#C9C0AC",
        "footer": "#C9C0AC",
        "ocr_line": "#D99B00",
    }
    w = 640
    total_chars = sum(max(12, len(b.get("text", ""))) for b in shown) or 1
    x = 0.0
    rects = []
    seen_types: List[str] = []
    for b in shown:
        bt = b.get("block_type", "paragraph")
        if bt not in seen_types:
            seen_types.append(bt)
        bw = (max(12, len(b.get("text", ""))) / total_chars) * w
        col = type_colors.get(bt, "#6E6859")
        rects.append(
            f'<rect x="{x:.2f}" y="2" width="{max(1.5, bw):.2f}" height="28" fill="{col}">'
            f'<title>#{b.get("reading_order", "")} [{bt}] { _esc((b.get("text") or "")[:60]) }</title></rect>'
        )
        x += bw

    leg = "".join(
        f'<span style="display:inline-flex;align-items:center;gap:5px;margin-right:12px;font-size:11px;">'
        f'<i style="width:9px;height:9px;border-radius:2px;background:{type_colors.get(bt, "#6E6859")};display:inline-block;"></i>'
        f'{_esc(bt)}</span>'
        for bt in seen_types
    )

    return (
        f'<div class="card-box">'
        f'<svg viewBox="0 0 {w} 32" style="width:100%;height:30px;border-radius:4px;overflow:hidden;" role="img" aria-label="Reading order block ribbon">{"".join(rects)}</svg>'
        f'<div style="margin-top:8px;display:flex;flex-wrap:wrap;gap:4px 0;">{leg}</div>'
        f'</div>'
    )


def numeric_scatter_svg(
    x_vals: Sequence[float],
    y_vals: Sequence[float],
    *,
    x_label: str,
    y_label: str,
) -> str:
    """Render an XY numeric correlation scatter plot for two table columns."""
    pairs = [(float(x), float(y)) for x, y in zip(x_vals, y_vals)]
    if len(pairs) < 2:
        return '<div class="card-box">Need at least 2 numeric pairs for scatter plot.</div>'

    w, h = 520, 220
    pad_l, pad_r, pad_t, pad_b = 52, 20, 18, 34
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    x_lo, x_hi = min(xs), max(xs)
    y_lo, y_hi = min(ys), max(ys)
    if abs(x_hi - x_lo) < 1e-9:
        x_hi = x_lo + 1.0
    if abs(y_hi - y_lo) < 1e-9:
        y_hi = y_lo + 1.0

    dots = []
    for xv, yv in pairs[:300]:
        px = pad_l + ((xv - x_lo) / (x_hi - x_lo)) * plot_w
        py = pad_t + (1.0 - (yv - y_lo) / (y_hi - y_lo)) * plot_h
        dots.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="#E8472B" fill-opacity="0.78" stroke="#16140F" stroke-width="1">'
            f'<title>{_esc(x_label)}={xv:g}, {_esc(y_label)}={yv:g}</title></circle>'
        )

    return (
        f'<div class="card-box">'
        f'<svg viewBox="0 0 {w} {h}" style="width:100%;height:auto;" role="img" aria-label="Numeric column scatter plot">'
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#16140F" stroke-opacity="0.35"/>'
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#16140F" stroke-opacity="0.35"/>'
        f'{"".join(dots)}'
        f'<text x="{pad_l - 6}" y="{pad_t + 8}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">{y_hi:.2f}</text>'
        f'<text x="{pad_l - 6}" y="{pad_t + plot_h}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">{y_lo:.2f}</text>'
        f'<text x="{pad_l}" y="{h - 8}" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6E6859">{_esc(x_label)}: {x_lo:.2f} → {x_hi:.2f}</text>'
        f'<text x="{w - pad_r}" y="{h - 8}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#4A453B">Y: {_esc(y_label)}</text>'
        f'</svg></div>'
    )
