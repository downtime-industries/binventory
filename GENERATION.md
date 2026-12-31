Binventory Overall Design
========================
The Binventory application is a web-based inventory management system that allows users to manage items, areas, containers, bins, and tags. The application is designed to be user-friendly and responsive, with a focus on providing a seamless experience for users.

## Running with Docker (Single Container)

The application can be run as a single Docker container that includes both the FastAPI backend and the compiled React frontend. This approach simplifies deployment and ensures that the application runs consistently across different environments.

### Prerequisites
- Docker and Docker Compose installed on your system

### Running the Application

1. Build and run the container with the provided script:
   ```
   ./build_and_run.sh
   ```

   Or manually:
   ```
   docker-compose build
   docker-compose up
   ```

2. Access the application in your browser:
   ```
   http://localhost:8000
   ```

## Development Setup

If you prefer to run the application in development mode, with separate frontend and backend servers, follow these instructions:

We should use tailwind CSS for styling the application. Tailwind CSS is a utility-first CSS framework that allows us to create custom designs without writing custom CSS. This will help us maintain a consistent design throughout the application and make it easier to update the design in the future.

Interactions should be smooth and responsive. For example if an item is deleted while viewing the item in a search view then it should be immediately removed. 

Each page, view, and modal should support a dark mode. The dark mode should be a toggle that allows users to switch between light and dark modes. The dark mode should be applied to all pages, views, and modals. The dark mode should also be applied to the search bar and the item detail view. 

Where it makes sense we should use individual react components for each element. This will help us maintain a consistent design throughout the application and make it easier to update the design in the future. The components should be reusable and should be able to be used in multiple places throughout the application.

The backend will be fastapi and a sqlite database. The fastapi backend will be responsible for handling all requests to the database and returning the data to the frontend. 

For authentication users should be able to login using GitHub OAuth. This will allow users to login using their GitHub account and will also allow us to use GitHub as the authentication provider. The authentication should be handled by fastapi and should be secure. It preferred to use an external library for this.

Binventory Views
========================

## Homepage

The homepage renders the item list. It's an arbitrary list of items, with the ability to filter by area, container, bin, and tags. The homepage also has a search bar that allows users to search for items by name or description. The homepage includes a button to add a new item. Finally, the homepage includes a button to view the item detail view for a selected item. 

When typing in search for an item the search should autocomplete with a list of items by name, container, area, bin, and tags. Pressing tab should select the currently highlighted item. Using the down arrow key should highlight the next item in the list. Using the up arrow key should highlight the previous item in the list. Pressing enter should submit the search.

## Item Detail Modal
The item detail view is a modal view of the item. Clicking into the item detail view will pop up a modal with the item details. This view should support being linked directly to such that following the link will open the modal. The item detail view should include a button to edit the item, a button to delete the item, and a button to add a tag. 

The item detail view should contain the following. At the top a set of pills representing the area, container, and bin. These pills should be clickable and should link to the corresponding detail views. The item view should have all the details of the item. This should include the name, description, area, container, bin, quantity, cost, and URL. The item detail view should also include a list of tags in a separate section below the details for the tags associated with the item. Each tag should be clickable and should link to the tag detail view.

## Tag Page
The tag detail is a full page view of a tag. There should be a section that shows It should contain a section of that shows up to the first 9 areas/containers/bins that are associated with the tag. This should be a list of pills that link to the corresponding detail views. The tag detail view should also include a list of items associated with the tag. Each item should be clickable and should link to the item detail view. The tag detail view should also include a button to add a new item.

## Area/Container/Bin Page
This view is a full page view of the respective area/container/bin. The first section on the page should show the view you are in (eg. Area: <area_name>), along with the path below it (Home/<area_name>). The next section should contain a total number of items, total quantity, and number of unique sub-containers/bins that are clickable to view their respective page.

It should contain a section of that shows up to the first 6 areas/containers/bins that are associated with the area/container/bin. This should be a list of pills that link to the corresponding detail views. If there are more than 6 this should include a button to view all.

The area/container/bin detail view should also include a list of items associated with the area/container/bin. Each item should be clickable and should link to the item detail view. The area/container/bin detail view should also include a button to add a new item. This should utilize the item list view.

Binventory API
========================
The Binventory API is a RESTful API that allows users to interact with the Binventory application. The API is built using FastAPI and is designed to be easy to use and understand. The API is organized into several endpoints that correspond to the different views in the application.

The API is designed to be secure and will require authentication for all endpoints. The API accepts either a GitHub OAuth JWT (for the web frontend), a workspace's own token from the "agent access" page (`bvmcp_...`, for other platforms and scripts), or a static bearer token set via the `API_TOKEN` environment variable (single-user self-hosting). Beyond authenticating *who* the caller is, every items/locations/tags endpoint also resolves *which workspace* the request applies to - see the Workspaces section below.

The API keeps a reasonable number of endpoints by treating areas/containers/bins as one `locations` resource (see Data Model below) rather than three parallel sets of routes. The backend logic for items/locations/tags lives in `backend/app/services/`, and both the REST routes (`backend/app/routes/`) and the MCP server (`backend/app/mcp_server.py`) call directly into that shared services layer - so REST and MCP can never drift out of sync with each other.

