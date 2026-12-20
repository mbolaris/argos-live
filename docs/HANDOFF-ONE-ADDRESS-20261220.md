# Handoff: One phone address for Argos, the Library, and Model Arena (2026-12-20)

Branch: `feat/one-phone-address` (cut from `origin/main` at `5d8a95d`).
Worktree: the one-address worktree.
`docs/HANDOFF-20261216-archive-library.md` is not present on `origin/main`, so the switch and rollback instructions are included here.

## Goal

Keep one phone address for Argos, the Library, and the read-only Model Arena viewer on Toronado's tailnet name while keeping untrusted book pages isolated on port 8444:

- `https://<name>/` — Argos phone workspace (`127.0.0.1:8767`)
- `https://<name>/library/` — Argos Library (`127.0.0.1:8090`, via Tailscale Serve `--set-path=/library`)
- `https://<name>/model-arena/` — Model Arena viewer (`127.0.0.1:8787`, via Tailscale Serve `--set-path=/model-arena`, read-only)
- `https://<name>:8444` — Library book pages (`127.0.0.1:8091`, separate security origin, unchanged)

## What changed

- **`scripts/offline_archive/library/argos_library.py`**
  - Added `BASE_MARK` (`__BASE__`), `ARGOS_MARK` (`<!--argos-->`), and `ARGOS_LINK` (`<a class="argos" href="/" title="Back to Argos">Argos</a>`). `Handler.static()` substitutes them for non-image assets when serving from `AppHandler` (empty prefix and no Argos link on loopback; `/library` and Argos link behind the relay).
  - Added `AppHandler.base()` (looks up prefix by `Host` in `server.bases`) and `AppHandler.local(path)` (strips `server.base` if present so both `/library/x` and `/x` route identically whether or not Tailscale Serve strips the mount path).
  - `AppHandler.route()` redirects bare `/library` (preserving query string) with `308` to `/library/` when `Host` matches the relay origin.
  - `AppHandler.do_POST()` runs `self.local(self.path)` after the existing `Host`, `Origin`, and `Content-Type` checks.
  - Added `APP_ADDRESS`, `PAGES_ADDRESS`, and `split_address()`. `read_remote()` still accepts the old port-based `{"app": "https://<name>:8443", "pages": "https://<name>:8444"}` format and now also accepts a path on `app` (for example `https://<name>/library` or `https://<name>:443/library`). Port `443` is omitted from the derived origin so it matches the port-less `Host`/`Origin` browsers send. Book pages remain restricted to an origin without a path and must differ from the app origin.
  - Rejects app paths whose first segment is `api` or that collide with an existing `STATIC` route.
  - `make_servers()` records `app.base` and `app.bases` (relay `Host` -> base path only; loopback visitors keep plain paths). `server.origins`, `server.hosts`, `app.page_origins`, and `pages.ancestors` (`frame-ancestors`) all derive from the normalized origins.
- **`scripts/offline_archive/library/static/index.html`**, **`models.html`**, **`app.webmanifest`**, **`app.js`**, **`models.js`**, **`style.css`**
  - Replaced root-relative asset, manifest (`start_url`, `scope`, `icons[0].src`), page link (`/models`, `/`), and `fetch` (`/api/...`, `/api/models...`, `/api/models/chat`) paths with `__BASE__/...`.
  - Added `<!--argos-->` placeholder in both headers (rendered only behind the relay) and styling for `.argos` in `style.css` (including keeping `.argos` beside the search input on narrow screens).
  - `portrait.js`, `models.css`, `reader.js`, and `reader.css` needed no changes (`reader.js` runs on the separate `:8444` pages origin).
- **`runtime/argoslive/web/static/navigation.js`**, **`workspace.js`**, **`workspace.css`**
  - Added relative `['Library', '/library/']` and `['Model Arena', '/model-arena/']` to the phone (`watchOnly`) menu in `navigation.js`.
  - In `workspace.js`, added `books: { desktop: null, phone: '/library/', label: 'Library', icon: '▦' }` to `primaryKeys` and `modelArena: { desktop: null, phone: '/model-arena/', label: 'Model Arena', icon: '◈' }` to `secondaryKeys`, filtered both lists with `shown(key)` so desktop omits both, and renamed the existing `/atlas` entry's label from `'Library'` to `'Archive'` to match `navigation.js` and avoid two items called `Library`.
  - In `workspace.css`, changed the mobile `.argos-workspace-links` grid from `repeat(5, minmax(0, 1fr))` to `grid-auto-flow: column; grid-auto-columns: minmax(0, 1fr)` so the 6 primary phone tabs fit evenly.
