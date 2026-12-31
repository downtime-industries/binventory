# Binventory - Home Inventory Management System

Binventory is a web-based inventory management system designed for home use. It allows you to organize and track your items by areas, containers, bins, and tags.

## Project Structure

- **Backend**: FastAPI + SQLite (default) or PostgreSQL
- **Frontend**: React + Tailwind CSS

## Getting Started

### Prerequisites

- Python 3.8+ (for backend)
- Node.js 20.19+ (for frontend)
- npm or yarn (for frontend)

### Setup Backend

1. Navigate to the project root directory:
   ```
   cd /path/to/binventory
   ```

2. Create and activate a virtual environment:
   ```
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. Install dependencies:
   ```
   pip install -r requirements.txt
   ```

4. Set up environment variables (create a `.env` file in the project root):
   ```
   GITHUB_CLIENT_ID=your_github_client_id
   GITHUB_CLIENT_SECRET=your_github_client_secret
   SECRET_KEY=your_secret_key
   # Optional: lets a script/MCP client authenticate without the GitHub OAuth
   # redirect flow - just send `Authorization: Bearer <API_TOKEN>`.
   API_TOKEN=some-long-random-value
   ```
   `SECRET_KEY` is optional too - if omitted, one is generated on first run and
   persisted to `.secret_key` next to the database, so it survives restarts.

   By default Binventory uses a local SQLite file - nothing else to configure.
   To use PostgreSQL instead (only worth it if you outgrow a single SQLite
   file), set:
   ```
   DATABASE_URL=postgresql+asyncpg://user:password@host:5432/binventory
   ```

   Photos on items/locations are stored locally by default too (under
   `ATTACHMENTS_DIR`, alongside the database). To use S3-compatible storage
   instead (needed for a multi-instance/hosted deployment):
   ```
   STORAGE_BACKEND=s3
   S3_BUCKET=your-bucket-name
   S3_ACCESS_KEY_ID=...
   S3_SECRET_ACCESS_KEY=...
   S3_REGION=us-east-1
   # Only needed for a non-AWS S3-compatible provider (e.g. MinIO):
   S3_ENDPOINT_URL=http://localhost:9000
   ```

   To open the site-wide admin page at `/admin` (users, workspaces and usage
   counts, read-only), see "Admin page" below.

5. Run the backend server:
   ```
   cd backend
   python main.py
   ```
   The API server will start on http://localhost:8000. Database schema
   migrations (Alembic) run automatically on startup - there's no separate
   migration step to run by hand.

   To run the backend test suite instead:
   ```
   pip install -r ../requirements-dev.txt
   cd backend && pytest
   ```

### Setup Frontend

1. Navigate to the frontend directory:
   ```
   cd /path/to/binventory/frontend
   ```

2. Install dependencies:
   ```
   npm install
   # or with yarn
   yarn
   ```

3. Run the development server:
   ```
   npm run dev
   # or with yarn
   yarn dev
   ```
   The frontend will be available at http://localhost:3000

## Features

- **Item Management**: Add, edit, and delete inventory items
- **Organization**: Organize items by areas, containers, and bins
- **Tagging**: Tag items for easy filtering and searching
- **Search**: Search items by name, description, location, or tags
- **Photos**: Attach photos to items or locations (local or S3-compatible storage)
- **Dark Mode**: Toggle between light and dark themes

## Autofill from a link

People can paste a link to a product when adding an item, and check what was
filled in before saving. It's off until you set these in `.env`:

```
# Fetches the page. https://www.firecrawl.dev, 1 credit a link
FIRECRAWL_API_KEY=
# Optional: a model to tidy the result, from any OpenAI-compatible API,
# including Ollama, vLLM and Open WebUI. The URL is the part before
# /chat/completions, e.g. http://localhost:11434/v1
AUTOFILL_AI_URL=
AUTOFILL_AI_KEY=
AUTOFILL_AI_MODEL=
```

Without a model, only what the shop labels for search engines is filled in.
The link goes to Firecrawl, and the page's text goes to the model you chose.

## Lending

Invite people as borrowers on the members page. A borrower can browse, check
things out and return them, and can't see costs, serial numbers or who has
what. Owners and members can lend an item to a borrower or to any name. An
owner sets how long things are lent for at the bottom of the checked out page.

Instead of inviting borrowers one by one, an owner can make one link for all
of them on the members page, with a QR code to put on the wall. Anyone who
opens it can join, only ever as a borrower. Replace it or turn it off there;
people who already joined stay until you remove them.

When there are several of something, people can take some of them and bring
back part of what they took. The rest stay in their place for others.

QR labels can go on items as well as places. Print them from the items page or
from an item. Scanning one opens the item, ready to check out or return.

### Training

To keep some tools for people who know how to use them, add a training on the
training page, such as "laser cutter". Then edit each item that needs it and
choose it there. Mark people as trained on the training page: members,
borrowers, and names on the front desk list.

- Nobody else can take those items, whether from the app, the front desk, the
  API or an agent. Staff need it too, and so does anyone they lend to.
- An item can need one training.
- It ends when someone leaves the workspace or their name comes off the list.
- Deleting a training lets anyone take the items that needed it.
- At the front desk it runs on trust, as people pick their own name.

### Front desk

For people without accounts, an owner can turn a shared tablet into a front
desk. On the front desk page, set up a tablet and open its link there. People
scan a tool's label with the tablet's camera or a handheld scanner, or find it
by name. Then they pick their own name, or add it.

- The tablet can only lend and return. Nobody is signed in on it. Turn it off
  from the front desk page if it's lost.
- Anyone at the tablet can see the names on the list and who has what, and can
  pick any name. It never shows costs, serial numbers or email addresses.
- The camera needs `https://`. A handheld scanner works without it.
- To keep the tablet on this page, use Guided Access on an iPad or app pinning
  on Android.

