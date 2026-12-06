"""FastAPI entrypoint for the triage agent."""

from __future__ import annotations

import httpx
from fastapi import FastAPI, HTTPException

from app.agent import run_triage
from app.schemas import TriageReport, TriageRequest

app = FastAPI(
    title="Code Triage Agent",
    description="AI-powered code review agent that checks diffs against company engineering rules.",
    version="1.0.0",
)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/triage", response_model=TriageReport)
async def triage(request: TriageRequest):
    """Triage a code diff or GitHub PR.

    Provide either `diff_text` (raw unified diff) or `pr_url` (GitHub PR URL).
    """
    diff_text = request.diff_text

    if request.pr_url and not diff_text:
        # Fetch the .diff from GitHub
        pr_url = request.pr_url.rstrip("/")
        diff_url = f"{pr_url}.diff"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(diff_url, follow_redirects=True)
                resp.raise_for_status()
                diff_text = resp.text
        except httpx.HTTPStatusError as e:
            raise HTTPException(
                status_code=502,
                detail=f"Failed to fetch diff from GitHub: {e.response.status_code}",
            )
        except httpx.RequestError as e:
            raise HTTPException(
                status_code=502,
                detail=f"Network error fetching diff: {e}",
            )

    if not diff_text:
        raise HTTPException(
            status_code=422,
            detail="Provide either diff_text or pr_url.",
        )

    try:
        report = run_triage(diff_text)
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Triage failed: {e}")
    return report


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
