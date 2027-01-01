# Syncing

`orbit sync` uploads changed files in the current folder to the active workspace. Files listed in `.orbitignore` are skipped.

Sync is incremental: Orbit compares content hashes and uploads only files that changed since the last sync.

Use `orbit sync --dry-run` to see what would be uploaded without uploading anything.
