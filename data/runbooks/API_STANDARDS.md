# API Standards Runbook

## API-01: HTTP Request Timeouts (Severity: P1)
All outbound HTTP requests (requests.get, requests.post, httpx calls) must set an explicit
timeout parameter of <= 5.0 seconds to prevent worker thread starvation and cascading failures.
Bad:  `requests.get(url)`
Good: `requests.get(url, timeout=3.0)`

## API-02: No Database Queries Inside Loops (Severity: P1)
Never execute database queries inside `for` or `while` loops (N+1 query problem).
Use batch queries, JOINs, or prefetch patterns instead.
Bad:  `for uid in user_ids: db.execute("SELECT * FROM users WHERE id = :id", {"id": uid})`
Good: `db.execute("SELECT * FROM users WHERE id IN :ids", {"ids": tuple(user_ids)})`

## API-03: Resource Management with Context Managers (Severity: P1)
Always use context managers (`with` statements) for files, database connections, and network
sockets to guarantee cleanup on both success and exception paths.
Bad:  `f = open("data.csv"); data = f.read()`
Good: `with open("data.csv") as f: data = f.read()`

## API-04: Idempotent POST/PUT Endpoints (Severity: P2)
State-changing API endpoints should be idempotent where possible.
Use unique request IDs or database constraints to prevent duplicate processing.
Document non-idempotent endpoints explicitly in API specs.

## API-05: Pagination for List Endpoints (Severity: P2)
All list/collection endpoints must support pagination (limit/offset or cursor-based).
Default page size should be <= 100 items. Never return unbounded result sets.
Include total_count or next_cursor in response metadata.
