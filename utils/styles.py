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

BRAND = "VisionMap AI"          # the product name, the same everywhere
DEFAULT_SCHOOL = "Yahya Kemal College – Tetovo"  # the school's name is a separate setting (Admin > Settings)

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
    .vm-pagetitle {{ font-size:1.4rem; font-weight:800; color:var(--vm-text); margin:4px 0 14px 0; display:flex;
        align-items:center; gap:12px; letter-spacing:-0.3px; }}
    .vm-pt-icon {{ width:40px; height:40px; border-radius:12px; display:inline-flex; align-items:center; justify-content:center;
        background:linear-gradient(135deg,var(--vm-purple),var(--vm-blue)); color:#fff; box-shadow:0 4px 12px rgba(123,63,228,.25); }}
    .vm-topbar .who {{ display:inline-flex; align-items:center; gap:12px; white-space:nowrap; }}
    .vm-topbar .school {{ display:inline-flex; align-items:center; gap:7px; font-weight:600; color:var(--vm-text); }}
    .vm-topbar .school svg {{ color:var(--vm-purple); }}
    .vm-topbar .sep {{ width:1px; height:18px; background:var(--vm-border); }}
    .vm-brand .logo {{ width:34px; height:34px; border-radius:10px; display:inline-flex; align-items:center; justify-content:center;
        background:linear-gradient(135deg,var(--vm-purple),var(--vm-green)); }}
    /* hide Streamlit's own Deploy button and the three-dot menu */
    [data-testid="stAppDeployButton"], .stAppDeployButton, [data-testid="stMainMenu"], #MainMenu,
    [data-testid="stToolbarActions"] {{ display:none !important; }}
    [data-testid="stDecoration"] {{ display:none !important; }}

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

    /* ---------- windows: question box + answer cards, the same in every panel (8 Dec) ---------- */
    .vm-desc {{ white-space:pre-wrap; background:#F7F8FB; border:1px solid #E3E7EF; border-radius:12px; padding:12px 14px;
      margin-bottom:10px; color:#172033; }}
    .vm-msg {{ border:1px solid #E3E7EF; border-radius:14px; padding:12px 14px; background:#fff; margin-bottom:6px; }}
    .vm-msg.unread {{ border-left:4px solid var(--vm-purple, #6C3FD1); background:#FBF9FF; }}
    .vm-msg .top {{ display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; font-size:.78rem; color:#6B7488; }}
    .vm-msg b {{ color:var(--vm-navy); }}
    .vm-msg .pv {{ font-size:.86rem; color:#3B4457; margin-top:4px; }}
    .vm-msg .ft, .vm-qbox .ft {{ text-align:right; font-size:.72rem; color:#6B7488; margin-top:6px; font-style:italic; }}
    .vm-qbox {{ position:relative; padding-top:30px !important; }}
    /* 9 Dec: ONE Overview box design for every panel (Admin, Teacher, Student) */
    .vm-ov {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; margin-bottom:10px; }}
    .vm-ov div {{ border:1px solid #E3E7EF; border-radius:12px; padding:8px 12px; background:#FAFBFD; }}
    .vm-ov span {{ display:block; font-size:.68rem; color:#6B7489; text-transform:uppercase; letter-spacing:.5px;
      font-weight:700; }}
    .vm-ov b {{ font-size:.9rem; color:#172033; word-break:break-word; }}
    @media (max-width: 640px) {{ .vm-ov {{ grid-template-columns:1fr; }} }}
    .vm-qbox .vm-corner {{ position:absolute; top:8px; right:10px; font-style:normal; }}

    /* ---------- tables made of Streamlit rows (they can hold buttons) ---------- */
    /* 13 Dec QA: on a phone the table keeps its columns and scrolls sideways (no squeezed, vertical text) */
    @media (max-width: 640px) {{
        [data-testid="stVerticalBlock"]:has(> [data-testid="stLayoutWrapper"] > [class*="st-key-vm_thead"]) {{ overflow-x:auto !important; }}
        [class*="st-key-vm_thead"], [class*="st-key-vm_row_"] {{ min-width:720px !important; }}
        .vm-topbar {{ flex-wrap:wrap; gap:6px; padding:10px 14px; }}
        .vm-topbar .who {{ white-space:normal !important; flex-wrap:wrap; gap:6px; }}
        .vm-topbar .sep {{ display:none; }}
    }}
    [class*="st-key-vm_thead"] {{ background:var(--vm-navy); border-radius:10px 10px 0 0; padding:10px 14px 2px 14px; margin-bottom:-14px; }}
    [class*="st-key-vm_thead"] p {{ color:#FFFFFF !important; font-size:0.74rem; letter-spacing:0.6px; }}
    [class*="st-key-vm_row_"] {{ background:#FFFFFF; border-bottom:1px solid var(--vm-border); padding:10px 14px;
        margin-bottom:-14px; min-height:62px; justify-content:center; }}
    [class*="st-key-vm_row_"] [data-testid="stHorizontalBlock"], [class*="st-key-vm_thead"] [data-testid="stHorizontalBlock"] {{
        gap:0.8rem !important; align-items:center; }}
    [class*="st-key-vm_row_"] [data-testid="stColumn"], [class*="st-key-vm_thead"] [data-testid="stColumn"] {{ min-width:0; }}
    [class*="st-key-vm_row_"] [data-testid="stHorizontalBlock"], [class*="st-key-vm_thead"] [data-testid="stHorizontalBlock"] {{
        flex-wrap:nowrap !important; }}
    [class*="st-key-vm_thead"] p {{ overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
    [class*="st-key-vm_row_"] [data-testid="stVerticalBlock"] {{ gap:0.15rem; }}
    [class*="st-key-vm_row_"] [data-testid="stMarkdownContainer"] p {{ margin:0; line-height:1.35; }}
    [class*="st-key-vm_row_"] [data-testid="stMarkdownContainer"] {{ overflow:hidden; }}
    [class*="st-key-vm_row_"] .vm-small, [class*="st-key-vm_row_"] .vm-sv-txt {{ display:block; overflow:hidden;
        text-overflow:ellipsis; white-space:nowrap; }}
    [class*="st-key-vm_row_"] .vm-sv-cell > div {{ min-width:0; }}
    [class*="st-key-vm_row_"] .vm-sv-t {{ display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }}
    /* action buttons in a row: small, side by side, never cut */
    [class*="st-key-vm_row_"] [data-testid="stColumn"] [data-testid="stHorizontalBlock"] {{ gap:6px !important;
        flex-wrap:nowrap !important; }}
    [class*="st-key-vm_row_"] [data-testid="stColumn"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
        flex:0 0 auto !important; width:auto !important; min-width:0 !important; }}
    [class*="st-key-vm_row_"] .stButton > button, [class*="st-key-vm_row_"] [data-testid="stPopover"] button {{
        min-width:36px; height:34px; padding:0 8px !important; justify-content:center; }}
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
    /* form "Save" buttons look like every other main button (green), in all panels */
    [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"] {{ background:var(--vm-green);
      border-color:var(--vm-green); color:#fff; }}
    [data-testid="stFormSubmitButton"] > button[kind="primaryFormSubmit"]:hover {{ background:#1C8A3B; }}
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
                f'<span class="who"><span class="school">{svg_icon("school", 16)}<span>{_e(school_name())}</span></span>'
                f'<span class="sep"></span><span>Welcome, <b>{_e(user_name)}</b></span></span></div>',
                unsafe_allow_html=True)


def page_title(text, icon=""):
    tile = f'<span class="vm-pt-icon">{svg_icon(icon, 20)}</span>' if icon else ""
    st.markdown(f'<div class="vm-pagetitle">{tile}{_e(text)}</div>', unsafe_allow_html=True)


def welcome_banner(name, line):
    now = datetime.now()
    st.markdown(_html(f"""
    <div class="vm-welcome">
      <div><h2>{greeting()}, {_e(name)}</h2><p>{_e(line)}</p></div>
      <div class="clock"><b>{now:%H:%M}</b><span>{now:%A, %d %B %Y}</span></div>
    </div>"""), unsafe_allow_html=True)


def stat_cards(cards):
    """cards = list of (number, label, colour name, icon, optional small text)."""
    parts = []
    for card in cards:
        num, label, colour, icon = card[:4]
        sub = card[4] if len(card) > 4 else ""
        bg = CARD_COLOURS.get(colour, colour)
        parts.append(f'<div class="vm-stat" style="background:{bg}"><div class="icon">{svg_icon(icon, 22, "#fff")}</div>'
                     f'<div><div class="num">{_e(num)}</div><div class="lbl">{_e(label)}</div>'
                     f'{f"<div class=sub>{_e(sub)}</div>" if sub else ""}</div></div>')
    st.markdown(f'<div class="vm-stats">{"".join(parts)}</div>', unsafe_allow_html=True)


def status_tabs(steps):
    """steps = list of (label, count, colour name). Shows the arrow-shaped counters."""
    parts = [f'<div class="vm-step" style="background:{CARD_COLOURS.get(c, c)}">{_e(label)} ({_e(n)})</div>'
             for label, n, c in steps]
    st.markdown(f'<div class="vm-steps">{"".join(parts)}</div>', unsafe_allow_html=True)


# ---------------- Dark mode for the Admin panel (8 Dec) ----------------
# The whole content area is inverted (light → dark, the colours keep their hue). Blocks that are already dark or
# strongly coloured (number cards, banners, table headers, avatars, pictures) are inverted a second time, so they
# look exactly as in light mode. The same rule covers pop-up windows, drop-down lists and charts, so no page can
# keep dark text on a dark background. The sidebar is already dark and stays as it is.
# ONE dark mode for every panel (Admin, Student; 8 Dec). The light page is turned dark with a 93 % inversion:
# white #FFFFFF becomes #121212 (background), dark text #172033 becomes about #E6E8EC (text), so normal text keeps far
# more than 4.5:1 contrast. Coloured blocks (cards, badges in headers, pictures) are inverted back so their colours stay.
_DARK_CSS = """
<style>
:root { color-scheme: dark; --vm-dark-bg:#121212; --vm-dark-text:#EDEDED; }
html, body, [data-testid="stApp"], [data-testid="stAppViewContainer"] { background:var(--vm-dark-bg) !important; }
[data-testid="stMain"], [data-testid="stHeader"], [data-testid="stDialog"] > div, [data-baseweb="popover"], [data-testid="stToast"] {
  filter: invert(.93) hue-rotate(180deg); }
[data-testid="stMain"] { background:#FFFFFF; }
:is([data-testid="stMain"], [data-testid="stDialog"] > div) :is(input, textarea)::placeholder { color:#6B7489 !important; opacity:1; }
:is([data-testid="stMain"], [data-testid="stDialog"] > div) :is(button, input, textarea, [role="tab"]):focus-visible {
  outline:3px solid #5B3CC4 !important; outline-offset:2px; }
:is([data-testid="stMain"], [data-testid="stDialog"] > div) :is(.vm-stat, .vm-welcome, .vm-step, .vm-code, .vm-hero-ai, .vm-ab-hero, .vm-hero,
  .vm-pt-icon, .vm-avatar-sm, .vm-sv-av, .vm-uo-av, .vm-st-av, .vm-ins-i, .vm-as-h span, .vm-set-h span, .vm-ab-h span,
  .vm-st-h span, .vm-profile-card .av, [class*="st-key-vm_thead"], .vm-gridt th, .vm-logt th, .vm-table th, img, video) {
  filter: invert(1) hue-rotate(180deg); }
</style>
"""


def apply_dark_mode():
    st.markdown(_DARK_CSS, unsafe_allow_html=True)


def dark_mode_button(dark, key):
    """The same Dark mode / Light mode button in every panel, placed and styled like Log out. True when clicked."""
    st.sidebar.markdown("<br>", unsafe_allow_html=True)
    return st.sidebar.button("☀ Light mode" if dark else "☾ Dark mode", key=key)


def filter_tabs(key, steps, default=None):
    """The Admin's coloured arrow tabs (see status_tabs), but clickable: filters a table.
    steps = list of (label, count, colour name). Returns the chosen label (kept in st.session_state[key])."""
    labels = [label for label, _, _ in steps]
    current = st.session_state.get(key, default or labels[0])
    if current not in labels:
        current = labels[0]
    css = [f".st-key-vm_ft_{key} [data-testid='stHorizontalBlock'] {{ gap:0 !important; flex-wrap:nowrap !important; "
           "overflow-x:auto; margin:4px 0 12px 0; }}",
           f".st-key-vm_ft_{key} [data-testid='stColumn'] {{ min-width:118px !important; margin-right:-10px; }}",
           f".st-key-vm_ft_{key} button {{ width:100%; border:none !important; border-radius:0 !important; color:#fff !important; "
           "font-weight:700 !important; font-size:.76rem !important; letter-spacing:.5px; text-transform:uppercase; "
           "padding:9px 8px 9px 22px !important; min-height:40px; "
           "clip-path:polygon(0 0, calc(100% - 14px) 0, 100% 50%, calc(100% - 14px) 100%, 0 100%, 14px 50%); "
           "opacity:.5; transition:opacity .15s; }}",
           f".st-key-vm_ft_{key} button:hover {{ opacity:.8; }}",
           f".st-key-vm_ft_{key} button p {{ color:#fff !important; }}",
           f".st-key-vm_ft_{key} [data-testid='stColumn']:first-child button {{ border-radius:8px 0 0 8px !important; "
           "clip-path:polygon(0 0, calc(100% - 14px) 0, 100% 50%, calc(100% - 14px) 100%, 0 100%); padding-left:12px !important; }}"]
    for i, (label, _, colour) in enumerate(steps, start=1):
        bg = CARD_COLOURS.get(colour, colour)
        css.append(f".st-key-vm_ft_{key} [data-testid='stColumn']:nth-child({i}) button {{ background:{bg} !important; "
                   + ("opacity:1; text-decoration:underline; text-underline-offset:4px; }}" if label == current else "}}"))
    st.markdown("<style>" + "\n".join(css) + "</style>", unsafe_allow_html=True)
    with st.container(key=f"vm_ft_{key}"):
        for col, (label, n, _) in zip(st.columns(len(steps)), steps):
            text = f"✓ {label} ({n})" if label == current else f"{label} ({n})"
            if col.button(text, key=f"ft_{key}_{label}", use_container_width=True):
                st.session_state[key] = label
                st.rerun()
    return current


def badge(text, colour="grey"):
    return f'<span class="vm-pill {colour}">{_e(text)}</span>'


def sidebar_profile(name, role, icon):
    st.sidebar.markdown(_html(f"""
    <div class="vm-brand"><span class="logo">{svg_icon("map", 20, "#fff")}</span>{BRAND}</div>
    <div class="vm-profile"><div class="vm-avatar">{svg_icon(icon, 34, "#fff") if icon in EMOJI_ICON else icon}</div>
      <div class="name">{_e(name)}</div><span class="vm-role">{_e(role)}</span></div>
    """), unsafe_allow_html=True)


def menu_title(text):
    st.sidebar.markdown(f'<div class="vm-menu-title">{_e(text)}</div>', unsafe_allow_html=True)


# =====================================================================
#  Small text helpers
# =====================================================================
_PLURALS = {"class": "classes", "child": "children", "analysis": "analyses"}


def plural(n, word):
    """1 student / 2 students (also 1 class / 2 classes)."""
    try:
        one = float(n) == 1
    except (TypeError, ValueError):
        one = False
    return f"{n} {word if one else _PLURALS.get(word, word + 's')}"


def school_name():
    """The school's name (Admin > Settings). The product name is always BRAND."""
    try:
        from utils.storage import get_setting
        return get_setting("school_name", DEFAULT_SCHOOL) or DEFAULT_SCHOOL
    except Exception:
        return DEFAULT_SCHOOL


# =====================================================================
#  ONE ICON SET (simple line icons) instead of emojis
# =====================================================================
_PATHS = {
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>'
             '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "cap": '<path d="M22 10 12 5 2 10l10 5 10-5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/><path d="M22 10v6"/>',
    "teacher": '<circle cx="12" cy="8" r="4"/><path d="M4 21v-1a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v1"/>',
    "school": '<path d="M3 21h18"/><path d="M5 21V8l7-4 7 4v13"/><path d="M9 21v-5h6v5"/><path d="M10 10h4"/>',
    "book": '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/><path d="M4 19.5V21h16"/>',
    "clipboard": '<rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 '
                 '2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="M9 12h6"/><path d="M9 16h4"/>',
    "check": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
    "message": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>'
            '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "key": '<circle cx="7.5" cy="15.5" r="5.5"/><path d="m21 2-9.6 9.6"/><path d="m15.5 7.5 3 3L22 7l-3-3"/>',
    "help": '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="4"/><path d="m4.93 4.93 4.24 4.24M14.83 14.83l4.24 '
            '4.24M14.83 9.17l4.24-4.24M4.93 19.07l4.24-4.24"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    "hourglass": '<path d="M5 22h14M5 2h14M17 22v-4.17a2 2 0 0 0-.59-1.42L12 12l-4.41 4.41A2 2 0 0 0 7 17.83V22M7 2v4.17'
                 'a2 2 0 0 0 .59 1.42L12 12l4.41-4.41A2 2 0 0 0 17 6.17V2"/>',
    "lock": '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    "archive": '<rect x="2" y="3" width="20" height="5" rx="1"/><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8"/>'
               '<path d="M10 12h4"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
    "sparkles": '<path d="M12 3l1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2z"/><path d="M19 3v4M17 5h4"/>',
    "chart": '<path d="M3 3v18h18"/><path d="M18 17V9M13 17V5M8 17v-3"/>',
    "trend": '<path d="m22 7-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/>',
    "bell": '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/>',
    "shield": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 '
              '6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
    "settings": '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73'
                'l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38'
                'a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18'
                'a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 '
                '0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1'
                '-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
    "child": '<circle cx="12" cy="12" r="10"/><path d="M8 14s1.5 2 4 2 4-2 4-2"/><path d="M9 9h.01M15 9h.01"/>',
    "map": '<path d="M14.1 5.55a2 2 0 0 0 1.8 0l3.65-1.83A1 1 0 0 1 21 4.62v12.76a1 1 0 0 1-.55.9l-4.55 2.27a2 2 0 0 1'
           '-1.8 0l-4.2-2.1a2 2 0 0 0-1.8 0l-3.65 1.83A1 1 0 0 1 3 19.38V6.62a1 1 0 0 1 .55-.9L8.1 3.45a2 2 0 0 1 1.8 0z"/>'
           '<path d="M15 5.76v15M9 3.24v15"/>',
    "edit": '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/>'
             '<path d="M12 17h.01"/>',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "bulb": '<path d="M15 14c.2-1 .7-1.7 1.5-2.5 1-.9 1.5-2.2 1.5-3.5A6 6 0 0 0 6 8c0 1 .2 2.2 1.5 3.5.7.7 1.3 1.5 1.5 2.5"/>'
            '<path d="M9 18h6"/><path d="M10 22h4"/>',
    "trophy": '<path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6"/><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18"/><path d="M4 22h16"/>'
              '<path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22"/><path d="M14 14.66V17c0 .55.47.98.97 '
              '1.21C16.15 18.75 17 20.24 17 22"/><path d="M18 2H6v7a6 6 0 0 0 12 0V2z"/>',
    "send": '<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',
    "eye": '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
}
EMOJI_ICON = {"👥": "users", "🎓": "cap", "👩‍🏫": "teacher", "🏫": "school", "📚": "book", "👪": "users",
              "📝": "clipboard", "📑": "clipboard", "✅": "check", "✔": "check", "💬": "message", "🔗": "link",
              "🔑": "key", "🆘": "help", "⏰": "clock", "⏳": "hourglass", "🔒": "lock", "🗄️": "archive",
              "🗂️": "archive", "📅": "calendar", "🧠": "sparkles", "🤖": "sparkles", "📊": "chart", "📈": "trend",
              "🔔": "bell", "⚙️": "settings", "🧒": "child", "🗺️": "map", "🛡️": "shield", "✏️": "edit", "👁️": "eye"}


def svg_icon(name, size=22, colour="currentColor"):
    """A line icon as SVG. name can be an icon name or one of the old emojis."""
    name = EMOJI_ICON.get(name, name)
    if name not in _PATHS:
        return _e(name)
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{colour}" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{_PATHS[name]}</svg>')


def overview_boxes(sender=None, sent_to=None, received=None, created_at=None, updated_at=None, category=None,
                   priority=None, status=None, edited_by=None, edited_at=None, extra=()):
    """9 Dec: the shared Overview boxes of every message / request / plan window (Admin, Teacher, Student).
    Only real values are shown: an empty field is left out (nothing is invented). "Edited by" appears only when
    the item was really edited and the editor is known. Never used for anonymous survey answers."""
    pairs = [("From", sender), ("Sent to", sent_to), ("Received", str(received)[:16] if received else None),
             ("Created at", str(created_at)[:16] if created_at else None),
             ("Last updated", str(updated_at)[:16] if updated_at else None),
             ("Category", category), ("Priority", priority), ("Status", status)] + list(extra)
    if edited_by and edited_at and str(edited_at) not in ("nan", "None"):
        pairs.append(("Edited by", f"{edited_by} · {str(edited_at)[:16]}"))
    cells = "".join(f"<div><span>{_e(k)}</span><b>{_e(str(v))}</b></div>" for k, v in pairs
                    if v not in (None, "", "nan", "None"))
    return f"<div class='vm-ov'>{cells}</div>"


def fill_blanks(fields):
    """13 Dec: the ONE check for required fields in every panel. fields = {label shown on the field: value}.
    Empty fields block the submit: the message "Fill the blanks" appears and the empty fields get a red frame.
    Returns True when everything is filled in."""
    empty = [label for label, value in fields.items() if not str(value or "").strip()]
    if not empty:
        return True
    safe = [label.replace("\\", "").replace('"', '\\"').replace("<", "") for label in empty]
    css = "".join(
        f'[data-testid="stTextInputRootElement"]:has(input[aria-label="{label}"]), '
        f'[data-testid="stTextAreaRootElement"]:has(textarea[aria-label="{label}"]), '
        f'[data-baseweb="input"]:has(input[aria-label="{label}"]), '
        f'[data-baseweb="textarea"]:has(textarea[aria-label="{label}"]), '
        f'[data-testid="stSelectbox"]:has(input[aria-label="{label}"]) > div > div '
        "{ border:2px solid #E53935 !important; border-radius:8px; }" for label in safe)
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    st.error("Fill the blanks: " + ", ".join(label.rstrip(" *") for label in empty), icon=":material/error:")
    return False
