"""Design tokens and CSS injection for the Agent Console (ChatGPT-inspired Dark + Light themes)."""

from __future__ import annotations

import streamlit as st

DARK_THEME = {
    "bg": "#212121",
    "surface": "#2F2F2F",
    "surface_alt": "#171717",
    "surface_hover": "#383838",
    "bubble_user": "#2F2F2F",
    "code_bg": "#171717",
    "border": "rgba(255, 255, 255, 0.10)",
    "text": "#ECECEC",
    "muted": "#A3A3A3",
    "primary": "#10A37F",
    "secondary": "#19C37D",
    "success": "#10A37F",
    "warning": "#F59E0B",
    "danger": "#EF4444",
    "shadow": "0 8px 30px rgba(0, 0, 0, 0.28)",
}

LIGHT_THEME = {
    "bg": "#FFFFFF",
    "surface": "#F4F4F4",
    "surface_alt": "#F9F9F9",
    "surface_hover": "#ECECEC",
    "bubble_user": "#F4F4F4",
    "code_bg": "#F4F4F4",
    "border": "rgba(0, 0, 0, 0.09)",
    "text": "#0D0D0D",
    "muted": "#5D5D5D",
    "primary": "#10A37F",
    "secondary": "#0E8A6D",
    "success": "#10A37F",
    "warning": "#D97706",
    "danger": "#DC2626",
    "shadow": "0 6px 24px rgba(0, 0, 0, 0.06)",
}


