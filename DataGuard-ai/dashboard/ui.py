"""Shared look for the DataGuard AI dashboard: void black, blue and green. Theme CSS, cards, figures, badges, empty states.

Colour meaning is the same on every page: green allowed (PASS), amber needs a person (WARN), red not allowed (FAIL),
blue for neutral figures and the AI. Badges carry words as well as colour, so meaning survives colour blindness.
The React views use the same tokens (pipeline_component/src/styles.css).
"""
from __future__ import annotations

import html

import streamlit as st

PRODUCT = "DataGuard AI"
TAGLINE = "AI-Powered Purpose-Aware Data Governance Engine"

# Colours for figures and legends, all readable on the dark panels.
PASS, WARN, FAIL, AI = "#35D392", "#F5BE55", "#FF7A7A", "#58A6FF"
BLUE, PLAIN = "#58A6FF", "#E9EFF6"

THEME_CSS = """
<style>
:root {
  --void: #050709; --panel: #0C1218; --raised: #141C25; --line: #263341; --ink: #E9EFF6; --soft: #A3B1C1;
  --blue: #58A6FF; --navy: #0F2744; --green: #35D392; --pine: #0B3325; --amber: #F5BE55; --umber: #3A2A0A; --red: #FF7A7A; --wine: #401518;
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stMainBlockContainer"] { max-width: 1280px; padding: 2.4rem 2.4rem 4rem; }
h2, h3 { font-weight: 700 !important; letter-spacing: -0.015em; }
h3 { font-size: 1.35rem !important; padding-top: 1.2rem !important; }
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p { color: var(--soft) !important; opacity: 1 !important; font-size: 15px; max-width: 90ch; }
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primary"] p { color: var(--void) !important; font-weight: 700; }
[data-testid="stBaseButton-secondary"]:hover { background: var(--navy) !important; border-color: var(--blue) !important; color: var(--ink) !important; }
[data-testid^="stBaseButton"]:focus-visible { outline: 2px solid var(--blue) !important; outline-offset: 3px; }
[data-testid="stForm"], [data-testid="stExpander"] details { background: var(--panel); }
[data-testid="stVegaLiteChart"] { background: var(--panel); outline: 1px solid var(--line); outline-offset: -1px; border-radius: 10px; }
[data-testid="stTabs"] [role="tab"] p { font-weight: 600; font-size: 16px; }
[data-testid="stSidebar"] [data-testid="stElementContainer"]:has([role="radiogroup"]), [data-testid="stSidebar"] [data-testid="stRadio"], [data-testid="stSidebar"] [role="radiogroup"], [data-testid="stSidebar"] [role="radiogroup"] > * { width: 100% !important; }
[data-testid="stSidebar"] [role="radiogroup"] { gap: 2px; }
[data-testid="stSidebar"] [role="radiogroup"] label { width: 100%; padding: 8px 12px; border-radius: 8px; }
[data-testid="stSidebar"] [role="radiogroup"] label > div > div:first-child:not([data-testid]) { display: none; }  /* the row highlight replaces the radio dot */
[data-testid="stSidebar"] [role="radiogroup"] label p { font-weight: 500; font-size: 16px; color: var(--soft); }
[data-testid="stSidebar"] [role="radiogroup"] label:hover { background: var(--raised); }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) { background: var(--navy); }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p { color: var(--ink); font-weight: 700; }
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:focus-visible) { outline: 2px solid var(--blue); }
[data-testid="stToast"], [data-testid="stSkillsNudge"] { display: none !important; }
/* product blocks */
.muted { color: var(--soft); font-size: 15px; }
.brand { padding: 0 0 14px; }
.brand .name { font-size: 24px; font-weight: 800; letter-spacing: -0.02em; line-height: 1.1; }
.brand .tag-line { font-size: 14px; color: var(--soft); line-height: 1.4; margin-top: 6px; }
.hero { margin: 0 0 20px; }
.hero .title { font-size: clamp(28px, 3.4vw, 38px); font-weight: 800; letter-spacing: -0.025em; line-height: 1.1; }
.hero .sub { font-size: 17px; line-height: 1.5; margin-top: 8px; max-width: 72ch; color: var(--soft); }
.card { padding: 18px 20px; border: 1px solid var(--line); border-radius: 10px; background: var(--panel); margin-bottom: 16px; overflow-wrap: anywhere; }
.card h4 { margin: 0 0 8px; padding: 0; font-size: 17px; font-weight: 700; }
.card.slim { padding: 12px 16px; margin-bottom: 10px; }
.badge { display: inline-block; padding: 2px 10px; font-size: 14px; font-weight: 600; border-radius: 6px; margin: 0 6px 6px 0; background: var(--raised); color: var(--ink); }
.badge.pass { background: var(--pine); color: var(--green); } .badge.warn { background: var(--umber); color: var(--amber); }
.badge.fail { background: var(--wine); color: var(--red); } .badge.ai, .badge.info { background: var(--navy); color: var(--blue); }
.kpi { border: 1px solid var(--line); border-radius: 10px; background: var(--panel); margin-bottom: 14px; padding: 14px 18px; min-height: 138px; }
.kpi .k-label { font-size: 15px; font-weight: 600; }
.kpi .k-value { font-size: 34px; font-weight: 700; letter-spacing: -0.02em; line-height: 1.25; color: var(--accent); font-variant-numeric: tabular-nums; }
.kpi .k-sub { font-size: 14px; color: var(--soft); line-height: 1.35; overflow-wrap: anywhere; }
.empty { border: 1px dashed #3A4B5E; border-radius: 10px; padding: 22px; color: var(--soft); margin-bottom: 14px; }
.empty .e-title { color: var(--ink); font-weight: 700; font-size: 18px; margin-bottom: 4px; }
.legend-row { display: flex; gap: 18px; flex-wrap: wrap; font-size: 15px; margin: 2px 0 8px; }
.legend-row span::before { content: ""; display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 7px; vertical-align: -1px; background: var(--c); }
@media (prefers-reduced-motion: reduce) { * { transition: none !important; } }
</style>
"""