MCP Server
========================
`backend/app/mcp_server.py` exposes the inventory as MCP tools for a custom
agent harness (or Claude Desktop, or any other MCP client). They are shaped
around what an agent is asked to do, not around the database tables:

| Tool | For |
| --- | --- |
| `find_item(query)` | "Where is my X?" - copes with typos, plurals and other words for the same thing |
| `add_item`, `bulk_import(items, dry_run, skip_duplicates)` | Recording one item, or up to 200 from a photo or CSV (all rows or none) |
| `move_item`, `update_item`, `remove_item` | Changing where it is, changing its details, deleting it |
| `check_out_item`, `check_in_item`, `list_checked_out` | Items taken out to use, by whom and until when |
| `list_location(name or location_id)` | What's in a room, shelf or bin; an overview with no arguments |
| `list_items`, `get_item`, `list_tags` | Filtering and paging, one item in full, all tags |

- **`inventory_key`**: every tool accepts one. It is only needed on a
  connection with no token: the agent calls `create_inventory`, then passes the
  key it returns to every other tool. Replies carry a `message` with the claim
  link to pass on until the inventory is claimed. A bearer token always wins
  over an `inventory_key`.
- **Places** are given by name and matched to existing ones ignoring capitals.
  A level left out is filled in when only one place fits, and the call is
  refused with the options when several do (`services/places.py`).
- **Search** (`services/search.py`) scores every item in the workspace in
  memory, about 0.2s for 5,000 items. It is separate from the web app's search. A match is
  only claimed when the words are really accounted for; anything weaker comes
  back under `suggestions`.
- **Annotations**: each tool says whether it is read-only or destructive.
  Arguments a tool doesn't have are refused rather than ignored.

A new tool must get its session from `open_inventory(inventory_key,
write=...)`, which picks the workspace and checks the credential's role, and
return its result through `inv.reply(...)`.

It talks directly to the same database as the FastAPI app (via
`DATABASE_URL`/`DATA_DIR`) rather than going over HTTP, so it can run
side-by-side with the API server or entirely standalone.

**The streamable-http transport is mounted directly into the main FastAPI
app**, at `/mcp` (`backend/app/main.py`) - so for any remote MCP client
(Open WebUI, ChatGPT's connector support, Claude.ai custom connectors,
`mcp-remote`, etc.) the URL to give it is just
`https://<your-domain>/mcp`; the client signs in with OAuth, or sends the
workspace's MCP credential as a `Bearer` token. No separate process, port, or ingress route to run - it
rides whatever's already routing to the main app (e.g. the hosted
deployment's Cloudflare Tunnel, which only forwards to that one
container). The two things this required, both handled in `main.py`:
combining the mounted MCP app's lifespan (`mcp.session_manager.run()`)
into the main app's `lifespan` (Starlette doesn't start a mounted
sub-app's lifespan on its own - skip this and every MCP request 500s with
"Task group is not initialized"), and setting
`TransportSecuritySettings.allowed_hosts` from `FRONTEND_URL` (MCP's
DNS-rebinding protection is on by default and 421s any Host header not on
that list).

Run `mcp_server.py` as its own process only if you specifically want:
```
cd backend
python -m app.mcp_server                                  # stdio transport (default) - for a harness that spawns it as a subprocess
MCP_TRANSPORT=streamable-http MCP_PORT=8765 python -m app.mcp_server   # HTTP transport, fully isolated from the API process
```
- **stdio** - a trusted local subprocess a harness spawns directly; this
  isn't available any other way, since it's inherently not a network
  transport.
- **A fully separate HTTP process** - e.g. to isolate MCP traffic from the
  web API's own latency/resource budget. `docker-compose.yml` has a
  commented-out `binventory-mcp` service for this. Not needed for the
  common case above.

**Workspace access, per transport** (Phase 5 of the hosted-product roadmap):
- **stdio** (the self-hosted default) is a single trusted local subprocess -
  there's no per-request identity to check over a pipe, so it keeps the
  Phase 1 stopgap: `MCP_WORKSPACE_ID` if set, otherwise auto-detect when
  exactly one workspace exists (true for every self-hosted install).
  Unchanged behavior, still full read/write, exactly like before this phase.
- **streamable-http / sse** (what a hosted, multi-workspace deployment uses,
  so one running server serves every customer) instead require a
  per-request `Authorization: Bearer <token>` header, checked against the
  `mcp_credentials` table. Create one from the workspace's "agent access" page
  (or `POST /api/mcp-credentials`, owner only) - it's scoped to exactly one
  workspace and to a role, `read_only` or `read_write`, and is independently
  revocable (`DELETE /api/mcp-credentials/{id}`) with immediate effect. Only
  a sha256 hash of the token is ever stored; the raw value is shown once, at
  creation time, like any API key.

  The mechanism is `MCPTokenAuthMiddleware` in `mcp_server.py`: a plain ASGI
  middleware (not Starlette's `BaseHTTPMiddleware`, which runs the wrapped
  app in a separately-spawned task) wrapping `mcp.streamable_http_app()`/
  `mcp.sse_app()` directly, so the `contextvars.ContextVar` it sets is
  guaranteed visible to every tool call handled later in that same request -
  the same propagation guarantee the MCP SDK's own OAuth-based
  `AuthContextMiddleware` relies on, just backed by this simpler
  single-table bearer-token model instead of full OAuth (which FastMCP's
  built-in `auth=`/`token_verifier=` support is designed around, and which
  is more machinery than a revocable API key needs here). `list_items` and
  friends resolve their workspace via `open_inventory()`, which checks that
  contextvar first and only falls back to the stdio behavior above if it's
  unset; tools that change data pass `write=True`, which rejects `read_only`
  credentials.
