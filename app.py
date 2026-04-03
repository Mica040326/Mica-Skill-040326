from __future__ import annotations

import os
import re
import io
import json
import time
import math
import uuid
import base64
import random
import zipfile
import hashlib
import textwrap
import datetime
import difflib
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import streamlit as st

# Soft deps (graceful import)
try:
    import yaml
except Exception:
    yaml = None

try:
    import requests
except Exception:
    requests = None

try:
    import pandas as pd
except Exception:
    pd = None

try:
    import altair as alt
except Exception:
    alt = None

try:
    from bs4 import BeautifulSoup
except Exception:
    BeautifulSoup = None

# LLM SDKs (graceful)
try:
    from openai import OpenAI
except Exception:
    OpenAI = None

try:
    import google.generativeai as genai
except Exception:
    genai = None

try:
    import anthropic
except Exception:
    anthropic = None

# Optional OCR/PDF
try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None

try:
    import pytesseract
except Exception:
    pytesseract = None

try:
    from PIL import Image
except Exception:
    Image = None

# Optional search
try:
    from duckduckgo_search import DDGS
except Exception:
    DDGS = None


# ----------------------------
# Constants & Registries
# ----------------------------

APP_VERSION = "2.1.0"
NOW = lambda: datetime.datetime.now(datetime.timezone.utc)

SUPPORTED_UI_LANGS = ["English", "繁體中文"]
SUPPORTED_THEMES = ["Light", "Dark"]

MODEL_REGISTRY = {
    "OpenAI": ["gpt-4o-mini", "gpt-4.1-mini"],
    "Gemini": ["gemini-2.5-flash", "gemini-3-flash-preview", "gemini-2.5-flash-lite"],
    "Anthropic": [
        # configurable list (can be edited in Settings > Providers)
        "claude-3-5-sonnet-latest",
        "claude-3-5-haiku-latest",
        "claude-3-opus-latest",
    ],
    "Grok": ["grok-4-fast-reasoning", "grok-3-mini"],
}

PROVIDER_ENV_KEYS = {
    "OpenAI": "OPENAI_API_KEY",
    "Gemini": "GEMINI_API_KEY",
    "Anthropic": "ANTHROPIC_API_KEY",
    "Grok": "GROK_API_KEY",  # user can set; for xAI you may prefer XAI_API_KEY
}

# Grok (xAI) is OpenAI-compatible in many setups; allow base_url override
GROK_BASE_URL_ENV = "GROK_BASE_URL"  # e.g., https://api.x.ai/v1

# MDRI authoritative domains (default allowlist)
DEFAULT_ALLOWLIST = [
    "fda.gov",
    "federalregister.gov",
    "eur-lex.europa.eu",
    "ec.europa.eu",
    "gov.uk",
    "nist.gov",
    "imdrf.org",
    "pmda.go.jp",
]

# Painter styles (20) — CSS token packs injected via st.markdown
PAINTER_STYLES = [
    "Monet", "Van Gogh", "Picasso", "Dali", "Klimt",
    "Hokusai", "Frida Kahlo", "Rothko", "Pollock", "Vermeer",
    "Caravaggio", "Turner", "Matisse", "Rembrandt", "Magritte",
    "Warhol", "Basquiat", "Georgia O’Keeffe", "Edward Hopper", "Cyber-Brush"
]


# ----------------------------
# Localization (UI strings)
# ----------------------------

I18N = {
    "English": {
        "app_title": "Artistic Agentic Flow System",
        "nav_dashboard": "WOW Control Center",
        "nav_agents": "Agents Studio",
        "nav_pipeline": "Pipeline Runner",
        "nav_brain": "Brain",
        "nav_notes": "AI Note Keeper",
        "nav_dir": "Directory & OCR → Markdown",
        "nav_skill": "Skill Runner",
        "nav_mdri": "Medical Device Regulation Intelligence (MDRI)",
        "nav_officer": "Officer Tools",
        "nav_settings": "Settings",
        "theme": "Theme",
        "language": "Language",
        "style": "Painter Style",
        "jackslot": "Jackslot (Random Style)",
        "provider_health": "Provider Health",
        "key_source": "Key Source",
        "env_configured": "Configured via Environment",
        "session_configured": "Configured via Session",
        "missing": "Missing",
        "run": "Run",
        "approve_next": "Approve as Next Input",
        "download": "Download",
        "warning_web_unavailable": "Web research is unavailable; generating using provided text only.",
        "disclaimer": "Draft for informational purposes; verify against official sources. Not legal/medical advice.",
    },
    "繁體中文": {
        "app_title": "藝術代理工作流系統",
        "nav_dashboard": "WOW 控制中心",
        "nav_agents": "代理工作室",
        "nav_pipeline": "流程執行器",
        "nav_brain": "大腦（聊天/推理）",
        "nav_notes": "AI 筆記管家",
        "nav_dir": "目錄掃描與 OCR → Markdown",
        "nav_skill": "技能執行器",
        "nav_mdri": "醫療器材法規情報（MDRI）",
        "nav_officer": "稽核/合規工具",
        "nav_settings": "設定",
        "theme": "主題",
        "language": "語言",
        "style": "畫家風格",
        "jackslot": "Jackslot（隨機風格）",
        "provider_health": "供應商狀態",
        "key_source": "金鑰來源",
        "env_configured": "已由環境變數設定",
        "session_configured": "已由本次工作階段設定",
        "missing": "缺少",
        "run": "執行",
        "approve_next": "核准作為下一步輸入",
        "download": "下載",
        "warning_web_unavailable": "無法使用網路研究；將僅以使用者提供內容生成。",
        "disclaimer": "本內容為資訊草稿；請以官方來源驗證。非法律/醫療建議。",
    },
}


def t(key: str) -> str:
    lang = st.session_state.get("ui_lang", "English")
    return I18N.get(lang, I18N["English"]).get(key, key)


# ----------------------------
# Styling (WOW UI)
# ----------------------------

def _style_tokens(style_name: str, theme: str) -> Dict[str, str]:
    # Minimal token system. You can expand these palettes.
    # Theme controls base bg/text; painter style controls accents.
    base = {
        "Light": {"bg": "#ffffff", "panel": "#f6f7fb", "text": "#0f172a", "muted": "#64748b"},
        "Dark": {"bg": "#0b1220", "panel": "#111a2e", "text": "#e5e7eb", "muted": "#94a3b8"},
    }[theme]

    palette = {
        "Monet": ("#4f9cf9", "#7dd3fc"),
        "Van Gogh": ("#f59e0b", "#2563eb"),
        "Picasso": ("#22c55e", "#a855f7"),
        "Dali": ("#fb7185", "#fbbf24"),
        "Klimt": ("#fbbf24", "#a16207"),
        "Hokusai": ("#38bdf8", "#1e40af"),
        "Frida Kahlo": ("#f43f5e", "#16a34a"),
        "Rothko": ("#ef4444", "#7c2d12"),
        "Pollock": ("#a855f7", "#22c55e"),
        "Vermeer": ("#0ea5e9", "#f59e0b"),
        "Caravaggio": ("#f97316", "#0f172a"),
        "Turner": ("#fda4af", "#fde68a"),
        "Matisse": ("#06b6d4", "#f43f5e"),
        "Rembrandt": ("#f59e0b", "#92400e"),
        "Magritte": ("#60a5fa", "#111827"),
        "Warhol": ("#f0abfc", "#22d3ee"),
        "Basquiat": ("#f97316", "#84cc16"),
        "Georgia O’Keeffe": ("#fb7185", "#a3e635"),
        "Edward Hopper": ("#94a3b8", "#60a5fa"),
        "Cyber-Brush": ("#22d3ee", "#a78bfa"),
    }
    a, b = palette.get(style_name, ("#4f9cf9", "#22c55e"))
    return {**base, "accent": a, "accent2": b}


def inject_css():
    theme = st.session_state.get("ui_theme", "Dark")
    style = st.session_state.get("painter_style", "Cyber-Brush")
    tok = _style_tokens(style, theme)
    css = f"""
    <style>
      .stApp {{
        background: {tok['bg']};
        color: {tok['text']};
      }}
      .wow-panel {{
        background: {tok['panel']};
        border: 1px solid rgba(148,163,184,0.25);
        border-radius: 14px;
        padding: 14px 14px;
        box-shadow: 0 12px 30px rgba(0,0,0,0.12);
      }}
      .wow-title {{
        font-weight: 800;
        letter-spacing: 0.2px;
      }}
      .wow-chip {{
        display: inline-flex;
        align-items: center;
        gap: 8px;
        border-radius: 999px;
        padding: 6px 10px;
        font-size: 12px;
        border: 1px solid rgba(148,163,184,0.25);
        background: rgba(15, 23, 42, 0.05);
      }}
      .wow-accent {{
        background: linear-gradient(90deg, {tok['accent']}, {tok['accent2']});
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
      }}
      .wow-badge-ok {{ color: #16a34a; font-weight: 700; }}
      .wow-badge-warn {{ color: #f59e0b; font-weight: 700; }}
      .wow-badge-bad {{ color: #ef4444; font-weight: 700; }}
      .wow-kpi {{
        border-radius: 14px;
        padding: 12px 12px;
        border: 1px solid rgba(148,163,184,0.20);
        background: rgba(255,255,255,0.02);
      }}
      .wow-small {{
        color: {tok['muted']};
        font-size: 12px;
      }}
      /* Make text areas feel more “pro app” */
      textarea {{
        border-radius: 10px !important;
      }}
    </style>
    """
    st.markdown(css, unsafe_allow_html=True)


