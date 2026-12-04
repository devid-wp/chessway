# Infrastructure

Reserved for deployment and operations assets that don't belong to a single
app, such as reverse-proxy config, production Compose overrides, database init
scripts and backup tooling.

It's empty on purpose for now. Local development is native (see the root `README.md`). The
optional containerised stack lives in the root `docker-compose.yml`. Each app's Dockerfile sits next to its code
(`backend/Dockerfile`, `frontend/Dockerfile`), which keeps each build context small.