- **OAuth** is the other way to get a bearer token for the same middleware.
  The app is its own authorization server (`routes/oauth_server.py`): PKCE is
  required, and `/oauth/authorize` sends the person to the `/connect` page to
  approve one workspace, read-only or not. Clients are identified by a
  published metadata document (`auth/oauth_clients.py`, fetched from public
  addresses only) or by a registration that is signed into the `client_id`
  rather than stored. `services/connected_apps.py` holds the tokens: only
  hashes are stored, access lasts an hour, refresh tokens rotate, and reusing
  an old one disconnects the app. Access also ends when the person leaves the
  workspace. Tokens are separate from `mcp_credentials` because they belong to
  a member, not to the workspace.

  When keyless access is on, an unauthenticated request is normal and gets a
  200, but clients only start signing in on a 401. The `sign_in` tool exists
  to ask for that 401.

Binventory Data Model
========================

Areas, containers, and bins are normalized into a single self-referential
`locations` table instead of being duplicated as free-text strings on every
item. This means renaming a location updates every item under it at once,
and two containers with the same name in different areas no longer collide
or get confused with each other. Tags are likewise a real table instead of
repeated strings, so a tag is one row no matter how many items carry it.

```
locations (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('area', 'container', 'bin')),
    parent_id INTEGER REFERENCES locations(id) ON DELETE CASCADE
    -- area: parent_id IS NULL
    -- container: parent's type = 'area' (or NULL)
    -- bin: parent's type = 'container' (or NULL)
);

items (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    location_id INTEGER REFERENCES locations(id) ON DELETE SET NULL,
    quantity INTEGER DEFAULT 1,
    cost REAL DEFAULT 0.0,
    url TEXT,
    created_at DATETIME,
    updated_at DATETIME
);

items_fts USING fts5 (
    name,
    description,
    content='items',
    content_rowid='id',
    tokenize='porter'
);

tags (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

item_tags (
    item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
    tag_id INTEGER REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (item_id, tag_id)
);
```

An item points at exactly one location node - whichever is most specific
(its bin if it has one, else its container, else its area). Fetching
"everything in this area" recursively includes items stored in any
container/bin underneath it, via a `WITH RECURSIVE` query
(`backend/app/services/locations.py`).

The REST API and MCP tools still accept plain `area`/`container`/`bin` name
strings when creating/updating an item - the service layer resolves them
into the normalized hierarchy with a get-or-create, so callers never need to
know location ids to file an item away.

Search combines three things into one result set
(`backend/app/services/items.py::_search_item_ids`): a full-text match
against `items.name`/`items.description`, an `ILIKE` match against location
names (matches recurse to every item under a matched location), and an
`ILIKE` match against tag names. The full-text match is dialect-aware
(`_is_postgres()` checks `session.get_bind().dialect.name`) - on SQLite it's
an FTS5 virtual table kept in sync via `AFTER INSERT/UPDATE/DELETE` triggers;
on Postgres it's a `tsvector` **generated column** (`items.search_vector`,
`GENERATED ALWAYS AS (...) STORED`) with a GIN index, queried via
`websearch_to_tsquery`. Both live behind the same function signature so
callers (REST + MCP) never know which one is running. DDL for both lives in
`backend/app/database/fts.py` - one source of truth shared by the
migrations and the test suite.

### Hosted search (Relevan)

With `RELEVAN_API_KEY` set, [Relevan](https://relevan.dev) ranks search in the
web app, on front desks and in `find_item`. Self-hosted installs leave it
unset, and none of this runs.

- **Index** (`services/search_index.py`): one index for all workspaces, created
  and mapped by the app (`services/relevan.py`). A change queues the item in
  `search_documents` in the same transaction, and a background task sends it
  within seconds. Anything new that changes what `build_documents` returns has
  to call `queue`. A sweep every 6 hours queues everything, which also fills a
  new index. Rows without an item are deletions, however the item went.
- **Signals:** how many are available, whether it's out, whether it has a
  photo, check-outs in 90 days, the last check-out, and when it was added and
  changed. Costs, serial numbers, links and people's names are never sent.
- **Isolation:** each query is filtered by workspace, but that isn't relied on.
  The index only suggests ids, and `list_items` reads them from our database,
  scoped to the workspace.
- **Local search still runs.** Its matches are added after Relevan's, for serial
  numbers and for what isn't indexed yet. If Relevan fails or takes over 3
  seconds, local search answers alone, and Relevan is left alone for 30 seconds.
- **Agents** are told how sure a match is, which only `services/search.py`
  knows, so it still decides what is a match. Relevan has a say in the order,
  and suggests things when nothing matched.
- **Sessions, users and feedback** (`services/item_search.py`): searches by one
  person less than 30 minutes apart share a session. Relevan knows the person
  by a keyed hash. Opening a result sends a click. Checking out, returning or
  moving something found in the last hour sends a conversion, and an agent's
  `get_item` sends an `llm_judgment`. `search_queries` holds what this needs
  for 7 days, without the words searched for.

The generated column is a meaningfully simpler mechanism than SQLite's
triggers: Postgres maintains it automatically on every insert/update, so
there's no separate sync code to get wrong (unlike the SQLite trigger-loss
bug described below).

