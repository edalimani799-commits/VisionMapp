import streamlit as st


def apply_styles():
    st.markdown("""
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
    :root { --vm-purple:#7950D8; --vm-green:#20B486; --vm-amber:#F4A340; --vm-red:#E45B65; --vm-bg:#F5F6FA; --vm-card:#FFFFFF; --vm-text:#172033; --vm-muted:#778197; --vm-border:#E6E8EF; }
    html, body, [class*="css"], .stApp { font-family:'Inter',sans-serif; }
    .stApp { background:var(--vm-bg); }
    .block-container { padding-top:2rem; max-width:1200px; }
    h1,h2,h3 { color:var(--vm-text); font-weight:600; letter-spacing:-0.2px; }
    h1 { font-size:1.9rem; }
    h2 { font-size:1.35rem; }
    h3 { font-size:1.1rem; }
    p, label, .stMarkdown { color:var(--vm-text); }
    .vm-header { background:var(--vm-card); border:1px solid var(--vm-border); border-left:5px solid var(--vm-purple); border-radius:16px; padding:22px 26px; margin-bottom:26px; box-shadow:0 1px 3px rgba(23,32,51,0.06); }
    .vm-header h1 { margin:0; color:var(--vm-purple); }
    .vm-header p { margin:6px 0 0 0; color:var(--vm-muted); font-size:0.95rem; }
    div[data-testid="stMetric"] { background:var(--vm-card); border:1px solid var(--vm-border); border-radius:14px; padding:18px 20px; box-shadow:0 1px 3px rgba(23,32,51,0.06); }
    div[data-testid="stMetricLabel"] p { color:var(--vm-muted); font-size:0.82rem; font-weight:500; text-transform:uppercase; letter-spacing:0.4px; }
    div[data-testid="stMetricValue"] { color:var(--vm-text); font-size:1.9rem; font-weight:700; }
    .stTabs [data-baseweb="tab-list"] { gap:4px; border-bottom:1px solid var(--vm-border); }
    .stTabs [data-baseweb="tab"] { font-size:0.95rem; font-weight:500; color:var(--vm-muted); padding:10px 16px; }
    .stTabs [aria-selected="true"] { color:var(--vm-purple); font-weight:600; }
    .stButton > button, .stFormSubmitButton > button { background:var(--vm-purple); color:#FFFFFF; border:none; border-radius:10px; padding:10px 22px; font-weight:500; transition:all 0.15s ease; }
    .stButton > button:hover, .stFormSubmitButton > button:hover { background:#6840C4; color:#FFFFFF; transform:translateY(-1px); }
    .stDownloadButton > button { background:var(--vm-green); color:#FFFFFF; border:none; border-radius:10px; padding:10px 22px; font-weight:500; }
    div[data-testid="stForm"], div[data-testid="stDataFrame"], .js-plotly-plot { background:var(--vm-card); border:1px solid var(--vm-border); border-radius:14px; padding:18px; box-shadow:0 1px 3px rgba(23,32,51,0.06); }
    div[data-testid="stAlert"] { border-radius:12px; border:none; }
    section[data-testid="stSidebar"] { background:var(--vm-card); border-right:1px solid var(--vm-border); }
    section[data-testid="stSidebar"] h1 { font-size:1.25rem; color:var(--vm-purple); }
    .stTextInput input, .stTextArea textarea, .stSelectbox div[data-baseweb="select"] > div { border-radius:10px; border-color:var(--vm-border); }
    </style>
    <div class="vm-header">
    <h1>VisionMapp</h1>
    <p>Understand Better. Teach Smarter. Improve Together.</p>
    </div>
    """, unsafe_allow_html=True)
