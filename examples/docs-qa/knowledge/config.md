# Configuration

Orbit reads its settings from `~/.orbit/config.toml`. The `ORBIT_CONFIG` environment variable points Orbit at a different file.

Profiles let one machine talk to several workspaces. Create one with `orbit profile add <name>` and switch with `orbit profile use <name>`.

The default request timeout is 30 seconds. Change it with the `timeout` key in the `[network]` table of the configuration file.