# ----------------------------
# Utilities: session init, artifacts, logs, diffs
# ----------------------------

def init_session():
    ss = st.session_state
    ss.setdefault("ui_lang", "English")
    ss.setdefault("ui_theme", "Dark")
    ss.setdefault("painter_style", "Cyber-Brush")
    ss.setdefault("provider_keys_session", {})  # provider -> key (session-only)
    ss.setdefault("provider_model_overrides", {"Anthropic": MODEL_REGISTRY["Anthropic"][:]})
    ss.setdefault("events", [])  # structured events for dashboard
    ss.setdefault("artifacts", {})  # artifact_name -> list[versions]
    ss.setdefault("agent_chain_state", {})  # chain_id -> dict
    ss.setdefault("token_estimates", {"OpenAI": 0, "Gemini": 0, "Anthropic": 0, "Grok": 0})
    ss.setdefault("cost_estimates", {"OpenAI": 0.0, "Gemini": 0.0, "Anthropic": 0.0, "Grok": 0.0})
    ss.setdefault("active_jobs", 0)
    ss.setdefault("agents_yaml", None)
    ss.setdefault("agents_yaml_error", None)
    ss.setdefault("notes", {"raw": "", "md": "", "history": []})
    ss.setdefault("mdri", {
        "input_raw": "",
        "template_raw": "",
        "use_default_template": True,
        "output_lang": "繁體中文",
        "jurisdiction_tags": [],
        "time_window": "24 months",
        "allowlist": DEFAULT_ALLOWLIST[:],
        "web_mode": "Allowlist + DuckDuckGo (if available)",
        "agent1": {"prompt": "", "model": "gemini-2.5-flash", "provider": "Gemini"},
        "agent2": {"prompt": "", "model": "gpt-4.1-mini", "provider": "OpenAI"},
        "agent3": {"prompt": "", "model": "claude-3-5-sonnet-latest", "provider": "Anthropic"},
        "sources": [],
        "evidence": [],
        "last_summary": "",
        "last_report": "",
        "last_skill": "",
        "approved_summary": "",
        "approved_report": "",
    })


def log_event(kind: str, message: str, meta: Optional[Dict[str, Any]] = None):
    evt = {
        "ts": NOW().isoformat(),
        "kind": kind,
        "message": message,
        "meta": meta or {},
    }
    st.session_state.events.append(evt)


def add_artifact(name: str, content: str, meta: Optional[Dict[str, Any]] = None):
    versions = st.session_state.artifacts.setdefault(name, [])
    ver = {
        "id": str(uuid.uuid4()),
        "ts": NOW().isoformat(),
        "content": content,
        "meta": meta or {},
    }
    versions.append(ver)
    log_event("artifact", f"Artifact saved: {name} (v{len(versions)})", {"artifact": name, "version": len(versions)})


def latest_artifact(name: str) -> Optional[Dict[str, Any]]:
    versions = st.session_state.artifacts.get(name, [])
    return versions[-1] if versions else None


def text_diff(a: str, b: str, context_lines: int = 3) -> str:
    a_lines = a.splitlines(keepends=True)
    b_lines = b.splitlines(keepends=True)
    diff = difflib.unified_diff(a_lines, b_lines, fromfile="previous", tofile="current", n=context_lines)
    return "".join(diff)


def approx_tokens(text: str) -> int:
    # crude heuristic: ~4 chars/token for English; for CJK it's different; still acceptable as a UI estimate.
    if not text:
        return 0
    return max(1, int(len(text) / 4))


# ----------------------------
# Provider keys & status
# ----------------------------

def env_key(provider: str) -> Optional[str]:
    return os.getenv(PROVIDER_ENV_KEYS.get(provider, ""), None)


def session_key(provider: str) -> Optional[str]:
    return st.session_state.provider_keys_session.get(provider)


def effective_key(provider: str) -> Optional[str]:
    return env_key(provider) or session_key(provider)


def key_source(provider: str) -> str:
    if env_key(provider):
        return "env"
    if session_key(provider):
        return "session"
    return "missing"


def provider_health(provider: str) -> str:
    # Simple heuristic: key presence => OK; missing => BAD. Rate-limit and runtime errors are tracked in events.
    src = key_source(provider)
    if src in ("env", "session"):
        return "ok"
    return "bad"


# ----------------------------
# LLM Calls (multi-provider)
# ----------------------------

@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    usage: Dict[str, Any]
    raw: Any = None


