# Hotspot templates (local source of truth)

These files are what the dashboard edits, previews and uploads to the router.

Rules:

1. **`login.html` is a redirect page, not a form.** RouterOS serves it on
   interception and it must hand the browser straight to the React portal,
   which is the real design (no duplicated markup, no local stylesheet). It
   forwards the router variables the portal needs to authenticate the device:

   | data-* | RouterOS value | Purpose |
   | --- | --- | --- |
   | `login` | `$(link-login-only)` | the router's `/login` endpoint |
   | `dst` | `$(link-orig)` | where the customer wanted to go |
   | `mac` | `$(mac)` | device address used by redemption |
   | `error` | `$(error)` | auth error returned by RADIUS |
   | `username` | `$(username)` | the code the customer just tried |

2. **Link back with `{{PORTAL_BASE_URL}}/b/{{BRANCH_ID}}`.** Each placeholder is
   named after the value that fills it: `{{PORTAL_BASE_URL}}` is the
   `PORTAL_BASE_URL` environment variable (the portal origin) and
   `{{BRANCH_ID}}` is the device's `branch_id`. The result is
   `https://portal.example.com/b/7`, so a router always sends its hotspot
   clients to its own branch catalogue. Without a branch (admin preview) the
   `/b/<id>` segment is dropped and the link points at the root portal - the
   owner view where Login is shown.
3. `{{PORTAL_URL}}` still resolves to the same branch URL, but it is a
   **deprecated alias** kept only for template rows saved before the rename.
   Do not use it in new or edited templates.
4. MikroTik substitutions (`$(username)`, `$(link-login-only)`, `$(if error)`,
   ...) are left untouched - RouterOS expands them when serving the page.
5. Only `*.html` files are listed and uploadable. The filename must match
   `^[A-Za-z0-9._-]+\.html?$`; anything else is rejected (path-traversal guard).
6. Files are uploaded to the router as `flash/hotspot/<filename>`
   (falls back to `hotspot/<filename>` on images where `flash/` is not visible
   over FTP).

Files shipped with the repo: `login.html`, `alogin.html`, `error.html`,
`logout.html`, `status.html`, `redirect.html`. Add any other RouterOS hotspot
page (e.g. `rlogin.html`, `radvert.html`) here and it appears in the Flash /
Files tab automatically - the list is built from this directory.

## Handoff pages (no design of their own)

`login.html`, `alogin.html` and `status.html` are **redirects**, not screens:
each renders a tiny `<div data-*>` with the RouterOS values and
`window.location.replace()`s to the portal, so the router never owns the UI.

| Page | Forwards to | When RouterOS serves it |
| --- | --- | --- |
| `login.html` | `/b/<id>?login=…&dst=…&mac=…` | every interception (the real form is React) |
| `alogin.html` | `/b/<id>/session?mac=…` | a successful login that carried no usable `dst` |
| `status.html` | `/b/<id>/session?mac=…&ip=…` | a customer opens `/status` directly |

The normal voucher flow never reaches `alogin.html`: the portal posts the
router's `/login` with `dst` set to the session URL, so RouterOS redirects
straight to the React session page. Because these files are rendered per device
(`{{BRANCH_ID}}`), always build the target from
`{{PORTAL_BASE_URL}}/b/{{BRANCH_ID}}…` and never hardcode a host.
