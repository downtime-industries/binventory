# Binventory

![Binventory Logo](docs/BinventoryIcon.png)

A home inventory management system for tracking items across areas,
containers, and bins - with tagging, search, photos, and MCP agent access
built in. Self-host it for free, or use the hosted version.

![Binventory dashboard](docs/BinventoryHomePage.png)

## Use it from an agent

Binventory has an MCP server at `https://app.binventory.dev/mcp`. An agent can
connect with no account, start an inventory, and give you a link to keep it.

In Claude Code, the plugin adds the server and two skills (set up an inventory
from photos or a CSV, and audit one):

```
claude plugin marketplace add downtime-industries/binventory
claude plugin install binventory@binventory
```

Or add only the server:

```
claude mcp add --scope user --transport http binventory https://app.binventory.dev/mcp
```

Inventories nobody claims hold up to 200 items and are deleted after 7 days. To
use the inventory in your own account, on any plan including Free, sign in when
your client offers it. In Claude Code: `claude mcp login binventory`.

- [Other clients](https://binventory.dev/docs/connect-an-agent): Claude, Cursor, ChatGPT
- [Tools](https://binventory.dev/docs/mcp-tools) and [all docs](https://binventory.dev/docs)
- [The plugin](plugins/binventory/README.md), which also installs in Codex

## Hosted version

Don't want to run your own server? **[binventory.dev](https://binventory.dev)**
is the managed version of this same project - create a free account and
start tracking inventory in a minute, no Docker or server required.

- **Free**: 1 member, 2GB storage, MCP agent access
- **Solo / Team / Org** paid tiers add more storage and more members - see
  the pricing page for current plans

The hosted product is billed and operated separately from this repo (see
"Billing" below) - this codebase itself never talks to Stripe and self-hosting
never requires any billing configuration.

## What's new

Binventory started as a single-user, single-workspace tool. It's since grown
multi-user support without giving up the zero-config self-hosted experience:

- **Workspaces and invites**: every account belongs to one or more
  workspaces, with shareable invite links and owner, member or borrower roles
- **Password login** (with GitHub OAuth still available as an optional
  second method), backed by argon2 password hashing
- **Photos**: attach images to items or locations, stored locally by default
  or in any S3-compatible bucket for a multi-instance/hosted deployment
- **MCP server**: query and update your inventory from Claude or any other
  MCP-compatible agent, authenticated with a revocable, workspace-bound token
- **PostgreSQL support** alongside the SQLite default, for anyone who
  outgrows a single file
- A hosted deployment path (`docker-compose.hosted.yml`) covering Postgres,
  S3-compatible object storage, a Cloudflare Tunnel for ingress, and
  automated off-site backups - entirely optional, and irrelevant to
  self-hosting

See [GENERATION.md](GENERATION.md) for the full build history and
architecture notes, and [SETUP.md](SETUP.md) for the complete API reference
and local setup instructions.

## Features

- Inventory item tracking with name, description, location, quantity, and tags
- Areas / containers / bins location hierarchy
- Multi-user workspaces with invite links and roles
- Lending: borrowers, a join link for them, due dates, and who has had what
- Training limits: tools that only people marked as trained can borrow
- Printable QR labels for places and items
- Front desk mode: a shared tablet where people scan a tool and pick their name, no account needed
- [API tokens and webhooks](SETUP.md#connecting-other-platforms) for connecting other platforms
- Full-text search, including across tags and locations
- Photo attachments on items and locations
- Dashboard with totals, a storage board and what's checked out
- Black and grey themes ([design system](docs/DESIGN.md))
- Mobile-friendly responsive design
- [MCP server](GENERATION.md#mcp-server) for use with a custom agent harness or any other MCP client

![Binventory Container Tracking Page](docs/BinventoryContainersPage.png)

## Self-hosted deployment with Docker

### Prerequisites

- Docker
- Docker Compose

### Quick Start

1. Clone this repository:
   ```
   git clone <repository-url>
   ```

2. Deploy with Docker Compose:
   ```
   docker compose up -d
   ```

3. Access the application at `http://<your-server-ip>:8000`

This is the zero-config path: SQLite database and local photo storage, both
persisted under `./data` next to `docker-compose.yml`. See
[SETUP.md](SETUP.md) for environment variables (GitHub OAuth, PostgreSQL,
S3-compatible storage, etc.) and running the backend/frontend directly
without Docker for development.

### Data Persistence

Application data (the SQLite database, the generated secret key, and local
photo attachments) is persisted under the `./data` directory, bind-mounted
into the container. This survives container restarts and rebuilds.

### Updating the Application

To update the application:

1. Pull the latest code:
   ```
   git pull
   ```

2. Rebuild and restart the containers:
   ```
   docker compose down
   docker compose up -d --build
   ```

### Customization

- To change the port the application listens on, modify the `ports` section in `docker-compose.yml`.
- To let a script or MCP client authenticate without the login flow, set `API_TOKEN` in `docker-compose.yml` and send `Authorization: Bearer <API_TOKEN>`.
- See [SETUP.md](SETUP.md) for the full list of environment variables (PostgreSQL, S3-compatible storage, GitHub OAuth, etc.).

## Backup and Restore

See the "Backups" section in [SETUP.md](SETUP.md) - a complete backup has
two parts once you've attached any photos: the database, and wherever
`STORAGE_BACKEND` points (local `ATTACHMENTS_DIR` by default, or your
`S3_BUCKET`).

## MCP Server

Binventory can also be driven by an MCP-compatible agent harness (Claude
Desktop, Claude.ai, Open WebUI, ChatGPT's connector support, a custom
harness, etc.) instead of - or alongside - the web UI. The API server
serves this itself at `https://<your-domain>/mcp` - sign in from the client
(OAuth), or use a workspace-bound token from the workspace's "agent access" page. An agent can
answer "where is my HDMI cable?" (`find_item`), record a whole shelf from a
photo or a CSV (`bulk_import`), and move, check out or look through what's
stored. See the
"MCP Server" section in [GENERATION.md](GENERATION.md#mcp-server) for the
tool list and details.

## Billing

This repo never talks to Stripe and self-hosting never requires any billing
configuration - the hosted product's billing lives entirely in a separate
private sibling repo. See the "Billing" section in
[GENERATION.md](GENERATION.md) for the full architecture if you're curious.