def run_llm(provider: str, model: str, system_prompt: str, user_prompt: str) -> LLMResult:
    """
    Minimal wrapper for OpenAI / Gemini / Anthropic / Grok.
    - All keys must be retrieved via effective_key(provider).
    - Never log keys.
    """
    key = effective_key(provider)
    if not key:
        raise RuntimeError(f"Missing API key for provider: {provider}")

    start = time.time()
    usage = {"input_tokens_est": approx_tokens(system_prompt + "\n" + user_prompt), "output_tokens_est": 0}

    if provider == "OpenAI":
        if OpenAI is None:
            raise RuntimeError("OpenAI SDK not installed. Please install `openai`.")
        client = OpenAI(api_key=key)
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        text = resp.choices[0].message.content or ""
        usage["output_tokens_est"] = approx_tokens(text)
        usage["latency_s"] = round(time.time() - start, 3)
        return LLMResult(text=text, provider=provider, model=model, usage=usage, raw=resp)

    if provider == "Grok":
        # OpenAI-compatible base URL approach
        if OpenAI is None:
            raise RuntimeError("OpenAI SDK not installed. Please install `openai`.")
        base_url = os.getenv(GROK_BASE_URL_ENV, "https://api.x.ai/v1")
        client = OpenAI(api_key=key, base_url=base_url)
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        text = resp.choices[0].message.content or ""
        usage["output_tokens_est"] = approx_tokens(text)
        usage["latency_s"] = round(time.time() - start, 3)
        return LLMResult(text=text, provider=provider, model=model, usage=usage, raw=resp)

    if provider == "Gemini":
        if genai is None:
            raise RuntimeError("Gemini SDK not installed. Please install `google-generativeai`.")
        genai.configure(api_key=key)
        m = genai.GenerativeModel(
            model_name=model,
            system_instruction=system_prompt,
        )
        resp = m.generate_content(user_prompt)
        text = getattr(resp, "text", "") or ""
        usage["output_tokens_est"] = approx_tokens(text)
        usage["latency_s"] = round(time.time() - start, 3)
        return LLMResult(text=text, provider=provider, model=model, usage=usage, raw=resp)

    if provider == "Anthropic":
        if anthropic is None:
            raise RuntimeError("Anthropic SDK not installed. Please install `anthropic`.")
        client = anthropic.Anthropic(api_key=key)
        resp = client.messages.create(
            model=model,
            max_tokens=4096,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        # Anthropic response content is list of blocks
        text = ""
        try:
            for blk in resp.content:
                if blk.type == "text":
                    text += blk.text
        except Exception:
            text = str(resp)
        usage["output_tokens_est"] = approx_tokens(text)
        usage["latency_s"] = round(time.time() - start, 3)
        return LLMResult(text=text, provider=provider, model=model, usage=usage, raw=resp)

    raise RuntimeError(f"Unknown provider: {provider}")


def update_usage_counters(result: LLMResult):
    ss = st.session_state
    ss.token_estimates[result.provider] += int(result.usage.get("input_tokens_est", 0)) + int(result.usage.get("output_tokens_est", 0))
    # Cost estimates are approximate placeholders; you can wire real pricing tables later.
    # Keep small to avoid misleading.
    ss.cost_estimates[result.provider] += 0.0


# ----------------------------
# agents.yaml loader (optional)
# ----------------------------

def load_agents_yaml():
    if yaml is None:
        st.session_state.agents_yaml_error = "pyyaml not installed; agents.yaml cannot be loaded."
        return

    candidates = ["agents.yaml", "agents.yml"]
    content = None
    for p in candidates:
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                content = f.read()
            break

    if not content:
        st.session_state.agents_yaml = None
        st.session_state.agents_yaml_error = "agents.yaml not found. Using built-in defaults."
        return

    try:
        st.session_state.agents_yaml = yaml.safe_load(content)
        st.session_state.agents_yaml_error = None
    except Exception as e:
        st.session_state.agents_yaml = None
        st.session_state.agents_yaml_error = f"Failed to parse agents.yaml: {e}"


# ----------------------------
# Web research (MDRI)
# ----------------------------

def normalize_url(url: str) -> str:
    url = url.strip()
    if not url:
        return ""
    if not re.match(r"^https?://", url):
        url = "https://" + url
    return url


def domain_allowed(url: str, allowlist: List[str]) -> bool:
    try:
        host = re.sub(r"^https?://", "", url).split("/")[0].lower()
    except Exception:
        return False
    return any(host.endswith(d.lower()) for d in allowlist)


def fetch_url_text(url: str, timeout_s: int = 15) -> Tuple[str, str]:
    if requests is None:
        raise RuntimeError("requests not installed; cannot fetch web pages.")
    if BeautifulSoup is None:
        raise RuntimeError("beautifulsoup4 not installed; cannot parse web pages.")
    headers = {"User-Agent": "Mozilla/5.0 (MDRI Research Bot; Streamlit)"}  # generic UA
    r = requests.get(url, headers=headers, timeout=timeout_s)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    # Remove script/style
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text("\n")
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    title = soup.title.string.strip() if soup.title and soup.title.string else url
    return title, text


def ddg_search(query: str, max_results: int = 8) -> List[Dict[str, str]]:
    if DDGS is None:
        return []
    out = []
    with DDGS() as ddgs:
        for r in ddgs.text(query, max_results=max_results):
            out.append({
                "title": r.get("title", ""),
                "href": r.get("href", ""),
                "body": r.get("body", ""),
            })
    return out


def mdri_research(user_text: str, allowlist: List[str], web_mode: str, jurisdiction_tags: List[str], time_window: str) -> Dict[str, Any]:
    """
    Returns:
      {
        "mode": "...",
        "query": "...",
        "results": [ {title, url, snippet, fetched, fetched_text_excerpt} ... ],
        "warnings": [ ... ]
      }
    """
    warnings = []
    query_bits = ["medical device regulation", "guidance", "standard", "FDA", "MDR", "cybersecurity"]
    if jurisdiction_tags:
        query_bits = jurisdiction_tags + query_bits
    # Extract a few keywords from user text
    kws = re.findall(r"[A-Za-z][A-Za-z0-9\-/]{2,}", user_text)[:12]
    query = " ".join(query_bits + kws + [time_window])

    results = []

    if "DuckDuckGo" in web_mode and DDGS is not None:
        try:
            hits = ddg_search(query, max_results=10)
            for h in hits:
                url = normalize_url(h.get("href", ""))
                if not url:
                    continue
                if allowlist and not domain_allowed(url, allowlist):
                    continue
                results.append({
                    "title": h.get("title", url),
                    "url": url,
                    "snippet": h.get("body", ""),
                    "fetched": False,
                    "excerpt": "",
                })
        except Exception as e:
            warnings.append(f"Search failed: {e}")

    if not results:
        warnings.append(t("warning_web_unavailable"))
        return {"mode": "no-search", "query": query, "results": [], "warnings": warnings}

    # Fetch top N results
    fetched = 0
    for item in results[:6]:
        url = item["url"]
        try:
            title, text = fetch_url_text(url)
            item["title"] = title
            item["fetched"] = True
            item["excerpt"] = text[:2500]
            fetched += 1
            time.sleep(0.2)
        except Exception as e:
            item["fetched"] = False
            item["excerpt"] = ""
            item["error"] = str(e)

    if fetched == 0:
        warnings.append("All fetch attempts failed; falling back to provided text only.")

    return {"mode": web_mode, "query": query, "results": results[:10], "warnings": warnings}


# ----------------------------
# OCR / PDF utilities
# ----------------------------

def extract_pdf_text_basic(file_bytes: bytes) -> str:
    if fitz is None:
        raise RuntimeError("PyMuPDF (fitz) not installed; cannot extract PDF text.")
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    chunks = []
    for i in range(min(doc.page_count, 40)):
        page = doc.load_page(i)
        chunks.append(page.get_text("text"))
    return "\n\n".join(chunks).strip()


def ocr_pdf_first_n_pages(file_bytes: bytes, n_pages: int, lang: str) -> str:
    if fitz is None:
        raise RuntimeError("PyMuPDF (fitz) not installed; cannot render PDF for OCR.")
    if pytesseract is None or Image is None:
        raise RuntimeError("pytesseract and pillow required for OCR; cannot OCR PDFs.")
    doc = fitz.open(stream=file_bytes, filetype="pdf")
    n = min(n_pages, doc.page_count)
    out = []
    for i in range(n):
        page = doc.load_page(i)
        pix = page.get_pixmap(dpi=200)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        txt = pytesseract.image_to_string(img, lang=lang)
        out.append(f"## Page {i+1}\n\n{txt.strip()}\n")
    return "\n\n".join(out).strip()


# ----------------------------
# Note transformation helpers
# ----------------------------

DEFAULT_SYS_NOTE = (
    "You are a meticulous note transformer. Convert raw text into clean, structured Markdown. "
    "Preserve meaning. Use headings, lists, and tables when helpful. Do not invent facts."
)

DEFAULT_SYS_SUMMARY = (
    "You are a professional summarizer. Create a clear, accurate summary in Markdown. "
    "Do not invent facts. If something is unknown, say so."
)

DEFAULT_SYS_ENTITIES = (
    "Extract exactly 20 entities from the note. Entities can be people, organizations, products, acronyms, concepts, locations, dates. "
    "Return a Markdown table with columns: Entity | Type | Context snippet | Why it matters | Suggested follow-up question. "
    "Do not invent entities not supported by the note."
)


def keyword_highlight_markdown(md: str, groups: List[Tuple[str, str]]) -> str:
    """
    groups: list of (keyword, color_hex)
    Uses HTML <mark> spans inside markdown (Streamlit supports unsafe_allow_html in st.markdown, but downloads remain markdown+html).
    """
    out = md
    for kw, color in groups:
        kw = kw.strip()
        if not kw:
            continue
        pattern = re.compile(re.escape(kw), re.IGNORECASE)
        out = pattern.sub(lambda m: f"<mark style='background:{color};padding:0 4px;border-radius:6px'>{m.group(0)}</mark>", out)
    return out


# ----------------------------
# MDRI prompts (defaults)
# ----------------------------

DEFAULT_TEMPLATE_ZH = """美國FDA醫療器材網路安全法規
FDA 對於發展快速的數位醫療關注於九大法規管理議題，包含(1)醫療器材軟體(Software as a Medical Device，簡稱SaMD)、(2)AI/ML-based醫療器材軟體、(3)網路安全(Cybersecurity)、(4)醫療器材軟體功能(包括行動醫療App.)、(5)健康資訊科技、(6)醫療器材數據系統(Medical Device Data System，簡稱MDDS)、(7)醫療器材的互用性(Medical Device Interoperability)、(8)遠距醫療、(9)無線醫療器材，其中網路安全為其核心，因此FDA訂定醫療器材網路安全指引說明相關管理要求．

FDA醫療器材網路安全指引文件
FDA認為需要透過一套強而有力的網路安全規範，來確保數位醫療器材的安全性及有效性，因此於2022年4月8日公布「醫療器材的網路安全：品質管理系統的相關考量與上市前提交文件內容」(即Cybersecurity in Medical Devices: Quality System Considerations and Content of Premarket Submission)的指引文件，一方面，這個新版本，是為了要取代2018年所發布的舊指引文件，並進一步強化醫療器材設計的安全性(因為在設計開發的最初即做好評估，就可以有效減少「整體產品生命週期」【Total Product Lifecycle】中的網路安全風險)，而另一方面，FDA藉著對此類型產品上市前申請(Premarket Submission)所需提繳的文件內容中有關網路安全的部分做出更清楚說明的方式，以一併解決網路安全性的疑慮。根據觀察，在這份新的指引草案中，有兩大重點，分別為：(一)產品安全開發架構(A Secure Product Development Framework)以及(二)提升「網路安全透明度」(Cybersecurity Transparency)．其中重點包含：
(一) 產品安全開發架構：
FDA提供相當完整的架構，使醫療器材製造商可以提供完整的文件供審核，其重點就在於網路安全的風險分析、提供完整的醫療器材連接架構(包含連接網路或是其他醫療器材)以及最後要做的網路安全測試，因此，透過這樣的架構，便可以評估產品開發到上市可能遇到的威脅，然後有效的降低這些危險。
(二) 提升網路安全透明度：
提升網路安全透明度則是需要提供可能的網路風險給使用者，使其知道潛在的風險在哪，以及該如何去避免，透過這樣的風險告知，讓使用者在使用醫療器材時可以維持其安全性及有效性。

小結
FDA意識到醫療器材網路安全是整個醫療系統使用者共同的責任，亦即製造商、醫院和相關醫護機構必須共同努力來管理網路安全風險，故在這份新指引中，提供了相當完整的架構，值得醫療器材相關產業的參與者參考。

參考資料
1. https://www.fda.gov/medical-devices/digital-health-center-excellence/what-digital-health
2. https://www.fda.gov/medical-devices/digital-health-center-excellence/cybersecurity
3. https://www.fda.gov/regulatory-information/search-fda-guidance-documents/cybersecurity-medical-devices-quality-system-considerations-and-content-premarket-submissions
""".strip()

DEFAULT_MDRI_SYS = (
    "You are a regulatory research assistant specializing in medical device regulations, guidance, and standards. "
    "You must be precise, cite sources, and avoid overclaiming. "
    "If web research is limited, say so explicitly. "
    "Write in the user's selected output language. "
    "Always produce Markdown with headings and tables where requested."
)

DEFAULT_AGENT1_PROMPT = (
    "Task: Create a comprehensive web-researched summary (2000–3000 words) of regulations/guidance/standards related to the user's provided text.\n\n"
    "Requirements:\n"
    "- Use Markdown.\n"
    "- Include sections: Title, Executive Summary, What user provided, Regulatory landscape, Key requirements, Recent updates & trends, Implications, Open questions.\n"
    "- Include an Evidence Map table: Claim | Source URLs | Confidence (High/Med/Low).\n"
    "- Include Sources consulted with access date.\n"
    "- Do not invent facts; label uncertainty.\n\n"
    "User provided text:\n"
    "{{USER_TEXT}}\n\n"
    "Web research snippets (may be empty):\n"
    "{{WEB_SNIPPETS}}\n"
)

DEFAULT_AGENT2_PROMPT = (
    "Task: Create a comprehensive medical device regulation report (3000–4000 words) based on the user's provided text and the web-researched summary, using the provided report template.\n\n"
    "Requirements:\n"
    "- Follow the template structure and headings as closely as possible.\n"
    "- Use Markdown.\n"
    "- Include Assumptions & Limitations.\n"
    "- Keep citations and add updated references as appropriate.\n"
    "- Do not provide legal advice.\n\n"
    "Output language: {{OUTPUT_LANG}}\n\n"
    "User provided text:\n"
    "{{USER_TEXT}}\n\n"
    "Approved web-researched summary:\n"
    "{{SUMMARY}}\n\n"
    "Report template:\n"
    "{{TEMPLATE}}\n"
)

DEFAULT_AGENT3_PROMPT = (
    "Task: Generate a reusable skill description file named skill.md that enables an agent to create comprehensive medical device regulation reports like this for similar inputs.\n\n"
    "The skill.md must include:\n"
    "- When to use (trigger guidance)\n"
    "- Required/optional inputs (user text, optional template, output language)\n"
    "- Step-by-step workflow: research -> summary -> report\n"
    "- Output format requirements for summary and report (Markdown structure)\n"
    "- Citation & evidence rules (evidence map)\n"
    "- Bilingual rules (English/Traditional Chinese)\n"
    "- Quality checklist\n"
    "- Failure modes & recovery\n"
    "- 2–3 test prompts\n\n"
    "Context:\n"
    "User provided text:\n"
    "{{USER_TEXT}}\n\n"
    "Template used:\n"
    "{{TEMPLATE}}\n\n"
    "Approved summary:\n"
    "{{SUMMARY}}\n\n"
    "Approved report:\n"
    "{{REPORT}}\n"
)


# ----------------------------
# UI Components
# ----------------------------

def wow_header():
    st.markdown(f"<div class='wow-title wow-accent' style='font-size:28px'>{t('app_title')}</div>", unsafe_allow_html=True)
    st.markdown(f"<div class='wow-small'>v{APP_VERSION} • Streamlit • Multi-provider Agents • WOW UI</div>", unsafe_allow_html=True)

    # Global toggles
    c1, c2, c3, c4 = st.columns([1, 1, 2, 1.2])
    with c1:
        st.selectbox(t("theme"), SUPPORTED_THEMES, key="ui_theme")
    with c2:
        st.selectbox(t("language"), SUPPORTED_UI_LANGS, key="ui_lang")
    with c3:
        st.selectbox(t("style"), PAINTER_STYLES, key="painter_style")
    with c4:
        if st.button(t("jackslot")):
            st.session_state.painter_style = random.choice(PAINTER_STYLES)
            log_event("ui", "Jackslot style selected", {"style": st.session_state.painter_style})
            st.toast(f"Style → {st.session_state.painter_style}")

    st.markdown("---")


def status_bar():
    providers = ["OpenAI", "Gemini", "Anthropic", "Grok"]
    chips = []
    for p in providers:
        health = provider_health(p)
        src = key_source(p)
        health_class = {"ok": "wow-badge-ok", "warn": "wow-badge-warn", "bad": "wow-badge-bad"}[health]
        src_label = t("env_configured") if src == "env" else (t("session_configured") if src == "session" else t("missing"))
        chips.append(f"<span class='wow-chip'><b>{p}</b>: <span class='{health_class}'>{health.upper()}</span> • {src_label}</span>")
    st.markdown(" ".join(chips), unsafe_allow_html=True)

    # session usage estimates
    tok = st.session_state.token_estimates
    cost = st.session_state.cost_estimates
    st.markdown(
        f"<div class='wow-small'>Tokens (est): OpenAI {tok['OpenAI']} • Gemini {tok['Gemini']} • Anthropic {tok['Anthropic']} • Grok {tok['Grok']} "
        f" • Active jobs: {st.session_state.active_jobs}</div>",
        unsafe_allow_html=True,
    )


def page_dashboard():
    st.markdown("<div class='wow-panel'>", unsafe_allow_html=True)
    st.subheader(t("nav_dashboard"))
    status_bar()
    st.caption(t("disclaimer"))

    events = st.session_state.events[-200:]
    if pd is None:
        st.info("Install pandas + altair for richer dashboard charts. Showing raw events only.")
    else:
        # KPIs
        runs = sum(1 for e in st.session_state.events if e["kind"] == "llm_run")
        fails = sum(1 for e in st.session_state.events if e["kind"] == "error")
        success_rate = (runs - fails) / runs * 100 if runs else 0.0
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("LLM Runs", runs)
        c2.metric("Errors", fails)
        c3.metric("Success Rate", f"{success_rate:.1f}%")
        c4.metric("Artifacts", sum(len(v) for v in st.session_state.artifacts.values()))

        df = pd.DataFrame(events)
        if not df.empty:
            st.markdown("#### Event Stream")
            st.dataframe(df[["ts", "kind", "message"]], use_container_width=True, height=260)

    st.markdown("</div>", unsafe_allow_html=True)


def page_settings():
    st.markdown("<div class='wow-panel'>", unsafe_allow_html=True)
    st.subheader(t("nav_settings"))
    st.caption("Environment keys are preferred. If a key exists in environment, it will not be shown.")

    providers = ["OpenAI", "Gemini", "Anthropic", "Grok"]
    for p in providers:
        st.markdown(f"### {p}")
        src = key_source(p)
        if src == "env":
            st.success(t("env_configured"))
        elif src == "session":
            st.info(t("session_configured"))
            if st.button(f"Clear {p} session key"):
                st.session_state.provider_keys_session.pop(p, None)
                log_event("security", f"Cleared session key for {p}")
                st.rerun()
        else:
            st.warning(t("missing"))
            key = st.text_input(f"Enter {p} API key (session only)", type="password", key=f"key_input_{p}")
            if st.button(f"Save {p} key to session"):
                if key.strip():
                    st.session_state.provider_keys_session[p] = key.strip()
                    log_event("security", f"Saved session key for {p}")
                    st.rerun()

    st.markdown("### Anthropic Model List (UI)")
    current = st.session_state.provider_model_overrides.get("Anthropic", MODEL_REGISTRY["Anthropic"])
    raw = st.text_area(
        "One model per line",
        value="\n".join(current),
        height=120,
    )
    if st.button("Update Anthropic model list"):
        models = [x.strip() for x in raw.splitlines() if x.strip()]
        st.session_state.provider_model_overrides["Anthropic"] = models
        MODEL_REGISTRY["Anthropic"] = models
        log_event("config", "Updated Anthropic model list", {"models": models})
        st.toast("Updated")

    st.markdown("</div>", unsafe_allow_html=True)


def provider_model_picker(prefix: str, default_provider: str, default_model: str) -> Tuple[str, str]:
    providers = list(MODEL_REGISTRY.keys())
    provider = st.selectbox("Provider", providers, index=providers.index(default_provider), key=f"{prefix}_prov")
    models = MODEL_REGISTRY.get(provider, [])
    if provider == "Anthropic":
        models = st.session_state.provider_model_overrides.get("Anthropic", models)
    if default_model not in models and models:
        default_model = models[0]
    model = st.selectbox("Model", models, index=models.index(default_model) if default_model in models else 0, key=f"{prefix}_model")
    return provider, model


def run_agent_ui(agent_name: str, system_prompt: str, prompt_template: str, prefix: str, default_provider: str, default_model: str, variables: Dict[str, str]) -> str:
    st.markdown(f"#### {agent_name}")
    provider, model = provider_model_picker(prefix, default_provider, default_model)
    prompt = st.text_area("Prompt (editable)", value=prompt_template, height=180, key=f"{prefix}_prompt")

    # render preview
    rendered = prompt
    for k, v in variables.items():
        rendered = rendered.replace("{{" + k + "}}", v)
    with st.expander("Rendered Prompt Preview", expanded=False):
        st.code(rendered[:6000] + ("\n\n...[truncated]" if len(rendered) > 6000 else ""))

    if st.button(f"{t('run')} • {agent_name}", key=f"{prefix}_run"):
        st.session_state.active_jobs += 1
        try:
            log_event("llm_run", f"Run agent: {agent_name}", {"provider": provider, "model": model})
            result = run_llm(provider, model, system_prompt, rendered)
            update_usage_counters(result)
            out = result.text
            add_artifact(f"{prefix}_output", out, {"agent": agent_name, "provider": provider, "model": model})
            st.success("Done")
            return out
        except Exception as e:
            log_event("error", f"{agent_name} failed", {"error": str(e)})
            st.error(str(e))
        finally:
            st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

    # return latest artifact if exists
    lat = latest_artifact(f"{prefix}_output")
    return (lat["content"] if lat else "")


def editable_markdown_artifact(title: str, artifact_name: str, default_text: str = "") -> str:
    st.markdown(f"### {title}")
    versions = st.session_state.artifacts.get(artifact_name, [])
    latest = versions[-1]["content"] if versions else default_text

    c1, c2 = st.columns(2)
    with c1:
        edited = st.text_area("Markdown (editable)", value=latest, height=360, key=f"edit_{artifact_name}")
        if st.button("Save as new version", key=f"save_{artifact_name}"):
            add_artifact(artifact_name, edited, {"edited_by_user": True})
            st.toast("Saved")
    with c2:
        st.markdown("Preview")
        st.markdown(edited, unsafe_allow_html=True)

    # Diff
    if len(versions) >= 2:
        with st.expander("Diff vs previous", expanded=False):
            prev = versions[-2]["content"]
            st.code(text_diff(prev, edited))

    # Download
    st.download_button(
        label=f"{t('download')} • {artifact_name}.md",
        data=edited.encode("utf-8"),
        file_name=f"{artifact_name}.md",
        mime="text/markdown",
        key=f"dl_{artifact_name}",
    )
    return edited


# ----------------------------
# Pages: Agents Studio (generic step-by-step)
# ----------------------------

def page_agents_studio():
    st.markdown("<div class='wow-panel'>", unsafe_allow_html=True)
    st.subheader(t("nav_agents"))
    status_bar()

    st.markdown("This is a generic step-by-step agent runner. For the medical device workflow, use MDRI module.")

    # Minimal chain: user defines N steps
    st.markdown("### Quick Agent Chain")
    n = st.slider("Number of steps", 1, 6, 3)
    base_input = st.text_area("Initial input", height=160, key="agents_base_input")

    prev_out = base_input
    for i in range(n):
        st.markdown("---")
        step_prefix = f"quick_step_{i+1}"
        st.markdown(f"## Step {i+1}")
        provider, model = provider_model_picker(step_prefix, "Gemini", "gemini-2.5-flash")
        sys = st.text_area("System prompt", value="You are a helpful assistant. Produce Markdown when appropriate.", height=90, key=f"{step_prefix}_sys")
        user_prompt = st.text_area("User prompt (editable). You can reference {{INPUT}}.", value="Process the input and produce a clean result.\n\n{{INPUT}}", height=140, key=f"{step_prefix}_user")

        rendered = user_prompt.replace("{{INPUT}}", prev_out)

        if st.button(f"{t('run')} Step {i+1}", key=f"{step_prefix}_run"):
            st.session_state.active_jobs += 1
            try:
                log_event("llm_run", "Quick chain step", {"step": i+1, "provider": provider, "model": model})
                res = run_llm(provider, model, sys, rendered)
                update_usage_counters(res)
                out = res.text
                add_artifact(f"{step_prefix}_output", out, {"step": i+1, "provider": provider, "model": model})
            except Exception as e:
                log_event("error", "Quick chain step failed", {"step": i+1, "error": str(e)})
                st.error(str(e))
            finally:
                st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

        out_latest = latest_artifact(f"{step_prefix}_output")
        out_text = out_latest["content"] if out_latest else ""
        if out_text:
            st.markdown("### Output (editable handoff)")
            c1, c2 = st.columns(2)
            with c1:
                edited = st.text_area("Output source", value=out_text, height=220, key=f"{step_prefix}_edit")
                if st.button(t("approve_next"), key=f"{step_prefix}_approve"):
                    prev_out = edited
                    add_artifact(f"{step_prefix}_approved", edited, {"approved": True, "step": i+1})
                    st.toast("Approved as next input")
            with c2:
                st.markdown("Preview")
                st.markdown(edited, unsafe_allow_html=True)

    st.markdown("</div>", unsafe_allow_html=True)


# ----------------------------
# Pages: Brain (chat)
# ----------------------------

def page_brain():
    st.markdown("<div class='wow-panel'>", unsafe_allow_html=True)
    st.subheader(t("nav_brain"))
    status_bar()

    st.markdown("### Chat Playground (multi-provider)")
    st.session_state.setdefault("brain_history", [])
    provider, model = provider_model_picker("brain", "OpenAI", "gpt-4o-mini")
    sys = st.text_area("System prompt", value="You are a concise, rigorous assistant.", height=80, key="brain_sys")
    msg = st.text_area("Message", height=120, key="brain_msg")

    if st.button("Send"):
        if not msg.strip():
            st.warning("Empty message")
        else:
            st.session_state.active_jobs += 1
            try:
                # Simple stateless call with concatenated context
                history = st.session_state.brain_history[-8:]
                ctx = "\n".join([f"{h['role'].upper()}: {h['content']}" for h in history])
                user_prompt = (ctx + "\n\nUSER: " + msg).strip()
                log_event("llm_run", "Brain chat", {"provider": provider, "model": model})
                res = run_llm(provider, model, sys, user_prompt)
                update_usage_counters(res)
                st.session_state.brain_history.append({"role": "user", "content": msg})
                st.session_state.brain_history.append({"role": "assistant", "content": res.text})
            except Exception as e:
                log_event("error", "Brain chat failed", {"error": str(e)})
                st.error(str(e))
            finally:
                st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

    for h in st.session_state.brain_history[-20:]:
        if h["role"] == "user":
            st.markdown(f"**You:** {h['content']}")
        else:
            st.markdown(f"**AI:**\n\n{h['content']}", unsafe_allow_html=True)

    if st.button("Export chat to Markdown"):
        md = "# Chat Export\n\n" + "\n\n".join(
            [f"## {h['role'].title()}\n\n{h['content']}" for h in st.session_state.brain_history]
        )
        add_artifact("brain_chat_export", md, {"type": "chat_export"})
        st.toast("Exported as artifact: brain_chat_export")

    st.markdown("</div>", unsafe_allow_html=True)


# ----------------------------
# Pages: AI Note Keeper
# ----------------------------

def page_notes():
    st.markdown("<div class='wow-panel'>", unsafe_allow_html=True)
    st.subheader(t("nav_notes"))
    status_bar()

    notes = st.session_state.notes

    st.markdown("### Paste Note")
    notes["raw"] = st.text_area("Raw text", value=notes.get("raw", ""), height=160, key="notes_raw")

    st.markdown("### Transform to Markdown")
    provider, model = provider_model_picker("notes_transform", "Gemini", "gemini-2.5-flash")
    if st.button("Transform"):
        st.session_state.active_jobs += 1
        try:
            log_event("llm_run", "Note transform", {"provider": provider, "model": model})
            res = run_llm(provider, model, DEFAULT_SYS_NOTE, notes["raw"])
            update_usage_counters(res)
            notes["md"] = res.text
            add_artifact("note_transformed", notes["md"], {"tool": "transform"})
        except Exception as e:
            log_event("error", "Note transform failed", {"error": str(e)})
            st.error(str(e))
        finally:
            st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

    c1, c2 = st.columns(2)
    with c1:
        notes["md"] = st.text_area("Markdown (editable)", value=notes.get("md", ""), height=340, key="notes_md")
        if st.button("Save note version"):
            add_artifact("note_md", notes["md"], {"type": "note"})
            st.toast("Saved")
    with c2:
        st.markdown("Preview")
        st.markdown(notes.get("md", ""), unsafe_allow_html=True)

    st.markdown("---")
    st.markdown("## Note Tools")

    tabs = st.tabs(["AI Formatting", "AI Keywords", "AI Entities", "AI Chat", "AI Summary", "AI Magics"])
    # AI Formatting
    with tabs[0]:
        provider, model = provider_model_picker("notes_fmt", "OpenAI", "gpt-4o-mini")
        prompt = st.text_area("Formatting prompt", value="Format the note into professional Markdown with clear headings, lists, and tables where helpful.", height=120)
        if st.button("Run AI Formatting"):
            st.session_state.active_jobs += 1
            try:
                res = run_llm(provider, model, DEFAULT_SYS_NOTE, prompt + "\n\nNOTE:\n" + notes["md"])
                update_usage_counters(res)
                notes["md"] = res.text
                add_artifact("note_formatted", notes["md"], {"tool": "formatting"})
                st.toast("Applied")
            except Exception as e:
                st.error(str(e))
                log_event("error", "AI Formatting failed", {"error": str(e)})
            finally:
                st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

    # AI Keywords
    with tabs[1]:
        st.markdown("Enter keywords (one per line) and choose a highlight color.")
        kw = st.text_area("Keywords", height=120, key="kw_list")
        color = st.color_picker("Color", value="#fde68a", key="kw_color")
        if st.button("Apply Keyword Highlight"):
            groups = [(k.strip(), color) for k in kw.splitlines() if k.strip()]
            highlighted = keyword_highlight_markdown(notes["md"], groups)
            notes["md"] = highlighted
            add_artifact("note_keywords", notes["md"], {"tool": "keywords", "count": len(groups)})
            st.toast("Applied")

    # AI Entities
    with tabs[2]:
        provider, model = provider_model_picker("notes_entities", "Anthropic", "claude-3-5-haiku-latest")
        if st.button("Extract 20 Entities"):
            st.session_state.active_jobs += 1
            try:
                res = run_llm(provider, model, DEFAULT_SYS_ENTITIES, notes["md"])
                update_usage_counters(res)
                add_artifact("note_entities", res.text, {"tool": "entities"})
                st.markdown(res.text, unsafe_allow_html=True)
            except Exception as e:
                st.error(str(e))
                log_event("error", "AI Entities failed", {"error": str(e)})
            finally:
                st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

    # AI Chat (note-scoped)
    with tabs[3]:
        st.session_state.setdefault("note_chat", [])
        provider, model = provider_model_picker("note_chat", "Gemini", "gemini-2.5-flash")
        q = st.text_area("Question / prompt", height=100, key="note_chat_q")
        if st.button("Ask about note"):
            if q.strip():
                st.session_state.active_jobs += 1
                try:
                    sys = "You answer questions using ONLY the provided note as ground truth. Quote relevant lines when possible."
                    user = f"NOTE:\n{notes['md']}\n\nQUESTION:\n{q}"
                    res = run_llm(provider, model, sys, user)
                    update_usage_counters(res)
                    st.session_state.note_chat.append({"q": q, "a": res.text})
                except Exception as e:
                    st.error(str(e))
                    log_event("error", "Note chat failed", {"error": str(e)})
                finally:
                    st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

        for item in st.session_state.note_chat[-10:]:
            st.markdown(f"**Q:** {item['q']}\n\n**A:**\n\n{item['a']}", unsafe_allow_html=True)

    # AI Summary
    with tabs[4]:
        provider, model = provider_model_picker("note_sum", "OpenAI", "gpt-4o-mini")
        sum_prompt = st.text_area("Summary prompt", value="Summarize the note in Markdown. Include: TL;DR, key points, risks/unknowns, action items.", height=120)
        if st.button("Generate Summary"):
            st.session_state.active_jobs += 1
            try:
                res = run_llm(provider, model, DEFAULT_SYS_SUMMARY, sum_prompt + "\n\nNOTE:\n" + notes["md"])
                update_usage_counters(res)
                add_artifact("note_summary", res.text, {"tool": "summary"})
                st.markdown(res.text, unsafe_allow_html=True)
            except Exception as e:
                st.error(str(e))
                log_event("error", "AI Summary failed", {"error": str(e)})
            finally:
                st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

    # AI Magics
    with tabs[5]:
        st.markdown("### AI Action Forge")
        provider, model = provider_model_picker("magic_action", "Gemini", "gemini-2.5-flash")
        if st.button("Generate tasks/decisions/questions"):
            st.session_state.active_jobs += 1
            try:
                sys = "You turn notes into actionable artifacts. Output Markdown with tables."
                user = "From the NOTE, produce: (1) Task list table (Owner, Due date, Priority, Task), (2) Decision log, (3) Open questions.\n\nNOTE:\n" + notes["md"]
                res = run_llm(provider, model, sys, user)
                update_usage_counters(res)
                add_artifact("note_magic_action_forge", res.text, {"tool": "action_forge"})
                st.markdown(res.text, unsafe_allow_html=True)
            except Exception as e:
                st.error(str(e))
                log_event("error", "Action Forge failed", {"error": str(e)})
            finally:
                st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

        st.markdown("### AI Consistency Guardian")
        provider, model = provider_model_picker("magic_guard", "OpenAI", "gpt-4.1-mini")
        if st.button("Find contradictions/ambiguities"):
            st.session_state.active_jobs += 1
            try:
                sys = "You detect inconsistencies and ambiguities in text. Output a Markdown fix list."
                user = "Analyze the NOTE for contradictions, ambiguous references, missing definitions, inconsistent numbering. Output a Markdown table: Issue | Quote | Suggested rewrite.\n\nNOTE:\n" + notes["md"]
                res = run_llm(provider, model, sys, user)
                update_usage_counters(res)
                add_artifact("note_magic_consistency_guardian", res.text, {"tool": "consistency_guardian"})
                st.markdown(res.text, unsafe_allow_html=True)
            except Exception as e:
                st.error(str(e))
                log_event("error", "Consistency Guardian failed", {"error": str(e)})
            finally:
                st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

    st.markdown("</div>", unsafe_allow_html=True)


# ----------------------------
# Pages: Directory & OCR → Markdown
# ----------------------------

def scan_dir_tree(root: str, exclude: List[str]) -> Dict[str, Any]:
    counts = {}
    tree_lines = []
    excluded = []
    total_files = 0
    total_dirs = 0

    for dirpath, dirnames, filenames in os.walk(root):
        # Exclude hidden and certain dirs
        rel = os.path.relpath(dirpath, root)
        if rel == ".":
            rel = ""
        parts = rel.split(os.sep) if rel else []
        if any(p.startswith(".") for p in parts):
            excluded.append({"path": dirpath, "reason": "hidden dir"})
            dirnames[:] = []
            continue

        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in exclude]
        total_dirs += 1

        indent = "  " * (len(parts))
        name = os.path.basename(dirpath) if rel else os.path.basename(root.rstrip(os.sep)) or root
        tree_lines.append(f"{indent}- **{name}/**")

        for fn in filenames:
            if fn.startswith("."):
                excluded.append({"path": os.path.join(dirpath, fn), "reason": "hidden file"})
                continue
            ext = os.path.splitext(fn)[1].lower() or "(noext)"
            counts[ext] = counts.get(ext, 0) + 1
            total_files += 1
            tree_lines.append(f"{indent}  - {fn}")

    return {
        "tree": "\n".join(tree_lines),
        "counts": counts,
        "total_files": total_files,
        "total_dirs": total_dirs,
        "excluded": excluded,
    }


