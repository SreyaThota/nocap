# Production preparation

The host-independent overlay and the launch runbook are in [docs/DEPLOY.md](../docs/DEPLOY.md).
Use `scripts/production-compose.sh` for production Compose commands; it refuses missing or
placeholder secrets before passing through to Docker Compose.