Migrations
========================

Schema changes are managed with **Alembic** (`backend/alembic/`,
`backend/alembic.ini`) - `Base.metadata.create_all()` is no longer used.
`backend/app/database/session.py::init_db()` runs `alembic upgrade head`
automatically on every app startup (via `asyncio.to_thread`, since
Alembic's command API - and this project's `alembic/env.py` - call
`asyncio.run()` internally and can't be invoked from an already-running
event loop). This is safe to run repeatedly/idempotently and matches how a
single-instance Docker/Pi deployment restarts.

`alembic/env.py` always points at the application's own `DATABASE_URL`
(from `app/core/config.py`), not the placeholder in `alembic.ini`, so
migrations run against whatever DB the app itself is configured for -
there's nothing extra to configure per-environment.

**Compatibility promise**: any self-hosted install on the last released
version upgrades cleanly by pulling the new code and starting the
container - `alembic upgrade head` runs automatically and must never lose
data. When adding a new migration: write it, then add/extend a test in
`backend/tests/test_migrations.py` (which runs `alembic upgrade head` in a
subprocess against a throwaway DB and asserts on the resulting schema) and
confirm `pytest` still passes end-to-end - against Postgres too if the
migration touches dialect-specific DDL (`TEST_POSTGRES_URL`, see Testing
below).

**Postgres gotcha worth knowing before writing the next migration**:
`sa.Enum(..., name=...)` creates a standalone Postgres `TYPE`, which
`DROP TABLE` does *not* remove - a migration that creates an enum column
must explicitly `DROP TYPE IF EXISTS <name>` in its `downgrade()`, or
re-running `upgrade()` after a downgrade fails with "type already exists"
(both `f62a841560c5` and `bdce1dcf777a` do this correctly - see
`test_postgres_migration_round_trip_survives_the_enum_type_gotcha` in
`test_migrations.py` for the regression test). SQLite has no such concept
(`sa.Enum` is just a CHECK constraint there), which is exactly why this one
was easy to miss.

Testing
========================

`backend/tests/` (`pytest`, `pytest-asyncio` in auto mode - see
`backend/pytest.ini`) covers the services layer directly: CRUD, recursive
location stats, cascade delete, tag/location rename propagation, hierarchy
validation, workspace isolation, and the Alembic migration path itself.
Run with:
```
cd backend
pip install -r ../requirements-dev.txt
pytest
```
Each test gets its own throwaway SQLite file (`tests/conftest.py`), created
via `Base.metadata.create_all()` + the FTS5 statements directly (fast), kept
independent from the subprocess-based Alembic tests in
`test_migrations.py` (which exercise the real migration path end-to-end).

**Running against Postgres too**: set `TEST_POSTGRES_URL` to a maintenance
connection string (e.g. a local `postgres:16-alpine` container) and the
whole service-layer suite parametrizes over both dialects automatically -
a throwaway database is created and dropped per test, mirroring the
one-file-per-test approach used for SQLite:
```
docker run -d -e POSTGRES_PASSWORD=test -e POSTGRES_USER=binventory -e POSTGRES_DB=binventory -p 45432:5432 postgres:16-alpine
TEST_POSTGRES_URL=postgresql+asyncpg://binventory:test@localhost:45432/postgres pytest
```
Without it, `pytest` still runs the full suite against SQLite only - Postgres
is opt-in, never required.

Workspaces
========================

Every resource holding customer data - items, locations, tags - belongs to
a **workspace** (`backend/app/models/workspace.py`): the tenant boundary,
called "workspace" (not "tenant") throughout the code and UI. A self-hosted
install always has exactly one; the hosted product will have many.

```
workspaces (id, name, created_at)

users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,  -- GitHub OAuth `sub`, "api-token", or the email for password accounts
    email TEXT UNIQUE,               -- null for GitHub-only accounts
    password_hash TEXT,              -- null for GitHub-only accounts; argon2id otherwise
    created_at DATETIME
)

memberships (
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    workspace_id INTEGER REFERENCES workspaces(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'member', 'borrower')),
    PRIMARY KEY (user_id, workspace_id)
)

invitations (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER REFERENCES workspaces(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    token TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK (role IN ('owner', 'member', 'borrower')),
    invited_by_user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    created_at DATETIME,
    expires_at DATETIME NOT NULL,
    accepted_at DATETIME  -- null until accepted
)
```

`locations.workspace_id`, `items.workspace_id`, and `tags.workspace_id` are
required FKs; `Location`'s unique constraint became
`(workspace_id, parent_id, type, name)` and `Tag.name` became unique per
`workspace_id` instead of globally, so two workspaces can each have their
own "Garage" area or "tools" tag without colliding.

**Resolving which workspace a request is for**
(`backend/app/auth/workspace.py::get_current_workspace`) - a FastAPI
dependency every items/locations/tags route requires - derives it from
`(authenticated user) x (requested workspace) x (confirmed membership)`,
never from a client-supplied id alone:
- The caller may send an `X-Workspace-Id` header. If omitted and the user
  has exactly one membership (true for every self-hosted install), that one
  is used automatically.