def page_directory_ocr():
    st.markdown("<div class='wow-panel'>", unsafe_allow_html=True)
    st.subheader(t("nav_dir"))
    status_bar()

    st.info("HF Spaces cannot access your local path. Use zip upload for directory scanning on Spaces, or run locally for direct path scanning.")

    mode = st.radio("Input mode", ["Zip upload (recommended on Spaces)", "Directory path (local/container)"], horizontal=True)
    exclude = st.text_input("Excluded directories (comma-separated)", value=".git,node_modules,__pycache__,dist,build,.venv").split(",")
    exclude = [x.strip() for x in exclude if x.strip()]

    root = None
    workspace = os.path.join(os.getcwd(), "workspace")
    os.makedirs(workspace, exist_ok=True)

    if mode.startswith("Zip"):
        z = st.file_uploader("Upload a .zip directory", type=["zip"])
        if z is not None:
            uid = str(uuid.uuid4())[:8]
            extract_to = os.path.join(workspace, f"upload_{uid}")
            os.makedirs(extract_to, exist_ok=True)
            with zipfile.ZipFile(z, "r") as zf:
                zf.extractall(extract_to)
            root = extract_to
            st.success(f"Extracted to: {extract_to}")
    else:
        root = st.text_input("Directory path", value=workspace)

    if root and st.button("Scan directory → directory.md"):
        try:
            data = scan_dir_tree(root, exclude)
            counts_md = ""
            if data["counts"]:
                rows = "\n".join([f"| {k} | {v} |" for k, v in sorted(data["counts"].items(), key=lambda x: -x[1])])
                counts_md = f"## Summary\n\nTotal folders: {data['total_dirs']}\n\nTotal files: {data['total_files']}\n\n### By extension\n\n| Ext | Count |\n|---|---:|\n{rows}\n"
            excl_md = ""
            if data["excluded"]:
                excl_rows = "\n".join([f"| `{e['path']}` | {e['reason']} |" for e in data["excluded"][:200]])
                excl_md = f"## Not scanned (excluded)\n\n| Path | Reason |\n|---|---|\n{excl_rows}\n"
            md = f"# Directory Inventory\n\nRoot: `{root}`\n\nGenerated: {NOW().isoformat()}\n\n## Tree\n\n{data['tree']}\n\n{counts_md}\n\n{excl_md}\n"
            add_artifact("directory_md", md, {"root": root})
            st.toast("Generated directory_md artifact")
        except Exception as e:
            st.error(str(e))
            log_event("error", "Directory scan failed", {"error": str(e)})

    if latest_artifact("directory_md"):
        edited = editable_markdown_artifact("directory.md", "directory_md")

        # OCR PDFs
        st.markdown("---")
        st.markdown("## PDF OCR (first N pages)")
        n_pages = st.slider("Pages to OCR", 1, 10, 3)
        lang = st.selectbox("Tesseract OCR language", ["eng", "chi_tra", "chi_sim", "jpn"])
        st.caption("Requires pytesseract + pillow + Tesseract language packs. On Spaces, OCR may require custom image setup.")
        pdfs = []
        # Collect pdf paths
        if root and os.path.isdir(root):
            for dirpath, _, filenames in os.walk(root):
                for fn in filenames:
                    if fn.lower().endswith(".pdf"):
                        pdfs.append(os.path.join(dirpath, fn))
        st.write(f"Found PDFs: {len(pdfs)}")
        chosen = st.multiselect("Select PDFs to OCR", options=pdfs, default=pdfs[:3])

        if st.button("Run OCR on selected PDFs"):
            for p in chosen:
                try:
                    with open(p, "rb") as f:
                        b = f.read()
                    ocr_md = f"# OCR Summary\n\nFile: `{p}`\n\nPages: {n_pages}\n\nLang: `{lang}`\n\nGenerated: {NOW().isoformat()}\n\n"
                    body = ocr_pdf_first_n_pages(b, n_pages=n_pages, lang=lang)
                    ocr_md += body + "\n"
                    name = os.path.basename(p).replace(".pdf", "") + "_ocr_summary"
                    add_artifact(name, ocr_md, {"type": "ocr", "path": p})
                    st.success(f"OCR generated: {name}")
                except Exception as e:
                    name = os.path.basename(p).replace(".pdf", "") + "_ocr_summary"
                    stub = f"# OCR Summary (Failed)\n\nFile: `{p}`\n\nError: {e}\n\nRemediation:\n- Ensure PyMuPDF + pytesseract + pillow installed\n- Ensure Tesseract language pack `{lang}` is installed\n"
                    add_artifact(name, stub, {"type": "ocr_failed", "path": p})
                    st.error(f"OCR failed: {p} • {e}")

    st.markdown("</div>", unsafe_allow_html=True)


