"""Design tokens and CSS injection for the Agent Console (Dark + Light themes)."""

from __future__ import annotations

import streamlit as st

DARK_THEME = {
    "bg": "#0B1020",
    "surface": "#121A2F",
    "surface_alt": "#16203A",
    "border": "#24304F",
    "text": "#E6EAF5",
    "muted": "#8A94B0",
    "primary": "#7C5CFF",
    "secondary": "#22D3EE",
    "success": "#34D399",
    "warning": "#FBBF24",
    "danger": "#F87171",
}

LIGHT_THEME = {
    "bg": "#F4F6FB",
    "surface": "#FFFFFF",
    "surface_alt": "#EEF2FA",
    "border": "#D5DDF0",
    "text": "#0F172A",
    "muted": "#52607A",
    "primary": "#6D4AFF",
    "secondary": "#0891B2",
    "success": "#059669",
    "warning": "#D97706",
    "danger": "#DC2626",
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
      --ac-border: {t["border"]};
      --ac-text: {t["text"]};
      --ac-muted: {t["muted"]};
      --ac-primary: {t["primary"]};
      --ac-secondary: {t["secondary"]};
      --ac-success: {t["success"]};
      --ac-warning: {t["warning"]};
      --ac-danger: {t["danger"]};
    }}

    html, body, [class*="css"], .stApp {{
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif !important;
      background-color: var(--ac-bg) !important;
      color: var(--ac-text) !important;
    }}

    code, pre, .ac-mono {{
      font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace !important;
    }}

    .block-container {{
      padding-top: 3.6rem !important;
      padding-bottom: 2.2rem !important;
      max-width: 1580px !important;
    }}

    [data-testid="stSidebar"] {{
      background-color: var(--ac-surface) !important;
      border-right: 1px solid var(--ac-border) !important;
    }}

    .ac-topbar {{
      background: var(--ac-surface);
      border: 1px solid var(--ac-border);
      border-radius: 12px;
      padding: 12px 18px;
      margin-bottom: 14px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }}

    .ac-brand {{
      display: flex;
      align-items: center;
      gap: 12px;
    }}

    .ac-logo {{
      width: 36px;
      height: 36px;
      border-radius: 10px;
      background: rgba(124, 92, 255, 0.14);
      border: 1px solid var(--ac-primary);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-size: 18px;
    }}

    .ac-title {{ font-weight: 700; font-size: 1.05rem; color: var(--ac-text); line-height: 1.2; }}
    .ac-subtitle {{ font-size: 0.78rem; color: var(--ac-muted); }}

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
      border-color: rgba(52, 211, 153, 0.45);
      background: rgba(52, 211, 153, 0.12);
    }}

    .ac-badge-demo {{
      color: var(--ac-warning);
      border-color: rgba(251, 191, 36, 0.45);
      background: rgba(251, 191, 36, 0.12);
    }}

    .ac-panel-header {{
      font-size: 0.74rem;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--ac-muted);
      margin: 6px 0 8px 0;
    }}

    .ac-card {{
      background: var(--ac-surface);
      border: 1px solid var(--ac-border);
      border-radius: 12px;
      padding: 14px 16px;
      margin-bottom: 10px;
    }}

    .ac-agent-card {{
      background: var(--ac-surface);
      border: 1px solid var(--ac-border);
      border-radius: 12px;
      padding: 8px 11px;
      margin-bottom: 6px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      transition: border-color 0.2s ease, box-shadow 0.2s ease;
    }}

    .ac-agent-card.is-working {{
      border-color: var(--ac-primary);
      box-shadow: 0 0 0 1px rgba(124, 92, 255, 0.35), 0 0 16px rgba(124, 92, 255, 0.18);
    }}

    .ac-agent-card.is-waiting {{
      border-color: var(--ac-warning);
      box-shadow: 0 0 0 1px rgba(251, 191, 36, 0.35), 0 0 14px rgba(251, 191, 36, 0.14);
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
      border-left: 2px solid var(--ac-border);
      margin-left: 8px;
      padding-left: 14px;
    }}

    .ac-trace-item {{
      position: relative;
      background: var(--ac-surface);
      border: 1px solid var(--ac-border);
      border-radius: 12px;
      padding: 9px 12px;
      margin-bottom: 8px;
    }}

    .ac-trace-item::before {{
      content: "";
      position: absolute;
      left: -20px;
      top: 14px;
      width: 9px;
      height: 9px;
      border-radius: 999px;
      background: var(--ac-secondary);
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
      background: rgba(34, 211, 238, 0.12);
      border: 1px solid rgba(34, 211, 238, 0.4);
      color: var(--ac-secondary);
      border-radius: 10px;
      padding: 7px 11px;
      font-family: 'JetBrains Mono', monospace;
      font-size: 0.78rem;
      margin-bottom: 10px;
    }}

    .ac-source-card {{
      background: var(--ac-surface);
      border: 1px solid var(--ac-border);
      border-radius: 12px;
      padding: 12px 14px;
      margin-bottom: 9px;
    }}

    .ac-pill-ok {{ color: var(--ac-success); border: 1px solid rgba(52,211,153,0.4); background: rgba(52,211,153,0.1); padding: 2px 8px; border-radius: 999px; font-size: 0.70rem; font-family: 'JetBrains Mono', monospace; }}
    .ac-pill-warn {{ color: var(--ac-warning); border: 1px solid rgba(251,191,36,0.4); background: rgba(251,191,36,0.1); padding: 2px 8px; border-radius: 999px; font-size: 0.70rem; font-family: 'JetBrains Mono', monospace; }}
    .ac-pill-err {{ color: var(--ac-danger); border: 1px solid rgba(248,113,113,0.4); background: rgba(248,113,113,0.1); padding: 2px 8px; border-radius: 999px; font-size: 0.70rem; font-family: 'JetBrains Mono', monospace; }}

    .ac-empty {{
      background: var(--ac-surface);
      border: 1px dashed var(--ac-border);
      border-radius: 12px;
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

    div[data-testid="stTabs"] button[role="tab"] {{
      font-weight: 500;
      color: var(--ac-muted);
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
