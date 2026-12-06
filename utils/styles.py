"""
VisionMapp design system.

One place for the colours and the look of the whole app:
  - dark navy sidebar with the user's profile card
  - light grey page, white cards, navy table headers
  - colourful statistic cards and arrow-shaped status tabs

Pages use the small helper functions below (stat_cards, status_tabs, ...)
so every panel looks the same.
"""
import html
from datetime import datetime

import streamlit as st

# ---- colour palette ----
NAVY = "#0F2557"
NAVY_DARK = "#0A1A40"
GREEN = "#22A447"
BLUE = "#1E9BD7"
PURPLE = "#7B3FE4"
PINK = "#E0338A"
RED = "#E53935"
ORANGE = "#F39C12"
GREY = "#8A94A6"
BG = "#EEF1F7"

# white graduation cap (like a school logo), used as the Admin profile picture
CAP_SVG = ('<svg width="38" height="38" viewBox="0 0 24 24" fill="none" stroke="#FFFFFF" stroke-width="1.6" '
           'stroke-linecap="round" stroke-linejoin="round"><path d="M2 9l10-5 10 5-10 5-10-5z"/>'
           '<path d="M6 11v5c0 1.5 2.7 3 6 3s6-1.5 6-3v-5"/><path d="M22 9v5"/></svg>')

CARD_COLOURS = {"navy": NAVY, "green": GREEN, "blue": BLUE, "purple": PURPLE,
                "pink": PINK, "red": RED, "orange": ORANGE, "grey": GREY}


