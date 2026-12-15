# Security Policy & Threat Model Summary

## Threat Model Overview
AquaTrack handles student/staff credentials, campus complaint descriptions, and uploaded photo evidence. Primary threats addressed:
1. **Unauthenticated access & privilege escalation:** Mitigated via default-deny authentication (`@login_required`, `@role_required(...)`), server-side role checks returning `403` on `/admin/*` for students and on manager/admin routes for ground staff.
2. **Insecure Direct Object References (IDOR):** Every complaint (`/complaints/<id>`) and media fetch (`/media/<file_key>`) verifies ownership (`student_id == user.id`) or assignment (`assigned_to == user.id`) or `manager`/`admin` role.
3. **Credential & session attacks:** Passwords hashed with Argon2id (`argon2-cffi`, min 10 chars, common-password blocklist); session IDs regenerated on login, stored hashed in SQLite `user_sessions` with 8h TTL, `HttpOnly`, `SameSite=Lax`, `Secure` in production, and revoked server-side on logout. Login throttling is persisted in SQLite per IP and per account with exponential backoff.
4. **CSRF & XSS:** `Flask-WTF` `CSRFProtect` enforced on all state-changing forms and JSON endpoints; Jinja2 autoescaping enabled; strict CSP (`default-src 'self'; script-src 'self'; style-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`).
5. **Malicious file uploads & privacy leaks:** Uploads verified by magic bytes (JPEG/PNG/WebP), dimension-capped (`<= 6000x6000`), fully decoded and re-encoded via Pillow to neutralize polyglots and strip all EXIF/GPS metadata, stored outside `public/` under random `secrets.token_urlsafe(24)` names, and served with `Content-Disposition: inline` and `X-Content-Type-Options: nosniff`.
6. **Injection & abuse:** Parameterized SQLite queries (`?` placeholders), CSV formula neutralization (`= + - @ \t \r` prefixed with `'`), `Flask-Limiter` rate limits, and per-IP/total SSE connection caps.
7. **Secrets & deployment:** Production startup refuses weak/short `SECRET_KEY`, `DEBUG` is forced off in production, and sensitive paths (`/.env`, `/.git/`, `/data/*.db`, `/instance/`) return `404`.