# ----------------------------
# Pages: Skill Runner
# ----------------------------

def page_skill_runner():
    st.markdown("<div class='wow-panel'>", unsafe_allow_html=True)
    st.subheader(t("nav_skill"))
    status_bar()

    st.markdown("### Skill Definition")
    skill_desc = st.text_area("Skill description (what to do, when to trigger, output format)", height=160, key="skill_desc")
    provider, model = provider_model_picker("skill_run", "OpenAI", "gpt-4o-mini")

    st.markdown("### Document Input")
    doc_mode = st.radio("Input type", ["Paste text/markdown", "Upload txt/md/pdf"], horizontal=True)
    doc_text = ""
    if doc_mode.startswith("Paste"):
        doc_text = st.text_area("Document content", height=200, key="skill_doc_paste")
    else:
        up = st.file_uploader("Upload", type=["txt", "md", "pdf"])
        if up is not None:
            b = up.read()
            if up.name.lower().endswith(".pdf"):
                try:
                    doc_text = extract_pdf_text_basic(b)
                except Exception as e:
                    st.error(f"PDF extraction failed: {e}")
            else:
                doc_text = b.decode("utf-8", errors="replace")

    st.markdown("### Run Skill on Document")
    if st.button("Execute Skill"):
        if not skill_desc.strip():
            st.warning("Please provide a skill description.")
        elif not doc_text.strip():
            st.warning("Please provide a document.")
        else:
            st.session_state.active_jobs += 1
            try:
                sys = "You are a skill executor. Follow the skill instructions precisely. Output Markdown unless the skill specifies otherwise."
                user = f"SKILL:\n{skill_desc}\n\nDOCUMENT:\n{doc_text}"
                log_event("llm_run", "Skill runner executed", {"provider": provider, "model": model})
                res = run_llm(provider, model, sys, user)
                update_usage_counters(res)
                add_artifact("skill_runner_output", res.text, {"provider": provider, "model": model})
                st.success("Done")
            except Exception as e:
                st.error(str(e))
                log_event("error", "Skill runner failed", {"error": str(e)})
            finally:
                st.session_state.active_jobs = max(0, st.session_state.active_jobs - 1)

    if latest_artifact("skill_runner_output"):
        editable_markdown_artifact("Skill Output", "skill_runner_output")

    st.markdown("</div>", unsafe_allow_html=True)


