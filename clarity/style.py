"""The little CSS that Streamlit's theme can't express. Everything else is in .streamlit/config.toml."""
import streamlit as st


def is_dark():
    return st.context.theme.type == "dark"


def inject():
    shadow = "0 1px 2px rgba(0,0,0,.4)" if is_dark() else "0 1px 2px rgba(16,50,57,.05), 0 6px 20px rgba(16,50,57,.05)"
    card, accent = ("#152427", "#4fb3bf") if is_dark() else ("#ffffff", "#1f6f78")
    soft, line, muted, text = (("#1a2d31", "#2c4449", "#9fb4b8", "#e6eff0") if is_dark()
                               else ("#eef4f4", "#dfe7e8", "#5b6f74", "#17252a"))
    st.html(f"""<style>
.jy-icon {{ font-family: "Material Symbols Rounded"; font-size: 1.35rem; line-height: 1; font-weight: 400; }}
.jy-flow {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 1.6rem; margin: .4rem 0 .8rem; }}
.jy-step {{ position: relative; background: {card}; color: {text}; border: 1.5px solid {line}; border-radius: 16px;
  padding: 1.1rem; display: flex; flex-direction: column; gap: .3rem; box-shadow: {shadow}; }}
.jy-step > .jy-icon {{ width: 2.6rem; height: 2.6rem; border-radius: 50%; display: grid; place-items: center;
  background: {soft}; color: {accent}; margin-bottom: .3rem; }}
.jy-step span:last-child {{ color: {muted}; font-size: .88rem; line-height: 1.4; }}
.jy-step:not(:last-child)::after {{ content: ""; position: absolute; top: 2.4rem; left: 100%; width: 1.6rem; height: 3px;
  background: repeating-linear-gradient(90deg, {accent} 0 6px, transparent 6px 12px); opacity: .45; }}
.jy-step.done, .jy-step.active {{ border-color: {accent}; }}
.jy-step.done > .jy-icon, .jy-step.active > .jy-icon {{ background: {accent}; color: {card}; }}
.jy-step.done::after {{ opacity: 1; animation: jy-move .6s linear infinite; }}
.jy-step.active > .jy-icon {{ animation: jy-pulse 1s ease-in-out infinite; }}
@keyframes jy-move {{ to {{ background-position: 12px 0; }} }}
@keyframes jy-pulse {{ 50% {{ transform: scale(1.12); }} }}
.jy-person {{ background: {card}; color: {text}; border: 1px solid {line}; border-radius: 16px; padding: 1.2rem; box-shadow: {shadow}; }}
.jy-who {{ display: flex; align-items: center; gap: .7rem; }}
.jy-who > .jy-icon {{ width: 2.4rem; height: 2.4rem; border-radius: 50%; display: grid; place-items: center; background: {soft}; color: {accent}; }}
.jy-who div, .jy-email div {{ display: flex; flex-direction: column; min-width: 0; }}
.jy-who div span, .jy-sub, .jy-email div span {{ color: {muted}; font-size: .82rem; }}
.jy-total {{ font-size: 2rem; font-weight: 700; margin-top: .9rem; line-height: 1.1; }}
.jy-sub {{ margin-bottom: .8rem; }}
.jy-region, .jy-email {{ display: flex; align-items: center; gap: .6rem; padding: .5rem .7rem; border-radius: 10px; background: {soft}; margin-top: .4rem; }}
.jy-region > span:nth-child(2) {{ flex: 1; }}
.jy-region .jy-icon, .jy-email > .jy-icon {{ color: {accent}; font-size: 1.15rem; }}
.jy-region.off {{ background: transparent; outline: 1px dashed {line}; outline-offset: -1px; color: {muted}; }}
.jy-region.off .jy-icon, .jy-email.off > .jy-icon {{ color: {muted}; }}
.jy-email {{ margin-top: .8rem; }}
.jy-email b {{ overflow-wrap: anywhere; font-size: .75rem; }}
.jy-receipt {{ color: {muted}; font-size: .74rem; margin-top: .8rem; overflow-wrap: anywhere; }}
@media (max-width: 900px) {{ .jy-flow {{ grid-template-columns: 1fr; gap: .7rem; }} .jy-step::after {{ display: none; }} }}
@media (prefers-reduced-motion: reduce) {{ .jy-step::after, .jy-step > .jy-icon {{ animation: none !important; }} }}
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
.st-key-hero h1, .st-key-hero p, .st-key-hero_file button {{ color: #fff !important; }}
.hero-stats {{ display: flex; flex-wrap: wrap; gap: .6rem 2.2rem; color: #d4e9eb; font-size: .9rem; }}
.hero-stats b {{ color: #fff; font-size: 1.2rem; margin-right: .3rem; }}
@media (prefers-reduced-motion: reduce) {{ [class*="st-key-tile"] button {{ transition: none; }} }}
</style>""")


def header(title, caption):
    st.title(title, anchor=False)
    st.markdown(f":gray[{caption}]")
