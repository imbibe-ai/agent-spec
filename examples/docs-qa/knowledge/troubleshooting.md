# Troubleshooting

If `orbit sync` fails with error E401, your access token has expired. Run `orbit login` to get a new token.

Error E429 means the workspace is rate limited. Orbit retries automatically three times with exponential backoff before giving up.

Run any command with `--verbose` to print the HTTP requests Orbit makes, which helps when reporting a bug.