## Connecting other platforms

Create a token on the agent access page (owners only). It opens one workspace,
through the MCP server and through the items, tags, locations and lending
endpoints listed under [API Endpoints](#api-endpoints):
```
curl -H "Authorization: Bearer bvmcp_..." https://<your-domain>/api/items
```
A read-only token can't change anything, and no token can reach members,
invitations or other tokens. Each may make 300 requests a minute; change that
with `API_REQUESTS_PER_MINUTE`.

### Webhooks

To hear about changes instead of asking, add a webhook on the same page. Each
message is a JSON `POST`:
```
{
  "id": "evt_...",
  "event": "item.checked_out",
  "created_at": "2026-01-31T12:00:00Z",
  "workspace_id": 1,
  "data": {"item": {...}, "loan": {...}}
}
```
The events are `item.created`, `item.updated`, `item.deleted`,
`item.checked_out`, `item.returned` and `item.overdue`. The page's test button
sends `ping`.

Answer with any 2xx status within 10 seconds. Otherwise it's tried again up to
five times over about 15 hours. A message can arrive twice, with the same `id`.

To check that a message is genuine, compare the `Binventory-Signature` header
(`t=<time>,v1=<signature>`) with your own signature, made with the secret shown
when you added the webhook:
```python
import hashlib, hmac, time

def is_genuine(secret: str, header: str, body: bytes) -> bool:
    parts = dict(part.split("=", 1) for part in header.split(","))
    expected = hmac.new(secret.encode(), parts["t"].encode() + b"." + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts["v1"]) and abs(time.time() - int(parts["t"])) < 300
```

Webhooks only go to public `https://` addresses. If you self-host and want to
reach something on your own network, such as Home Assistant, set
`WEBHOOK_ALLOW_PRIVATE=true`. Every owner on the server can then reach your
network, so leave it off if you host other people.

## Admin page

`/admin` shows who has signed up and how much each workspace stores, as counts
only. Nobody can open it until you say who may, as comma-separated emails:
```
ADMIN_EMAILS=you@example.com
```
Sign-up doesn't verify emails, so these addresses can't be registered from the
sign-up page or through an invitation (they are reported as already taken).
Create the account yourself, from `backend/`:
```
python -m app.create_admin you@example.com
# or, with Docker Compose:
docker compose exec -w /app/backend binventory python -m app.create_admin you@example.com
```
It asks for a password. If the address already had an account, that account
becomes the admin, so first make sure it's yours. The admin signs in with that
email and password: signing in with GitHub doesn't count, even if the GitHub
account uses the same address.

Turn on two-factor sign-in for the admin on the app's account page.

## Lost passwords

There is no "forgot password" email. Set a new password on the server, from
`backend/`:
```
python -m app.reset_password you@example.com
# or, with Docker Compose:
docker compose exec -w /app/backend binventory python -m app.reset_password you@example.com
```
This signs the account out everywhere. Add `--turn-off-two-factor` if the phone
and recovery codes are lost too. Agents and tokens stay connected; if someone
else got in, remove those on the agent access page as well.

## Backups

A complete backup has **two parts** once you've attached any photos - the
database, and wherever `STORAGE_BACKEND` points:
- **Local storage** (default): back up `ATTACHMENTS_DIR` (sits next to the
  database under your data directory) alongside the database file.
- **S3 storage**: back up the `S3_BUCKET` itself (e.g. with your cloud
  provider's bucket versioning/replication, or a periodic sync).

A database-only backup will restore items whose photos resolve to nothing.

## API Endpoints

### Authentication
- `POST /api/auth/register`: Create an account with email + password
- `POST /api/auth/login`: Log in with email + password, plus `code` if the account has two-factor sign-in (403 asks for it)
- `GET /api/auth/methods`: Whether signing in with GitHub is set up - `{github}`
- `GET /api/auth/login`: GitHub OAuth login (optional, 404 unless `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` are set)
- `GET /api/auth/callback`: GitHub OAuth callback

- `GET /api/me`: The signed-in account - `{username, email, is_admin, has_password, two_factor, recovery_codes_left}`
- `POST /api/me/password`: Change the password - `{"password": "...", "new_password": "..."}`. Signs out every other session and returns a new token
- `POST /api/me/two-factor/setup`: Start two-factor sign-in - `{"password": "..."}`, returns a `secret` and its `qr` code
- `POST /api/me/two-factor`: Turn it on - `{"password", "secret", "code"}`, returns recovery codes once
- `POST /api/me/two-factor/off`: Turn it off - `{"password", "code"}`
- `GET /api/me/deletion`: What deleting the account would take with it - `{deleted, left, blocked}`
- `POST /api/me/delete`: Delete the account for good - `{"password": "..."}`, or `{"username": "..."}` for an account without a password. Workspaces nobody else is in go with it. 409 if you're the only owner of a shared one

### Labels
- `GET /api/labels`: The sticker sheets on offer, and the address the codes lead to (from `FRONTEND_URL`)
- `POST /api/labels`: QR labels as a PDF - `{"location_ids": [1, 2], "item_ids": [3], "sheet": "avery-5163", "skip": 0, "outlines": false}`
- `GET /api/labels/items`: Every item there could be a label for
- `GET /api/labels/items/{item_id}`: What a scanned item label opens - `{id, workspace_id}`
- `GET /api/labels/{location_id}`: What a scanned label opens, in any of the caller's workspaces - `{id, type, workspace_id}`

### Workspaces and members
Every request to items/locations/tags is scoped to a workspace, resolved
from the caller's membership (send `X-Workspace-Id` if you belong to more
than one; omit it if you only have one):
- `GET /api/workspaces`: List the current user's workspace memberships
- `GET /api/entitlements`: The current workspace's plan/limits (unlimited defaults if no plan has been assigned)
- `GET /api/members`: List the current workspace's members
- `PATCH /api/members/{user_id}`: Change a member's `name` or `role` (`owner`, `member` or `borrower`; owner only)
- `DELETE /api/members/{user_id}`: Remove a member (workspace owner only)
- `POST /api/invitations`: Create a shareable invite link (owner only) - returns `invite_url`
- `GET /api/invitations/{token}`: Preview an invitation (public, no auth)
- `POST /api/invitations/{token}/accept`: Accept an invitation - creates an account (pass `password`) if not already logged in, otherwise just joins the current account
- `GET /api/join-link`: The link for borrowers and its `qr` code, both null while it's off (owner only)
- `POST /api/join-link`: Turn it on, or replace it (owner only)
- `DELETE /api/join-link`: Turn it off (owner only)
- `GET /api/join/{token}`: What the link is for (public, no auth)
- `POST /api/join/{token}`: Join as a borrower - `{"name": "..."}`, plus `email` and `password` to create an account if not already logged in
- `GET /api/people`, `POST /api/people`, `DELETE /api/people/{id}`: People who borrow without an account, by `name`
- `GET /api/desks`, `POST /api/desks`, `DELETE /api/desks/{id}`: Front desk tablets. Adding one returns its link once (owner only)
- `POST /api/mcp-credentials`: Create a workspace-bound MCP bearer token (owner only) - `{"name": "...", "scope": "read_only"|"read_write"}`, returns the raw `token` once
- `GET /api/mcp-credentials`: List this workspace's MCP credentials (owner only) - never returns the raw token again
- `DELETE /api/mcp-credentials/{id}`: Revoke an MCP credential immediately (owner only)
- `GET /api/connected-apps`: List apps connected by signing in (owners see everyone's, members their own)
- `DELETE /api/connected-apps/{id}`: Disconnect an app immediately

### Items
- `GET /api/items`: List items, with optional filtering. A `search` puts the best match first unless you give a `sort`
- `POST /api/items`: Create a new item
- `GET /api/items/{item_id}`: Get a specific item
- `PUT /api/items/{item_id}`: Update an item
- `DELETE /api/items/{item_id}`: Delete an item
- `POST /api/items/{item_id}/check-out`: Take an item out. Optional: `{"borrower": "...", "due_on": "2026-01-31", "quantity": 2}`. Without `quantity`, it's all that are left
- `POST /api/items/{item_id}/check-in`: Put it back where it came from, or in the `area`, `container` or `bin` given. `quantity` returns only some, and `loan_id` says whose when more than one loan is open
- `GET /api/search/autocomplete`: Autocomplete search results
- `POST /api/search/clicks`: Say which result was opened: `{"search_id": "...", "item_id": 1}`. Only for a search that came with a `search_id`, which is null when search is local

### Lending
An item's `loans` lists who has some of it and `available` is how many are
left. `checked_out_at` is only set once none are.
- `GET /api/loans?status=open|overdue|returned|all&item_id=`: Who has, or had, what. Borrowers see only their own
- `PATCH /api/loans/{id}`: Change when it's due - `{"due_on": "2026-01-31"}`, or `null` for no due date
- `GET /api/lending`, `PUT /api/lending`: How long things are lent for - `{"loan_days": 14}`, or `null`. Only an owner can change it

### Trainings
An item's `training` is what people need before they can take it. Set it with
`training_id` when adding or updating an item; `""` clears it.
- `GET /api/trainings`: Each training, how many items need it and who has done it
- `POST /api/trainings`, `PUT /api/trainings/{id}`: Add or rename one, by `name`
- `DELETE /api/trainings/{id}`: Delete one. Anyone can then take the items that needed it
- `GET /api/trainings/people`: Everyone who can be marked as trained, with a `key` each
- `PUT /api/trainings/{id}/people/{key}`, `DELETE ...`: Mark someone as trained, or undo it

### Webhooks (owner only)
- `GET /api/webhooks`: List them
- `POST /api/webhooks`: Add one - `{"url": "https://...", "events": ["item.checked_out"]}`, returns its `secret` once
- `POST /api/webhooks/{id}/test`: Send a test message now - `{ok, error}`
- `DELETE /api/webhooks/{id}`: Remove one

### Autofill

- `GET /api/autofill`: whether it's on, and how many links were used this month
- `POST /api/autofill`: `{"url": "..."}` returns a suggested item. Nothing is saved.

### Tags
- `GET /api/tags`: List all tags (with item counts)
- `GET /api/tags/{tag}`: Get details about a specific tag

### Locations (areas / containers / bins)
Areas, containers, and bins are all rows in one `locations` hierarchy
(container nests under area, bin nests under container), so they share one
resource - pass `type` to filter:
- `GET /api/locations?type=area|container|bin&parent_id=&search=`: List locations
- `POST /api/locations`: Create a location
- `GET /api/locations/{id}`: Get detail - breadcrumb, child locations, items (recursively including everything nested underneath)
- `PATCH /api/locations/{id}`: Rename or move a location (updates every item under it at once)
- `DELETE /api/locations/{id}`: Delete a location (children cascade; items are unassigned, not deleted)

### Attachments (photos on items or locations)
- `POST /api/items/{item_id}/attachments`: Upload a photo for an item (multipart form field `file`)
- `POST /api/locations/{location_id}/attachments`: Upload a photo for a location
- `GET /api/attachments/{id}/content`: Fetch the (normalized, EXIF-stripped) image bytes
- `GET /api/attachments/{id}/content?size=thumbnail`: Fetch the thumbnail instead
- `DELETE /api/attachments/{id}`: Delete a photo

Attachments returned on an item/location already include `url`/`thumbnail_url`
pointing at the endpoints above - there's no separate "list attachments" call.

## MCP Server

The same inventory is also exposed as an MCP server for use with a custom
agent harness, Claude Desktop, or any other MCP client, with tools such as
`find_item`, `add_item`, `bulk_import` and `list_location` - see the "MCP Server"
section in `GENERATION.md` for the tool list, how to run it, and how
workspace access is resolved for each transport (a simple env var for the
self-hosted stdio default; signing in with OAuth, or a revocable,
workspace-bound bearer token from the "agent access" page, for the HTTP
transports a hosted, multi-workspace deployment uses). Signing in needs
`FRONTEND_URL` to be the exact address clients connect to.

## Hosted Deployment

Running this as a multi-tenant paid service (rather than self-hosting for
yourself) uses a separate `docker-compose.hosted.yml` override - Postgres,
MinIO, a Cloudflare Tunnel for ingress, and an automated off-site backup job
- alongside the same base `docker-compose.yml`. See the "Hosted Deployment"
section in `GENERATION.md` for setup, resource sizing for a Raspberry Pi
CM4, and a tested disaster-recovery runbook. Not needed at all for
self-hosting.

## Billing

This repo never talks to Stripe - billing lives entirely in a separate
private sibling repo, `binventory-control-plane`, which calls one narrow
internal endpoint here (`POST/DELETE /api/internal/workspaces/{id}/entitlements`,
gated by `INTERNAL_API_TOKEN`) to assign what a workspace is entitled to.
Unset by default, so self-hosting needs no billing configuration at all.
See the "Billing" section in `GENERATION.md` for the full architecture.
