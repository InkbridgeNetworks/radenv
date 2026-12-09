# Write an environment

An environment is a Docker Compose file that describes the containers of a test. This guide shows how to connect a FreeRADIUS container to radenv, how to give FreeRADIUS the subnet of the clients, and how to make radenv wait until FreeRADIUS is ready. The files in `environments/` are working examples, and the snippets below come from `environments/use-files.yml`.

## The variables that radenv sets

The environment file can use the variables below. radenv sets each variable before radenv runs `docker compose`.

| Variable | Value |
|----------|-------|
| `DATA_PATH` | The data directory, from `--data`. |
| `LISTENER_DIR` | The listener directory, from `--listener-dir`. |
| `TEST_LOGGER_CONFIG` | The file name of the `linelog` configuration for the listener type, in `data/freeradius/utils/`: `linelog_socket`, or `linelog_file` with `--use-files`. |
| `COMPOSE_PROJECT_NAME` | The project name of the test, for example `pass-code-rule-use-files`. |
| `TEST_LISTENER` | The file name of the listener of the service. radenv sets `TEST_LISTENER` inside each service that mounts the listener directory. |
| `FREERADIUS_IMAGE` | The FreeRADIUS image. radenv does not set `FREERADIUS_IMAGE`. Set the variable in the shell that runs radenv. |

The sample environments name the FreeRADIUS image as `${FREERADIUS_IMAGE:-freeradius4-radenv/ubuntu24:latest}`. Set `FREERADIUS_IMAGE` to run the same environment against another image.

## Listeners

FreeRADIUS reports events to radenv through listeners in the listener directory. Each service that mounts the listener directory at `/var/run/multi-server/` gets a separate listener, named after the project of the test and the service:

1. By default, each listener is a unix socket, for example `<project>-freeradius.sock`.
2. With `--use-files`, each listener is a file, for example `<project>-freeradius.txt`. Use `--use-files` when the containers cannot reach a unix socket on the host, for example with Docker Desktop on macOS.