# ----------------------------
# Pages: MDRI (New)
# ----------------------------

def mdri_build_snippets(research: Dict[str, Any]) -> str:
    lines = []
    for r in research.get("results", []):
        url = r.get("url", "")
        title = r.get("title", url)
        excerpt = r.get("excerpt", "")[:1200]
        snippet = r.get("snippet", "")[:500]
        fetched = r.get("fetched", False)
        lines.append(f"- Title: {title}\n  URL: {url}\n  Snippet: {snippet}\n  Fetched: {fetched}\n  Excerpt: {excerpt}\n")
    return "\n".join(lines).strip()


def page_mdri():
    st.markdown("<div class='wow-panel'>", unsafe_allow_html=True)
    st.subheader(t("nav_mdri"))
    status_bar()
    st.caption(t("disclaimer"))

    mdri = st.session_state.mdri

    # Inputs
    st.markdown("## 1) Inputs")
    c1, c2 = st.columns([2, 1])
    with c1:
        mdri["input_raw"] = st.text_area(
            "Paste medical device regulation news / guidance / regulation / standard (txt/markdown)",
            value=mdri.get("input_raw", ""),
            height=200,
            key="mdri_input_raw",
        )
    with c2:
        mdri["output_lang"] = st.selectbox("Output language", ["English", "繁體中文"], index=1 if mdri.get("output_lang") == "繁體中文" else 0)
        mdri["time_window"] = st.selectbox("Web research time window (hint)", ["12 months", "24 months", "All time"], index=1)
        mdri["jurisdiction_tags"] = st.multiselect(
            "Jurisdiction tags (optional)",
            ["US FDA", "EU MDR/IVDR", "UK MHRA", "IMDRF", "ISO/IEC", "NIST", "Taiwan TFDA", "Japan PMDA"],
            default=mdri.get("jurisdiction_tags", []),
        )
        mdri["web_mode"] = st.selectbox(
            "Web research mode",
            ["Allowlist + DuckDuckGo (if available)", "No-search mode (provided text only)"],
            index=0 if "DuckDuckGo" in mdri.get("web_mode", "") else 1
        )
        allowlist_raw = st.text_area("Authoritative domain allowlist (one per line)", value="\n".join(mdri.get("allowlist", DEFAULT_ALLOWLIST)), height=120)
        mdri["allowlist"] = [x.strip() for x in allowlist_raw.splitlines() if x.strip()]

    st.markdown("## 2) Report Template")
    mdri["use_default_template"] = st.checkbox("Use default template", value=mdri.get("use_default_template", True))
    if mdri["use_default_template"]:
        mdri["template_raw"] = DEFAULT_TEMPLATE_ZH
        st.markdown("Default template loaded: 「美國FDA醫療器材網路安全法規」")
        with st.expander("View / edit default template (optional)"):
            mdri["template_raw"] = st.text_area("Template (editable)", value=mdri["template_raw"], height=240, key="mdri_template_edit")
    else:
        mdri["template_raw"] = st.text_area("Paste your template (txt/markdown)", value=mdri.get("template_raw", ""), height=240, key="mdri_template_raw")

    # Research step
    st.markdown("---")
    st.markdown("## 3) Web Research (pre-step)")
    do_research = st.button("Run web research")
    if do_research:
        if not mdri["input_raw"].strip():
            st.warning("Please paste input text first.")
        else:
            if mdri["web_mode"].startswith("No-search"):
                mdri["sources"] = []
                mdri["research"] = {"mode": "no-search", "results": [], "warnings": [t("warning_web_unavailable")], "query": ""}
                log_event("research", "MDRI research skipped (no-search mode)")
            else:
                try:
                    log_event("research", "MDRI web research started")
                    mdri["research"] = mdri_research(
                        user_text=mdri["input_raw"],
                        allowlist=mdri["allowlist"],
                        web_mode=mdri["web_mode"],
                        jurisdiction_tags=mdri["jurisdiction_tags"],
                        time_window=mdri["time_window"],
                    )
                    mdri["sources"] = mdri["research"].get("results", [])
                    add_artifact("mdri_sources", json.dumps(mdri["sources"], ensure_ascii=False, indent=2), {"type": "sources"})
                except Exception as e:
                    mdri["research"] = {"mode": "error", "results": [], "warnings": [str(e)], "query": ""}
                    log_event("error", "MDRI research failed", {"error": str(e)})
                    st.error(str(e))

    research = mdri.get("research", {"results": [], "warnings": []})
    if research.get("warnings"):
        for w in research["warnings"]:
            st.warning(w)
    if research.get("query"):
        st.caption(f"Query (hint): {research['query']}")

    with st.expander("Research results (sources + excerpts)", expanded=False):
        st.write(research.get("results", []))

    web_snippets = mdri_build_snippets(research) if research else ""

    # Agents chain
    st.markdown("---")
    st.markdown("## 4) Agents (editable prompts, selectable models, editable handoff)")

    # Defaults (only fill if empty)
    if not mdri["agent1"]["prompt"]:
        mdri["agent1"]["prompt"] = DEFAULT_AGENT1_PROMPT
    if not mdri["agent2"]["prompt"]:
        mdri["agent2"]["prompt"] = DEFAULT_AGENT2_PROMPT
    if not mdri["agent3"]["prompt"]:
        mdri["agent3"]["prompt"] = DEFAULT_AGENT3_PROMPT

    # Agent 1
    st.markdown("### Agent 1 — Web-researched Summary (2000–3000 words)")
    a1_vars = {"USER_TEXT": mdri["input_raw"], "WEB_SNIPPETS": web_snippets}
    a1_out = run_agent_ui(
        agent_name="MDRI Agent 1: Summary",
        system_prompt=DEFAULT_MDRI_SYS + f"\nOutput language: {mdri['output_lang']}",
        prompt_template=mdri["agent1"]["prompt"],
        prefix="mdri_agent1",
        default_provider=mdri["agent1"]["provider"],
        default_model=mdri["agent1"]["model"],
        variables=a1_vars,
    )
    if a1_out:
        mdri["last_summary"] = a1_out

    if mdri.get("last_summary"):
        st.markdown("#### Agent 1 Output (edit + approve)")
        c1, c2 = st.columns(2)
        with c1:
            edited = st.text_area("Summary (Markdown source)", value=mdri["last_summary"], height=260, key="mdri_sum_edit")
            if st.button(t("approve_next") + " → Agent 2", key="mdri_approve_sum"):
                mdri["approved_summary"] = edited
                add_artifact("mdri_summary_approved", edited, {"approved": True})
                st.toast("Approved summary")
        with c2:
            st.markdown("Preview")
            st.markdown(edited, unsafe_allow_html=True)
        st.download_button(t("download") + " • mdri_summary.md", data=edited.encode("utf-8"), file_name="mdri_summary.md", mime="text/markdown")

    # Agent 2
    st.markdown("---")
    st.markdown("### Agent 2 — Comprehensive Report (3000–4000 words, template-based)")
    a2_vars = {
        "OUTPUT_LANG": mdri["output_lang"],
        "USER_TEXT": mdri["input_raw"],
        "SUMMARY": mdri.get("approved_summary") or mdri.get("last_summary", ""),
        "TEMPLATE": mdri["template_raw"],
    }
    a2_out = run_agent_ui(
        agent_name="MDRI Agent 2: Report",
        system_prompt=DEFAULT_MDRI_SYS + f"\nOutput language: {mdri['output_lang']}",
        prompt_template=mdri["agent2"]["prompt"],
        prefix="mdri_agent2",
        default_provider=mdri["agent2"]["provider"],
        default_model=mdri["agent2"]["model"],
        variables=a2_vars,
    )
    if a2_out:
        mdri["last_report"] = a2_out

    if mdri.get("last_report"):
        st.markdown("#### Agent 2 Output (edit + approve)")
        c1, c2 = st.columns(2)
        with c1:
            edited = st.text_area("Report (Markdown source)", value=mdri["last_report"], height=260, key="mdri_report_edit")
            if st.button(t("approve_next") + " → Agent 3", key="mdri_approve_report"):
                mdri["approved_report"] = edited
                add_artifact("mdri_report_approved", edited, {"approved": True})
                st.toast("Approved report")
        with c2:
            st.markdown("Preview")
            st.markdown(edited, unsafe_allow_html=True)
        st.download_button(t("download") + " • mdri_report.md", data=edited.encode("utf-8"), file_name="mdri_report.md", mime="text/markdown")

    # Agent 3
    st.markdown("---")
    st.markdown("### Agent 3 — skill.md Generator (reusable skill description)")
    a3_vars = {
        "USER_TEXT": mdri["input_raw"],
        "TEMPLATE": mdri["template_raw"],
        "SUMMARY": mdri.get("approved_summary") or mdri.get("last_summary", ""),
        "REPORT": mdri.get("approved_report") or mdri.get("last_report", ""),
    }
    a3_out = run_agent_ui(
        agent_name="MDRI Agent 3: skill.md",
        system_prompt="You are a skill creator. Produce a reusable skill.md. Be explicit about triggers, workflow, outputs, QC, and failure modes.",
        prompt_template=mdri["agent3"]["prompt"],
        prefix="mdri_agent3",
        default_provider=mdri["agent3"]["provider"],
        default_model=mdri["agent3"]["model"],
        variables=a3_vars,
    )
    if a3_out:
        mdri["last_skill"] = a3_out

    if mdri.get("last_skill"):
        edited = editable_markdown_artifact("skill.md", "mdri_agent3_output", default_text=mdri["last_skill"])
        # Keep mdri state updated with latest edit
        mdri["last_skill"] = edited

    # MDRI bundle export
    st.markdown("---")
    st.markdown("## 5) Export MDRI Bundle")
    if st.button("Generate MDRI bundle (zip)"):
        # Create zip in memory
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("mdri_input.txt", mdri.get("input_raw", ""))
            zf.writestr("template.md", mdri.get("template_raw", ""))
            sum_art = latest_artifact("mdri_agent1_output")
            rep_art = latest_artifact("mdri_agent2_output")
            skl_art = latest_artifact("mdri_agent3_output")
            zf.writestr("mdri_summary.md", (sum_art["content"] if sum_art else mdri.get("last_summary", "")))
            zf.writestr("mdri_report.md", (rep_art["content"] if rep_art else mdri.get("last_report", "")))
            zf.writestr("skill.md", (skl_art["content"] if skl_art else mdri.get("last_skill", "")))
            zf.writestr("sources.json", json.dumps(mdri.get("sources", []), ensure_ascii=False, indent=2))
        zbuf.seek(0)
        st.download_button("Download MDRI bundle.zip", data=zbuf.getvalue(), file_name="mdri_bundle.zip", mime="application/zip")

    st.markdown("</div>", unsafe_allow_html=True)


