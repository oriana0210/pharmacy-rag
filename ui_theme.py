"""Shared visual theme — matches the personal site (blog-v2).

Design tokens taken from blog-v2 (app/globals.css, components/hero,
components/projects):
  - dark background #050505, light background #F5F5F2, text #F5F5F5 / #111111
  - hero glow accents: blue / violet / cyan radial gradients at low opacity
  - cards: 24px radius (rounded-3xl), 1px border white/10, zinc-950 surface
  - buttons: full pill radius, white-on-dark primary
  - section labels: uppercase, letter-spacing 0.28-0.32em, white/45
  - headings: semibold, tight tracking (-0.03em)

Streamlit cannot use the site's Tailwind classes, so the same tokens are
expressed here as injected CSS plus .streamlit/config.toml theme colours.
Streamlit is only the UI (User Interface) layer; business logic is untouched.
"""
import streamlit as st

CSS = """
<style>
  .block-container{max-width:1200px;padding-top:2.2rem;padding-bottom:3.5rem}
  html,body,[class*="css"]{font-family:-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
  h1{font-size:2.55rem!important;font-weight:600!important;letter-spacing:-0.03em!important;line-height:1.08!important}
  h2{font-size:1.65rem!important;font-weight:600!important;letter-spacing:-0.02em!important;margin-top:1.6rem!important}
  h3{font-size:1.2rem!important;font-weight:600!important;letter-spacing:-0.01em!important}
  p,li{line-height:1.65}
  [data-testid="stSidebar"]{background:#0A0A0B;border-right:1px solid rgba(255,255,255,.10)}
  [data-testid="stMetric"]{background:#101012;border:1px solid rgba(255,255,255,.10);border-radius:16px;padding:14px 16px}
  [data-testid="stMetricValue"]{font-weight:600;letter-spacing:-0.02em}
  .stButton>button,.stDownloadButton>button{border-radius:999px;border:1px solid rgba(255,255,255,.16);
    padding:.45rem 1.3rem;font-weight:500;transition:transform .15s ease,background .15s ease}
  .stButton>button:hover,.stDownloadButton>button:hover{transform:translateY(-1px)}
  button[kind="primary"]{background:#F5F5F5!important;color:#050505!important;border-color:transparent!important}
  [data-testid="stExpander"]{background:#101012;border:1px solid rgba(255,255,255,.10);border-radius:16px}
  [data-baseweb="tab-list"]{gap:.4rem}
  [data-baseweb="tab"]{border-radius:999px;padding:.35rem 1rem}
  [data-testid="stDataFrame"]{border:1px solid rgba(255,255,255,.10);border-radius:16px;overflow:hidden}
  input,textarea,[data-baseweb="select"]>div{border-radius:12px!important}
  .yh-hero{position:relative;overflow:hidden;border:1px solid rgba(255,255,255,.10);border-radius:24px;
    background:
      radial-gradient(480px 240px at 18% 0%, rgba(59,130,246,.28), transparent 65%),
      radial-gradient(420px 220px at 82% 10%, rgba(139,92,246,.22), transparent 65%),
      radial-gradient(380px 220px at 55% 115%, rgba(34,211,238,.16), transparent 65%),
      #0A0A0B;
    padding:30px 34px;margin-bottom:1.4rem}
  .yh-eyebrow{font-size:.72rem;font-weight:500;letter-spacing:.32em;text-transform:uppercase;color:rgba(245,245,245,.45);margin:0 0 .7rem}
  .yh-hero h1{margin:0 0 .55rem!important}
  .yh-sub{color:rgba(245,245,245,.62);font-size:1rem;line-height:1.65;max-width:46rem;margin:0}
  .yh-card{background:#101012;border:1px solid rgba(255,255,255,.10);border-radius:24px;padding:22px 24px;margin:.6rem 0 1rem}
  .small-muted{opacity:.62;font-size:.85rem}
  .gradeA{font-weight:700}
  .section-gap{margin-top:.4rem}
  hr{border-color:rgba(255,255,255,.10)!important}
</style>
"""


def apply_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def hero(eyebrow: str, title: str, subtitle: str) -> None:
    """Top banner in the personal site's hero language."""
    st.markdown(
        f"""<div class="yh-hero">
<p class="yh-eyebrow">{eyebrow}</p>
<h1>{title}</h1>
<p class="yh-sub">{subtitle}</p>
</div>""",
        unsafe_allow_html=True,
    )
