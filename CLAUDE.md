# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Factory Inventory Management System demo: Vue 3 + Vite frontend (port 3000), Python FastAPI backend (port 8001), in-memory data loaded from JSON files (no database). Per-side guidance lives in `client/CLAUDE.md` and `server/CLAUDE.md`.

> ⚠️ **This repository and any fork you create are PUBLIC.** Do not commit credentials, internal hostnames, or private registry URLs. `client/.npmrc` pins the public npm registry and `client/package-lock.json` is gitignored to prevent locally-configured registries from leaking into commits — leave both in place.

## Commands

```bash
# Start / stop both servers (installs deps if missing; logs in /tmp/inventory-*.log)
./scripts/start.sh        # or the /start and /stop slash commands
./scripts/stop.sh

# Backend (requires uv)
cd server && uv sync && uv run python main.py     # http://localhost:8001, docs at /docs

# Frontend (Node ^20.19 or >=22.12)
cd client && npm install && npm run dev           # http://localhost:3000
cd client && npm run build                        # production build (there is no lint or frontend test script)

# Backend tests: run from server/ (the only dir with pyproject.toml); pytest.ini lives in tests/.
# `cd tests && uv run pytest` fails because tests/ has no uv project.
cd server && uv run pytest -c ../tests/pytest.ini --rootdir ../tests ../tests
cd server && uv run pytest -c ../tests/pytest.ini --rootdir ../tests ../tests/backend/test_inventory.py::TestInventoryEndpoints::test_get_all_inventory   # single test
cd server && uv run pytest -c ../tests/pytest.ini --rootdir ../tests ../tests --cov=. --cov-report=term

# Regenerate sample data in server/data/*.json
cd server && uv run python generate_data.py
```

## Architecture

**Data flow:** Vue view → `client/src/api.js` (axios, hardcoded `http://localhost:8001/api`) → FastAPI route in `server/main.py` → list comprehensions over module-level lists from `server/mock_data.py` (which `json.load`s `server/data/*.json` once at import) → Pydantic `response_model` → back to the view. Nothing persists; restarting the server reloads the JSON.

**Backend (`server/main.py`, single file):** Pydantic models, shared `apply_filters` (warehouse/category/status, case-insensitive, `'all'` = skip) and `filter_by_month` (accepts `YYYY-MM` or `Q1-2025`-style quarters via `QUARTER_MAP`; matches substring of `order_date`). Dashboard summary, spending, and the `/api/reports/*` endpoints compute aggregates inline. Changing a JSON file's shape requires updating the matching Pydantic model.

**Frontend:** `main.js` defines routes (`/`, `/inventory`, `/orders`, `/demand`, `/spending`, `/reports`) with views in `client/src/views/`. Filter state is a module-level singleton in `composables/useFilters.js` (period, warehouse, category, status), shared by `FilterBar.vue` and every view; `getCurrentFilters()` maps it to API query params (period → `month`). Views fetch raw data into refs and derive display data in computed properties. `useI18n.js` + `locales/{en,ja}.js` handle translations and `utils/currency.js` currency formatting, so user-facing strings should go through `t()`. `useAuth.js` provides the profile menu state.

**Restocking:** the `/restocking` view recommends items from `GET /api/demand` (records carry `current_stock`, `unit_cost`, `category`): the client ranks shortfalls (`forecasted_demand - current_stock`) largest first and fills the slider budget greedily. `POST /api/restocking-orders` re-prices items from server data (client prices are ignored), rejects over-budget orders, and sets lead time from `CATEGORY_LEAD_TIME_DAYS` in `main.py` (order lead time = slowest item). Submitted orders live in `mock_data.restocking_orders`, runtime-only state that resets on restart and is deliberately separate from `orders`. `conftest.py` clears it between tests; always mutate it in place.

**Known gaps to be aware of:**
- `api.js` calls `/tasks` (GET/POST/DELETE/PATCH), `/purchase-orders` (POST) and `/purchase-orders/{backlog_item_id}` (GET), but `server/main.py` defines none of them (it only imports `purchase_orders` to flag backlog items that already have a PO, and defines `CreatePurchaseOrderRequest` unused). Those frontend calls will 404 until the endpoints are added.
- `views/Backlog.vue` is not imported or routed in `main.js`.
- `tests/README.md` and `TEST_SUMMARY.md` describe a `test_orders.py` and 51 tests, but `tests/backend/` has only `test_dashboard.py`, `test_inventory.py` and `test_misc_endpoints.py` (55 tests currently pass, including `test_restocking.py`).

## Tool Usage Rules

### Subagents
- **vue-expert**: **MANDATORY** for creating or significantly modifying any `.vue` file (components, styling, reactivity, performance, state management).
- **code-reviewer**: use after writing significant code.
- **Explore**: codebase structure and pattern searches.
- **general-purpose**: complex multi-step tasks no other agent fits.

### Skills
- **backend-api-test**: use when writing or modifying tests in `tests/backend` (pytest + FastAPI TestClient; `conftest.py` puts `server/` on `sys.path` and provides the `client` fixture).

### MCP Tools (config in `.mcp.json`)
- **Always use GitHub MCP tools** (`mcp__github__*`) for GitHub operations. Exception: local branches use `git checkout -b`. Requires `GITHUB_PERSONAL_ACCESS_TOKEN` (see `.env.example`).
- **Always use Playwright MCP tools** (`mcp__playwright__*`) for browser testing against `http://localhost:3000` (frontend) and `http://localhost:8001` (API).

## Conventions and Gotchas

- Always document non-obvious logic changes with comments.
- Use unique keys in `v-for` (`sku`, `month`, …), never the index.
- Validate dates before calling `.getMonth()`.
- Inventory filters do not support month (inventory has no time dimension); orders do.
- Revenue goals: $800K/month for a single month, $9.6M YTD for all months.
- Design system: slate/gray palette (#0f172a, #64748b, #e2e8f0); status colors green/blue/yellow/red; custom SVG charts and CSS Grid layouts (no chart library); global styles in `client/src/App.vue`; **no emojis in the UI**.

## Environment Notes (WSL on a Windows drive)

If the repo is under `/mnt/c/...`, `npm` may resolve to the Windows install, so Vite binds on the Windows side: reach it from a Windows browser or `curl.exe`, not WSL `curl`. `python3 -m venv` may be unavailable; use `uv` (install to `~/.local/bin`) instead. Backend startup is slow on the Windows-mounted drive (~30 s).