def _html(text):
    """Streamlit treats an empty line as 'the HTML is over' and prints the rest as text.
    So we remove empty lines and the spaces at the start of every line."""
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def apply_styles():
    st.markdown(_html(f"""
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
    <style>
    :root {{ --vm-navy:{NAVY}; --vm-navy-dark:{NAVY_DARK}; --vm-green:{GREEN}; --vm-blue:{BLUE};
             --vm-purple:{PURPLE}; --vm-red:{RED}; --vm-orange:{ORANGE}; --vm-bg:{BG};
             --vm-card:#FFFFFF; --vm-text:#172033; --vm-muted:#6B7488; --vm-border:#E3E7EF; }}
    html, body, [class*="css"], .stApp {{ font-family:'Inter',sans-serif; }}
    .stApp {{ background:var(--vm-bg); }}
    .block-container {{ padding-top:4.2rem; max-width:1280px; }}
    h1,h2,h3 {{ color:var(--vm-text); font-weight:700; letter-spacing:-0.2px; }}
    h2 {{ font-size:1.3rem; }} h3 {{ font-size:1.08rem; }}

    /* ---------- sidebar ---------- */
    section[data-testid="stSidebar"] {{ background:linear-gradient(180deg,var(--vm-navy) 0%,var(--vm-navy-dark) 100%); }}
    section[data-testid="stSidebar"] * {{ color:#DDE4F4; }}
    section[data-testid="stSidebar"] .stButton > button {{ background:rgba(255,255,255,0.06); color:#FFFFFF;
        border:1px solid rgba(255,255,255,0.12); border-radius:10px; width:100%; }}
    section[data-testid="stSidebar"] .stButton > button:hover {{ background:rgba(255,255,255,0.14); }}
    section[data-testid="stSidebar"] .stButton > button {{ justify-content:flex-start; text-align:left; margin-bottom:-6px; }}
    section[data-testid="stSidebar"] .stButton > button > div {{ justify-content:flex-start; width:100%; }}
    section[data-testid="stSidebar"] .stButton > button p {{ text-align:left; }}
    section[data-testid="stSidebar"] .stButton > button[kind="primary"],
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {{
        background:rgba(255,255,255,0.18); border-left:4px solid var(--vm-green); font-weight:700; }}
    .vm-brand {{ display:flex; align-items:center; gap:10px; font-weight:800; font-size:1.15rem; color:#FFFFFF !important;
        padding:4px 0 14px 0; border-bottom:1px solid rgba(255,255,255,0.10); }}
    .vm-profile {{ text-align:center; padding:18px 0 14px 0; }}
    .vm-avatar {{ width:74px; height:74px; border-radius:50%; margin:0 auto 10px auto; display:flex; align-items:center;
        justify-content:center; font-size:2rem; background:rgba(255,255,255,0.08); border:3px solid rgba(255,255,255,0.25); }}
    .vm-profile .name {{ font-weight:700; color:#FFFFFF !important; font-size:1.02rem; }}
    .vm-role {{ display:inline-block; margin-top:5px; padding:2px 10px; border-radius:20px; font-size:0.72rem;
        background:rgba(255,255,255,0.12); color:#FFFFFF !important; }}
    .vm-menu-title {{ font-size:0.68rem; letter-spacing:1.4px; text-transform:uppercase; color:#8FA0C8 !important;
        margin:16px 0 4px 2px; font-weight:600; }}
    section[data-testid="stSidebar"] div[role="radiogroup"] label {{ padding:7px 10px; border-radius:8px; margin-bottom:2px; }}
    section[data-testid="stSidebar"] div[role="radiogroup"] label:hover {{ background:rgba(255,255,255,0.08); }}
    section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) {{
        background:rgba(255,255,255,0.12); border-left:3px solid var(--vm-green); }}

    /* ---------- top bar and page title ---------- */
    .vm-topbar {{ display:flex; justify-content:space-between; align-items:center; background:#FFFFFF;
        border:1px solid var(--vm-border); border-radius:12px; padding:12px 20px; margin-bottom:18px; }}
    .vm-topbar .title {{ font-weight:700; color:var(--vm-text); font-size:1.02rem; }}
    .vm-topbar .who {{ color:var(--vm-muted); font-size:0.88rem; }}
    .vm-topbar .who b {{ color:var(--vm-text); }}
    .vm-pagetitle {{ font-size:1.35rem; font-weight:800; color:var(--vm-text); margin:4px 0 14px 0; }}

    /* ---------- welcome banner ---------- */
    .vm-welcome {{ background:linear-gradient(120deg,var(--vm-navy) 0%,#1B3A86 100%); color:#FFFFFF; border-radius:14px;
        padding:22px 26px; display:flex; justify-content:space-between; align-items:center; margin-bottom:18px; }}
    .vm-welcome h2 {{ color:#FFFFFF; margin:0; font-size:1.35rem; }}
    .vm-welcome p {{ color:#C9D4EE; margin:4px 0 0 0; font-size:0.9rem; }}
    .vm-welcome .clock {{ text-align:right; }}
    .vm-welcome .clock b {{ font-size:1.6rem; display:block; color:#FFFFFF; }}
    .vm-welcome .clock span {{ color:#C9D4EE; font-size:0.82rem; }}

    /* ---------- statistic cards ---------- */
    .vm-stats {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(190px,1fr)); gap:14px; margin-bottom:18px; }}
    .vm-stat {{ border-radius:12px; padding:16px 18px; color:#FFFFFF; display:flex; gap:14px; align-items:center;
        box-shadow:0 4px 12px rgba(15,37,87,0.12); min-height:86px; }}
    .vm-stat .icon {{ width:44px; height:44px; border-radius:10px; background:rgba(255,255,255,0.18);
        display:flex; align-items:center; justify-content:center; font-size:1.35rem; flex-shrink:0; }}
    .vm-stat .num {{ font-size:1.55rem; font-weight:800; line-height:1.1; }}
    .vm-stat .lbl {{ font-size:0.72rem; font-weight:700; letter-spacing:0.6px; text-transform:uppercase; opacity:0.95; }}
    .vm-stat .sub {{ font-size:0.72rem; opacity:0.85; margin-top:2px; }}

    /* ---------- arrow-shaped status tabs ---------- */
    .vm-steps {{ display:flex; margin:4px 0 16px 0; }}
    .vm-step {{ flex:1; color:#FFFFFF; font-weight:700; font-size:0.78rem; letter-spacing:0.5px; text-transform:uppercase;
        text-align:center; padding:11px 8px 11px 22px; margin-right:-10px;
        clip-path:polygon(0 0, calc(100% - 14px) 0, 100% 50%, calc(100% - 14px) 100%, 0 100%, 14px 50%); }}
    .vm-step:first-child {{ clip-path:polygon(0 0, calc(100% - 14px) 0, 100% 50%, calc(100% - 14px) 100%, 0 100%); border-radius:8px 0 0 8px; }}

    /* ---------- tables (our own HTML tables) ---------- */
    .vm-table {{ width:100%; border-collapse:collapse; background:#FFFFFF; border-radius:10px; overflow:hidden; font-size:0.88rem; }}
    .vm-table th {{ background:var(--vm-navy); color:#FFFFFF; text-align:left; padding:11px 12px; font-size:0.74rem;
        letter-spacing:0.6px; text-transform:uppercase; }}
    .vm-table td {{ padding:11px 12px; border-bottom:1px solid var(--vm-border); color:var(--vm-text); }}
    .vm-table tr:hover td {{ background:#F6F8FC; }}
    .vm-pill {{ display:inline-block; padding:3px 10px; border-radius:20px; font-size:0.72rem; font-weight:700; }}
    .vm-pill.green {{ background:#E3F6E8; color:#1C8A3B; }} .vm-pill.red {{ background:#FDE7E7; color:#C62828; }}
    .vm-pill.grey {{ background:#EEF0F4; color:#5C6577; }} .vm-pill.blue {{ background:#E2F1FB; color:#1B7DB0; }}
    .vm-pill.orange {{ background:#FDF1DE; color:#B86E00; }} .vm-pill.purple {{ background:#EFE7FD; color:#5B2DB8; }}

    /* ---------- tables made of Streamlit rows (they can hold buttons) ---------- */
    [class*="st-key-vm_thead"] {{ background:var(--vm-navy); border-radius:10px 10px 0 0; padding:10px 14px 2px 14px; margin-bottom:-14px; }}
    [class*="st-key-vm_thead"] p {{ color:#FFFFFF !important; font-size:0.74rem; letter-spacing:0.6px; }}
    [class*="st-key-vm_row_"] {{ background:#FFFFFF; border-bottom:1px solid var(--vm-border); padding:6px 14px; margin-bottom:-14px; }}
    [class*="st-key-vm_row_"]:hover {{ background:#F6F8FC; }}
    [class*="st-key-vm_row_"] .stButton > button {{ background:#F1F4FA; color:var(--vm-navy); border:1px solid var(--vm-border);
        padding:2px 8px; min-height:32px; }}
    [class*="st-key-vm_row_"] .stButton > button:hover {{ background:#E3E9F6; color:var(--vm-navy); }}
    .vm-avatar-sm {{ display:inline-flex; width:30px; height:30px; border-radius:50%; background:var(--vm-navy); color:#FFFFFF;
        align-items:center; justify-content:center; font-weight:700; font-size:0.8rem; margin-right:6px; }}
    /* ---------- white boxes, buttons, inputs ---------- */
    div[data-testid="stForm"], div[data-testid="stDataFrame"], .js-plotly-plot, div[data-testid="stExpander"] {{
        background:var(--vm-card); border:1px solid var(--vm-border); border-radius:12px; }}
    div[data-testid="stForm"] {{ padding:18px; }}
    .stButton > button, .stFormSubmitButton > button {{ background:var(--vm-navy); color:#FFFFFF; border:none;
        border-radius:8px; font-weight:600; }}
    .stButton > button:hover, .stFormSubmitButton > button:hover {{ background:#1B3A86; color:#FFFFFF; }}
    .stButton > button[kind="primary"] {{ background:var(--vm-green); }}
    .stButton > button[kind="primary"]:hover {{ background:#1C8A3B; }}
    .stDownloadButton > button {{ background:var(--vm-green); color:#FFFFFF; border:none; border-radius:8px; font-weight:600; }}
    div[data-testid="stMetric"] {{ background:#FFFFFF; border:1px solid var(--vm-border); border-radius:12px; padding:14px 18px; }}
    .stTabs [data-baseweb="tab-list"] {{ gap:4px; border-bottom:1px solid var(--vm-border); }}
    .stTabs [aria-selected="true"] {{ color:var(--vm-navy); font-weight:700; }}
    div[data-testid="stAlert"] {{ border-radius:10px; }}
    .stTextInput input, .stTextArea textarea, .stSelectbox div[data-baseweb="select"] > div {{ border-radius:8px; }}

    /* ---------- login page ---------- */
    .vm-hero {{ background:linear-gradient(120deg,var(--vm-navy) 0%,#1B3A86 60%,#2B4FB0 100%); border-radius:18px;
        padding:42px 40px; color:#FFFFFF; margin-bottom:24px; }}
    .vm-hero h1 {{ color:#FFFFFF; font-size:2.3rem; margin:0; }}
    .vm-hero p {{ color:#C9D4EE; font-size:1.02rem; margin:8px 0 0 0; }}
    .vm-rolecard {{ background:#FFFFFF; border:1px solid var(--vm-border); border-radius:14px; padding:22px 18px 12px 18px;
        text-align:center; border-top:5px solid var(--vm-navy); }}
    .vm-rolecard .ico {{ width:64px; height:64px; margin:0 auto; border-radius:50%; background:var(--vm-navy);
        display:flex; align-items:center; justify-content:center; font-size:1.9rem; border:3px solid #C9D4EE; }}
    .vm-rolecard .t {{ font-weight:800; color:var(--vm-text); font-size:1.08rem; margin-top:6px; }}
    .vm-rolecard .d {{ color:var(--vm-muted); font-size:0.82rem; min-height:38px; margin-top:4px; }}
    .vm-demo {{ background:#FFF6E0; border:1px solid #F5D58A; color:#7A5300; border-radius:10px; padding:8px 14px;
        font-size:0.82rem; margin-bottom:14px; }}
    </style>
    """), unsafe_allow_html=True)