- **`scripts/model-arena/phone-server.py`** and **`scripts/model-arena/index.html`** (new; no logs or `reviewed.json` committed)
  - Imported the read-only stdlib loopback viewer (`127.0.0.1`) with `--logs` (default `/mnt/argos-models/logs/fair-20261219`) and `--port` (default `8787`) CLI options via `argparse` and a `make_server()` / `ArenaViewer` wrapper.
  - Changed `index.html` to fetch relative `api/snapshot` instead of `/api/snapshot`.
  - Server accepts both prefixed (`/model-arena/...`) and stripped (`/...`) paths, redirects bare `/model-arena` (preserving query string) with `308` to `/model-arena/`, returns JSON `404` for unknown paths, and refuses `POST`/`PUT`/`DELETE`/`PATCH` with `405` and `Allow: GET` (draining up to 20,000 bytes to avoid resets).
  - Keeps `"Evaluation logs unavailable"` when the logs folder is missing and returns `{}` if `reviewed.json` is absent.
- **`scripts/phone/one-address.sh`** (new, mode `100755`)
  - Print-only helper that validates `<tailnet-name>` and outputs the exact `tailscale serve` commands to mount `/library` and `/model-arena`, update `remote.json`, restart, verify, remove `:8443` and `:10000`, and roll back. Does not modify Toronado or Tailscale.
- **`tests/test_archive_library.py`**
  - Added `OneAddressTests` covering: both prefixed (`/library/...`) and stripped (`/...`) GET/POST routes and CSP `frame-src`; every served HTML/JS/manifest URL carrying `/library/` (except the single `<a class="argos" href="/">` link on `/` and `/models`); `308` redirect on bare `/library` (with and without query string); unchanged loopback behavior (both with and without `remote.json`); port-less `Host`/`Origin` acceptance and rejection of wrong `Host`, wrong `Origin`, `:8443`, `:443`, `:8444`, `http://`, `null`, and non-JSON POSTs; pages server `frame-ancestors` and origin isolation; `read_remote()` and `split_address()` validation for path and port forms.
- **`tests/test_model_arena_viewer.py`** (new)
  - Covers default CLI constants and loopback bind, index and snapshot under both `/model-arena/...` and stripped paths, `308` redirect on bare `/model-arena` (with and without query string), `404` on unknown paths (including `/model-arena-other/` and `/reviewed.json`), `405` (`Allow: GET`) for `POST`/`PUT`/`DELETE`/`PATCH`, and the `"Evaluation logs unavailable"` message when the logs folder is missing.
- **`tests/test_workspace.py`**
  - Discards `/library/` and `/model-arena/` when verifying every phone menu link is served by `phone_workspace` (since they are mounted by Tailscale Serve).
  - `test_phone_menu_opens_the_library_and_model_arena_by_relative_paths` checks both `workspace.js` (relative paths, desktop exclusion, single `Library` label) and `navigation.js` (`watchOnly` only).

## Checks run

- Commit 1 (`c19fa53`, Library one-address changes):
  - `py -3 -m unittest tests.test_archive_library tests.test_workspace` → `Ran 41 tests in 11.046s` — `OK (skipped=1)` (Windows symlink test skip)
  - `py -3 -m unittest tests.test_remote_monitor tests.test_model_archive tests.test_dashboard` → `Ran 44 tests in 30.487s` — `OK`
  - `scripts/phone/one-address.sh` via Git Bash: `bash -n` exit `0`, valid hostname exit `0`, `'bad name;rm'`, no args, and `'UPPER.ts.net'` exit `2`.
- Commit 2 (Model Arena viewer fold-in):
  - `py -3 -m unittest tests.test_model_arena_viewer tests.test_workspace tests.test_archive_library` → `Ran 47 tests in 14.368s` — `OK (skipped=1)` (Windows symlink test skip)
  - `py -3 scripts/model-arena/phone-server.py --help` → exit `0`, shows `--logs` and `--port`.
  - `scripts/phone/one-address.sh` via Git Bash: `bash -n` exit `0`, `toronado.example.ts.net` exit `0` (verified output includes `/model-arena` mount, `:10000 off`, and rollback).

## Switch Toronado to one address

Run `scripts/phone/one-address.sh <name>` to print the exact commands for your tailnet name (for example `toronado.example.ts.net`). Summary:

1. Check the current serve table: `sudo tailscale serve status`.
2. Install the updated files:
   - Copy `scripts/offline_archive/library/` to `/mnt/argos-archive/software/library/` (keeping a backup of the replaced files) and update `SHA256SUMS`.
   - Copy `scripts/model-arena/phone-server.py` and `index.html` beside the existing `reviewed.json` (keeping a backup first) and restart the viewer service on `127.0.0.1:8787`.
   - Deploy the updated Argos web static files (`navigation.js`, `workspace.js`, `workspace.css`) wherever the phone service loads them from.
