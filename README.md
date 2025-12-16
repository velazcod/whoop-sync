# whoop-sync

A Python library to sync WHOOP health data locally and expose it via MCP (Model Context Protocol) for AI assistants.

## Overview

`whoop-sync` pulls your WHOOP data via the official API, stores it in a local SQLite database, and provides an MCP server for AI assistants like Claude to query your health metrics.

## Features

- **OAuth 2.0 Authentication** - Seamless browser-based login with automatic callback capture
- **Local SQLite Storage** - Your health data stays on your machine
- **Multi-Profile Support** - Manage multiple WHOOP accounts
- **MCP Server** - Query your health data from Claude Desktop or other MCP-compatible assistants
- **CLI Tools** - Simple commands for syncing and managing data

## Installation

```bash
pip install whoop-sync
```

With MCP server support:

```bash
pip install whoop-sync[mcp]
```

## Prerequisites

1. Register an app at the [WHOOP Developer Portal](https://developer.whoop.com/)
2. Set redirect URI to `http://localhost:8338/callback`
3. Enable all required scopes: `read:profile`, `read:body_measurement`, `read:cycles`, `read:recovery`, `read:sleep`, `read:workout`, `offline`

## Quick Start

### Authentication

```bash
# Login with your WHOOP developer credentials
whoop-sync login --client-id YOUR_CLIENT_ID --client-secret YOUR_CLIENT_SECRET
```

### Sync Data

```bash
# Sync last 7 days
whoop-sync sync --last-days 7

# Sync specific date range
whoop-sync sync --start-date 2024-01-01 --end-date 2024-12-31

# Sync specific metrics only
whoop-sync sync --last-days 30 --metrics sleep,recovery
```

### Check Status

```bash
whoop-sync status
```

## MCP Server (Claude Desktop Integration)

Start the MCP server:

```bash
whoop-mcp server
```

Add to your Claude Desktop config (`~/.claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "whoop-health": {
      "command": "whoop-mcp",
      "args": ["server"]
    }
  }
}
```

### Available MCP Tools

| Tool | Description |
|------|-------------|
| `query_health_data` | Execute read-only SQL queries on your health database |
| `get_recovery_summary` | Get recovery scores and HRV for a date range |
| `get_sleep_analysis` | Analyze sleep stages, efficiency, and performance |
| `get_workout_summary` | Summarize workouts with optional sport filtering |
| `get_strain_trends` | View daily strain trends |
| `get_hrv_trends` | Track HRV trends over time |
| `get_database_schema` | Get database schema information |

## Data Types

- **Cycles** - Daily physiological cycles with strain scores
- **Recovery** - Recovery scores, HRV, resting heart rate, SpO2, skin temp
- **Sleep** - Sleep stages, efficiency, performance, respiratory rate
- **Workouts** - Strain, heart rate zones, distance, altitude
- **Profile** - User information
- **Body Measurements** - Height, weight, max heart rate

## Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `WHOOP_SYNC_PROFILE_PATH` | Profile directory path | `~/.whoop-sync/` |
| `WHOOP_CLIENT_ID` | WHOOP OAuth client ID | - |
| `WHOOP_CLIENT_SECRET` | WHOOP OAuth client secret | - |

## Multi-Profile Usage

```bash
# Login to a specific profile
whoop-sync --profile-path ~/profiles/user1 login

# Sync data for that profile
whoop-sync --profile-path ~/profiles/user1 sync --last-days 7

# Start MCP server for that profile
whoop-mcp server --profile-path ~/profiles/user1
```

## Development

```bash
# Install development dependencies
make install-dev

# Run tests
make test

# Lint and format
make lint
make format
```

## License

Apache-2.0

## Acknowledgments

- Built on top of [whoopy](https://github.com/hedgertronic/whoopy) - unofficial WHOOP API client
- Inspired by [garmy](https://github.com/cybrdelic/garmy) - Garmin data sync library
