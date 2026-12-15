"""
DocuStruct v2.0 — Intelligent Document Engineering & Knowledge Extraction Workbench.

Run UI:   streamlit run app.py
Run API:  python cli.py serve --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import re
import tempfile
import time
from datetime import datetime
from pathlib import Path

import streamlit as st

try:
    from core.runtime import detect_runtime_capabilities
    from extractors.document_extractor import DocumentExtractor
    from processing.exporters import table_to_csv, to_json
    from processing.schema_mapper import map_to_custom_schema
    from storage.repository import CorpusRepository
    EXTRACTOR_ERROR = None
except Exception as exc:  # noqa: BLE001
    DocumentExtractor = None
    detect_runtime_capabilities = None
    table_to_csv = None
    to_json = None
    map_to_custom_schema = None
    CorpusRepository = None
    EXTRACTOR_ERROR = exc


# =====================================================
# PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="DocuStruct · Document Engineering Workbench",
    page_icon="📑",
    layout="wide",
    initial_sidebar_state="expanded",
)

NAV = ["Dashboard", "Document Workbench", "Corpus History", "System & API"]
FORMATS = [
    "pdf", "docx", "xlsx", "xlsm", "csv", "tsv",
    "txt", "md", "json", "html", "htm",
    "jpg", "jpeg", "png", "tiff", "tif", "bmp", "webp",
]
PREVIEW_LIMIT = 60_000
MIN_LOADER_SECONDS = 0.65


# =====================================================
# SESSION STATE
# =====================================================

st.session_state.setdefault("page", "Dashboard")
st.session_state.setdefault("results_map", {})
st.session_state.setdefault("active_result_key", None)
st.session_state.setdefault("history", [])


def _get_repo():
    if CorpusRepository is None:
        return None
    if "corpus_repo" not in st.session_state:
        st.session_state.corpus_repo = CorpusRepository()
    return st.session_state.corpus_repo


def go_to(page_name: str) -> None:
    st.session_state.page = page_name


def clear_session() -> None:
    st.session_state.history = []
    st.session_state.results_map = {}
    st.session_state.active_result_key = None
    repo = _get_repo()
    if repo is not None:
        repo.clear()
    st.session_state.flash = "Session and persistent SQLite corpus cleared."


# =====================================================
# STYLES (Editorial Warm-Paper + Scientific Precision)
# =====================================================

CSS = r"""
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500..800&family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:wght@400;500;600&display=swap');

@property --n { syntax: '<integer>'; inherits: false; initial-value: 0; }

:root {
    --paper: #F2EDE1;
    --paper-2: #FAF7EF;
    --paper-3: #E9E2D0;
    --ink: #16140F;
    --ink-2: #4A453B;
    --mute: #6E6859;
    --hair: rgba(22, 20, 15, .16);
    --accent: #E8472B;
    --accent-d: #C23516;
    --hi: #F5D547;
    --ok: #2F6B4F;
    --r: 6px;
    --display: 'Bricolage Grotesque', 'IBM Plex Sans', system-ui, sans-serif;
    --body: 'IBM Plex Sans', system-ui, -apple-system, 'Segoe UI', sans-serif;
    --mono: 'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
    color-scheme: light;
}

html, body { background: var(--paper); }

.stApp {
    background: var(--paper);
    color: var(--ink);
    font-family: var(--body);
    -webkit-font-smoothing: antialiased;
}

.stApp::before {
    content: "";
    position: fixed;
    inset: 0;
    pointer-events: none;
    z-index: 0;
    opacity: .06;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.8' numOctaves='2' stitchTiles='stitch'/%3E%3CfeColorMatrix values='0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 .7 0'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
}

[data-testid="stHeader"] { background: transparent; }
[data-testid="stDecoration"] { display: none; }
footer { visibility: hidden; }

.block-container {
    padding: 2.6rem 2.6rem 3rem;
    max-width: 1220px;
}

::selection { background: var(--hi); color: var(--ink); }

::-webkit-scrollbar { width: 10px; height: 10px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--ink); border-radius: 10px; border: 2px solid var(--paper); }

@keyframes rise { from { opacity: 0; transform: translateY(16px); } }
@keyframes reveal { to { transform: translateY(0); } }
@keyframes hl { to { background-size: 100% 36%; } }
@keyframes grow { from { transform: scaleX(0); } }
@keyframes ping { 0% { transform: scale(.4); opacity: .9; } 100% { transform: scale(1.5); opacity: 0; } }
@keyframes marquee { to { transform: translateX(-50%); } }
@keyframes countUp { from { --n: 0; } }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes floatA { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-7px); } }
@keyframes floatB { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(6px); } }

.rise { animation: rise .7s cubic-bezier(.2, .8, .2, 1) backwards; }

[data-testid="stSidebar"] {
    background: var(--paper-3);
    border-right: 1.5px solid var(--ink);
}

.brand { display: flex; align-items: center; gap: 12px; padding: 6px 2px 0; }
.brand svg { flex: none; transition: transform .5s cubic-bezier(.2, .8, .2, 1); }
.brand:hover svg { transform: rotate(-8deg) scale(1.07); }
.brand .nm { font: 800 25px/1 var(--display); letter-spacing: -.03em; color: var(--ink); }
.brand .nm i { font-style: normal; color: var(--accent); }
.brand-sub {
    font: 500 10px var(--mono);
    letter-spacing: .2em;
    text-transform: uppercase;
    color: var(--mute);
    margin: 10px 0 6px;
}
.side-h {
    font: 700 10.5px var(--mono);
    letter-spacing: .18em;
    text-transform: uppercase;
    color: #3D3429 !important;
    margin: 24px 0 10px;
    display: flex;
    align-items: center;
    gap: 10px;
}
.side-h::after { content: ""; flex: 1; height: 1px; background: var(--hair); }

[data-testid="stRadio"] [role="radiogroup"] { gap: 6px; width: 100%; }
[data-testid="stRadio"] label[data-baseweb="radio"] {
    width: 100%;
    margin: 0;
    padding: 11px 14px;
    border: 1.5px solid transparent;
    border-radius: var(--r);
    cursor: pointer;
    transition: transform .25s cubic-bezier(.2, .8, .2, 1), background .2s, border-color .2s, box-shadow .25s;
}
[data-testid="stRadio"] label[data-baseweb="radio"] > div:first-child:not([data-testid="stMarkdownContainer"]) { display: none; }
[data-testid="stRadio"] label[data-baseweb="radio"] * {
    font: 600 12px var(--mono) !important;
    letter-spacing: .07em;
    text-transform: uppercase;
    color: #29251F !important;
}
[data-testid="stRadio"] label[data-baseweb="radio"]:hover {
    background: var(--paper-2);
    border-color: var(--ink);
    transform: translateX(4px);
}
[data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) {
    background: var(--ink);
    border-color: var(--ink);
    box-shadow: 4px 4px 0 var(--accent);
}
[data-testid="stRadio"] label[data-baseweb="radio"]:has(input:checked) * {
    color: #FAF7EF !important;
}

.status { border: 1.5px solid var(--ink); border-radius: var(--r); background: var(--paper-2); }
.status-row {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 13px;
    font: 500 12px var(--body);
    color: var(--ink);
}
.status-row + .status-row { border-top: 1px solid var(--hair); }
.status-row b { margin-left: auto; font: 600 10px var(--mono); letter-spacing: .12em; color: var(--mute); }
.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--ok); flex: none; position: relative; }
.dot.bad { background: var(--accent); }
.dot.warn { background: #C28A0A; }
.dot.live::after {
    content: "";
    position: absolute;
    inset: -4px;
    border-radius: 50%;
    border: 1.5px solid var(--ok);
    animation: ping 1.9s ease-out infinite;
}
.side-foot { margin-top: 24px; font: 500 10.5px/1.8 var(--mono); letter-spacing: .1em; color: var(--mute); text-transform: uppercase; }

.masthead {
    display: flex;
    align-items: center;
    gap: 14px;
    font: 500 11px/1 var(--mono);
    letter-spacing: .14em;
    text-transform: uppercase;
    color: var(--ink);
    padding-bottom: 13px;
    border-bottom: 1.5px solid var(--ink);
    margin-bottom: 34px;
}
.masthead .grow {
    flex: 1;
    height: 1px;
    background: repeating-linear-gradient(90deg, var(--ink) 0 2px, transparent 2px 7px);
    opacity: .35;
}

.eyebrow {
    display: inline-flex;
    align-items: center;
    gap: 11px;
    font: 500 11px var(--mono);
    letter-spacing: .16em;
    text-transform: uppercase;
    color: var(--accent-d);
}
.pulse-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--accent); position: relative; flex: none; }
.pulse-dot::after {
    content: "";
    position: absolute;
    inset: -5px;
    border-radius: 50%;
    border: 1.5px solid var(--accent);
    animation: ping 1.8s ease-out infinite;
}

.display {
    font-family: var(--display);
    font-weight: 800;
    font-size: clamp(38px, 5vw, 64px);
    line-height: .98;
    letter-spacing: -.035em;
    color: var(--ink);
    margin: 16px 0 20px;
}
.display.md { font-size: clamp(32px, 4vw, 50px); margin: 14px 0 16px; }