3. Add the `/library` and `/model-arena` mounts on port 443 (Argos at `/` stays untouched):
   ```sh
   sudo tailscale serve --bg --https=443 --set-path=/library http://127.0.0.1:8090
   sudo tailscale serve --bg --https=443 --set-path=/model-arena http://127.0.0.1:8787
   ```
4. Back up `${XDG_STATE_HOME:-$HOME/.local/state}/argos-live/library/remote.json` and update it to:
   ```json
   {"app": "https://<name>/library", "pages": "https://<name>:8444"}
   ```
5. Restart the Library: `sudo systemctl restart argos-library`.
6. On the phone, open `https://<name>/library/` (and one book page from `:8444`), open `https://<name>/model-arena/` (confirm `api/snapshot` loads), check the `Argos` link returns to `https://<name>/`, and check the Argos phone menu opens `/library/` and `/model-arena/`.
7. Once confirmed, remove the old `:8443` and `:10000` listeners (keep `:8444`):
   ```sh
   sudo tailscale serve --https=8443 off
   sudo tailscale serve --https=10000 off
   sudo tailscale serve status
   ```

## Roll back

```sh
sudo tailscale serve --bg --https=8443 http://127.0.0.1:8090
sudo tailscale serve --bg --https=10000 http://127.0.0.1:8787
# Restore remote.json to {"app": "https://<name>:8443", "pages": "https://<name>:8444"}
sudo systemctl restart argos-library
sudo tailscale serve --https=443 --set-path=/library off
sudo tailscale serve --https=443 --set-path=/model-arena off
sudo tailscale serve status
```

## Uncertainties and things not checked

- **Prefix stripping in Tailscale Serve:** Both `AppHandler.local()` (Library) and `Handler._local_path()` (Model Arena) handle stripped (`/api/...`) and unstripped (`/library/api/...`, `/model-arena/api/...`) paths. However, if Tailscale Serve strips the mount prefix, a bare `https://<name>/library` or `https://<name>/model-arena` request arrives as `/` (or Tailscale Serve redirects it itself) rather than hitting the app's `308` redirect. Verify bare `/library`, `/library/`, `/model-arena`, and `/model-arena/` on Toronado after mounting.
- **Model Arena `reviewed.json` missing:** The live viewer raised `FileNotFoundError` if `reviewed.json` was missing; this copy returns `{}` so it still renders with a missing file. Keep the existing `reviewed.json` beside `phone-server.py` when deploying.
- **Model Arena CSP / Host check:** Matching the existing Toronado viewer, `scripts/model-arena/phone-server.py` has no `Host` allowlist or `Content-Security-Policy` header beyond binding to `127.0.0.1` and refusing non-GET methods with `405`.
- **Visual/browser layout on phone:** Adding `Library` gives the phone bottom nav in `workspace.js` 6 primary tabs (`Home`, `Watch`, `Arena`, `Archive`, `Library`, `Chat`) plus `More` (which now holds `Model Arena`), and `index.html` places `<a class="argos">` before the search input on narrow screens (`.argos + .find { order: 0; flex-basis: 0; }`). Neither change has been visually checked in a browser or on a real iPhone yet.
- **iOS home-screen manifest:** `start_url` and `scope` are `/library/` when accessed via the relay. Behavior when adding to the iOS home screen has not been tested on a device.
- **Loopback with `remote.json` configured:** On loopback (`Host: 127.0.0.1:8090`), HTML/JS/manifest keep plain paths and omit the `Argos` link, and without `remote.json`, `/library/` returns `404`. With `remote.json` configured for `/library`, `AppHandler.local()` still maps `/library/x` to `/x` on loopback because it checks `self.server.base` rather than `self.base()`. Harmless, left simple.
- **Explicit `:443` in `Origin`:** `split_address()` omits port `443` so `server.origins` contains `https://<name>`. Requests sending literal `Origin: https://<name>:443` are refused (`403`), matching standard browser behavior.

## Left undone / next step

- Nothing was pushed, no PR was opened, and Toronado / Tailscale were not touched.
- `--apply` was not added to `scripts/phone/one-address.sh` (default print-only was preferred to keep the script simple and side-effect free).
- Next step: review both commits, visually check the 6-tab phone bar, the `More` menu (`Model Arena`), and the Library's `Argos` header link on a phone viewport, then follow the switch steps on Toronado.