radenv passes each service the name of the listener of the service in `TEST_LISTENER`. Because radenv sets `TEST_LISTENER` in a Compose override file, the environment file does not name the listener. radenv writes the override file to `<log-dir>/<test>.compose-override.yml`. radenv tags each event from the listener of a service with `event_source`. See [Event streams](../concepts.md#event-streams).

radenv also keeps one shared listener for the whole test, `<project>.sock` or `<project>.txt`. An event on the shared listener does not carry `event_source`. The shared listener serves `linelog` configurations that name the listener after the project of the test. The sample environments export the project name as `TEST_PROJECT_NAME` for such configurations.

### Connect a FreeRADIUS container to the listener

To connect a FreeRADIUS container to the listener of the container:

1. Mount the listener directory at `/var/run/multi-server/`.
2. Mount the `linelog` configuration for the listener type, `data/freeradius/utils/${TEST_LOGGER_CONFIG}`, as the module `linelog_test_framework`. The module writes to `/var/run/multi-server/$ENV{TEST_LISTENER}`.
3. Enable the module in the entrypoint.

The snippet below, from the `freeradius` service of `environments/use-files.yml`, takes the three steps:

```
    volumes:
    - ${DATA_PATH}/freeradius/utils/${TEST_LOGGER_CONFIG}:/etc/raddb/mods-available/linelog_test_framework
    - ${LISTENER_DIR}/:/var/run/multi-server/
    command: radiusd -X
    restart: unless-stopped
    entrypoint:
    - bash
    - -c
    - |
      apt-get update && \
      source /tmp/env-setup.sh && \
      export TEST_PROJECT_NAME=${COMPOSE_PROJECT_NAME} && \
      ln -sf /etc/raddb/mods-available/json /etc/raddb/mods-enabled/json && \
      ln -sf /etc/raddb/mods-available/sql /etc/raddb/mods-enabled/sql && \
      ln -sf /etc/raddb/mods-available/linelog_test_framework /etc/raddb/mods-enabled/linelog_test_framework && \
      exec /docker-entrypoint.sh "$@"
```

radenv opens a listener only for the services that mount the listener directory. A service that does not report events, for example a database, does not need the mount.

### Write an event from FreeRADIUS

In a FreeRADIUS trigger, call `%linelog_test_framework()` to write an event to the listener:

```
request_sent = %linelog_test_framework("{\"trigger\": \"request_sent\", \"msg\": {\"module\": \"${....:name}\"}}")
```

To write an event from a virtual server, call `%linelog_test_framework()` in a section such as `recv Access-Request`. The sample site `data/freeradius/default/sites-available/default` writes an event for each Access-Request with the values of `User-Name` and `NAS-Port`. `tests/pass-structured-event.yml` checks `msg.user` and `msg.nas_port` of the event:

```
recv Access-Request {
	%linelog_test_framework("{\"trigger\": \"access_request_received\", \"msg\": {\"user\": \"%{User-Name}\", \"nas_port\": %{NAS-Port}}}")
	...
```

[The events reference](../reference/events.md) describes the format of an event line.

## The test subnet

Docker Compose picks a random subnet for each project. Because of that, `clients.conf` cannot name the subnet of the clients in advance. The script `data/freeradius/env-setup.sh` finds the subnet of the container, and exports the subnet as `TEST_SUBNET`. The script also installs `iproute2`, which the `packet_loss` action needs.

To give FreeRADIUS the test subnet:

1. Mount the script into the container.
2. Run `apt-get update`, then source the script in the entrypoint, before FreeRADIUS starts.
3. Read the subnet in `clients.conf` with `ipaddr = $ENV{TEST_SUBNET}`.

The snippet below, from `environments/use-files.yml`, takes steps 1 and 2:

```
    volumes:
    - ${DATA_PATH}/freeradius/env-setup.sh:/tmp/env-setup.sh
    entrypoint:
    - bash
    - -c
    - |
      apt-get update && \
      source /tmp/env-setup.sh && \
      exec /docker-entrypoint.sh "$@"
```

`radenv-setup` writes the script into `data/freeradius/env-setup.sh` of a new working directory. See [`radenv-setup`](../reference/cli.md#radenv-setup).

## Healthchecks

radenv waits until each container with a healthcheck reports healthy, or exits, before radenv runs the first state. Without a healthcheck, the first state can start before FreeRADIUS is ready, and FreeRADIUS does not receive the first request. The wait counts towards `--setup-timeout`.

The sample environments check that FreeRADIUS has bound UDP port 1812 (`0714` in hexadecimal):

```
x-radius-healthcheck: &radius-healthcheck
  # Port 1812 (0x0714) is bound once the modules are loaded.  A RADIUS
  # request would fire the triggers that the tests count.
  test: ["CMD-SHELL", "grep -qs ':0714 ' /proc/net/udp /proc/net/udp6"]
  interval: 2s
  timeout: 5s
  retries: 10
  start_period: 30s
```

Each FreeRADIUS service then uses the anchor:

```
    healthcheck: *radius-healthcheck
```

Do not use a request to FreeRADIUS, such as Status-Server, as a healthcheck. A request fires the triggers whose events the tests count, and radenv counts an event that arrives during setup towards the first state.

## Crashes and restarts

radenv stops a test with exit code 1 when a container exits with a code other than 0, or when a container starts a second time. A restart policy such as `restart: unless-stopped` hides the exit of a container. Because of that, radenv treats a second start as a failure. A container that exits with code 0 is not a failure, because FreeRADIUS exits with code 0 when a load generator (`proto_load`) finishes.

## Let tests run at the same time

radenv runs every test against the environment at the same time, each test in a separate Docker Compose project. Compose names the containers and the default network after the project, for example `pass-code-rule-use-files-freeradius-1`, so the tests do not collide. Two settings give every project the same resource, and the tests then collide:

1. A network with a fixed `name`, for example `networks: default: name: test_network`. Every test joins the same network.
2. A published host port, for example `ports: ["1812:1812/udp"]`. Only one container can bind the port.

Leave these settings out of an environment that several tests share.

Because Docker refuses a second container with the same name, radenv adds the project name as a prefix to each `container_name`. For example, `container_name: custom-fr` becomes `pass-code-rule-use-files-custom-fr`. radenv also adds `custom-fr` as a network alias of the service, on each network of the service, so that the other containers of the test reach the service as `custom-fr`. A service with `network_mode` has no networks of its own. radenv does not add an alias to that service. Because the container name changes, a script on the host must run `docker exec pass-code-rule-use-files-custom-fr` instead of `docker exec custom-fr`. The actions, the `${<service>}` expansion in `command`, and the `container` key of `event_source` use the new container name. radenv writes the new container names and the aliases to `<log-dir>/<test>.compose-override.yml`.

## Run the tests against the environment

Pass the environment file to `radenv` with `--compose`:

```
radenv --compose environments/use-files.yml -t tests/pass-builtin-rules.yml
```

[Write and run your first test](../tutorial.md) walks through a full run.
