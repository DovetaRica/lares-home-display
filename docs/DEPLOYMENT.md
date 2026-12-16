# Deployment and migration

## Local server

Install the package, configure .env and entities.local.yaml, then:

```sh
python -m lares_display --host 127.0.0.1 --port 8090
```

The default output folder is output/ and the normalized last-state cache lives in
runtime/. Both must be writable and persistent. A restart retains offline data;
fresh HA data clears stale state. The normal image/render time is not a live clock.

Configure fonts as absolute paths for service deployments. Without custom fonts,
English works using Pillow's packaged font. Chinese needs a Chinese glyph font.
Configure the display timezone; UTC is the portable default.

## NAS / Linux Docker

Copy .env.example to .env and the entity example to config/entities.local.yaml.
Fill private HA settings locally. Then:

```sh
docker compose -f compose.example.yaml up -d --build
docker compose -f compose.example.yaml logs --tail 50
```

The application runs as a non-root user and exposes port 8090. Named volumes retain
output/runtime data; configuration is mounted read-only. No Wi-Fi/OTA password or
legacy newspaper data is copied into the image. The root .dockerignore is an
allowlist so local secrets and fonts stay out of the build context.

Font options: mount a font directory read-only at /fonts and set the two font env
variables to /fonts/regular.ttf and /fonts/bold.ttf. Do not reuse host-specific paths
from a local .env inside a Linux container. Similarly use the container's local
mapping path /app/config/entities.local.yaml for LARES_ENTITIES.

Docker configuration is supplied but was not executed on the development host.
The HA token is a runtime environment secret, not a build argument. The API
defaults to no token on a trusted local connection; LARES_API_TOKEN enables bearer
authentication. For broader access, terminate HTTPS at an existing proxy.

Alternatively, set `HA_TOKEN_FILE` to a private mounted UTF-8 token file. An
explicit `HA_TOKEN` takes precedence. Keep that file outside source exports,
readable only by the service account. The service never logs token contents.
Room presence bindings can use `any: [{entity: binary_sensor.example_a},
{entity: binary_sensor.example_b}]`: any occupied sensor means occupied; all clear
means clear; missing readings remain unknown.

Compose binds to loopback by default. For physical displays, configure a restricted LAN endpoint and protect access to the manifest and frames.