def inject_theme() -> None:
    st.markdown(THEME_CSS, unsafe_allow_html=True)


def esc(text) -> str:
    return html.escape(str(text))


def badge(text: str, kind: str = "neutral") -> str:
    return f'<span class="badge {kind}">{esc(text)}</span>'


def decision_badge(decision: str | None) -> str:
    kind = {"PASS": "pass", "WARN": "warn", "FAIL": "fail"}.get(decision or "", "neutral")
    return badge(decision or "n/a", kind)


def ai_badge(text: str) -> str:
    return badge(text, "ai")


def kpi(label: str, value, sub: str = "", accent: str = BLUE) -> str:
    return (f'<div class="kpi" style="--accent:{accent}"><div class="k-label">{esc(label)}</div>'
            f'<div class="k-value">{esc(value)}</div><div class="k-sub">{esc(sub)}</div></div>')


def hero(title: str, sub: str) -> None:
    st.markdown(f'<div class="hero"><div class="title">{esc(title)}</div>'
                f'<div class="sub">{esc(sub)}</div></div>', unsafe_allow_html=True)


def card(title: str, body: str) -> str:
    return f'<div class="card"><h4>{esc(title)}</h4>{body}</div>'


def empty_state(title: str, body: str) -> None:
    st.markdown(f'<div class="empty"><div class="e-title">{esc(title)}</div>{esc(body)}</div>', unsafe_allow_html=True)


def legend(items: list[tuple[str, str]]) -> None:
    spans = "".join(f'<span style="--c:{c}">{esc(t)}</span>' for t, c in items)
    st.markdown(f'<div class="legend-row">{spans}</div>', unsafe_allow_html=True)


def brand_sidebar() -> None:
    st.sidebar.markdown(f'<div class="brand"><div class="name">{PRODUCT}</div>'
                        f'<div class="tag-line">{TAGLINE}</div></div>', unsafe_allow_html=True)
