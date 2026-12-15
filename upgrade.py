"""Rolling upgrade from version A to version B, run from a container.

It drives the guest's podman through the mounted socket.

Version B is version A's compose file plus whatever changes:
override files merged on top (`docker-compose -f A -f override`), variables
the compose file interpolates (`--set APP_VERSION=2.0`), or both. The services
to upgrade are the ones whose resolved config differs between the two.
"""
import argparse
import json
import os
import subprocess
import sys
from time import sleep

from antithesis.assertions import sometimes, unreachable
from antithesis.random import get_random

DEFAULT_BASE_FILE = "/opt/config/docker-compose.yaml"
DEFAULT_UPGRADE_FILE = "/opt/config/docker-compose.upgrade.yaml"

# The roll that triggers an upgrade. Must be 0 so that p=1 fires every tick.
LOCK = 0


# ==============================================================================
# Compose
# ==============================================================================

def compose(files, variables, *args):
    file_args = [arg for f in files for arg in ("-f", f)]
    return subprocess.run(
        ["docker-compose", *file_args, *args],
        env={**os.environ, **variables},
        capture_output=True,
        text=True,
    )


# The compose file(s) the guest started the system from, read back from the
# running project so the path does not have to be repeated.
def running_compose_files():
    listing = compose([], {}, "ls", "--all", "--format", "json")
    if listing.returncode == 0:
        project_name = os.environ.get("COMPOSE_PROJECT_NAME")
        for project in json.loads(listing.stdout or "[]"):
            if project.get("Name") == project_name and project.get("ConfigFiles"):
                return project["ConfigFiles"].split(",")
    print(f"Could not read the running project's compose files, assuming {DEFAULT_BASE_FILE}: {listing.stderr}")
    return [DEFAULT_BASE_FILE]


# service name -> hash of its resolved config
def service_hashes(files, variables):
    result = compose(files, variables, "config", "--hash", "*")
    if result.returncode != 0:
        sys.exit(f"docker-compose could not resolve {files}: {result.stderr}")
    return dict(line.split() for line in result.stdout.splitlines() if line.strip())


def changed_services(base_files, upgrade_files, variables):
    before = service_hashes(base_files, {})
    after = service_hashes(base_files + upgrade_files, variables)
    return [service for service in after if before.get(service) != after[service]]


# `kill` and NOT `stop`: stopping a container the fault injector has paused
# fails. Kill by container id, so container_name need not match the service.
def kill(base_files, service):
    ids = compose(base_files, {}, "ps", "--all", "-q", service).stdout.split()
    # Fall back to the service name, which is right when container_name matches.
    subprocess.run(["docker", "kill", *(ids or [service])])


# ==============================================================================
# Upgrade loop
# ==============================================================================

# p: an upgrade event happens on ~1/p of the 5 second ticks
# delay: seconds to wait before the first upgrade can happen
def upgrade(base_files, upgrade_files, variables, services, p, delay):
    # depends_on only orders container start. The delay is what lets the system
    # come up and do some work on version A first.
    print(f"Waiting {delay}s before the first upgrade")
    sleep(delay)
    cur_step = 0
    max_step = len(services)
    while True:
        all_upgraded = cur_step == max_step
        sometimes(all_upgraded, "All eligible containers have been upgraded", {"containers": services})
        if all_upgraded:
            print("All eligible containers have been upgraded")
            return

        if get_random() % p == LOCK:
            service = services[cur_step]
            print(f"UPGRADE - {cur_step}")
            kill(base_files, service)
            # --no-deps: recreate only this service, not what it depends on.
            start = compose(base_files + upgrade_files, variables, "up", "-d", "--no-deps", service)
            upgraded = start.returncode == 0
            sometimes(upgraded, "Container upgraded", {"container": service})
            if upgraded:
                print(f"{service} has been upgraded")
            else:
                print(f"{service} failed to upgrade: {start.stderr}")
            # A failed upgrade still advances.
            # TODO: retry failed upgrades instead of skipping them.
            cur_step += 1
        sleep(5)
        print(f"Upgrade is at {cur_step} of {max_step}")


def main():
    print("Rolling Updates are turned ON")
    parser = argparse.ArgumentParser()
    parser.add_argument("-f", "--file", action="append", default=[], help=f"Override file merged over the running compose file to get version B. Repeatable. Default: {DEFAULT_UPGRADE_FILE}, if it exists")
    parser.add_argument("-s", "--set", action="append", default=[], metavar="NAME=VALUE", help="Compose variable to set for version B. Repeatable")
    parser.add_argument("-o", "--order", nargs="+", help="Services to upgrade, in order. Default: every service that changes, by name")
    parser.add_argument("-b", "--base", action="append", default=[], help="Compose file of version A. Default: the running project's")
    parser.add_argument("-p", "--probability", type=int, default=10, help="Probability an upgrade event happens ~1/<p>")
    parser.add_argument("-d", "--delay", type=int, default=0, help="Seconds to wait before the first upgrade can happen")
    args = parser.parse_args()

    base_files = args.base or running_compose_files()
    upgrade_files = args.file or ([DEFAULT_UPGRADE_FILE] if os.path.exists(DEFAULT_UPGRADE_FILE) else [])
    variables = dict(assignment.split("=", 1) for assignment in args.set)
    print(f"Version A: {base_files}. Version B adds files {upgrade_files} and variables {variables}")

    changed = changed_services(base_files, upgrade_files, variables)
    services = args.order or changed
    print(f"Services that change: {changed}. Upgrading, in order: {services}")
    if not services:
        unreachable("Upgrader found no service to upgrade", {"base": base_files, "files": upgrade_files})
        sys.exit("Nothing to upgrade: version B resolves to the same config as version A")

    upgrade(base_files, upgrade_files, variables, services, args.probability, args.delay)


if __name__ == "__main__":
    main()