.reveal { display: block; overflow: hidden; padding-bottom: .12em; margin-bottom: -.12em; }
.reveal > span {
    display: inline-block;
    transform: translateY(112%);
    animation: reveal .9s cubic-bezier(.2, .8, .2, 1) forwards;
}

.hl {
    background-image: linear-gradient(var(--hi), var(--hi));
    background-repeat: no-repeat;
    background-position: 0 90%;
    background-size: 0% 36%;
    animation: hl .9s cubic-bezier(.2, .8, .2, 1) .8s forwards;
    -webkit-box-decoration-break: clone;
    box-decoration-break: clone;
}

.lead { font-size: 16.5px; line-height: 1.65; color: var(--ink-2); max-width: 560px; margin-bottom: 24px; }
.pghead { margin-bottom: 24px; }

.hero-art {
    position: relative;
    border: 1.5px solid var(--ink);
    border-radius: var(--r);
    background-color: var(--paper-2);
    background-image: radial-gradient(rgba(22, 20, 15, .17) 1px, transparent 1.4px);
    background-size: 18px 18px;
    box-shadow: 7px 7px 0 var(--ink);
    overflow: hidden;
    animation: rise .9s cubic-bezier(.2, .8, .2, 1) .15s backwards;
}
.hero-art svg { display: block; width: 100%; height: auto; }
.hero-art text { font-family: var(--mono); }
.hero-art .ln { fill: #D9D0BA; animation: lit 6s linear infinite backwards; }
.hero-art .scan { opacity: 0; animation: scan 6s linear infinite; }
.hero-art .chipg { animation: chipIn 6s linear infinite backwards; }
.hero-art .conn { stroke-dasharray: 4 4; animation: connIn 6s linear infinite backwards, march .7s linear infinite; }
.hero-art .fl-a { animation: floatA 8s ease-in-out infinite; }
.hero-art .fl-b { animation: floatB 9s ease-in-out infinite; }
.hero-art .ring { transform-box: fill-box; transform-origin: center; animation: spin 14s linear infinite; }

@keyframes lit { 0% { fill: #D9D0BA; } 3% { fill: #16140F; } 50% { fill: #16140F; } 62% { fill: #D9D0BA; } 100% { fill: #D9D0BA; } }
@keyframes scan {
    0% { transform: translateY(96px); opacity: 0; }
    4% { opacity: 1; }
    50% { transform: translateY(312px); opacity: 1; }
    56% { transform: translateY(312px); opacity: 0; }
    100% { transform: translateY(312px); opacity: 0; }
}
@keyframes chipIn {
    0% { opacity: 0; transform: translateX(-14px); }
    4% { opacity: 1; transform: translateX(0); }
    52% { opacity: 1; transform: translateX(0); }
    64% { opacity: 0; transform: translateX(6px); }
    100% { opacity: 0; transform: translateX(6px); }
}
@keyframes connIn { 0% { opacity: 0; } 3% { opacity: 1; } 52% { opacity: 1; } 64% { opacity: 0; } 100% { opacity: 0; } }
@keyframes march { to { stroke-dashoffset: -16; } }

.ticker {
    overflow: hidden;
    background: var(--ink);
    color: var(--paper);
    border-radius: var(--r);
    margin: 42px 0 8px;
    padding: 13px 0;
}
.ticker-track { display: inline-flex; white-space: nowrap; animation: marquee 36s linear infinite; will-change: transform; }
.ticker:hover .ticker-track { animation-play-state: paused; }
.ticker-item {
    display: inline-flex;
    align-items: center;
    gap: 22px;
    padding-right: 22px;
    font: 500 12.5px var(--mono);
    letter-spacing: .2em;
    text-transform: uppercase;
    color: var(--paper);
}
.ticker-item i { width: 7px; height: 7px; background: var(--accent); transform: rotate(45deg); display: inline-block; }

.sec { display: flex; align-items: center; gap: 16px; margin: 46px 0 20px; }
.sec .no { font: 500 12px var(--mono); letter-spacing: .14em; color: var(--accent-d); }
.sec .ttl { font: 700 28px/1.05 var(--display); letter-spacing: -.025em; color: var(--ink); }
.sec .rule { flex: 1; height: 1.5px; background: var(--ink); transform-origin: left; animation: grow 1s cubic-bezier(.2, .8, .2, 1) .1s backwards; }

.metric {
    background: var(--paper-2);
    border: 1.5px solid var(--ink);
    border-radius: var(--r);
    padding: 18px 20px 20px;
    min-height: 116px;
    transition: transform .25s cubic-bezier(.2, .8, .2, 1), box-shadow .25s;
}
.metric:hover { transform: translate(-3px, -3px); box-shadow: 5px 5px 0 var(--ink); }
.metric .k { font: 500 10.5px var(--mono); letter-spacing: .16em; text-transform: uppercase; color: var(--mute); }
.metric .v { font: 700 36px/1.05 var(--display); letter-spacing: -.03em; margin-top: 14px; color: var(--ink); overflow-wrap: anywhere; }
.metric .v.sm { font-size: 20px; letter-spacing: -.01em; line-height: 1.25; margin-top: 16px; }
.metric .sub { font: 500 11px var(--mono); color: var(--mute); margin-top: 6px; }

.cnt { counter-reset: num var(--n); animation: countUp 1.5s cubic-bezier(.2, .8, .2, 1) backwards; }
.cnt::after { content: counter(num); }

.index { border-top: 1.5px solid var(--ink); }
.row {
    position: relative;
    isolation: isolate;
    display: grid;
    grid-template-columns: 52px 1.1fr 1.7fr auto;
    gap: 20px;
    align-items: baseline;
    padding: 22px 12px;
    border-bottom: 1px solid var(--hair);
}
.row::before {
    content: "";
    position: absolute;
    inset: 0;
    background: var(--hi);
    transform: scaleX(0);
    transform-origin: left;
    transition: transform .45s cubic-bezier(.2, .8, .2, 1);
    z-index: -1;
}
.row:hover::before { transform: scaleX(1); }
.row .n { font: 500 12px var(--mono); letter-spacing: .12em; color: var(--accent-d); }
.row .t { font: 700 23px/1.1 var(--display); letter-spacing: -.02em; color: var(--ink); transition: transform .35s; }
.row:hover .t { transform: translateX(8px); }
.row .d { font-size: 14.5px; line-height: 1.6; color: var(--ink-2); }
.row .tg { font: 500 10.5px var(--mono); letter-spacing: .12em; color: var(--ink); white-space: nowrap; border: 1.5px solid var(--ink); border-radius: 999px; padding: 4px 11px; background: var(--paper-2); }

.ledger { border-top: 1.5px solid var(--ink); }
.entry {
    display: grid;
    grid-template-columns: 44px 1fr auto auto auto auto;
    gap: 16px;
    align-items: center;
    padding: 15px 12px;
    border-bottom: 1px solid var(--hair);
    transition: background .2s, padding .25s;
}
.entry:hover { background: var(--paper-3); padding-left: 18px; }
.entry .n { font: 500 12px var(--mono); color: var(--mute); }
.entry .f { font-weight: 600; font-size: 15px; overflow-wrap: anywhere; color: var(--ink); }
.entry .m { font: 400 11px var(--mono); letter-spacing: .07em; color: var(--mute); text-transform: uppercase; margin-top: 3px; }
.entry .w { font: 400 11px var(--mono); letter-spacing: .07em; color: var(--mute); text-transform: uppercase; text-align: right; }

.chips { display: flex; flex-wrap: wrap; gap: 7px; margin: 14px 0 18px; }
.chip {
    display: inline-block;
    border: 1.5px solid var(--ink);
    border-radius: 999px;
    padding: 3px 11px;
    font: 600 10.5px var(--mono);
    letter-spacing: .09em;
    text-transform: uppercase;
    color: var(--ink);
    background: var(--paper-2);
}
.chip.ok { background: var(--ok); border-color: var(--ok); color: #fff; }
.chip.hot { background: var(--hi); border-color: var(--ink); color: var(--ink); }
.chip.err { background: var(--accent); border-color: var(--ink); color: #fff; }
.chip.soon { background: transparent; border-style: dashed; color: var(--mute); border-color: var(--mute); }

.note {
    display: flex;
    gap: 14px;
    align-items: flex-start;
    border: 1.5px solid var(--ink);
    border-radius: var(--r);
    padding: 13px 16px;
    background: var(--paper-2);
    font-size: 14px;
    line-height: 1.55;
    color: var(--ink);
    margin: 12px 0;
}
.note b { font: 600 10.5px var(--mono); letter-spacing: .14em; text-transform: uppercase; padding: 4px 9px; border-radius: 3px; background: var(--ink); color: var(--paper); white-space: nowrap; }
.note span { flex: 1; overflow-wrap: anywhere; padding-top: 1px; }
.note.ok b { background: var(--ok); color: #fff; }
.note.err { border-color: var(--accent-d); background: #FCEDE8; }
.note.err b { background: var(--accent-d); color: #fff; }

.cap { font: 600 11px var(--mono); letter-spacing: .11em; text-transform: uppercase; color: var(--mute); margin: 6px 0 10px; }

.kv { border-top: 1.5px solid var(--ink); }
.kvr { display: flex; align-items: baseline; gap: 14px; padding: 12px 4px; border-bottom: 1px solid var(--hair); }
.kvr .k { font: 500 11.5px var(--mono); letter-spacing: .12em; text-transform: uppercase; color: var(--mute); }
.kvr .dots { flex: 1; border-bottom: 1.5px dotted rgba(22, 20, 15, .3); transform: translateY(-4px); }
.kvr .v { font-weight: 600; color: var(--ink); }

.bar-row { margin: 9px 0; }
.bar-head { display: flex; justify-content: space-between; font: 500 11.5px var(--mono); margin-bottom: 4px; }
.bar-track { height: 9px; border: 1.5px solid var(--ink); border-radius: 99px; background: var(--paper); overflow: hidden; }
.bar-fill { height: 100%; background: var(--accent); border-radius: 99px; }
.bar-fill.ok { background: var(--ok); }
.bar-fill.ink { background: var(--ink); }

.card-box {
    border: 1.5px solid var(--ink);
    border-radius: var(--r);
    background: var(--paper-2);
    padding: 16px 18px;
    margin-bottom: 14px;
}

.graph-box {
    border: 1.5px solid var(--ink);
    border-radius: var(--r);
    background: var(--paper-2);
    padding: 12px;
    box-shadow: 5px 5px 0 var(--ink);
}
.graph-box svg { width: 100%; height: auto; display: block; }

.empty { text-align: center; border: 1.5px dashed var(--ink); border-radius: var(--r); padding: 44px 20px 38px; background: var(--paper-2); }
.empty svg { width: 140px; height: auto; }
.empty .t { font: 700 25px var(--display); letter-spacing: -.02em; margin-top: 6px; color: var(--ink); }
.empty .d { color: var(--mute); font-size: 14.5px; margin-top: 6px; }
.empty .fl-a { animation: floatA 4s ease-in-out infinite; }

.footer {
    margin-top: 64px;
    padding-top: 16px;
    border-top: 1.5px solid var(--ink);
    display: flex;
    justify-content: space-between;
    gap: 14px;
    flex-wrap: wrap;
    font: 500 11px var(--mono);
    letter-spacing: .12em;
    text-transform: uppercase;
    color: var(--mute);
}

[data-testid="stFileUploaderDropzone"] {
    background: var(--paper-2);
    border: 1.5px dashed var(--ink);
    border-radius: var(--r);
    padding: 24px;
}
[data-testid="stFileUploaderDropzone"]:hover {
    background: #FFFDF7;
    border-style: solid;
    box-shadow: 5px 5px 0 var(--ink);
}
[data-testid="stFileUploaderDropzone"] button {
    background: var(--ink);
    color: var(--paper);
    border: 1.5px solid var(--ink);
    border-radius: var(--r);
    font: 600 12px var(--mono);
    letter-spacing: .1em;
    text-transform: uppercase;
}

.stButton > button, .stDownloadButton > button {
    font: 600 12.5px var(--mono);
    letter-spacing: .09em;
    text-transform: uppercase;
    border: 1.5px solid var(--ink);
    border-radius: var(--r);
    padding: .7rem 1.3rem;
    min-height: 0;
    transition: transform .2s, box-shadow .2s, background .2s, color .2s;
}
.stButton > button *, .stDownloadButton > button * { color: inherit !important; font: inherit !important; }
.stButton > button, .stButton > button:focus:not(:active) { background: var(--ink); color: var(--paper); border-color: var(--ink); }
.stButton > button:hover { background: var(--accent); color: var(--ink); transform: translate(-2px, -2px); box-shadow: 4px 4px 0 var(--ink); }
.stDownloadButton > button, .stDownloadButton > button:focus:not(:active) { background: var(--hi); color: var(--ink); border-color: var(--ink); }
.stDownloadButton > button:hover { background: #FFE46B; color: var(--ink); transform: translate(-2px, -2px); box-shadow: 4px 4px 0 var(--ink); }

[data-baseweb="tab-list"] { gap: 6px; background: transparent; border-bottom: 1.5px solid var(--ink); flex-wrap: wrap; }
button[data-baseweb="tab"] { background: transparent; border-radius: var(--r) var(--r) 0 0; padding: 9px 15px; }
button[data-baseweb="tab"] * { font: 600 11.5px var(--mono) !important; letter-spacing: .07em; text-transform: uppercase; color: var(--mute) !important; }
button[data-baseweb="tab"][aria-selected="true"] { background: var(--ink); }
button[data-baseweb="tab"][aria-selected="true"] * { color: var(--paper) !important; }
[data-baseweb="tab-highlight"] { background: var(--accent); height: 3px; }
[data-baseweb="tab-border"] { background: transparent; }

[data-testid="stJson"], [data-testid="stCode"] {
    border: 1.5px solid var(--ink);
    border-radius: var(--r);
    background: var(--paper-2);
}

.loader {
    display: grid;
    grid-template-columns: 112px 1fr;
    gap: 26px;
    align-items: center;
    border: 1.5px solid var(--ink);
    border-radius: var(--r);
    padding: 22px 26px;
    background: var(--paper-2);
    box-shadow: 6px 6px 0 var(--ink);
    margin: 18px 0;
}
.loader .sheet {
    position: relative;
    width: 96px;
    height: 124px;
    border: 1.5px solid var(--ink);
    border-radius: 3px;
    background: var(--paper);
    overflow: hidden;
    padding-top: 14px;
}
.loader .sheet i { display: block; height: 6px; border-radius: 3px; background: rgba(22, 20, 15, .2); margin: 0 0 9px 12px; }
.loader .beam { position: absolute; left: -4px; right: -4px; top: 0; height: 3px; background: var(--accent); box-shadow: 0 0 14px 3px rgba(232, 71, 43, .45); animation: beam 1.4s ease-in-out infinite alternate; }
.loader .stat { font: 700 22px var(--display); color: var(--ink); }
.loader .bar { position: relative; height: 7px; border: 1.5px solid var(--ink); border-radius: 99px; overflow: hidden; margin: 12px 0 10px; }
.loader .bar::after { content: ""; position: absolute; top: 0; bottom: 0; width: 34%; background: var(--accent); border-radius: 99px; animation: slide 1.2s ease-in-out infinite; }
.loader .m { font: 500 11px var(--mono); letter-spacing: .1em; text-transform: uppercase; color: var(--mute); }
@keyframes beam { from { transform: translateY(8px); } to { transform: translateY(112px); } }
@keyframes slide { from { left: -34%; } to { left: 100%; } }
"""

st.markdown("<style>" + CSS + "</style>", unsafe_allow_html=True)


# =====================================================
# HELPERS
# =====================================================

def esc(value) -> str:
    return html.escape(str(value), quote=True)


def flat(markup: str) -> str:
    return "".join(line.strip() for line in markup.strip().splitlines())


def render(markup: str) -> None:
    st.markdown(flat(markup), unsafe_allow_html=True)


def human_size(num) -> str:
    try:
        num = float(num)
    except (TypeError, ValueError):
        return "—"
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return "—"


def nav_label(page_name: str) -> str:
    return f"{NAV.index(page_name) + 1:02d} · {page_name}"


def section(number: str, title: str) -> None:
    render(
        f'<div class="sec"><span class="no">{esc(number)}</span>'
        f'<span class="ttl">{esc(title)}</span><span class="rule"></span></div>'
    )


def notice(kind: str, label: str, text: str) -> None:
    text = " ".join(str(text).split())
    render(f'<div class="note {kind}"><b>{esc(label)}</b><span>{esc(text)}</span></div>')


def metric_card(label: str, value=None, *, count=None, suffix: str = "", sub: str = "", small: bool = False, delay: float = 0.0) -> None:
    if count is not None:
        n = max(0, int(count))
        body = f'<span class="cnt cnt-{n}"></span>{esc(suffix)}'
        extra = f"<style>.cnt-{n}{{--n:{n}}}</style>"
        cls = "v"
    else:
        body = esc(value)
        extra = ""
        cls = "v sm" if small else "v"
    sub_html = f'<div class="sub">{esc(sub)}</div>' if sub else ""
    render(
        f'<div class="metric" style="animation-delay:{delay:.2f}s">'
        f'<div class="k">{esc(label)}</div><div class="{cls}">{body}</div>{sub_html}</div>{extra}'
    )


def page_head(number: str, eyebrow: str, line1: str, line2_html: str, lead: str) -> None:
    render(
        f'<div class="pghead"><div class="eyebrow rise">{number} — {eyebrow}</div>'
        f'<div class="display md"><span class="reveal"><span style="animation-delay:.05s">{line1}</span></span>'
        f'<span class="reveal"><span style="animation-delay:.2s">{line2_html}</span></span></div>'
        f'<div class="lead rise" style="animation-delay:.35s">{lead}</div></div>'
    )


def progress_bar(label: str, pct: float, right_text: str, fill_cls: str = "") -> str:
    clamped = max(0.0, min(100.0, pct))
    return (
        f'<div class="bar-row">'
        f'<div class="bar-head"><span>{esc(label)}</span><span>{esc(right_text)}</span></div>'
        f'<div class="bar-track"><div class="bar-fill {fill_cls}" style="width:{clamped:.1f}%"></div></div>'
        f'</div>'
    )


def kv_table(rows: list[tuple[str, object]]) -> None:
    render(
        '<div class="kv">'
        + "".join(
            f'<div class="kvr"><span class="k">{esc(k)}</span>'
            f'<span class="dots"></span><span class="v">{esc(v)}</span></div>'
            for k, v in rows
        )
        + "</div>"
    )


def ledger(items: list[dict], total: int) -> None:
    rows = []
    for i, item in enumerate(items):
        grade = item.get("fidelity_grade", "—")
        grade_cls = "ok" if grade == "A" else ("hot" if grade == "B" else "err")
        rows.append(
            f'<div class="entry">'
            f'<span class="n">{total - i:02d}</span>'
            f'<div><div class="f">{esc(item["file_name"])}</div>'
            f'<div class="m">{esc(item["document_type"])} · {esc(item.get("domain", "general"))} · {item.get("entities", 0)} entities</div></div>'
            f'<span class="chip">{esc(item["file_type"])}</span>'
            f'<span class="chip {grade_cls}">GRADE {esc(grade)}</span>'
            f'<span class="w">{esc(item.get("time_ms", "—"))} ms</span>'
            f'<span class="w">{esc(item["processed_at"])}</span></div>'
        )
    render(f'<div class="ledger">{"".join(rows)}</div>')


def knowledge_graph_svg(kg: dict) -> str:
    """Render a deterministic circular/hub-weighted SVG knowledge graph."""
    nodes = kg.get("nodes", [])[:18]
    edges = kg.get("edges", [])
    if not nodes:
        return '<div class="card-box">No entity/concept co-occurrences detected for graph construction.</div>'

    w, h = 760, 420
    cx, cy = w / 2.0, h / 2.0
    type_colors = {
        "section": "#16140F",
        "concept": "#E8472B",
        "email": "#2F6B4F",
        "date": "#3B5B92",
        "money": "#D99B00",
        "identifier": "#7B3E8C",
        "doi": "#2F6B4F",
    }

    pos: dict[str, tuple[float, float]] = {}
    n = len(nodes)
    # Place highest-centrality node near center, remaining on an ellipse
    if n == 1:
        pos[nodes[0]["id"]] = (cx, cy)
    else:
        pos[nodes[0]["id"]] = (cx, cy)
        ring_nodes = nodes[1:]
        for idx, nd in enumerate(ring_nodes):
            angle = (2.0 * math.pi * idx) / len(ring_nodes) - math.pi / 2.0
            rx = 265.0 if idx % 2 == 0 else 190.0
            ry = 158.0 if idx % 2 == 0 else 115.0
            pos[nd["id"]] = (cx + rx * math.cos(angle), cy + ry * math.sin(angle))

    edge_svg = []
    for e in edges:
        if e["source"] in pos and e["target"] in pos:
            x1, y1 = pos[e["source"]]
            x2, y2 = pos[e["target"]]
            sw = min(4.2, 1.0 + 0.65 * e.get("weight", 1))
            edge_svg.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="#16140F" stroke-opacity="0.28" stroke-width="{sw:.1f}"/>'
            )

    node_svg = []
    for nd in nodes:
        nid = nd["id"]
        x, y = pos[nid]
        color = type_colors.get(nd["type"], "#E8472B")
        r = min(22.0, 9.0 + 1.8 * nd.get("weighted_degree", 0) + 1.2 * nd.get("mentions", 1))
        label = nid if len(nid) <= 22 else nid[:20] + "…"
        node_svg.append(
            f'<g>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{color}" stroke="#16140F" stroke-width="1.6"/>'
            f'<rect x="{x - 56:.1f}" y="{y + r + 4:.1f}" width="112" height="16" rx="3" fill="#FAF7EF" fill-opacity="0.92" stroke="#16140F" stroke-width="0.8"/>'
            f'<text x="{x:.1f}" y="{y + r + 15:.1f}" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="9.5" font-weight="600" fill="#16140F">{esc(label)}</text>'
            f'</g>'
        )

    return (
        f'<div class="graph-box">'
        f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg">'
        f'{"".join(edge_svg)}{"".join(node_svg)}'
        f'</svg></div>'
    )


def hero_art() -> str:
    widths = [150, 168, 118, 160, 94, 150, 128, 168, 84]
    y0, step = 108, 24

    def reach(y: float) -> float:
        return max(0.0, (y - 96) / 216 * 3.0)

    bars = "".join(
        f'<rect class="ln" x="62" y="{y0 + i * step}" width="{w}" height="7" rx="3.5" '
        f'style="animation-delay:{reach(y0 + i * step + 3.5):.2f}s"/>'
        for i, w in enumerate(widths)
    )

    spec = [
        ("DOMAIN", "technical_spec", 1, False),
        ("ENTROPY", "4.82 bits/tok", 3, False),
        ("TEXTRANK", "graph centrality", 5, False),
        ("FIDELITY", "GRADE A · 0.94", 7, True),
    ]
    chips = []
    for j, (key, val, src, hot) in enumerate(spec):
        top = 70 + j * 68
        sy = y0 + src * step + 3.5
        sx = 62 + widths[src] + 8
        t = reach(sy) + 0.3
        fill = "#F5D547" if hot else "#FAF7EF"
        chips.append(
            f'<path class="conn" d="M{sx} {sy} C{sx + 36} {sy} 282 {top + 22} 310 {top + 22}" fill="none" '
            f'stroke="#E8472B" stroke-width="1.6" stroke-linecap="round" style="animation-delay:{t - 0.2:.2f}s,0s"/>'
            f'<g class="chipg" style="animation-delay:{t:.2f}s">'
            f'<rect x="314" y="{top + 4}" width="200" height="44" rx="4" fill="#16140F"/>'
            f'<rect x="310" y="{top}" width="200" height="44" rx="4" fill="{fill}" stroke="#16140F" stroke-width="1.5"/>'
            f'<circle cx="310" cy="{top + 22}" r="4.5" fill="#E8472B" stroke="#16140F" stroke-width="1.5"/>'
            f'<text x="326" y="{top + 18}" font-size="9" letter-spacing="1.6" fill="#6E6859">{key}</text>'
            f'<text x="326" y="{top + 35}" font-size="13" font-weight="600" fill="#16140F">{val}</text>'
            f'</g>'
        )

    return f"""
    <div class="hero-art" role="img" aria-label="Document scanned into structured IR, graph, and metrics">
    <svg viewBox="0 0 540 420" xmlns="http://www.w3.org/2000/svg">
    <g stroke="#16140F" stroke-width="1.5" fill="none" opacity=".5">
    <path d="M14 24V14h10M516 14h10v10M14 396v10h10M526 396v10h-10"/>
    </g>
    <text x="44" y="38" font-size="10" letter-spacing="2" fill="#6E6859">RAW · ARTIFACT</text>
    <text x="310" y="38" font-size="10" letter-spacing="2" fill="#6E6859">CANONICAL · IR v2</text>
    <g class="fl-a"><rect x="40" y="70" width="204" height="296" rx="3" fill="#E7DFCB" stroke="#16140F" stroke-width="1.5" transform="rotate(-6 142 218)"/></g>
    <g class="fl-b"><rect x="52" y="62" width="204" height="296" rx="3" fill="#F0E9D8" stroke="#16140F" stroke-width="1.5" transform="rotate(4 154 210)"/></g>
    <path d="M44 54H218L248 84V350H44Z" fill="#FBF8F1" stroke="#16140F" stroke-width="1.5" stroke-linejoin="round"/>
    <path d="M218 54L248 84H218Z" fill="#E7DFCB" stroke="#16140F" stroke-width="1.5" stroke-linejoin="round"/>
    <rect x="62" y="72" width="70" height="12" fill="#E8472B"/>
    <rect x="62" y="90" width="40" height="5" rx="2.5" fill="#D9D0BA"/>
    {bars}
    <g class="scan">
    <rect x="44" y="-26" width="204" height="26" fill="#E8472B" opacity=".07"/>
    <rect x="44" y="-16" width="204" height="16" fill="#E8472B" opacity=".10"/>
    <rect x="44" y="-7" width="204" height="7" fill="#E8472B" opacity=".16"/>
    <rect x="36" y="-1.5" width="220" height="3" rx="1.5" fill="#E8472B"/>
    <circle cx="36" cy="0" r="4" fill="#E8472B"/>
    <circle cx="256" cy="0" r="4" fill="#E8472B"/>
    </g>
    {"".join(chips)}
    <text x="44" y="380" font-size="10.5" letter-spacing="1" fill="#6E6859">unstructured.pdf</text>
    <text x="310" y="380" font-size="10.5" letter-spacing="1" fill="#6E6859">canonical_ir.json</text>
    <g transform="translate(480 366)">
    <circle class="ring" r="26" fill="none" stroke="#E8472B" stroke-width="1.6" stroke-dasharray="3 5" stroke-linecap="round"/>
    <circle r="18" fill="#16140F"/>
    <text text-anchor="middle" y="5" font-size="14" font-weight="600" fill="#F2EDE1">{{ }}</text>
    </g>
    </svg>
    </div>
    """


def ticker() -> None:
    words = [
        "XY-Cut Layout", "PDF", "Sauvola OCR", "DOCX", "TextRank Graph",
        "XLSX", "Shannon Entropy", "CSV", "RAG Chunks", "Markdown", "JSONL", "SHA-256",
    ]
    items = "".join(f'<span class="ticker-item">{esc(w)}<i></i></span>' for w in words)
    render(f'<div class="ticker"><div class="ticker-track">{items}{items}</div></div>')


BRAND = """
<div class="brand">
<svg width="36" height="36" viewBox="0 0 34 34" aria-hidden="true">
<rect x="2" y="2" width="30" height="30" rx="6" fill="#16140F"/>
<path d="M10 8h9l5 5v13H10z" fill="#F2EDE1"/>
<path d="M19 8v5h5z" fill="#E8472B"/>
<rect x="13" y="17" width="8" height="1.8" fill="#16140F"/>
<rect x="13" y="20.5" width="6" height="1.8" fill="#16140F"/>
</svg>
<div class="nm">DocuStruct<i>.</i></div>
</div>
<div class="brand-sub">Document Engineering</div>
"""

LOADER = """
<div class="loader">
<div class="sheet"><i style="width:62%"></i><i style="width:48%"></i><i style="width:66%"></i><i style="width:40%"></i><i style="width:58%"></i><i style="width:36%"></i><div class="beam"></div></div>
<div>
<div class="stat">Reconstructing layout, entities, and knowledge graph…</div>
<div class="bar"></div>
<div class="m">Running extraction · text normalization · TextRank · fidelity scoring</div>
</div>
</div>
"""

EMPTY = """
<div class="empty">
<svg viewBox="0 0 160 120" aria-hidden="true">
<g class="fl-a"><rect x="46" y="12" width="68" height="56" rx="3" fill="none" stroke="#16140F" stroke-width="1.5" stroke-dasharray="5 5"/></g>
<path d="M20 70H48L56 84H104L112 70H140V104a4 4 0 0 1-4 4H24a4 4 0 0 1-4-4Z" fill="#FAF7EF" stroke="#16140F" stroke-width="1.5" stroke-linejoin="round"/>
</svg>
<div class="t">Corpus history is empty</div>
<div class="d">Process documents in the Document Workbench to populate provenance &amp; telemetry records.</div>
</div>
"""

CAPABILITIES = [
    ("01", "Layout & hybrid OCR extraction",
     "XY-cut multi-column PDF reading order, vector tables, OOXML hierarchy, spreadsheet profiling, and CV/Tesseract OCR.",
     "PDF · DOCX · XLSX · CV2"),
    ("02", "Linguistic & OCR repair",
     "NFKC normalization, ligature expansion, broken hyphenation repair, and sentence continuation unwrapping.",
     "HYPHEN · LIGATURE"),
    ("03", "Normalized entity mining",
     "Extract and normalize emails, E.164 phones, ISO-8601 dates, currencies, DOIs, arXiv/ref IDs, and key-value fields.",
     "ISO-8601 · DOI · KV"),
    ("04", "NLP analytics & knowledge graph",
     "Shannon lexical entropy, readability indices, softmax domain classifier, TextRank keyphrases, and co-occurrence graph.",
     "ENTROPY · TEXTRANK"),
    ("05", "RAG chunks, CLI & REST API",
     "Hierarchy-aware chunk streams (JSONL), reconstructed Markdown, table CSVs, SHA-256 provenance IR, and Starlette API.",
     "IR v2 · JSONL · API"),
]


def _file_in_session(file_name: str, outcome: dict, *, persist: bool = True) -> str:
    ir = outcome.get("ir", {})
    summary = outcome.get("summary", {})
    repo = _get_repo()
    if persist and repo is not None and not outcome.get("cache_hit"):
        doc_id = repo.save_extraction(outcome)
        outcome["doc_id"] = doc_id

    key = f"{file_name} · {datetime.now().strftime('%H:%M:%S.%f')[:-3]}"
    st.session_state.results_map[key] = outcome
    st.session_state.active_result_key = key

    st.session_state.history.append({
        "key": key,
        "doc_id": outcome.get("doc_id"),
        "file_name": file_name,
        "file_type": str(outcome.get("file_extension", "")).lstrip(".").upper() or "—",
        "document_type": str(outcome.get("document_type", "—")),
        "domain": summary.get("domain", "general_document"),
        "fidelity_score": summary.get("fidelity_score", 0.0),
        "fidelity_grade": summary.get("fidelity_grade", "—"),
        "entities": summary.get("total_entities", 0),
        "time_ms": summary.get("processing_time_ms", 0.0),
        "sha256": ir.get("provenance", {}).get("sha256", "")[:12],
        "cache_hit": bool(outcome.get("cache_hit", False)),
        "processed_at": datetime.now().strftime("%d %b %Y, %I:%M %p"),
    })
    return key


def _extract_with_cache(file_path: Path, *, raw_bytes: bytes | None = None, use_cache: bool = True, **kwargs) -> dict:
    repo = _get_repo()
    if use_cache and repo is not None:
        data_bytes = raw_bytes if raw_bytes is not None else Path(file_path).read_bytes()
        sha = hashlib.sha256(data_bytes).hexdigest()
        cached = repo.get_by_sha256(sha)
        if cached is not None:
            return cached
    return DocumentExtractor.extract(file_path, **kwargs)


# =====================================================
# SIDEBAR
# =====================================================

caps = detect_runtime_capabilities() if detect_runtime_capabilities else None

with st.sidebar:
    render(BRAND)
    render('<div class="side-h">Navigate</div>')

    page = st.radio(
        "Navigate",
        NAV,
        key="page",
        format_func=nav_label,
        label_visibility="collapsed",
    )

    render('<div class="side-h">Engine Status</div>')

    engine_ok = EXTRACTOR_ERROR is None
    ocr_ok = bool(caps and caps.ocr_ready)
    cv_ok = bool(caps and caps.cv_pipeline_ready)
    render(
        '<div class="status">'
        f'<div class="status-row"><i class="dot {"live" if engine_ok else "bad"}"></i>'
        f'IR Pipeline v2<b>{"ONLINE" if engine_ok else "OFFLINE"}</b></div>'
        f'<div class="status-row"><i class="dot {"live" if ocr_ok else "bad"}"></i>'
        f'Tesseract OCR<b>{"READY" if ocr_ok else "MISSING"}</b></div>'
        f'<div class="status-row"><i class="dot {"live" if cv_ok else "warn"}"></i>'
        f'OpenCV CV2<b>{"FULL CV" if cv_ok else "FALLBACK"}</b></div>'
        '<div class="status-row"><i class="dot"></i>NLP &amp; Graph<b>ACTIVE</b></div>'
        '</div>'
    )

    render('<div class="side-foot">DocuStruct v2.0.0<br>Document Engineering Platform</div>')


# =====================================================
# MASTHEAD
# =====================================================

render(
    '<div class="masthead rise">'
    '<span>DocuStruct · IR v2.0</span>'
    f'<span>{esc(page)}</span>'
    '<span class="grow"></span>'
    f'<span>{esc(datetime.now().strftime("%a %d %b %Y").upper())}</span>'
    '</div>'
)


# =====================================================
# 01 · DASHBOARD
# =====================================================

if page == "Dashboard":
    left, right = st.columns([1.05, 1], gap="large")

    with left:
        render(
            '<div class="eyebrow rise"><i class="pulse-dot"></i>Document Engineering Platform · v2.0</div>'
            '<div class="display">'
            '<span class="reveal"><span style="animation-delay:.1s">Unstructured files in.</span></span>'
            '<span class="reveal"><span style="animation-delay:.28s"><span class="hl">Structured knowledge</span> out.</span></span>'
            '</div>'
            '<div class="lead rise" style="animation-delay:.5s">'
            'Transform PDFs, scans, spreadsheets, Word files, Markdown, and HTML into '
            'canonical Intermediate Representations with layout order, normalized entities, '
            'TextRank summaries, knowledge graphs, and RAG-ready chunks.'
            '</div>'
        )
        st.button("Launch Document Workbench  →", key="cta_open", on_click=go_to, args=("Document Workbench",))

    with right:
        render(hero_art())

    ticker()

    hist = st.session_state.history
    avg_fid = (
        f"{sum(h['fidelity_score'] for h in hist) / len(hist):.2f}"
        if hist else "0.90+"
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        metric_card("Documents filed", count=len(hist), delay=0.08)
    with c2:
        metric_card("Supported formats", count=len(FORMATS), suffix="+", delay=0.16)
    with c3:
        metric_card("Mean fidelity", avg_fid, sub="4-axis composite score", delay=0.24)

    section("01", "System Architecture")

    rows = "".join(
        f'<div class="row">'
        f'<span class="n">{num}</span><span class="t">{esc(title)}</span>'
        f'<span class="d">{esc(desc)}</span><span class="tg">{esc(tag)}</span></div>'
        for num, title, desc, tag in CAPABILITIES
    )
    render(f'<div class="index">{rows}</div>')

    if hist:
        section("02", "Recent Corpus Filings")
        ledger(list(reversed(hist))[:4], len(hist))


# =====================================================
# 02 · DOCUMENT WORKBENCH
# =====================================================

elif page == "Document Workbench":
    page_head(
        "02", "Workbench",
        "Ingest any artifact.",
        '<span class="hl">Inspect the structure</span> inside.',
        "Upload single or batch documents, or load a built-in sample to run full layout reconstruction, "
        "entity normalization, TextRank summarization, knowledge graphing, and multi-format export.",
    )

    chips = "".join(f'<span class="chip">{esc(f)}</span>' for f in FORMATS)
    render(f'<div class="chips rise">{chips}</div>')

    if EXTRACTOR_ERROR is not None:
        notice("err", "Engine offline", f"The extraction module could not be loaded: {EXTRACTOR_ERROR}")

    with st.expander("Pipeline configuration", expanded=False):
        cfg1, cfg2, cfg3, cfg4 = st.columns(4)
        with cfg1:
            opt_ocr_fallback = st.checkbox("Scanned PDF OCR fallback", value=True)
        with cfg2:
            opt_cv_pre = st.checkbox("CV image preprocessing (Sauvola / Deskew)", value=True)
        with cfg3:
            opt_use_cache = st.checkbox("SHA-256 SQLite cache", value=True)
        with cfg4:
            opt_chunk_tokens = st.slider("RAG chunk target (tokens)", min_value=80, max_value=500, value=220, step=20)

    uploaded_files = st.file_uploader(
        "Choose one or more documents",
        type=FORMATS,
        accept_multiple_files=True,
        key="uploader",
        label_visibility="collapsed",
    )

    # Built-in Sample Corpus Quick-Loaders
    sample_candidates = [p for p in ["sample.pdf", "sample.docx", "sample.xlsx", "sample.png", "sample.txt"] if Path(p).is_file()]
    if sample_candidates and EXTRACTOR_ERROR is None:
        render('<div class="cap" style="margin-top:12px">Quick-run built-in sample corpus</div>')
        s_cols = st.columns(len(sample_candidates))
        for col, spath in zip(s_cols, sample_candidates):
            with col:
                if st.button(f"Run {spath}", key=f"sample_{spath}"):
                    ph = st.empty()
                    ph.markdown(flat(LOADER), unsafe_allow_html=True)
                    started = time.time()
                    try:
                        out = _extract_with_cache(
                            Path(spath),
                            use_cache=opt_use_cache,
                            chunk_tokens=opt_chunk_tokens,
                            enable_ocr_fallback=opt_ocr_fallback,
                            enable_image_preprocessing=opt_cv_pre,
                        )
                        rem = MIN_LOADER_SECONDS - (time.time() - started)
                        if rem > 0:
                            time.sleep(rem)
                        ph.empty()
                        _file_in_session(spath, out)
                        cache_note = " (SHA-256 cache hit)" if out.get("cache_hit") else ""
                        notice("ok", "Processed", f"Sample {spath} processed in {out['summary']['processing_time_ms']} ms{cache_note}.")
                    except Exception as err:  # noqa: BLE001
                        ph.empty()
                        notice("err", "Failed", str(err))

    if uploaded_files:
        total_bytes = sum(getattr(f, "size", 0) or 0 for f in uploaded_files)
        notice("info", "Staged", f"{len(uploaded_files)} file(s) · {human_size(total_bytes)}")

        if st.button("Run Extraction Pipeline", key="extract_btn", disabled=EXTRACTOR_ERROR is not None):
            ph = st.empty()
            ph.markdown(flat(LOADER), unsafe_allow_html=True)
            started = time.time()
            processed_cnt = 0
            failures = []

            with tempfile.TemporaryDirectory() as tmp_dir:
                for up in uploaded_files:
                    try:
                        safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(up.name).name) or "document"
                        fpath = Path(tmp_dir) / safe_name
                        raw_b = up.getvalue()
                        fpath.write_bytes(raw_b)
                        out = _extract_with_cache(
                            fpath,
                            raw_bytes=raw_b,
                            use_cache=opt_use_cache,
                            chunk_tokens=opt_chunk_tokens,
                            enable_ocr_fallback=opt_ocr_fallback,
                            enable_image_preprocessing=opt_cv_pre,
                        )
                        _file_in_session(up.name, out)
                        processed_cnt += 1
                    except Exception as err:  # noqa: BLE001
                        failures.append(f"{up.name}: {err}")

            rem = MIN_LOADER_SECONDS - (time.time() - started)
            if rem > 0:
                time.sleep(rem)
            ph.empty()

            if processed_cnt:
                notice("ok", "Complete", f"Processed {processed_cnt} document(s) into canonical IR.")
            for fail in failures:
                notice("err", "Failed", fail)

    # ---------- Active Result Inspector ----------
    results_map = st.session_state.results_map
    if results_map:
        keys = list(reversed(list(results_map.keys())))
        active_key = st.session_state.active_result_key
        if active_key not in results_map:
            active_key = keys[0]

        if len(keys) > 1:
            active_key = st.selectbox("Inspecting document", keys, index=keys.index(active_key))
            st.session_state.active_result_key = active_key

        res = results_map[active_key]
        ir = res["ir"]
        prov = ir["provenance"]
        analytics = ir["analytics"]
        clf = analytics["classification"]
        lex = analytics["lexical"]
        read = lex["readability"]
        quality = ir["quality"]
        entities = ir["entities"]
        kg = ir["knowledge_graph"]
        chunks = ir["chunks"]
        tables = ir["tables"]
        cleaning_rep = ir.get("cleaning_report", {})

        section("→", f"Inspection · {prov['file_name']}")

        m1, m2, m3, m4 = st.columns(4)
        with m1:
            metric_card(
                "Domain archetype",
                clf["predicted_domain"].replace("_", " ").title(),
                sub=f"Confidence {clf['confidence'] * 100:.1f}%",
                small=True,
            )
        with m2:
            metric_card(
                "Fidelity grade",
                f"Grade {quality['grade']}",
                sub=f"Composite {quality['overall_fidelity']:.3f}",
            )
        with m3:
            metric_card(
                "Shannon entropy",
                f"{lex['shannon_entropy_bits']:.2f}",
                sub=f"bits/tok · V={lex['vocabulary_size']}",
            )
        with m4:
            metric_card(
                "Entities / Chunks",
                f"{entities['total_entities']} / {len(chunks)}",
                sub=f"{ir['telemetry']['timings_ms']['total']} ms total",
            )

        t_diag, t_struct, t_ent, t_kg, t_prov, t_exp = st.tabs([
            "Diagnostics & NLP",
            "Structure & Tables",
            "Entities & Summary",
            "Knowledge Graph & RAG",
            "Provenance & Tree",
            "Exports",
        ])

        with t_diag:
            col_a, col_b = st.columns(2, gap="large")
            with col_a:
                render('<div class="cap">Zero-shot domain probability distribution</div>')
                bars_html = "".join(
                    progress_bar(dom.replace("_", " "), prob * 100.0, f"{prob * 100:.1f}%")
                    for dom, prob in list(clf["probabilities"].items())[:6]
                )
                render(f'<div class="card-box">{bars_html}</div>')

                render('<div class="cap">Extraction fidelity breakdown</div>')
                q_bars = "".join(
                    progress_bar(k.replace("_", " "), v * 100.0, f"{v:.3f}", "ok")
                    for k, v in quality["breakdown"].items()
                )
                render(f'<div class="card-box">{q_bars}</div>')

            with col_b:
                render('<div class="cap">Information-theoretic &amp; readability profile</div>')
                kv_table([
                    ("Tokens / Vocabulary", f"{lex['token_count']} / {lex['vocabulary_size']}"),
                    ("Sentences", lex["sentence_count"]),
                    ("Guiraud's Root TTR", lex["guiraud_root_ttr"]),
                    ("Hapax Legomena Ratio", lex["hapax_legomena_ratio"]),
                    ("Flesch Reading Ease", read["flesch_reading_ease"]),
                    ("Flesch-Kincaid Grade", read["flesch_kincaid_grade"]),
                    ("Coleman-Liau Index", read["coleman_liau_index"]),
                    ("Automated Readability (ARI)", read["automated_readability_index"]),
                ])

                render('<div class="cap" style="margin-top:16px">Linguistic cleaning telemetry</div>')
                kv_table([
                    ("Ligatures expanded", cleaning_rep.get("ligatures_expanded", 0)),
                    ("Hyphenations repaired", cleaning_rep.get("hyphenations_repaired", 0)),
                    ("Lines unwrapped", cleaning_rep.get("lines_unwrapped", 0)),
                    ("Zero-width stripped", cleaning_rep.get("zero_width_removed", 0)),
                    ("Compression ratio", cleaning_rep.get("compression_ratio", 1.0)),
                ])

        with t_struct:
            col_s1, col_s2 = st.columns([0.9, 1.1], gap="large")
            with col_s1:
                render('<div class="cap">Reconstructed section hierarchy</div>')
                sections = ir.get("sections", [])
                if sections:
                    def _render_sec(nodes, depth=0):
                        html_parts = []
                        for nd in nodes:
                            pad = depth * 18
                            pg = f"p.{nd['page']}" if nd.get("page") else ""
                            html_parts.append(
                                f'<div style="padding:6px 0 6px {pad}px; border-bottom:1px solid var(--hair);">'
                                f'<b>{esc(nd["title"])}</b> '
                                f'<span style="font:500 10.5px var(--mono); color:var(--mute);">H{nd["level"]} {esc(pg)} · {len(nd["block_ids"])} blocks</span>'
                                f'</div>'
                            )
                            if nd.get("children"):
                                html_parts.append(_render_sec(nd["children"], depth + 1))
                        return "".join(html_parts)
                    render(f'<div class="card-box">{_render_sec(sections)}</div>')
                else:
                    render('<div class="card-box">No hierarchical headings detected; document stored as flat blocks.</div>')

            with col_s2:
                render('<div class="cap">Reconstructed Markdown view</div>')
                st.code(res["markdown"][:12000], language="markdown")

            if tables:
                render('<div class="cap" style="margin-top:14px">Extracted &amp; statistically profiled tables</div>')
                for idx, tbl in enumerate(tables):
                    title = tbl.get("title") or tbl.get("sheet_name") or tbl["table_id"]
                    with st.expander(f"{title} ({tbl['row_count']} rows × {tbl['column_count']} cols)", expanded=(idx == 0)):
                        st.dataframe(
                            [dict(zip(tbl["headers"], r)) for r in tbl["rows"][:200]],
                            use_container_width=True,
                        )
                        prof_rows = []
                        for col_nm in tbl["headers"]:
                            ctype = tbl["column_types"].get(col_nm, "text")
                            prof = tbl["column_profiles"].get(col_nm, {})
                            summary_str = (
                                f"min={prof.get('min')}, mean={prof.get('mean')}, max={prof.get('max')}, std={prof.get('std')}"
                                if "mean" in prof
                                else f"unique={prof.get('unique_count', 0)}, nulls={prof.get('null_count', 0)}"
                            )
                            prof_rows.append({"Column": col_nm, "Type": ctype, "Profile": summary_str})
                        st.table(prof_rows)
                        if table_to_csv:
                            st.download_button(
                                label=f"Download {tbl['table_id']} CSV",
                                data=table_to_csv(tbl),
                                file_name=f"{tbl['table_id']}.csv",
                                mime="text/csv",
                                key=f"csv_{active_key}_{idx}",
                            )

        with t_ent:
            c_e1, c_e2 = st.columns(2, gap="large")
            with c_e1:
                render('<div class="cap">Normalized structured entities</div>')
                ent_rows = [
                    ("Emails", ", ".join(entities["emails"]) or "—"),
                    ("Phone numbers", ", ".join(entities["phone_numbers"]) or "—"),
                    ("Dates (ISO-8601)", ", ".join(f"{d['raw']} → {d['iso_8601']}" for d in entities["dates"]) or "—"),
                    ("Monetary amounts", ", ".join(f"{a['raw']} ({a['currency']})" for a in entities["monetary_amounts"]) or "—"),
                    ("Percentages", ", ".join(p["raw"] for p in entities["percentages"]) or "—"),
                    ("Reference IDs", ", ".join(entities["identifiers"]["reference_ids"]) or "—"),
                    ("DOIs / arXiv", ", ".join(entities["identifiers"]["dois"] + entities["identifiers"]["arxiv_ids"]) or "—"),
                    ("URLs", ", ".join(entities["urls"]) or "—"),
                ]
                kv_table(ent_rows)

                if entities["key_value_pairs"]:
                    render('<div class="cap" style="margin-top:18px">Detected Key-Value fields</div>')
                    kv_table([(kv["key"], kv["value"]) for kv in entities["key_value_pairs"][:20]])

                if map_to_custom_schema is not None:
                    render('<div class="cap" style="margin-top:18px">Custom JSON schema mapper</div>')
                    schema_input = st.text_input(
                        "Target fields (comma-separated)",
                        value="name, email, date, invoice_number, total_amount",
                        key=f"schema_{active_key}",
                    )
                    fields = [f.strip() for f in schema_input.split(",") if f.strip()]
                    if fields:
                        mapped_res = map_to_custom_schema(ir, fields)
                        st.caption(f"Schema coverage: {mapped_res['coverage_ratio'] * 100:.0f}%")
                        st.json(mapped_res["mapped"], expanded=1)

            with c_e2:
                render('<div class="cap">TextRank keyphrases (PageRank centrality)</div>')
                kps = analytics.get("keyphrases", [])
                if kps:
                    max_sc = max(k["score"] for k in kps) or 1.0
                    kp_bars = "".join(
                        progress_bar(kp["phrase"], (kp["score"] / max_sc) * 100.0, f"{kp['score']:.4f} (×{kp['frequency']})", "ink")
                        for kp in kps
                    )
                    render(f'<div class="card-box">{kp_bars}</div>')
                else:
                    render('<div class="card-box">Insufficient lexical tokens for TextRank graph.</div>')

                render('<div class="cap">Extractive summary (central sentences)</div>')
                summ = analytics.get("extractive_summary", [])
                if summ:
                    summ_html = "".join(
                        f'<p style="margin:0 0 10px 0;"><b>[S{s["index"] + 1} · {s["salience"]:.3f}]</b> {esc(s["text"])}</p>'
                        for s in summ
                    )
                    render(f'<div class="card-box">{summ_html}</div>')
                else:
                    render('<div class="card-box">No multi-sentence prose available for extractive summarization.</div>')

        with t_kg:
            gm = kg.get("metrics", {})
            g1, g2, g3, g4 = st.columns(4)
            with g1:
                metric_card("Graph nodes", gm.get("node_count", 0))
            with g2:
                metric_card("Co-occurrence edges", gm.get("edge_count", 0))
            with g3:
                metric_card("Graph density", gm.get("density", 0.0))
            with g4:
                metric_card("Components", gm.get("connected_components", 0))

            render('<div class="cap" style="margin-top:16px">Entity &amp; concept co-occurrence topology</div>')
            render(knowledge_graph_svg(kg))

            render('<div class="cap" style="margin-top:20px">Structure-aware RAG semantic chunks</div>')
            for chk in chunks[:15]:
                sec_lbl = " › ".join(chk["section_path"]) if chk["section_path"] else "Root"
                with st.expander(f"{chk['chunk_id']} · [{chk['chunk_type']}] · {sec_lbl} ({chk['estimated_tokens']} tok)"):
                    st.text(chk["text"])

        with t_prov:
            render('<div class="cap">Cryptographic &amp; pipeline provenance</div>')
            kv_table([
                ("SHA-256 Digest", prov["sha256"]),
                ("Byte Size", f"{prov['byte_size']} bytes ({human_size(prov['byte_size'])})"),
                ("Detected MIME", prov["detected_mime"]),
                ("Magic Signature Match", "VERIFIED" if prov["signature_match"] else "MISMATCH"),
                ("Encoding", prov.get("encoding") or "binary / container"),
                ("Ingested (UTC)", prov["ingested_at_utc"]),
                ("Extraction / Clean / NLP (ms)", f"{ir['telemetry']['timings_ms']['extraction']} / {ir['telemetry']['timings_ms']['cleaning']} / {ir['telemetry']['timings_ms']['scientific_nlp']}"),
            ])

            raw_tab, clean_tab = st.tabs(["Raw Extractor Output", "Cleaned Nested Output"])
            with raw_tab:
                st.json(res["data"], expanded=1)
            with clean_tab:
                st.json(res["cleaned_data"], expanded=1)

        with t_exp:
            stem = re.sub(r"[^\w\-]+", "_", Path(prov["file_name"]).stem).strip("_") or "docustruct_out"
            ir_json_str = to_json(ir) if to_json else json.dumps(ir, indent=2, default=str)
            kg_json_str = to_json(kg) if to_json else json.dumps(kg, indent=2, default=str)
            legacy_json_str = to_json(res["cleaned_data"]) if to_json else json.dumps(res["cleaned_data"], indent=2, default=str)

            d1, d2, d3, d4, d5 = st.columns(5)
            with d1:
                st.download_button("Canonical IR JSON", data=ir_json_str, file_name=f"{stem}_ir.json", mime="application/json")
            with d2:
                st.download_button("Markdown (.md)", data=res["markdown"], file_name=f"{stem}.md", mime="text/markdown")
            with d3:
                st.download_button("RAG Chunks (.jsonl)", data=res["chunks_jsonl"], file_name=f"{stem}_chunks.jsonl", mime="application/x-ndjson")
            with d4:
                st.download_button("Knowledge Graph", data=kg_json_str, file_name=f"{stem}_graph.json", mime="application/json")
            with d5:
                st.download_button("Cleaned JSON", data=legacy_json_str, file_name=f"{stem}_structured.json", mime="application/json")

            preview = ir_json_str[:PREVIEW_LIMIT]
            if len(ir_json_str) > PREVIEW_LIMIT:
                preview += "\n… preview trimmed — download Canonical IR JSON for complete output."
            st.code(preview, language="json")


# =====================================================
# 03 · CORPUS HISTORY, BM25 SEARCH & DIFF
# =====================================================

elif page == "Corpus History":
    page_head(
        "03", "Corpus History",
        "Search, compare &amp;",
        '<span class="hl">audit your corpus.</span>',
        "Persistent SQLite corpus filings with Okapi BM25 passage retrieval, cross-document entity linking, and structural diff.",
    )

    repo = _get_repo()
    db_docs = repo.list_documents() if repo is not None else []
    hist = db_docs if db_docs else st.session_state.history

    if hist:
        c1, c2, c3 = st.columns(3)
        with c1:
            metric_card("Persisted filings", count=len(hist))
        with c2:
            ent_key = "total_entities" if db_docs else "entities"
            metric_card("Indexed entities", count=sum(h[ent_key] for h in hist))
        with c3:
            t_key = "processing_time_ms" if db_docs else "time_ms"
            mean_ms = round(sum(h[t_key] for h in hist) / len(hist), 1)
            metric_card("Mean latency", f"{mean_ms} ms")

        tab_filings, tab_search, tab_diff = st.tabs([
            "Corpus Filings",
            "BM25 Search & Entity Links",
            "Document Diff",
        ])

        with tab_filings:
            normalized_hist = [
                {
                    "file_name": h["file_name"],
                    "file_type": str(h.get("file_extension") or h.get("file_type") or "").lstrip(".").upper(),
                    "document_type": h["document_type"],
                    "domain": h.get("domain", "general"),
                    "fidelity_grade": h.get("fidelity_grade", "—"),
                    "entities": h.get("total_entities", h.get("entities", 0)),
                    "time_ms": h.get("processing_time_ms", h.get("time_ms", 0)),
                    "processed_at": str(h.get("created_at_utc") or h.get("processed_at", ""))[:19].replace("T", " "),
                }
                for h in hist
            ]
            ledger(normalized_hist, len(normalized_hist))
            render('<div style="height:14px"></div>')
            st.download_button(
                "Download Corpus Manifest JSON",
                data=json.dumps(hist, indent=2, default=str),
                file_name="docustruct_corpus_manifest.json",
                mime="application/json",
            )

        with tab_search:
            if repo is None:
                notice("err", "Unavailable", "SQLite CorpusRepository could not be loaded.")
            else:
                q = st.text_input("Okapi BM25 query across all persisted RAG chunks", placeholder="e.g. John Smith invoice engineering")
                if q.strip():
                    hits = repo.search_bm25(q.strip(), top_k=10)
                    if hits:
                        render(f'<div class="cap">{len(hits)} ranked passage(s) matched</div>')
                        for hit in hits:
                            sec_lbl = " › ".join(hit["section_path"]) if hit["section_path"] else "Root"
                            with st.expander(f"[{hit['score']:.3f}] {hit['file_name']} · {sec_lbl} ({hit['chunk_id']})"):
                                st.write(hit["snippet"])
                                st.caption(f"Domain: {hit['domain']} | Grade: {hit['fidelity_grade']} | Matched: {', '.join(hit['matched_terms'])}")
                    else:
                        notice("info", "No matches", f"No chunks matched '{q}'.")

                links = repo.get_entity_cross_links(min_docs=2)
                render('<div class="cap" style="margin-top:20px">Cross-document entity links (shared across 2+ files)</div>')
                if links:
                    kv_table([
                        (f"{lk['entity_type']}: {lk['display_value']}", ", ".join(d["file_name"] for d in lk["documents"]))
                        for lk in links[:20]
                    ])
                else:
                    render('<div class="card-box">No shared entities across multiple filings yet. Process 2+ related documents to surface links.</div>')

        with tab_diff:
            if repo is None or len(db_docs) < 2:
                render('<div class="card-box">Persist at least 2 documents in the corpus to run structural and entity diff comparison.</div>')
            else:
                doc_labels = {f"#{d['id']} · {d['file_name']} ({d['sha256'][:8]})": d["id"] for d in db_docs}
                keys_list = list(doc_labels.keys())
                dcol1, dcol2 = st.columns(2)
                with dcol1:
                    sel_a = st.selectbox("Baseline document (A)", keys_list, index=min(1, len(keys_list) - 1))
                with dcol2:
                    sel_b = st.selectbox("Target document (B)", keys_list, index=0)

                diff = repo.compare_documents(doc_labels[sel_a], doc_labels[sel_b])
                dm1, dm2, dm3 = st.columns(3)
                with dm1:
                    metric_card("Text similarity", f"{diff['text_similarity_ratio'] * 100:.1f}%")
                with dm2:
                    metric_card("Fidelity delta", f"{diff['fidelity_delta']:+.3f}")
                with dm3:
                    metric_card("Table delta", f"{diff['table_count_delta']:+d}")

                kv_table([
                    ("Shared entities", ", ".join(diff["shared_entities"]) or "—"),
                    ("Added in B", ", ".join(diff["added_entities"]) or "—"),
                    ("Removed from A", ", ".join(diff["removed_entities"]) or "—"),
                ])
                if diff["unified_diff"]:
                    st.code("\n".join(diff["unified_diff"]), language="diff")
    else:
        render(EMPTY)


# =====================================================
# 04 · SYSTEM & API
# =====================================================

elif page == "System & API":
    page_head(
        "04", "System & API",
        "Architecture &amp;",
        '<span class="hl">runtime telemetry.</span>',
        "Live backend probing across document parsers, OCR engines, OpenCV pipelines, NLP modules, SQLite store, and the ASGI REST API.",
    )

    flash = st.session_state.pop("flash", None)
    if flash:
        notice("ok", "Done", flash)

    section("01", "Environment")
    repo = _get_repo()
    db_count = len(repo.list_documents(limit=500)) if repo is not None else 0
    kv_table([
        ("Application", "DocuStruct Document Engineering Workbench"),
        ("Engine Version", "2.0.0"),
        ("Python Runtime", caps.python_version if caps else "Unknown"),
        ("Tesseract OCR", caps.tesseract_version if (caps and caps.tesseract_version) else "Not detected"),
        ("CV Preprocessing Mode", "OpenCV + Sauvola + Deskew" if (caps and caps.cv_pipeline_ready) else "PyMuPDF / Tesseract CLI Fallback"),
        ("SQLite Corpus DB", str(repo.db_path) if repo is not None else "Disabled"),
        ("Persisted Documents", db_count),
    ])

    section("02", "Active Pipeline Modules")
    modules = [
        ("Layout-Aware PDF (XY-Cut + Tables)", bool(caps and caps.modules.get("pymupdf"))),
        ("Structure-Preserving DOCX / OOXML", True),
        ("Excel / CSV Statistical Profiler", bool(caps and caps.modules.get("openpyxl"))),
        ("Tesseract OCR Engine", bool(caps and caps.ocr_ready)),
        ("OpenCV Computer Vision Pipeline", bool(caps and caps.cv_pipeline_ready)),
        ("Linguistic Cleaner (Ligature + Hyphen)", True),
        ("Normalized Entity & Schema Mapper", True),
        ("Entropy, Readability & Classifier Engine", True),
        ("TextRank Keyphrases & Summarizer", True),
        ("Co-occurrence Knowledge Graph", True),
        ("SQLite Cache + Okapi BM25 Search", repo is not None),
        ("ASGI REST API + OpenAPI /docs", True),
    ]
    render(
        '<div class="kv">'
        + "".join(
            f'<div class="kvr"><span class="k">{esc(name)}</span><span class="dots"></span>'
            f'<span class="chip {"ok" if live else "soon"}">{"ACTIVE" if live else "FALLBACK / OFF"}</span></div>'
            for name, live in modules
        )
        + "</div>"
    )

    section("03", "REST API Endpoints")
    kv_table([
        ("GET /health", "Service liveness & engine version"),
        ("GET /capabilities", "Live parser, OCR, and CV backend diagnostics"),
        ("GET /openapi.json & /docs", "OpenAPI 3.0.3 schema & Swagger UI"),
        ("POST /extract", "Multipart upload (?format=ir|markdown|chunks|summary|legacy)"),
        ("POST /extract/batch", "Multi-file or ZIP archive batch ingestion"),
        ("POST /extract/template", "Custom target JSON schema field mapping"),
        ("GET /corpus", "List persisted documents & entity cross-links"),
        ("GET /corpus/search?q=...", "Okapi BM25 passage search across corpus"),
        ("GET /corpus/diff?a=1&b=2", "Structural & entity diff between two filings"),
    ])
    st.code("python cli.py serve --host 127.0.0.1 --port 8000", language="bash")

    render('<div style="height:14px"></div>')
    st.button("Clear session & SQLite corpus", key="clear_hist", on_click=clear_session)


# =====================================================
# FOOTER
# =====================================================

render(
    '<div class="footer">'
    '<span>DocuStruct v2.0 · Intelligent Document Engineering Platform</span>'
    f'<span>Python · Canonical IR · TextRank · Starlette API · {datetime.now().year}</span>'
    '</div>'
)