# =====================================================================
#  Small building blocks used by every panel
# =====================================================================
def _e(text):
    """Makes text safe to put inside HTML (so typed text cannot break the page)."""
    return html.escape(str(text))


def greeting():
    hour = datetime.now().hour
    return "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"


def topbar(title, user_name):
    st.markdown(f'<div class="vm-topbar"><span class="title">{_e(title)}</span>'
                f'<span class="who">🏫 VisionMapp School &nbsp;·&nbsp; Welcome, <b>{_e(user_name)}</b></span></div>',
                unsafe_allow_html=True)


def page_title(text, icon=""):
    st.markdown(f'<div class="vm-pagetitle">{icon} {_e(text)}</div>', unsafe_allow_html=True)


def welcome_banner(name, line):
    now = datetime.now()
    st.markdown(_html(f"""
    <div class="vm-welcome">
      <div><h2>{greeting()}, {_e(name)} 👋</h2><p>{_e(line)}</p></div>
      <div class="clock"><b>{now:%H:%M}</b><span>{now:%A, %d %B %Y}</span></div>
    </div>"""), unsafe_allow_html=True)


def stat_cards(cards):
    """cards = list of (number, label, colour name, icon, optional small text)."""
    parts = []
    for card in cards:
        num, label, colour, icon = card[:4]
        sub = card[4] if len(card) > 4 else ""
        bg = CARD_COLOURS.get(colour, colour)
        parts.append(f'<div class="vm-stat" style="background:{bg}"><div class="icon">{icon}</div>'
                     f'<div><div class="num">{_e(num)}</div><div class="lbl">{_e(label)}</div>'
                     f'{f"<div class=sub>{_e(sub)}</div>" if sub else ""}</div></div>')
    st.markdown(f'<div class="vm-stats">{"".join(parts)}</div>', unsafe_allow_html=True)


def status_tabs(steps):
    """steps = list of (label, count, colour name). Shows the arrow-shaped counters."""
    parts = [f'<div class="vm-step" style="background:{CARD_COLOURS.get(c, c)}">{_e(label)} ({_e(n)})</div>'
             for label, n, c in steps]
    st.markdown(f'<div class="vm-steps">{"".join(parts)}</div>', unsafe_allow_html=True)


def badge(text, colour="grey"):
    return f'<span class="vm-pill {colour}">{_e(text)}</span>'


def sidebar_profile(name, role, icon):
    st.sidebar.markdown(_html(f"""
    <div class="vm-brand">🗺️ VisionMapp</div>
    <div class="vm-profile"><div class="vm-avatar">{icon}</div>
      <div class="name">{_e(name)}</div><span class="vm-role">{_e(role)}</span></div>
    """), unsafe_allow_html=True)


def menu_title(text):
    st.sidebar.markdown(f'<div class="vm-menu-title">{_e(text)}</div>', unsafe_allow_html=True)
