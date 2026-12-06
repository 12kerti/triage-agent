"""Strict Pydantic output schemas for the triage agent."""

from __future__ import annotations

from enum import Enum
from typing import List

from pydantic import BaseModel, Field


class Severity(str, Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class Status(str, Enum):
    PASS = "PASS"
    BLOCK = "BLOCK"


class Finding(BaseModel):
    severity: Severity = Field(description="P0 (critical) through P3 (informational)")
    rule_id: str = Field(description="Rule identifier from runbooks, e.g. SEC-02, API-01")
    file_path: str = Field(description="Relative file path cited from the diff")
    line_number: int = Field(description="Line number in the new file version")
    issue_summary: str = Field(description="One-sentence description of the issue")
    suggested_fix: str = Field(description="Concrete code or config change to resolve the issue")


class TriageReport(BaseModel):
    status: Status = Field(description="PASS if no blocking findings, BLOCK if any P0/P1 found")
    findings: List[Finding] = Field(default_factory=list)
    verified: bool = Field(
        default=True,
        description="False if the guardrail detected hallucinated file/line references",
    )
    latency_ms: float = Field(default=0.0, description="End-to-end pipeline latency in ms")


class TriageRequest(BaseModel):
    diff_text: str | None = Field(default=None, description="Raw git diff text")
    pr_url: str | None = Field(default=None, description="GitHub PR URL (we fetch .diff)")
