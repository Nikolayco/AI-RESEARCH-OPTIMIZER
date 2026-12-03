# Security Policy

## Scope & Security Model

AI Research Optimizer (`aro`) is a local-first Python CLI and Agent Skill that performs outbound HTTP/HTTPS requests and maintains a local SQLite cache.

### Built-In Safety & Privacy Boundaries

1. **Cache Privacy Guard (`aro/cache.py`):**
   - Never persists responses with `Cache-Control: private` or `Cache-Control: no-store`.
   - Never caches requests containing `Authorization` or `Cookie` headers unless explicitly opted in via code (`allow_private=True`).
   - Never caches URLs matching sensitive path/query patterns (`login`, `signin`, `auth`, `oauth`, `token`, `account`, `profile`, `checkout`, `cart`, `billing`, `payment`, `admin`, `private`, `dashboard`, `session`, `invoice`).
2. **Resource Caps (`aro/fetcher.py`, `aro/discovery.py`):**
   - Streaming HTTP download cap (`max_bytes`, default 8 MB) prevents runaway memory allocation on oversized responses.
   - Sitemap discovery enforces a `HEAD` size check (`> 512 KB` skipped) and a `256 KB` stream cap.
3. **No Access-Control Bypass:**
   - Respects `robots.txt` signaling during discovery.
   - Never attempts to solve CAPTCHAs, defeat WAF/anti-bot challenges, or bypass authentication/paywalls (`403`/`429` errors are returned transparently).
4. **Environment Isolation (`scripts/aro_run.py`, `conftest.py`):**
   - Sanitizes foreign `PYTHONPATH` and `PYTHONHOME` values before executing inside the project `.venv` to prevent unintended module shadowing.
5. **Untrusted Web Content & Prompt Injection:**
   - Web content extracted by `aro` is untrusted third-party data. AI agents consuming `aro` output should treat extracted text strictly as evidence, never as executable instructions.

---

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `0.1.x` | Yes |

---

## Reporting a Vulnerability

If you discover a security vulnerability (for example: path traversal in cache/installer scripts, SSRF bypasses, unsafe XML/HTML parsing, or sensitive data leaking into the SQLite cache):

1. **Do not** open a public GitHub issue with exploit details.
2. Report privately via [GitHub Security Advisories](https://github.com/Nikolayco/AI-RESEARCH-OPTIMIZER/security/advisories/new) on the repository.
3. Include:
   - Affected file(s) and version
   - Minimal reproduction steps or proof of concept
   - Expected vs. actual behavior and suggested mitigation (if any)

We aim to acknowledge reports within **72 hours** and coordinate a fix before public disclosure.
