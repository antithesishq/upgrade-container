# Upgrader container

Runs a rolling upgrade inside an Antithesis test, from a container. The container
mounts the guest's podman socket and upgrades its sibling containers one by one
from version A to version B. It works with the stock `basic_test`.

Status: ran in Antithesis on compose 5.4.0. The kill-and-recreate loop, the
override-file interface and `--set` ran from a Nix-built container (2026-12-02 and
2026-12-04). The image built from `Dockerfile` ran with an override file on
2026-12-07 (`etcd_example/`). Not yet run with a fault that pauses containers.

## Describing version B

`docker-compose.yaml` describes version A. Version B is that file plus your changes,
and the upgrader upgrades every service whose resolved config differs. Two ways to
state the changes, which can be combined:

**Override file.** Add `docker-compose.upgrade.yaml` next to `docker-compose.yaml`
with only the services and keys that change. It is merged the way
`docker-compose -f docker-compose.yaml -f docker-compose.upgrade.yaml` merges, so it
can change anything: image, environment, command, volumes.

```yaml
services:
  node-1:
    image: myapp:2.0
```

**Variables.** Interpolate a variable with version A as its default, and give the
upgrader version B's value. No second file.

```yaml
services:
  node-1:
    image: myapp:${APP_VERSION:-1.0}
  upgrader:
    command: ["--set", "APP_VERSION=2.0"]
```

## Files

- `Dockerfile` - the upgrader image
- `upgrade.py` - the upgrade loop, with Antithesis SDK assertions
- `docker-compose.yaml` / `docker-compose.upgrade.yaml` - example of the mounts and
  of an override file
- `etcd_example/` - a full example: the tutorial's etcd cluster upgraded from 3.5
  to 3.6

## Build

```sh
docker build -t upgrader:latest .
```

Push it along with your images. The version B images must be pushed too:
the guest cannot pull them during the run.

## Assertions

- `All eligible containers have been upgraded` (sometimes) - the upgrade finished
- `Container upgraded` (sometimes) - at least one `docker-compose up` succeeded

## Options

All optional, passed as the upgrader's `command`.

- `--file` - override file for version B, repeatable. Default:
  `/opt/config/docker-compose.upgrade.yaml` if it exists
- `--set NAME=VALUE` - compose variable for version B, repeatable
- `--order` - services to upgrade, in order. Default: every service that changes,
  by name
- `--base` - version A's compose file. Default: read from the running project
- `-p` - an upgrade happens on ~1/p of the 5 second ticks (default 10)
- `--delay` - seconds before the first upgrade can happen (default 0). Set it
  longer than your system takes to start, so version A does real work first.

## Constraints

- Give `upgrader` a `depends_on` on every other service so it starts last.
  `depends_on` only orders startup, it does not wait for readiness; use `--delay`
  for that.
- Do not change the `upgrader` service itself in version B.
- The compose files must be in the config image, at `/opt/config`.
- If the fault injector kills the upgrader, it restarts from step 0 and kills the
  already upgraded containers again. That is a harmless restart on version B, but
  exclude the upgrader from faults if it matters.

## TODO

- Upgrade-then-downgrade variant.
- Retry a failed upgrade instead of skipping to the next service.
