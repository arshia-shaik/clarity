"""The little CSS that Streamlit's theme can't express. Everything else is in .streamlit/config.toml."""
import streamlit as st


def is_dark():
    return st.context.theme.type == "dark"


def inject():
    shadow = "0 1px 2px rgba(0,0,0,.4)" if is_dark() else "0 1px 2px rgba(16,50,57,.05), 0 6px 20px rgba(16,50,57,.05)"
    card, accent = ("#152427", "#4fb3bf") if is_dark() else ("#ffffff", "#1f6f78")
    st.html(f"""<style>
[class*="st-key-card"], [data-testid="stMetric"] {{
  background: {card}; box-shadow: {shadow}; border-radius: 16px;
}}
[data-testid="stMetric"] svg, [data-testid="stMetric"] canvas {{ background: transparent !important; }}
[class*="st-key-tile"] button {{
  min-height: 84px; justify-content: flex-start; text-align: left; box-shadow: {shadow};
  transition: transform .15s ease, border-color .15s ease;
}}
[class*="st-key-tile"] button:hover {{ transform: translateY(-2px); border-color: {accent}; }}
[class*="st-key-tile"] button > div {{ width: 100%; justify-content: flex-start; }}
.st-key-hero {{
  background: radial-gradient(900px 320px at 88% -20%, rgba(108,201,211,.38), transparent 65%),
              linear-gradient(120deg, #0f3239, #1f6f78);
  border-radius: 22px; padding: 2.2rem 2.2rem 1.8rem;
}}
.st-key-hero h1, .st-key-hero p {{ color: #fff; }}
.hero-stats {{ display: flex; flex-wrap: wrap; gap: .6rem 2.2rem; color: #d4e9eb; font-size: .9rem; }}
.hero-stats b {{ color: #fff; font-size: 1.2rem; margin-right: .3rem; }}
@media (prefers-reduced-motion: reduce) {{ [class*="st-key-tile"] button {{ transition: none; }} }}
</style>""")


def header(title, caption):
    st.title(title, anchor=False)
    st.markdown(f":gray[{caption}]")