- A membership row must exist for `(user, workspace)`, or the request 404s -
  identically whether the workspace doesn't exist or the caller just isn't
  a member of it, so a client can never distinguish "not yours" from
  "doesn't exist" (see `backend/tests/test_workspace_routes.py`).
- `services/workspaces.py::ensure_bootstrap_membership` auto-joins a
  brand-new user as **owner** of the sole workspace, but only while exactly
  one workspace exists in the whole database *and that workspace has zero
  members yet* - this is what makes a fresh self-hosted login "just work"
  with no signup step, while not letting a second self-service registrant
  silently become a co-owner of someone else's already-claimed workspace
  (a real bug in the Phase 1 version of this check, fixed in Phase 3 once
  open registration made it exploitable - see
  `test_second_registrant_gets_their_own_workspace_not_the_first_users`).

**MCP**: `backend/app/mcp_server.py` resolves its workspace the same way in
spirit - `MCP_WORKSPACE_ID` env var if set, otherwise the sole workspace in
the database (erroring if there are zero or several). This is a stopgap:
a later phase replaces it with a revocable, workspace-bound MCP credential
instead of an environment variable, mirroring how a hosted API token will
work.

**Frontend**: `frontend/src/context/WorkspaceContext.tsx` calls
`GET /api/workspaces` after login, stores the resolved workspace id
alongside the auth token (`localStorage`), and `api.ts` sends it as
`X-Workspace-Id` on every request. It keeps whichever workspace was already
selected if it's still valid (e.g. after a reload), defaulting to the first
membership otherwise. `frontend/src/components/common/WorkspaceSwitcher.tsx`
renders a dropdown in the header - hidden entirely while there's only one
membership, since there's nothing to switch between yet for most accounts.
Switching calls `window.location.reload()`-equivalent (a full navigation to
`/`) rather than swapping state in place, since react-query's cache keys
don't include the workspace - an in-place switch would show stale data
from the previous workspace until every query happened to refetch.

**Isolation is a tested security boundary, not a UI filter**: every
recursive location query (`get_descendant_ids`, `get_stats_for_ids` in
`services/locations.py`) re-checks `workspace_id` at *every* step of the
walk, not just on the starting root, and the combined item search
(`_search_item_ids` in `services/items.py`) explicitly re-scopes the raw
full-text match set to the caller's workspace before returning it, since
neither the SQLite FTS5 table nor a Postgres tsvector match on its own
carries a workspace filter. See `backend/tests/test_workspace_isolation.py`
(service layer) and `test_workspace_routes.py` (the `get_current_workspace`
dependency itself) for the isolation test suite - cross-workspace
list/get/update/delete/search must all come back empty or 404, for every
resource type, on both SQLite and Postgres.

Authentication and Membership Management
========================

Three ways to authenticate, all producing the same JWT
(`backend/app/auth/oauth.py::create_access_token`, `sub` = the user's
`username`) so downstream code never branches on how someone logged in:
1. **Email/password** (`backend/app/routes/auth.py` - `POST /api/auth/register`,
   `POST /api/auth/login`) - passwords hashed with **argon2id**
   (`backend/app/auth/password.py`, via `argon2-cffi`), the current
   OWASP-recommended algorithm. This is the primary path for both
   self-hosted and hosted.
2. **GitHub OAuth** (`backend/app/auth/oauth.py` - unchanged from Phase 0/1) -
   kept as an optional secondary login.
3. **Static `API_TOKEN`** (unchanged) - for the MCP server / scripts.

**Registration workspace provisioning**
(`services/workspaces.py::register_user`) mirrors
`ensure_bootstrap_membership`'s rule: the very first person to register on a
fresh install joins the sole unclaimed workspace as owner; anyone
registering after that gets their own brand-new workspace, since a second
self-service signup is a new customer, not someone who should land inside
an existing household's inventory.

**Invitations are shareable links, not emails** - self-hosted has no SMTP
dependency to configure, and the hosted product doesn't need one for this
either. An owner calls `POST /api/invitations {email}` and gets back an
`invite_url` (`{FRONTEND_URL}/invite/{token}`) to copy and send however they
like (text, email client, whatever). `GET /api/invitations/{token}` is a
public preview (workspace name, invited email/role, whether it's still
valid) the frontend's accept page uses before the visitor logs in or
registers. `POST /api/invitations/{token}/accept` behaves differently
depending on whether the caller is already authenticated
(`get_current_user_optional` in `auth/oauth.py`):
- **Not logged in**: body must include a `password` - creates a brand-new
  account for the invited email and joins it to the workspace at the
  invitation's role (409-equivalent 400 if that email is already
  registered - the frontend then points them at `/login`).
- **Already logged in**: no password needed - just attaches the current
  account to the workspace. Possession of the (unguessable) link plus being
  logged in as *some* account is the trust bar, matching how most products
  treat invite links; it doesn't have to be the exact account the invite
  named. Re-opening an already-used invite link while already a member is a
  harmless no-op rather than an "expired" error - the "already a member"
  check runs *before* the validity/expiry check for exactly this reason
  (see `test_accept_invitation_twice_is_idempotent_for_current_user`).

