"""Streamlit UI for the Code Triage Agent."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Add project root to path so we can import app modules
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import streamlit as st

# Load API key from Streamlit secrets (cloud) or .env (local)
if hasattr(st, "secrets") and "LLM_API_KEY" in st.secrets:
    os.environ["LLM_API_KEY"] = st.secrets["LLM_API_KEY"]

from app.agent import run_triage
from app.schemas import TriageReport

st.set_page_config(page_title="Code Triage Agent", page_icon="🔍", layout="wide")

# Custom CSS for severity badges
st.markdown(
    """
    <style>
    .severity-p0 {
        background-color: #dc3545; color: white; padding: 2px 10px;
        border-radius: 12px; font-weight: bold; font-size: 14px;
    }
    .severity-p1 {
        background-color: #fd7e14; color: white; padding: 2px 10px;
        border-radius: 12px; font-weight: bold; font-size: 14px;
    }
    .severity-p2 {
        background-color: #ffc107; color: black; padding: 2px 10px;
        border-radius: 12px; font-weight: bold; font-size: 14px;
    }
    .severity-p3 {
        background-color: #6c757d; color: white; padding: 2px 10px;
        border-radius: 12px; font-weight: bold; font-size: 14px;
    }
    .status-block {
        background-color: #dc3545; color: white; padding: 6px 20px;
        border-radius: 8px; font-weight: bold; font-size: 20px;
    }
    .status-pass {
        background-color: #28a745; color: white; padding: 6px 20px;
        border-radius: 8px; font-weight: bold; font-size: 20px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("Code Triage Agent")
st.caption("AI-powered code review against company engineering rules")

# --- Input Section ---
st.subheader("Input")
input_tab1, input_tab2 = st.tabs(["Paste Diff", "GitHub PR URL"])

diff_text = ""
pr_url = ""

with input_tab1:
    diff_text = st.text_area(
        "Paste your git diff here:",
        height=300,
        placeholder="diff --git a/file.py b/file.py\n--- a/file.py\n+++ b/file.py\n@@ -1,3 +1,5 @@\n ...",
    )

with input_tab2:
    pr_url = st.text_input(
        "Enter GitHub Pull Request URL:",
        placeholder="https://github.com/owner/repo/pull/123",
    )

run_button = st.button("Run Triage", type="primary", use_container_width=True)

# --- Triage Execution ---
if run_button:
    actual_diff = diff_text.strip()

    if pr_url.strip() and not actual_diff:
        import httpx
        with st.spinner("Fetching diff from GitHub..."):
            try:
                resp = httpx.get(f"{pr_url.strip().rstrip('/')}.diff", timeout=10.0, follow_redirects=True)
                resp.raise_for_status()
                actual_diff = resp.text
            except Exception as e:
                st.error(f"Failed to fetch diff: {e}")
                st.stop()

    if not actual_diff:
        st.warning("Please provide a diff (paste text or enter a PR URL).")
        st.stop()

    with st.spinner("Running triage agent (calling LLM + RAG search)..."):
        try:
            report: TriageReport = run_triage(actual_diff)
        except RuntimeError as e:
            st.error(str(e))
            st.stop()

    # --- Results Section ---
    st.divider()
    st.subheader("Triage Result")

    # Status badge
    status_class = "status-block" if report.status.value == "BLOCK" else "status-pass"
    st.markdown(
        f'<span class="{status_class}">{report.status.value}</span>'
        f'&nbsp;&nbsp; Latency: {report.latency_ms:.0f} ms'
        f'&nbsp;&nbsp; Verified: {"Yes" if report.verified else "No (hallucinations detected)"}',
        unsafe_allow_html=True,
    )

    if not report.verified:
        st.warning(
            "The guardrail detected that one or more findings cite file paths or "
            "line numbers not present in the diff. Those findings are marked [HALLUCINATED]."
        )

    st.markdown("")

    # Findings
    if report.findings:
        for i, finding in enumerate(report.findings, 1):
            severity_class = f"severity-{finding.severity.value.lower()}"
            is_hallucinated = finding.issue_summary.startswith("[HALLUCINATED]")

            with st.expander(
                f"Finding {i}: {finding.rule_id} — {finding.file_path}:{finding.line_number}",
                expanded=True,
            ):
                col1, col2 = st.columns([1, 4])
                with col1:
                    st.markdown(
                        f'<span class="{severity_class}">{finding.severity.value}</span>',
                        unsafe_allow_html=True,
                    )
                with col2:
                    st.markdown(f"**Rule:** `{finding.rule_id}`")

                if is_hallucinated:
                    st.error("This finding was flagged by the guardrail as hallucinated.")

                st.markdown(f"**Issue:** {finding.issue_summary}")
                st.markdown(f"**Location:** `{finding.file_path}` line `{finding.line_number}`")
                st.markdown(f"**Suggested Fix:**")
                st.code(finding.suggested_fix, language="python")
    else:
        st.success("No issues found. The diff looks clean!")

    # Raw JSON tab
    st.divider()
    with st.expander("Raw JSON Response"):
        st.json(json.loads(report.model_dump_json()))
