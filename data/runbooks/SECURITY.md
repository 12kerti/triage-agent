# Security Runbook

## SEC-01: No Hardcoded Secrets (Severity: P0)
Never commit API keys, passwords, tokens, or any secret credentials directly in source code.
Use environment variables or a secrets manager (e.g., AWS Secrets Manager, HashiCorp Vault).
Grep for patterns like `password=`, `api_key=`, `token=`, `secret=` in all PRs.

## SEC-02: Parameterized SQL Queries (Severity: P0)
Never use f-strings, `.format()`, or string concatenation to build SQL queries.
Always use parameterized queries with bind variables to prevent SQL injection.
Bad:  `db.execute(f"SELECT * FROM users WHERE email = '{email}'")`
Good: `db.execute("SELECT * FROM users WHERE email = :email", {"email": email})`

## SEC-03: SSRF Protection (Severity: P0)
Validate all user-supplied URLs before making outbound HTTP requests.
Block requests to private/internal IP ranges (10.x, 172.16-31.x, 192.168.x, 127.x, 169.254.x).
Use an allowlist of permitted domains when possible.

## SEC-04: Input Validation and Sanitization (Severity: P1)
All external inputs (query params, request bodies, headers) must be validated.
Use Pydantic models or similar validation frameworks for request parsing.
Never pass raw user input to shell commands, file paths, or template engines.

## SEC-05: Sensitive Data Exposure (Severity: P1)
Never log sensitive user data (passwords, tokens, PII, credit card numbers).
Ensure error responses do not leak stack traces or internal paths in production.
Use structured logging and redact sensitive fields before writing to logs.
