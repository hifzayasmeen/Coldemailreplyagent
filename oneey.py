"""
Cold Email Replier — Streamlit dashboard + CrewAI agent.

Run:
  1. Copy .env.example to .env and set OPENAI_API_KEY
  2. pip install -r requirements.txt
  3. python api.py          (API on port 8000)
  4. streamlit run oneey.py (Dashboard)
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import httpx
import streamlit as st

from config import settings
from services.email_store import store
from services.reply_service import generate_reply_for_company, process_incoming_email

API_BASE = settings.api_base_url

st.set_page_config(
    page_title="Cold Email Replier",
    page_icon="📧",
    layout="wide",
    initial_sidebar_state="expanded",
)


def api_reachable() -> bool:
    try:
        r = httpx.get(f"{API_BASE}/health", timeout=2.0)
        return r.status_code == 200
    except Exception:
        return False


def paste_via_api(
    company_id: str,
    subject: str,
    incoming_body: str,
    tone: str,
    extra_context: str,
    auto_send: bool,
) -> dict | None:
    try:
        r = httpx.post(
            f"{API_BASE}/api/email/paste",
            json={
                "company_id": company_id,
                "subject": subject,
                "incoming_body": incoming_body,
                "tone": tone,
                "extra_context": extra_context,
                "auto_send": auto_send,
            },
            timeout=120.0,
        )
        r.raise_for_status()
        return r.json()
    except Exception as exc:
        st.error(f"API error: {exc}")
        return None


def render_sidebar() -> str | None:
    st.sidebar.title("🏢 Companies")
    st.sidebar.caption("Add companies you receive cold emails from")

    with st.sidebar.form("add_company", clear_on_submit=True):
        name = st.text_input("Company name *")
        email = st.text_input("Contact email *")
        industry = st.text_input("Industry")
        notes = st.text_area("Notes (products, past conversations)")
        st.markdown("**Your identity (used in replies)**")
        your_name = st.text_input("Your name")
        your_role = st.text_input("Your role")
        your_company = st.text_input("Your company")
        submitted = st.form_submit_button("Add company", use_container_width=True)

        if submitted:
            if not name.strip() or not email.strip():
                st.sidebar.error("Company name and email are required.")
            else:
                store.add_company(
                    name=name.strip(),
                    contact_email=email.strip(),
                    industry=industry.strip(),
                    notes=notes.strip(),
                    your_name=your_name.strip(),
                    your_role=your_role.strip(),
                    your_company=your_company.strip(),
                )
                st.sidebar.success(f"Added {name}")
                st.rerun()

    companies = store.list_companies()
    if not companies:
        st.sidebar.info("No companies yet. Add one above.")
        return None

    st.sidebar.divider()
    options = {f"{c.name} ({c.contact_email})": c.id for c in companies}
    selected_label = st.sidebar.radio("Select company", list(options.keys()))
    selected_id = options[selected_label]

    company = store.get_company(selected_id)
    if company:
        with st.sidebar.expander("Company details", expanded=False):
            st.write(f"**Industry:** {company.industry or '—'}")
            st.write(f"**Notes:** {company.notes or '—'}")
            st.write(f"**Reply as:** {company.your_name or '—'}, {company.your_role or '—'}")
            st.write(f"**From:** {company.your_company or '—'}")
            if st.button("Delete company", type="secondary"):
                store.delete_company(selected_id)
                st.rerun()

    return selected_id


def render_api_panel() -> None:
    st.subheader("🔌 Real-time API")
    col1, col2 = st.columns(2)

    with col1:
        st.markdown("**REST endpoints**")
        st.code(
            f"""POST {API_BASE}/api/email/paste
POST {API_BASE}/api/reply/generate
GET  {API_BASE}/api/companies
GET  {API_BASE}/api/threads
WS   ws://{settings.api_host}:{settings.api_port}/ws/realtime""",
            language="text",
        )

    with col2:
        st.markdown("**Paste via curl**")
        st.code(
            f"""curl -X POST "{API_BASE}/api/email/paste" \\
  -H "Content-Type: application/json" \\
  -d '{{
    "company_id": "YOUR_COMPANY_ID",
    "subject": "Quick intro",
    "incoming_body": "Hi, I wanted to reach out about...",
    "auto_send": false
  }}'""",
            language="bash",
        )

    api_ok = api_reachable()
    if api_ok:
        st.success(f"API is running at {API_BASE} — [Open docs]({API_BASE}/docs)")
    else:
        st.warning("API is not running. Start it with: `python api.py`")
        if st.button("Start API server"):
            subprocess.Popen(
                [sys.executable, str(Path(__file__).parent / "api.py")],
                creationflags=subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0,
            )
            time.sleep(2)
            st.rerun()