# ----------------------------
# Officer Tools (placeholder)
# ----------------------------

def page_officer_tools():
    st.markdown("<div class='wow-panel'>", unsafe_allow_html=True)
    st.subheader(t("nav_officer"))
    status_bar()
    st.info("Officer Tools can be extended with compliance checklists, review workflows, and bilingual exports.")
    st.markdown("</div>", unsafe_allow_html=True)


# ----------------------------
# Pipeline Runner (minimal placeholder)
# ----------------------------

def page_pipeline_runner():
    st.markdown("<div class='wow-panel'>", unsafe_allow_html=True)
    st.subheader(t("nav_pipeline"))
    status_bar()

    st.markdown("Pipeline Runner reads `agents.yaml` if present. This page shows the parsed file and allows manual execution later.")
    if st.button("Reload agents.yaml"):
        load_agents_yaml()
        st.toast("Reloaded")

    if st.session_state.agents_yaml_error:
        st.warning(st.session_state.agents_yaml_error)

    if st.session_state.agents_yaml is None:
        st.info("No agents.yaml loaded. You can still use Agents Studio and MDRI.")
    else:
        st.json(st.session_state.agents_yaml)

    st.markdown("</div>", unsafe_allow_html=True)


# ----------------------------
# Main App
# ----------------------------

