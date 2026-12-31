# Binventory plugin

Lets your agent keep track of what's in your home and where it is, using
[Binventory](https://binventory.dev). The plugin connects the Binventory MCP
server at `https://app.binventory.dev/mcp` and adds two skills:

- **set-up-inventory**: build an inventory from photos or a CSV
- **audit-inventory**: find duplicates, unplaced things and missing details

## Install in Claude Code

```
claude plugin marketplace add downtime-industries/binventory
claude plugin install binventory@binventory
```

## Install in Codex

```
codex plugin marketplace add downtime-industries/binventory
```

Then install Binventory from the Plugins Directory in the ChatGPT desktop app.

## With or without an account

The plugin sends no credentials, so it works with no account: the agent starts
an inventory and gives you a link to keep it. An inventory nobody claims is
capped and deleted after 7 days.

To use the inventory in your own account (the free plan includes this), ask the
agent to sign in to Binventory, or choose the server under `/mcp` in Claude
Code and authenticate. You approve it in your browser.

For a client that can't sign in, create a token on the app's "agent access"
page and add the server yourself:

```
claude mcp add --scope user --transport http binventory https://app.binventory.dev/mcp \
  --header "Authorization: Bearer YOUR_TOKEN"
```

Claude Code matches servers by address, so this entry replaces the plugin's
and the skills use it. The plugin has no token setting of its own because an
unset one would send a broken header.

For Codex, add the server yourself instead of installing the plugin. Set
`BINVENTORY_TOKEN` in your environment and put this in `~/.codex/config.toml`:

```toml
[mcp_servers.binventory]
url = "https://app.binventory.dev/mcp"
bearer_token_env_var = "BINVENTORY_TOKEN"
```

## What it sends

The item names, places and details your agent records go to Binventory. If you
self-host, point the server address at your own install instead.

See the [privacy policy](https://binventory.dev/docs/privacy). Questions: privacy@tippybits.com.
