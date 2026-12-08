# Security policy

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x (pre-release) | yes |

## Boundaries you should know about

- The plugin spawns plain Python scripts (`scripts/`) via the configured `python_path` or the system `python`; the scripts write only into workspace run directories (crash-safe writes go through a sibling `.tmp` file and an atomic replace). No credentials are read, stored, or transmitted anywhere.
- Custom web routes registered by DSH plugins are **not token-gated** by the DSH web server. This plugin registers no web routes of its own; every artifact it produces is a plain text file inside the workspace run directory.

## Reporting a vulnerability

Until the public repository goes live, report privately to the maintainer. Once published, use the GitHub security advisory flow of the repository (link to be added at publication).