def main():
    st.set_page_config(page_title="Artistic Agentic Flow", layout="wide")
    init_session()
    inject_css()
    wow_header()

    # Navigation
    nav_items = [
        t("nav_dashboard"),
        t("nav_agents"),
        t("nav_pipeline"),
        t("nav_brain"),
        t("nav_notes"),
        t("nav_dir"),
        t("nav_skill"),
        t("nav_mdri"),
        t("nav_officer"),
        t("nav_settings"),
    ]
    page = st.sidebar.radio("Navigation", nav_items)
    st.sidebar.markdown("---")
    st.sidebar.caption("WOW UI • Multi-provider • Human-in-the-loop agents")

    # Load agents.yaml once
    if st.session_state.agents_yaml is None and st.session_state.agents_yaml_error is None:
        load_agents_yaml()

    if page == t("nav_dashboard"):
        page_dashboard()
    elif page == t("nav_agents"):
        page_agents_studio()
    elif page == t("nav_pipeline"):
        page_pipeline_runner()
    elif page == t("nav_brain"):
        page_brain()
    elif page == t("nav_notes"):
        page_notes()
    elif page == t("nav_dir"):
        page_directory_ocr()
    elif page == t("nav_skill"):
        page_skill_runner()
    elif page == t("nav_mdri"):
        page_mdri()
    elif page == t("nav_officer"):
        page_officer_tools()
    elif page == t("nav_settings"):
        page_settings()
    else:
        page_dashboard()


if __name__ == "__main__":
    main()
