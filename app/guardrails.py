"""Deterministic guardrail that validates LLM findings against the actual diff."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.schemas import Finding, TriageReport


@dataclass
class DiffFile:
    """Represents one file's changed-line ranges parsed from a unified diff."""
    path: str
    new_lines: set[int] = field(default_factory=set)


def parse_diff(diff_text: str) -> dict[str, DiffFile]:
    """Parse a unified diff and return a mapping of file_path -> DiffFile.

    Tracks which line numbers in the *new* version of the file correspond
    to added (+) or context lines so we can verify LLM citations.
    """
    files: dict[str, DiffFile] = {}
    current_file: DiffFile | None = None

    for line in diff_text.splitlines():
        # Match the +++ b/path header
        header_match = re.match(r"^\+\+\+ b/(.+)$", line)
        if header_match:
            path = header_match.group(1).strip()
            current_file = DiffFile(path=path)
            files[path] = current_file
            continue

        # Match hunk headers: @@ -old_start,old_count +new_start,new_count @@
        hunk_match = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
        if hunk_match and current_file is not None:
            new_start = int(hunk_match.group(1))
            new_count = int(hunk_match.group(2)) if hunk_match.group(2) else 1
            # Record the range of new-side lines for this hunk
            for ln in range(new_start, new_start + new_count):
                current_file.new_lines.add(ln)
            continue

    return files


def verify_findings(diff_text: str, report: TriageReport) -> TriageReport:
    """Check every Finding's file_path and line_number against the parsed diff.

    - Valid findings are kept as-is.
    - Findings that cite a file or line not present in the diff are marked with
      '[HALLUCINATED]' prefix on issue_summary and the report is flagged
      verified=False.

    Returns a new TriageReport with the validated results.
    """
    parsed = parse_diff(diff_text)
    verified_findings: list[Finding] = []
    all_valid = True

    for f in report.findings:
        file_ok = f.file_path in parsed
        line_ok = file_ok and f.line_number in parsed[f.file_path].new_lines

        if file_ok and line_ok:
            verified_findings.append(f)
        else:
            all_valid = False
            # Keep the finding but mark it so the user knows it was hallucinated
            verified_findings.append(
                f.model_copy(
                    update={
                        "issue_summary": f"[HALLUCINATED] {f.issue_summary}"
                    }
                )
            )

    return report.model_copy(
        update={
            "findings": verified_findings,
            "verified": all_valid,
        }
    )
