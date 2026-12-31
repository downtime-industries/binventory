# Where to list Binventory

Checked 2026-12-30. Nothing has been submitted. Rules change, so re-read the
linked page before submitting.

**Before any of these:** the hosted server must be live with `KEYLESS_ENABLED`
on, so a directory can connect and list tools without a token.

| Directory | Can we list now? | Blocked by |
|---|---|---|
| MCP Registry | Yes, once keyless is live | Owner proves they own the domain |
| Glama | Yes, imports from the MCP Registry | Nothing |
| PulseMCP | No, submissions are paused | Them |
| mcpservers.org | Yes | Nothing |
| Smithery | No documented way in | Them |
| Cursor Marketplace | Can apply | Manual review |
| Claude directory | Not yet | OAuth, privacy policy |

## MCP Registry (do this first)

[Publishing remote servers](https://github.com/modelcontextprotocol/registry/blob/main/docs/modelcontextprotocol-io/remote-servers.mdx),
[authentication](https://github.com/modelcontextprotocol/registry/blob/main/docs/modelcontextprotocol-io/authentication.mdx).
The registry is in preview and may reset its data.

- **Requires:** a `server.json` matching the current schema (2025-12-11), a
  public remote URL, and proof that you own the name's namespace.
- **We have:** [`server.json`](../server.json), valid against that schema. The
  `Authorization` header is marked optional and secret. The name is
  `dev.binventory/binventory`, because the registry recommends a domain name
  when the server runs on your domain. Published versions can't be edited.
- **Missing:** domain proof.
- **Owner's step:**
  1. Install [`mcp-publisher`](https://github.com/modelcontextprotocol/registry/releases)
     and generate an Ed25519 key as the authentication page shows. Keep
     `key.pem` out of the repo.
  2. Add the TXT record it prints to `binventory.dev` itself, not a subdomain.
  3. Log in with `mcp-publisher login dns --domain binventory.dev`, passing the
     key as that page shows.
  4. From the repo root, run `mcp-publisher publish`.
  5. For each later release, raise `version` in `server.json` and publish again.

The alternative name is `io.github.downtime-industries/binventory`. It needs an
organization Owner, and the interactive GitHub login can't currently publish to
organization names; use a token with `read:org`, or GitHub Actions.

## Glama

[FAQ: submitting and claiming](https://glama.ai/mcp/faq).

- **Requires:** an HTTPS streamable HTTP endpoint. It imports remote servers
  from the MCP Registry hourly, without a separate submission.
- **We have:** both, after the registry step. Glama health-checks by listing
  tools, which works without a token.
- **Owner's step:** after the import, open the listing, choose **Claim
  ownership**, and verify `binventory.dev` with a DNS record or a
  `/.well-known/glama.json` file.

## PulseMCP

[Submit page](https://www.pulsemcp.com/submit), read through a search engine's
copy because the site blocks automated reading.

- **Status:** submissions are paused. The page says to publish to the MCP
  Registry, and that it will pick servers up from there when it reopens.
- **Owner's step:** none beyond the MCP Registry. Check the page again later.

## mcpservers.org

[Submit form](https://mcpservers.org/submit).

- **Requires:** name, category, short description, a repository or website
  link, and a contact email. There's an optional MCP Registry name and a
  "supports remote connections" box.
- **Cost:** free, reviewed within 2 weeks; or a $39 one-time fee for review
  within 24 hours. Free is enough.
- **We have:** everything it asks for.
- **Owner's step:** publish to the MCP Registry, then fill in the form with
  `dev.binventory/binventory`.

## Smithery

[Shutdown notice](https://www.smithery.ai/servers/new).

- **Status:** Smithery is now part of Arcade. Its accounts, API and CLI shut
  down on 2026-10-31. What remains is a public directory with "a curated set of
  verified servers". Its publishing docs now return 404, so older guides that
  use `smithery.ai/new` or `smithery mcp publish` no longer apply.
- **Unverified:** how a server gets into the curated set.
- **Owner's step:** none, unless you want to ask Arcade.

## Cursor

[Plugins](https://cursor.com/docs/plugins),
[publish page](https://cursor.com/marketplace/publish),
[publisher terms](https://cursor.com/marketplace-publisher-terms). Cursor's
documentation now calls the product Grok Build.

- **Requires:** an open-source plugin in a public Git repository, with a root
  `plugin.json` (the Agent Plugins standard) or `.cursor-plugin/plugin.json`.
  Every plugin is reviewed by hand.
- **We have:** a standard plugin in [`plugins/binventory`](../plugins/binventory),
  valid against the Agent Plugins 1.0.0 schemas, under Apache-2.0.
- **Missing:** a test in Cursor itself. Copy the folder to
  `~/.cursor/plugins/local/binventory` and reload.
- **Unverified:** the fields on the application form, and whether it accepts a
  plugin in a subfolder. The page needs a sign-in.
- **Owner's step:** test it, then sign in at the publish page and apply.

[cursor.directory](https://cursor.directory) is a separate, community-run list.
**Unverified:** its requirements; the site blocks automated reading.

## Claude directory

[Submit a connector](https://claude.com/docs/connectors/building/submission),
[review criteria](https://claude.com/docs/connectors/building/review-criteria),
[submit a plugin](https://claude.com/docs/plugins/submit). Connectors and
plugins are separate submissions through the
[developer portal](https://claude.ai/directory/manage).

- **Connector requires:** a remote HTTPS server; OAuth 2.0 for tools that act on
  a user's account; a `title` and a `readOnlyHint` or `destructiveHint` on every
  tool; documentation, privacy policy, support contact and icon; a paid Claude
  plan to submit from.
- **We have:** the server and documentation.
- **Missing:**
  - **OAuth.** We support a bearer token or no account. Users can enter a token
    in a custom connector, but the requirements ask for OAuth. Whether a
    keyless-only listing would be accepted is unverified.
  - A **privacy policy** page and a support contact.
  - A check that every tool has the title and hint.
- **Plugin requires:** a public GitHub repository, a README and a license, and
  passing the portal's validation.
- **Plugin status:** `claude plugin validate --strict` passes. With
  `--profile directory` it warns about two gaps: no `privacyPolicyUrl`, and no
  square PNG icon of at least 512 px.
- **Owner's step:** publish a privacy policy, add its URL and an icon to the
  plugin, then submit the plugin from path `plugins/binventory`. Submit the
  connector after OAuth ships.

Neither is needed to use Binventory in Claude: users can add the URL as a
custom connector or install the plugin from this repo today.

## ChatGPT and Codex plugin directory

[Submission docs](https://developers.openai.com/plugins/deploy/submission). Not
in the original list, noted because the plugin here also installs in Codex.

- **Missing:** public submissions don't support fixed bearer tokens, so accounts
  would need OAuth. Privacy policy, terms and support URLs are also required,
  as is a verified developer identity.