def render_email_workspace(company_id: str) -> None:
    company = store.get_company(company_id)
    if not company:
        st.error("Company not found.")
        return

    st.subheader(f"📨 Reply to {company.name}")

    col_left, col_right = st.columns(2)

    with col_left:
        st.markdown("**Paste incoming cold email**")
        subject = st.text_input("Subject", placeholder="Partnership opportunity")
        incoming = st.text_area(
            "Email body",
            height=280,
            placeholder="Paste the cold email you received here...",
        )
        tone = st.selectbox(
            "Reply tone",
            ["professional and warm", "friendly and casual", "direct and concise", "polite decline"],
        )
        extra = st.text_input("Extra context (optional)", placeholder="e.g. not interested in SaaS tools right now")
        use_api = st.checkbox("Send via API (real-time)", value=api_reachable())
        auto_send = st.checkbox("Auto-send reply via SMTP", value=False, help="Requires SMTP settings in .env")

    with col_right:
        st.markdown("**Generated reply**")
        reply_placeholder = st.empty()

        if st.button("Generate reply", type="primary", use_container_width=True):
            if not subject.strip() or not incoming.strip():
                st.error("Subject and email body are required.")
            else:
                with st.spinner("CrewAI agents are drafting your reply..."):
                    try:
                        if use_api and api_reachable():
                            result = paste_via_api(
                                company_id=company_id,
                                subject=subject.strip(),
                                incoming_body=incoming.strip(),
                                tone=tone,
                                extra_context=extra.strip(),
                                auto_send=auto_send,
                            )
                            if result:
                                reply_placeholder.text_area(
                                    "Reply",
                                    value=result["reply"],
                                    height=280,
                                    key="generated_reply",
                                )
                                st.success(f"Status: {result['status']}")
                        else:
                            result = process_incoming_email(
                                company_id=company_id,
                                subject=subject.strip(),
                                incoming_body=incoming.strip(),
                                tone=tone,
                                extra_context=extra.strip(),
                                auto_send=auto_send,
                            )
                            reply_placeholder.text_area(
                                "Reply",
                                value=result["reply"],
                                height=280,
                                key="generated_reply_local",
                            )
                            st.success(f"Status: {result['status']}")
                    except ValueError as exc:
                        st.error(str(exc))
                    except Exception as exc:
                        st.error(f"Generation failed: {exc}")

    st.divider()
    st.markdown("**Recent threads**")
    threads = store.list_threads(company_id=company_id, limit=10)
    if not threads:
        st.info("No email threads yet for this company.")
    else:
        for t in threads:
            with st.expander(f"{t.subject} — {t.status} ({t.created_at[:19]})"):
                st.markdown("**Incoming:**")
                st.text(t.incoming_body)
                if t.reply_body:
                    st.markdown("**Reply:**")
                    st.text(t.reply_body)


def main() -> None:
    st.title("📧 Cold Email Replier")
    st.caption("AI-powered replies to cold outreach — powered by CrewAI")

    if not settings.openai_api_key:
        st.error("Set `OPENAI_API_KEY` in your `.env` file to generate replies.")

    company_id = render_sidebar()

    tab_reply, tab_api, tab_history = st.tabs(["Reply workspace", "API", "All history"])

    with tab_reply:
        if company_id:
            render_email_workspace(company_id)
        else:
            st.info("Add a company in the sidebar to start replying.")

    with tab_api:
        render_api_panel()

    with tab_history:
        st.subheader("All email threads")
        all_threads = store.list_threads(limit=30)
        companies_map = {c.id: c.name for c in store.list_companies()}
        if not all_threads:
            st.info("No threads yet.")
        else:
            for t in all_threads:
                cname = companies_map.get(t.company_id, "Unknown")
                with st.expander(f"[{cname}] {t.subject} — {t.status}"):
                    st.text(t.incoming_body)
                    if t.reply_body:
                        st.markdown("---")
                        st.text(t.reply_body)


if __name__ == "__main__":
    main()