**Roles are deliberately thin** (`owner` / `member` / `borrower`, `MembershipRole`):
owners can invite, view, and remove members
(`backend/app/auth/workspace.py::require_owner` - a plain 403, not a 404,
since the caller already knows the workspace exists and that they belong to
it); members get full inventory CRUD with no workspace-management access;
borrowers can only browse, check out and return. Borrowers don't count toward
`max_members`. Routes refuse borrowers and workspace tokens unless they opt in
with `get_access` (`auth/workspace.py`), and a borrower's results go through
`services/lending.py::for_borrower`, which hides costs, serial numbers and who
has what.
`services/workspaces.py::remove_member` refuses to remove a workspace's last
owner. No finer-grained permissions exist yet.

**Lending**: each time some or all of an item is taken out there is a row in
`loans`, and several can be open at once. Bringing back part of one splits off
a returned row. `services/items.py::_lock_item` stops two people taking the
last one, and `_settle` keeps the item in its place until none are left. A
loan keeps the item's and the borrower's names, so the history outlives the
item. Deleting an account removes the person's name from it.

**Join link** (`services/join_links.py`): one token per workspace
(`workspaces.join_token`) that anyone can use to become a borrower.

**Front desk** (`services/desks.py`): a shared tablet (`desks`) has its own
`bvdesk_` token, which opens only the `/api/desk` routes (`auth/desk.py`).
People without an account are rows in `people`; their loans keep just the name.
Everything it returns goes through `to_desk_item` and `public_name`, which leave
out costs, serial numbers and email addresses.

**Webhooks** (`services/webhooks.py`): a change and its messages are saved in
one transaction, and a background task in the API process sends them. It
assumes one API process.

Still ahead (not yet built): magic-link login, password reset, and
enforcing entitlements (Phase 8 - e.g. blocking a new member past
`max_members`) - none of which the open-source app depends on to function.
The private billing control plane is described under "Billing" below.

Attachments
========================

Items and locations can each have photos attached
(`backend/app/models/attachment.py`) - an `Attachment` row belongs to
exactly one of the two (a DB check constraint enforces this, not just
application code):

```
attachments (
    id INTEGER PRIMARY KEY,
    workspace_id INTEGER REFERENCES workspaces(id) ON DELETE CASCADE,
    item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,        -- exactly one of
    location_id INTEGER REFERENCES locations(id) ON DELETE CASCADE, -- item_id/location_id is set
    storage_key TEXT UNIQUE NOT NULL,
    thumbnail_storage_key TEXT UNIQUE NOT NULL,
    content_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    original_filename TEXT,
    created_at DATETIME
)
```

**Storage is pluggable** (`backend/app/storage/`, `StorageBackend` ABC with
just `put`/`get`/`delete`): `LocalStorageBackend` writes under
`ATTACHMENTS_DIR` (self-hosted default, same data volume as the database -
one backup covers both); `S3StorageBackend` (via `aioboto3`) talks to any
S3-compatible endpoint - real AWS S3, or MinIO locally via
`S3_ENDPOINT_URL` - with no code difference between them, which is also
exactly what the eventual AWS migration needs. Selected via `STORAGE_BACKEND`
(`local` default, or `s3`) in `app/core/config.py`.

**Attachment identity is stable and never a URL**: `storage_key`/
`thumbnail_storage_key` are opaque, server-generated paths
(`workspaces/{id}/attachments/{random}.{ext}`) - the only supported way to
fetch the bytes is `GET /api/attachments/{id}/content` (or
`?size=thumbnail`), which re-resolves the caller's workspace and re-checks
ownership on *every* request, exactly like every other resource. Possessing
an attachment id or a guessed storage key is never sufficient on its own.