def inject_console_css(theme_mode: str = "dark") -> None:
    """Inject Agent Console CSS variables, typography, cards, and responsive layout."""
    t = LIGHT_THEME if theme_mode == "light" else DARK_THEME
    css = f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

    :root {{
      --ac-bg: {t["bg"]};
      --ac-surface: {t["surface"]};
      --ac-surface-alt: {t["surface_alt"]};
      --ac-surface-hover: {t["surface_hover"]};
      --ac-bubble-user: {t["bubble_user"]};
      --ac-code-bg: {t["code_bg"]};
      --ac-border: {t["border"]};
      --ac-text: {t["text"]};
      --ac-muted: {t["muted"]};
      --ac-primary: {t["primary"]};
      --ac-secondary: {t["secondary"]};
      --ac-success: {t["success"]};
      --ac-warning: {t["warning"]};
      --ac-danger: {t["danger"]};
      --ac-shadow: {t["shadow"]};
    }}

    html, body, [class*="css"], .stApp {{
      font-family: ui-sans-serif, 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif !important;
      background-color: var(--ac-bg) !important;
      color: var(--ac-text) !important;
      -webkit-font-smoothing: antialiased;
    }}

    header[data-testid="stHeader"] {{
      background-color: var(--ac-bg) !important;
      border-bottom: 1px solid transparent;
    }}

    code, pre, .ac-mono {{
      font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace !important;
    }}

    .block-container {{
      padding-top: 3.1rem !important;
      padding-bottom: 2.6rem !important;
      max-width: 1540px !important;
    }}

    [data-testid="stSidebar"] {{
      background-color: var(--ac-surface-alt) !important;
      border-right: 1px solid var(--ac-border) !important;
    }}

    .ac-topbar {{
      background: transparent;
      border-bottom: 1px solid var(--ac-border);
      padding: 6px 4px 12px 4px;
      margin-bottom: 18px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }}

    .ac-brand {{
      display: flex;
      align-items: center;
      gap: 11px;
    }}

    .ac-logo {{
      width: 34px;
      height: 34px;
      border-radius: 999px;
      background: rgba(16, 163, 127, 0.14);
      border: 1px solid rgba(16, 163, 127, 0.35);
      color: var(--ac-primary);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
    }}

    .ac-title {{ font-weight: 600; font-size: 1.02rem; color: var(--ac-text); line-height: 1.25; letter-spacing: -0.01em; }}
    .ac-subtitle {{ font-size: 0.78rem; color: var(--ac-muted); }}

    .ac-hero {{
      text-align: center;
      padding: 26px 12px 16px 12px;
    }}
    .ac-hero-title {{
      font-size: 1.85rem;
      font-weight: 600;
      letter-spacing: -0.025em;
      color: var(--ac-text);
      margin-bottom: 6px;
    }}
    .ac-hero-sub {{
      font-size: 0.88rem;
      color: var(--ac-muted);
    }}

    .ac-user-row {{
      display: flex;
      justify-content: flex-end;
      margin: 8px 0 16px 0;
    }}
    .ac-user-bubble {{
      max-width: 82%;
      background: var(--ac-bubble-user);
      border: 1px solid var(--ac-border);
      color: var(--ac-text);
      border-radius: 22px;
      padding: 12px 18px;
      font-size: 0.94rem;
      line-height: 1.5;
      box-shadow: 0 2px 10px rgba(0, 0, 0, 0.08);
    }}

    .ac-assistant-head {{
      display: flex;
      align-items: center;
      gap: 10px;
      margin: 6px 0 12px 0;
    }}
    .ac-assistant-avatar {{
      width: 28px;
      height: 28px;
      border-radius: 999px;
      background: var(--ac-primary);
      color: #FFFFFF;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-size: 0.85rem;
      flex-shrink: 0;
    }}
    .ac-assistant-label {{
      font-weight: 600;
      font-size: 0.92rem;
      color: var(--ac-text);
    }}
    .ac-assistant-meta {{
      font-family: 'JetBrains Mono', monospace;
      font-size: 0.72rem;
      color: var(--ac-muted);
    }}

    .ac-badge {{
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 5px 12px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
      font-family: 'JetBrains Mono', monospace;
      border: 1px solid;
      white-space: nowrap;
    }}

    .ac-badge-live {{
      color: var(--ac-success);
      border-color: rgba(16, 163, 127, 0.45);
      background: rgba(16, 163, 127, 0.12);
    }}

    .ac-badge-demo {{
      color: var(--ac-warning);
      border-color: rgba(245, 158, 11, 0.45);
      background: rgba(245, 158, 11, 0.12);
    }}

    .ac-panel-header {{
      font-size: 0.71rem;
      font-weight: 600;
      letter-spacing: 0.07em;
      text-transform: uppercase;
      color: var(--ac-muted);
      margin: 6px 0 8px 4px;
    }}

    .ac-card {{
      background: var(--ac-surface-alt);
      border: 1px solid var(--ac-border);
      border-radius: 18px;
      padding: 16px 18px;
      margin-bottom: 12px;
    }}

    .ac-agent-card {{
      background: transparent;
      border: 1px solid transparent;
      border-radius: 10px;
      padding: 7px 10px;
      margin-bottom: 3px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      transition: background-color 0.15s ease, border-color 0.15s ease;
    }}
    .ac-agent-card:hover {{
      background: var(--ac-surface);
    }}

    .ac-agent-card.is-working {{
      background: var(--ac-surface);
      border-color: rgba(16, 163, 127, 0.55);
      box-shadow: 0 0 0 1px rgba(16, 163, 127, 0.25);
    }}

    .ac-agent-card.is-waiting {{
      background: var(--ac-surface);
      border-color: rgba(245, 158, 11, 0.55);
    }}

    .ac-agent-left {{ display: flex; align-items: center; gap: 9px; min-width: 0; }}
    .ac-agent-icon {{ font-size: 0.95rem; flex-shrink: 0; }}
    .ac-agent-name {{ font-size: 0.84rem; font-weight: 600; color: var(--ac-text); }}
    .ac-agent-role {{ font-size: 0.71rem; color: var(--ac-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}

    .ac-dot {{
      width: 9px;
      height: 9px;
      border-radius: 999px;
      flex-shrink: 0;
      display: inline-block;
    }}
    .ac-dot-idle {{ background: var(--ac-muted); opacity: 0.45; }}
    .ac-dot-working {{ background: var(--ac-primary); box-shadow: 0 0 8px var(--ac-primary); }}
    .ac-dot-waiting {{ background: var(--ac-warning); box-shadow: 0 0 8px var(--ac-warning); }}
    .ac-dot-done {{ background: var(--ac-success); }}
    .ac-dot-failed {{ background: var(--ac-danger); }}

    .ac-timeline {{
      border-left: 1.5px solid var(--ac-border);
      margin-left: 8px;
      padding-left: 14px;
    }}

    .ac-trace-item {{
      position: relative;
      background: var(--ac-surface-alt);
      border: 1px solid var(--ac-border);
      border-radius: 12px;
      padding: 9px 12px;
      margin-bottom: 8px;
    }}

    .ac-trace-item::before {{
      content: "";
      position: absolute;
      left: -19.5px;
      top: 14px;
      width: 9px;
      height: 9px;
      border-radius: 999px;
      background: var(--ac-primary);
      border: 2px solid var(--ac-bg);
    }}

    .ac-trace-head {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 0.82rem;
      font-weight: 600;
      color: var(--ac-text);
    }}

    .ac-trace-meta {{
      font-family: 'JetBrains Mono', monospace;
      font-size: 0.71rem;
      color: var(--ac-muted);
      margin-top: 4px;
    }}

    .ac-loop-pill {{
      background: rgba(16, 163, 127, 0.12);
      border: 1px solid rgba(16, 163, 127, 0.4);
      color: var(--ac-secondary);
      border-radius: 12px;
      padding: 7px 11px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 0.78rem;
      margin-bottom: 10px;
    }}

    .ac-source-card {{
      background: var(--ac-surface);
      border: 1px solid var(--ac-border);
      border-radius: 14px;
      padding: 12px 14px;
      margin-bottom: 9px;
    }}

    .ac-pill-ok {{ color: var(--ac-success); border: 1px solid rgba(16,163,127,0.4); background: rgba(16,163,127,0.1); padding: 2px 8px; border-radius: 999px; font-size: 0.70rem; font-family: 'JetBrains Mono', monospace; }}
    .ac-pill-warn {{ color: var(--ac-warning); border: 1px solid rgba(245,158,11,0.4); background: rgba(245,158,11,0.1); padding: 2px 8px; border-radius: 999px; font-size: 0.70rem; font-family: 'JetBrains Mono', monospace; }}
    .ac-pill-err {{ color: var(--ac-danger); border: 1px solid rgba(239,68,68,0.4); background: rgba(239,68,68,0.1); padding: 2px 8px; border-radius: 999px; font-size: 0.70rem; font-family: 'JetBrains Mono', monospace; }}

    .ac-empty {{
      background: var(--ac-surface);
      border: 1px dashed var(--ac-border);
      border-radius: 16px;
      padding: 26px 20px;
      text-align: center;
      color: var(--ac-muted);
      margin: 8px 0;
    }}

    .ac-skeleton {{
      height: 14px;
      border-radius: 8px;
      background: var(--ac-surface-alt);
      margin: 8px 0;
      opacity: 0.8;
    }}

    /* ChatGPT-inspired native Streamlit control surfaces */
    div[data-testid="stVerticalBlockBorderWrapper"] {{
      background-color: var(--ac-surface-alt) !important;
      border: 1px solid var(--ac-border) !important;
      border-radius: 22px !important;
      box-shadow: var(--ac-shadow);
    }}

    div[data-testid="stTextArea"] textarea {{
      background-color: var(--ac-surface) !important;
      color: var(--ac-text) !important;
      border: 1px solid var(--ac-border) !important;
      border-radius: 14px !important;
      font-size: 0.94rem !important;
      line-height: 1.5 !important;
    }}
    div[data-testid="stVerticalBlockBorderWrapper"] div[data-testid="stTextArea"] textarea {{
      background-color: transparent !important;
      border: none !important;
      box-shadow: none !important;
    }}
    div[data-testid="stTextArea"] textarea:focus {{
      border-color: var(--ac-primary) !important;
    }}
    div[data-testid="stVerticalBlockBorderWrapper"] div[data-testid="stTextArea"] textarea:focus {{
      border: none !important;
      box-shadow: none !important;
    }}
    div[data-testid="stTextInput"] input {{
      background-color: var(--ac-surface) !important;
      color: var(--ac-text) !important;
      border: 1px solid var(--ac-border) !important;
      border-radius: 14px !important;
    }}
    div[data-testid="stTextInput"] input:focus {{
      border-color: var(--ac-primary) !important;
      box-shadow: 0 0 0 1px var(--ac-primary) !important;
    }}

    div[data-baseweb="select"] > div {{
      background-color: var(--ac-surface) !important;
      color: var(--ac-text) !important;
      border: 1px solid var(--ac-border) !important;
      border-radius: 12px !important;
    }}

    div[data-testid="stButton"] button[kind="primary"] {{
      background-color: var(--ac-primary) !important;
      color: #FFFFFF !important;
      border: none !important;
      border-radius: 9999px !important;
      font-weight: 600 !important;
      padding: 0.45rem 1.15rem !important;
    }}
    div[data-testid="stButton"] button[kind="primary"]:hover {{
      filter: brightness(1.08);
    }}

    div[data-testid="stButton"] button[kind="secondary"],
    div[data-testid="stDownloadButton"] button {{
      background-color: var(--ac-surface) !important;
      color: var(--ac-text) !important;
      border: 1px solid var(--ac-border) !important;
      border-radius: 9999px !important;
    }}
    div[data-testid="stButton"] button[kind="secondary"]:hover,
    div[data-testid="stDownloadButton"] button:hover {{
      background-color: var(--ac-surface-hover) !important;
    }}

    div[data-testid="stPills"] button {{
      background-color: var(--ac-surface-alt) !important;
      border: 1px solid var(--ac-border) !important;
      border-radius: 9999px !important;
      color: var(--ac-muted) !important;
      font-size: 0.78rem !important;
    }}
    div[data-testid="stPills"] button:hover {{
      background-color: var(--ac-surface) !important;
      color: var(--ac-text) !important;
    }}

    div[data-testid="stCodeBlock"] pre {{
      background-color: var(--ac-code-bg) !important;
      border: 1px solid var(--ac-border) !important;
      border-radius: 14px !important;
    }}

    div[data-testid="stExpander"] {{
      background-color: var(--ac-surface-alt) !important;
      border: 1px solid var(--ac-border) !important;
      border-radius: 16px !important;
    }}

    div[data-testid="stTabs"] button[role="tab"] {{
      font-weight: 500;
      color: var(--ac-muted);
      padding-left: 10px;
      padding-right: 10px;
    }}
    div[data-testid="stTabs"] button[aria-selected="true"] {{
      color: var(--ac-text) !important;
      border-bottom-color: var(--ac-primary) !important;
    }}

    @media (max-width: 900px) {{
      .block-container {{ padding: 0.75rem !important; }}
    }}
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)
