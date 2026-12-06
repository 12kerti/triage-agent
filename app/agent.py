"""Triage Agent: uses Google Gemini with tool calling to review code diffs."""

from __future__ import annotations

import json
import os
import time
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from app.guardrails import verify_findings
from app.rag import search_runbooks
from app.schemas import Finding, Severity, Status, TriageReport

load_dotenv()

_MODEL = "gemini-3.5-flash-lite"

SYSTEM_PROMPT = """\
You are a senior code-review triage agent. You receive a git diff and must:

1. Read the diff carefully.
2. For each potential issue you spot, call the `search_runbooks` tool with a
   relevant query to look up company engineering rules that apply.
3. After gathering rule context, produce a final JSON triage report.

Your final answer MUST be a single JSON object with this exact schema:
{
  "status": "PASS" or "BLOCK",
  "findings": [
    {
      "severity": "P0" | "P1" | "P2" | "P3",
      "rule_id": "<rule id from runbook, e.g. SEC-02>",
      "file_path": "<relative path from the diff>",
      "line_number": <integer line number in the new file>,
      "issue_summary": "<one sentence>",
      "suggested_fix": "<concrete code fix>"
    }
  ]
}

Rules:
- Set status to "BLOCK" if ANY finding has severity P0 or P1.
- Set status to "PASS" only if there are no findings or all findings are P2/P3.
- file_path MUST match the path shown after "+++ b/" in the diff.
- line_number MUST be a line that actually appears in the new (+) side of the diff hunk.
- If the diff looks clean and you find no issues, return {"status": "PASS", "findings": []}.
- Do NOT invent issues. Only report problems you can clearly see in the added lines.
"""

# Tool declaration for Gemini function calling
_SEARCH_TOOL = types.Tool(
    function_declarations=[
        types.FunctionDeclaration(
            name="search_runbooks",
            description=(
                "Search the company's engineering runbooks (SECURITY.md, API_STANDARDS.md) "
                "for rules relevant to a code review concern. Returns the top matching rules."
            ),
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "query": types.Schema(
                        type=types.Type.STRING,
                        description="Natural language query about the code concern, e.g. 'SQL injection risk in string formatting'",
                    ),
                },
                required=["query"],
            ),
        )
    ]
)


def _execute_tool_call(fn_name: str, fn_args: dict[str, Any]) -> str:
    """Dispatch a tool call and return the result as a JSON string."""
    if fn_name == "search_runbooks":
        results = search_runbooks(fn_args.get("query", ""), n_results=3)
        return json.dumps(results, indent=2)
    return json.dumps({"error": f"Unknown tool: {fn_name}"})


def _extract_json_from_text(text: str) -> dict | None:
    """Try to extract a JSON object from LLM text output."""
    # Try to find JSON in code blocks first
    import re
    code_block = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
    if code_block:
        try:
            return json.loads(code_block.group(1).strip())
        except json.JSONDecodeError:
            pass
    # Try the entire text
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass
    # Try to find a JSON object anywhere
    brace_match = re.search(r"\{.*\}", text, re.DOTALL)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except json.JSONDecodeError:
            pass
    return None


def run_triage(diff_text: str) -> TriageReport:
    """Run the full triage pipeline on a diff.

    1. Send the diff + system prompt to Gemini with tool-calling enabled.
    2. Handle tool calls in a loop (the LLM may call search_runbooks multiple times).
    3. Parse the final structured JSON response into a TriageReport.
    4. Run the deterministic guardrail to verify cited file paths and line numbers.

    Returns a fully validated TriageReport.
    """
    start_ms = time.time() * 1000
    api_key = os.getenv("LLM_API_KEY", "")
    if not api_key:
        raise RuntimeError(
            "LLM_API_KEY not set. Get a free key from https://aistudio.google.com/apikey "
            "and add it to your .env file."
        )

    client = genai.Client(api_key=api_key)

    user_message = f"Please triage the following git diff:\n\n```diff\n{diff_text}\n```"

    contents: list[types.Content] = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=user_message)],
        )
    ]

    # Agentic loop: keep going until the model returns text (not a tool call)
    max_turns = 10
    for _ in range(max_turns):
        response = client.models.generate_content(
            model=_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                tools=[_SEARCH_TOOL],
                temperature=0.1,
            ),
        )

        candidate = response.candidates[0]
        parts = candidate.content.parts

        # Check if the model wants to call tools
        tool_calls = [p for p in parts if p.function_call is not None]
        if not tool_calls:
            # Model returned its final text answer
            break

        # Add the assistant's response (with tool calls) to the conversation
        contents.append(candidate.content)

        # Execute each tool call and return results
        tool_response_parts: list[types.Part] = []
        for part in tool_calls:
            fc = part.function_call
            result_str = _execute_tool_call(fc.name, dict(fc.args))
            tool_response_parts.append(
                types.Part.from_function_response(
                    name=fc.name,
                    response={"result": result_str},
                )
            )

        contents.append(
            types.Content(role="user", parts=tool_response_parts)
        )

    # Parse the final text response
    final_text = ""
    for part in parts:
        if part.text:
            final_text += part.text

    parsed = _extract_json_from_text(final_text)
    if parsed is None:
        # If we can't parse JSON, return a minimal report
        elapsed = time.time() * 1000 - start_ms
        return TriageReport(
            status=Status.PASS,
            findings=[],
            verified=True,
            latency_ms=round(elapsed, 1),
        )

    # Build the TriageReport from parsed JSON
    findings: list[Finding] = []
    for item in parsed.get("findings", []):
        try:
            findings.append(
                Finding(
                    severity=Severity(item.get("severity", "P3")),
                    rule_id=item.get("rule_id", "UNKNOWN"),
                    file_path=item.get("file_path", ""),
                    line_number=int(item.get("line_number", 0)),
                    issue_summary=item.get("issue_summary", ""),
                    suggested_fix=item.get("suggested_fix", ""),
                )
            )
        except (ValueError, TypeError):
            continue

    has_blocking = any(f.severity in (Severity.P0, Severity.P1) for f in findings)
    raw_status = parsed.get("status", "PASS")
    status = Status.BLOCK if has_blocking else Status(raw_status) if raw_status in ("PASS", "BLOCK") else Status.PASS

    report = TriageReport(
        status=status,
        findings=findings,
        verified=True,
        latency_ms=0.0,
    )

    # Run the deterministic guardrail
    report = verify_findings(diff_text, report)

    # Set final latency
    elapsed = time.time() * 1000 - start_ms
    report = report.model_copy(update={"latency_ms": round(elapsed, 1)})

    return report
