# etcd upgrade example

A rolling upgrade of a 3-node etcd cluster from 3.5 to 3.6, using the
[upgrader container](../README.md) and the stock `basic_test`.

The cluster, clients and health checker are the ones from the
[Docker Compose tutorial](https://antithesis.com/docs/getting_started/tutorials/docker_compose/).
Build `etcd-client:v1` and `etcd-health-checker:v1` by following it.

Status: ran in Antithesis on 2026-12-07 (30 minutes, `basic_test`), with the
upgrader image built from `../Dockerfile`. Nodes went from 3.5.21 to 3.6.1,
`Container upgraded` passed 2.1k times with no failures, and
`All eligible containers have been upgraded` passed. See Known failure below.

## What differs from the tutorial

- `docker-compose.upgrade.yaml` - version B, the three etcd images on 3.6
- `upgrader` service in `docker-compose.yaml`
- A named volume per etcd node. An upgrade replaces the container, so the data
  dir has to live outside it.
- `Dockerfile.config` copies both compose files

## Run it

Replace `$TENANT_NAME` with your tenant's name.

```sh
REGISTRY=us-central1-docker.pkg.dev/molten-verve-216720/$TENANT_NAME-repository

# The upgrader image
docker build -t $REGISTRY/upgrader:latest ..
docker push $REGISTRY/upgrader:latest

# The config image
docker build -f Dockerfile.config -t $REGISTRY/etcd-upgrade-config:v1 .
docker push $REGISTRY/etcd-upgrade-config:v1

snouty launch --launcher basic_test \
  --config-image $REGISTRY/etcd-upgrade-config:v1 \
  --duration 30m \
  --description "etcd 3.5 -> 3.6 rolling upgrade" \
  --param "antithesis.images=docker.io/bitnamilegacy/etcd:3.6"
```

`antithesis.images` is what gets the version B image into the environment: no
service in `docker-compose.yaml` uses it, and the guest cannot pull during the run.

## What to look for

- `All eligible containers have been upgraded` and `Container upgraded` pass
- The upgrader's log shows `Services that change: ['etcd0', 'etcd1', 'etcd2']`
  and three `UPGRADE - <n>` lines per timeline that finishes
- No `failed to upgrade` in the upgrader's log
- The tutorial's client properties still pass
- `No unexpected container exits` fails for the etcd nodes. That is expected with
  these images, see Known failure.

## Known failure

`No unexpected container exits` fails for the etcd nodes: in roughly 1 upgrade in
20 (96 of 2.1k in the 2026-12-07 run), the node exits with code 1 right after it
is recreated.

This is the bitnami image's start script, not the upgrader. When it finds an
existing data dir it starts a temporary etcd to check cluster membership, and
sometimes that etcd is still holding port 2380 when the real one starts:

```
Detected data from previous deployments
Error: context deadline exceeded
/opt/bitnami/scripts/libetcd.sh: line 387: ETCD_ACTIVE_ENDPOINTS: unbound variable
** Starting etcd **
listen tcp 0.0.0.0:2380: bind: address already in use
```

The compose file has no restart policy, so the node should stay down for the rest
of that timeline. The example keeps the tutorial's images and leaves this in: it is
the kind of bug an upgrade test is for. To get a clean run, use the upstream etcd
image or add a restart policy; neither has been tried here.

Traced in one timeline only. Not checked whether the 3.5 image does the same on a
plain restart.

## Notes

- etcd only supports 3.5 -> 3.6 from 3.5.20 or later. `bitnamilegacy/etcd:3.5` is a
  rolling tag (3.5.21 on 2026-12-07); pin a patch version if you need to be sure.
- The cluster stays on cluster version 3.5 until every member runs 3.6, so a mixed
  cluster is expected mid-upgrade.
- Use `podman` if the machine has no docker daemon.
