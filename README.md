# Code Triage Agent

> **[Live Demo](https://triage-agent-ps7z35tktf93seybd3zayk.streamlit.app/)** — Try it now! Paste any git diff and get an instant code review.

An AI-powered code review agent that automatically triages pull request diffs against company engineering rules. It uses RAG (Retrieval-Augmented Generation) with vector search, LLM tool calling, structured JSON output, and a deterministic hallucination guardrail.

## Architecture

```mermaid
flowchart LR
    subgraph Input Layer
        A[Streamlit UI] --> C[Diff Text]
        B[FastAPI /triage] --> C
    end

    subgraph Knowledge Base
        D[(Vector Store\nnumpy + Gemini Embeddings)]
        E[SECURITY.md]
        F[API_STANDARDS.md]
        E --> D
        F --> D
    end

    subgraph Agent Layer
        C --> G[Gemini LLM\n+ Tool Calling]
        G -- search_runbooks --> D
        D -- Relevant Rules --> G
        G --> H[TriageReport JSON]
    end

    subgraph Guardrail Layer
        H --> I[verify_findings\nDiff Parser]
        I --> J{Lines exist\nin diff?}
        J -- Yes --> K[Verified Report]
        J -- No --> L[Mark HALLUCINATED]
    end

    subgraph Evaluation
        M[eval.py\n15 test cases] --> G
        M --> N[Benchmark\nMetrics]
    end
```

## Features

- **RAG-powered rule matching**: Runbook rules are embedded using Gemini's `text-embedding-004` model and searched via numpy cosine similarity
- **LLM tool calling**: Gemini 2.0 Flash calls `search_runbooks` to ground findings in company policies
- **Structured output**: Pydantic schemas enforce strict JSON (severity, rule_id, file_path, line_number, fix)
- **Hallucination guardrail**: Deterministic Python check verifies every cited file_path and line_number exists in the diff
- **Dual interface**: FastAPI REST endpoint + Streamlit web UI
- **Evaluation harness**: 15 labeled test cases with automated accuracy, false-positive, and latency metrics

## Folder Structure

```
triage-agent/
├── app/
│   ├── __init__.py
│   ├── agent.py          # LLM + tool calling logic
│   ├── guardrails.py     # Deterministic hallucination check
│   ├── main.py           # FastAPI endpoint
│   ├── rag.py            # Vector store indexing & semantic search
│   └── schemas.py        # Pydantic output models
├── ui/
│   └── streamlit_app.py  # Streamlit web interface
├── data/
│   ├── runbooks/
│   │   ├── SECURITY.md       # 5 security rules (SEC-01 to SEC-05)
│   │   └── API_STANDARDS.md  # 5 API rules (API-01 to API-05)
│   └── test_cases.json       # 15 labeled test diffs
├── eval.py               # Evaluation benchmark script
├── requirements.txt
├── Dockerfile
├── .env.example
└── README.md
```

## Quick Start

### 1. Clone & Install

```bash
git clone https://github.com/YOUR_USERNAME/triage-agent.git
cd triage-agent
python -m venv venv
source venv/bin/activate       # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Add Your API Key

Get a free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey) (no credit card required).

```bash
cp .env.example .env
# Edit .env and set: LLM_API_KEY=your-key-here
```

### 3. Index Runbooks

The first time you run the agent, it automatically embeds and indexes the runbooks. The index is cached to `vector_store.json`. To force re-indexing:

```python
from app.rag import reset_collection
reset_collection()
```

### 4. Run the FastAPI Server

```bash
uvicorn app.main:app --reload --port 8000
```

Then POST a diff:

```bash
curl -X POST http://localhost:8000/triage \
  -H "Content-Type: application/json" \
  -d '{"diff_text": "diff --git a/svc.py b/svc.py\n..."}'
```

Or use a GitHub PR URL:

```bash
curl -X POST http://localhost:8000/triage \
  -H "Content-Type: application/json" \
  -d '{"pr_url": "https://github.com/owner/repo/pull/123"}'
```

### 5. Run the Streamlit UI

```bash
streamlit run ui/streamlit_app.py
```

### 6. Run Evaluation

```bash
python eval.py
```

## Example Output

Given this diff with SQL injection + missing timeout:

```diff
+def fetch_user_profile(db, user_email: str, auth_service_url: str):
+    query = f"SELECT * FROM users WHERE email = '{user_email}'"
+    user = db.execute(query).fetchone()
+    profile = requests.get(f"{auth_service_url}/profile/{user.id}").json()
+    return profile
```

The agent returns:

```json
{
  "status": "BLOCK",
  "findings": [
    {
      "severity": "P0",
      "rule_id": "SEC-02",
      "file_path": "app/services/user_service.py",
      "line_number": 18,
      "issue_summary": "SQL injection: user_email interpolated into query via f-string",
      "suggested_fix": "db.execute('SELECT * FROM users WHERE email = :email', {'email': user_email})"
    },
    {
      "severity": "P1",
      "rule_id": "API-01",
      "file_path": "app/services/user_service.py",
      "line_number": 20,
      "issue_summary": "HTTP GET request has no timeout parameter",
      "suggested_fix": "requests.get(..., timeout=3.0).json()"
    }
  ],
  "verified": true,
  "latency_ms": 1140.5
}
```

## Benchmark Results

Run `python eval.py` to reproduce:

```
================ TRIAGE AGENT BENCHMARK (n=15) ================
 Rule Detection Recall (Buggy PRs):   XX.X%  (X/X caught)
 False Positive Rate (Clean PRs):      X.X%  (X/5 falsely blocked)
 Citation Grounding (Guardrail Pass): XXX.X%  (X hallucinated findings)
 p95 End-to-End Latency:              X,XXX ms
=================================================================
```

*(Run eval.py with your API key to fill in actual numbers)*

## Docker

```bash
docker build -t triage-agent .
docker run -p 8000:8000 -e LLM_API_KEY=your-key triage-agent
```

## How It Works

1. **Input**: User submits a raw git diff or GitHub PR URL
2. **RAG Search**: The LLM calls `search_runbooks` to find matching company rules via semantic vector search
3. **Structured Output**: Findings are returned as strict Pydantic JSON with severity, rule_id, file_path, line_number
4. **Guardrail**: A deterministic Python function parses the diff headers and verifies every cited file/line actually exists
5. **Result**: Verified triage report with PASS/BLOCK status and actionable fix suggestions

## Tech Stack

| Component | Technology |
|-----------|-----------|
| LLM | Google Gemini 2.0 Flash (free tier) |
| Embeddings | Gemini text-embedding-004 (free tier) |
| Vector Search | numpy cosine similarity (lightweight, no native deps) |
| API | FastAPI |
| UI | Streamlit |
| Schemas | Pydantic v2 |
| Guardrail | Pure Python diff parser |