**Uploads are normalized, not stored as-is**
(`backend/app/imaging.py::process_upload`): validated against a fixed
content-type allowlist (JPEG/PNG/WebP - rejected outright otherwise, not
sniffed), auto-oriented from EXIF and then re-encoded with no EXIF/ICC
carried over (this is what actually strips GPS location data - verified in
`tests/test_imaging.py` by embedding real GPS EXIF into a test image and
asserting it's gone from the output), capped to `MAX_DISPLAY_DIMENSION`
(2048px) for the stored "display" image, plus a separate `THUMBNAIL_DIMENSION`
(400px) derivative - both generated once at upload time and stored as two
objects, not resized on every request. The original upload bytes are
discarded once processed; phone photos are routinely 10-20MB uncompressed,
and there's no product reason to keep that once a normalized copy exists.
`MAX_ATTACHMENT_SIZE_BYTES` (default 10MB) caps the upload itself before
any processing happens.

**Frontend**: since attachment content is served from an authenticated
endpoint rather than a public URL, a plain `<img src="...">` can't load it
- the browser won't attach the bearer token/workspace header to that
request. `frontend/src/components/common/AuthenticatedImage.tsx` fetches
the bytes through the authenticated axios client and renders the result as
a `blob:` URL instead, revoking it on unmount. `ItemForm` only offers photo
upload while editing an existing item (an item needs to exist before an
attachment can reference it); `ItemCard` shows the first photo as a
thumbnail, and `ItemDetailModal` shows the full set with a click-to-enlarge
lightbox.

**Backups now have two parts, not one**: a complete backup must include
both the database *and* wherever `STORAGE_BACKEND` is pointed (the
`ATTACHMENTS_DIR` volume, or the S3 bucket) - a database-only backup will
restore items with photo references that resolve to nothing. Document this
explicitly wherever backup/restore instructions live (see SETUP.md).

**Testing**: `backend/tests/test_imaging.py` covers the image pipeline
directly (content-type validation, corrupt-file rejection, orientation,
EXIF/GPS stripping - proven by round-tripping a real embedded-GPS image,
not just asserting the code "should" strip it - resizing, PNG/WebP
support). `test_storage.py` and the `storage_backend` fixture in
`conftest.py` parametrize over local + a real MinIO instance
(`TEST_S3_ENDPOINT_URL`, opt-in like `TEST_POSTGRES_URL`) so the same
put/get/delete contract tests run against both. `test_attachments_service.py`
and `test_attachments_routes.py` cover creation, deletion (including that
the actual stored bytes are removed, not just the DB row), embedding into
`ItemOut`/`LocationDetail`, and workspace isolation end-to-end.

Hosted Deployment (Phase 6)
========================

The self-hosted single-container `docker-compose.yml` stays exactly as it
was - zero-config, SQLite, local file storage. The actual topology behind
the paid hosted product is a separate override file,
`docker-compose.hosted.yml`, run *alongside* the base file, never instead of
it:
```
cp .env.hosted.example .env   # fill in real secrets - see the file itself
docker compose -f docker-compose.yml -f docker-compose.hosted.yml up -d
```
It adds Postgres, MinIO, a Cloudflare Tunnel for ingress, and an automated
off-site backup job - none of which a self-hoster needs to know exists.

**Why Cloudflare Tunnel, not a reverse proxy**: the reference hardware
(Raspberry Pi CM4, homelab) sits behind residential NAT with no guaranteed
public IP or port-forwarding - a plain Caddy/nginx reverse proxy needs
inbound port 443 to actually reach the box, which residential ISPs
routinely block or CGNAT away entirely. `cloudflared` instead makes an
*outbound* connection to Cloudflare's edge, so there's nothing to forward
and no public IP required - Cloudflare terminates TLS and proxies the
request back down the tunnel.

**Cloudflare Tunnel setup** (one-time, in the Cloudflare dashboard - this
requires a real Cloudflare account with a domain added to it, so it can't
be exercised inside a sandboxed dev environment; everything else on this
page was verified against real running containers):
1. [one.dash.cloudflare.com](https://one.dash.cloudflare.com) → Networks →
   Tunnels → Create a tunnel → Cloudflared.
2. Name it (e.g. `binventory`), copy the token it shows you into
   `CLOUDFLARE_TUNNEL_TOKEN` in `.env`.
3. Add a **Public Hostname**: the subdomain you want (e.g.
   `inventory.yourdomain.com`), service type `HTTP`, URL `binventory:8000`
   (the Docker Compose service name/port - `cloudflared` reaches it over
   the compose network, not the internet).
4. `docker compose -f docker-compose.yml -f docker-compose.hosted.yml up -d
   cloudflared` - the tunnel shows "Healthy" in the dashboard once
   connected, and the site is reachable at the hostname from step 3 with a
   real, automatically-issued TLS certificate.

**Resource sizing for a CM4 (8GB RAM)**: each service in the override sets
a `mem_limit` sized for a handful of concurrent users, not high traffic -
binventory 768MB, Postgres 512MB, MinIO 512MB, cloudflared 128MB, backup
256MB (~2.2GB total, leaving headroom for the OS and growth). Adjust these
if you see OOM kills in `docker compose logs`; there's no CPU pinning since
a single-board computer has few cores to divide up in the first place.

**Backups (hosted)**: one encrypted restic repository holds a Postgres dump,
MinIO's data directory, and any SQLite databases in `BACKUP_EXTRA_DIR`. The
`backup` container runs every night at 3:00 (`BACKUP_TZ`) and keeps 7 daily, 4
weekly and 6 monthly backups. It isn't running until you set it up:
```
ops/backup/setup.sh
```
This asks for the storage details, makes the backup password, and runs a real
backup and restore test before turning the schedule on. The storage must be
physically separate from this machine; Backblaze B2 through its S3-compatible
address is what restic recommends for B2.

- **Restore test**: `verify.sh` runs every Sunday. It downloads the newest
  backup, loads the database into a private temporary Postgres and checks that
  every photo is there. Run it any time with
  `docker compose -f docker-compose.yml -f docker-compose.hosted.yml exec backup verify.sh`.
- **Being told about failures**: a failed run is tried again hourly and logged.
  Set `BACKUP_PING_URL` to a healthchecks.io-style address to get an alert when
  backups fail or stop.
- **Not included**: `.env`. Keep a copy of it in a password manager, with the
  backup password.

**Restoring** after losing the data (`C` stands for
`docker compose -f docker-compose.yml -f docker-compose.hosted.yml`):
1. On a new machine, check out this repo and put `.env` back.
2. `C stop binventory backup postgres minio`. If damaged data is still there,
   move `data/postgres` and `data/minio` aside rather than deleting them.
3. `C build backup && C up -d postgres`, and wait for it to be healthy. Leave
   MinIO stopped, because its files are about to be written.
4. Restore the newest backup:
   ```
   C run --rm --no-deps -v "$PWD/data/minio:/restore-minio" -v "$PWD/restored:/restored" backup bash -c '
     set -e
     restic restore latest --host binventory-hosted --target /restored
     PGPASSWORD=$POSTGRES_PASSWORD pg_restore -h postgres -U binventory -d binventory \
       --clean --if-exists --exit-on-error /restored/staging/binventory.dump
     cp -a /restored/minio-data/. /restore-minio/'
   ```
   SQLite databases are now in `restored/staging/extra`; copy them back to
   where they came from while their service is stopped.
5. `C up -d`, then sign in and check that items and photos are back.
6. Delete `restored/`. It holds an unencrypted copy of everything.

Billing (Phase 7)
========================

This repo never talks to Stripe, has no Stripe dependency in
`requirements.txt`, and self-hosted installs never need to configure
anything billing-related - all by design. Billing lives entirely in a
separate private sibling repo, **`binventory-control-plane`**, which this
repo only knows about through one narrow internal API contract.

**`Entitlements`** (`backend/app/models/entitlement.py`) is what a
workspace is allowed - `plan_name`, `max_members`, `mcp_enabled`,
`storage_quota_bytes`, `autofill_monthly_limit`. Every field is nullable/optional, and a workspace
with **no row at all** gets the no-plan default (`services/entitlements.py`'s
`get_effective_entitlements` is the one place that lives): unlimited, unless
`FREE_MAX_MEMBERS` / `FREE_STORAGE_QUOTA_BYTES` /
`FREE_AUTOFILL_MONTHLY_LIMIT` are set, or `FREE_REPORT_PHOTOS` is `false`
(which leaves photos out of the insurance report). The hosted compose
file sets them; self-hosted installs don't, and stay unlimited. Limits are
checked when inviting, joining, uploading and autofilling. Being over a limit never
removes anything; it only refuses to add more.

**The internal API** (`backend/app/routes/internal.py`,
`POST/DELETE /api/internal/workspaces/{id}/entitlements`) is the *only*
thing the control plane is allowed to call, gated by a shared secret
(`INTERNAL_API_TOKEN`, `X-Internal-Token` header,
`auth/internal.py::require_internal_token`) rather than a user credential -
this is service-to-service, not a logged-in person. Unset by default (every
self-hosted install), which fails every request closed via
`secrets.compare_digest` against an empty/missing token - there's no way to
accidentally expose this by forgetting to set it. The payload is always the
*resulting* entitlement set, never anything Stripe-specific (no price,
product, or customer IDs stored in this repo) - `set_entitlements` is a
full upsert, not a partial patch, since the control plane always sends the
complete current state on every subscription event.

Workspace members see their own plan via `GET /api/entitlements`
(`routes/workspaces.py`) - always fully populated (unlimited defaults look
identical to an explicitly-assigned unlimited plan), so the frontend never
special-cases "no plan assigned yet".

**`binventory-control-plane`** (sibling repo, private, own git history) owns
everything Stripe-specific:
- `POST /checkout/session` and `POST /portal/session` - links to Stripe's own
  hosted checkout and subscription management. Both need the signed token from
  this app's `GET /api/auth/billing-token`, which names the caller's workspace
  and is only given to its owner. The app's `/billing` page fetches it, after
  signing the visitor in or up if needed.
- `POST /webhooks/stripe` - verifies Stripe's signature, reads the customer's
  current subscription back from Stripe, and calls the internal API. The
  workspace id travels in the subscription's metadata, so a payment reaches the
  right workspace with nobody linking it.
- `POST /admin/link` - for a subscription made by hand in Stripe, which has no
  workspace yet. `GET /admin/customers/unlinked` lists those.
- Its own tiny `customers` table (`stripe_customer_id`, `email`,
  `stripe_subscription_id`, `stripe_price_id`, `workspace_id` - nullable
  until linked) - plain sync SQLAlchemy + `create_all()`, not Alembic/async;
  a single small table with no real write concurrency doesn't need the
  machinery Binventory itself needs for a schema with years of migrations
  ahead of it.
- **Stripe price ID → entitlement bundle is a JSON config file
  (`plans.json`, gitignored; `plans.example.json` committed as the
  template)**, not Python code - matching "entitlements-based pricing, not
  hardcoded Stripe IDs" from the plan. An operator adding a new Stripe price
  without updating this file gets a loud failure (the webhook handler
  raises rather than silently granting or revoking access), not silent
  data drift.

**Tested against `stripe/stripe-mock`** (Stripe's official test-double API
server - no real Stripe account needed to exercise the SDK call shapes for
Checkout/portal session creation) **and hand-signed webhook payloads**
(built with the exact HMAC-SHA256 scheme `stripe.Webhook.construct_event`
verifies, so signature verification is exercised for real, not bypassed) -
14 tests in `binventory-control-plane/tests/`. Beyond that, a full live
walkthrough was run against two real running servers (a live Binventory
instance and a live control-plane instance) plus stripe-mock: a signed
`checkout.session.completed` event, a signed `customer.subscription.created`
event carrying a real plan price, `POST /admin/link` connecting that
customer to a real registered user's real workspace, confirming via
`GET /api/entitlements` (as that real user) that the workspace's plan
changed from `self-hosted`/unlimited to the assigned plan's actual limits,
then a signed `customer.subscription.deleted` event confirming entitlements
cleared back to unlimited. **What this environment could not verify**: an
actual live Stripe test-mode account - real Checkout redirect flow, `stripe
listen`-forwarded webhooks, real webhook signing secrets. That's the
natural next step once a real (even test-mode) Stripe account is
available.