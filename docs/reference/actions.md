# Actions reference

An action is one thing that a state does to a container, for example sending an Access-Request. This page lists every action, the parameters of each action, and what happens when an action fails.

## How radenv runs actions

A state lists the actions under `host`, below the service name of the container that runs the actions. radenv runs the actions on the container of the service. The container name is `<project>-<container_name>` when the environment sets `container_name` on the service, and `<project>-<service>-1` when the environment does not set `container_name`. For example, the service `radius-client` of the project `pass-code-rule-use-files` runs in the container `pass-code-rule-use-files-radius-client-1`. For a service with several containers, radenv runs the actions on the first container, `<project>-<service>-1`.

radenv runs the actions one at a time, in the order of the test file. radenv starts the next action when the previous action returns. Some actions return before the work of the action finishes, for example `access_request`, and `command` with `detach: true`.

When an action fails, radenv stops the test with exit code 3. The other tests of the run carry on.

radenv checks the parameters of each action when radenv loads the test file. An unknown action, a parameter that the action does not accept, or a missing parameter stops radenv with exit code 3. A parameter with a default is optional. Every other parameter is required.

## Actions

Action names that share a heading are aliases.

### `access_request`, `radius_request`

Sends one Access-Request with `radtest`, from the container of the state to the service that `target` names.

| Parameter | Description |
|-----------|-------------|
| `target` | The service that receives the request, for example `freeradius`. |
| `secret` | The shared secret of the client. |
| `username` | The `User-Name` of the request. |
| `password` | The `User-Password` of the request. |

The container of the state must have `bash` and `radtest`. In the sample environments, the `radius-client` service installs `freeradius-utils`, which holds `radtest`.

radenv sends the request to the address of the target on a network that the two containers share. When the containers do not share a network, radenv sends the request to the container name of the target.

Because `radtest` runs in the background, the state carries on while `radtest` waits for the reply. When `radtest` finishes, radenv adds the event `access_request_reply` to the test, with the type of the reply in `msg`. See [the events reference](events.md#access_request_reply). A request without a reply does not fail the action.

### `command`, `run_command`, `execute_command`

Runs a command with `bash -c` in the container of the state.

| Parameter | Default | Description |
|-----------|---------|-------------|
| `command` | none | The command. |
| `detach` | `false` | With `true`, runs the command in the background. |

Before the command runs, radenv replaces each `${<service>}` in the command with the container name of the service. For example, in the project `pass-code-rule-use-files`, `${freeradius}` becomes `pass-code-rule-use-files-freeradius-1`. When the environment sets `container_name` on the service `freeradius`, `${freeradius}` becomes `pass-code-rule-use-files-<container_name>`. radenv replaces every `${name}` whose name holds only letters, digits, `_`, and `-`, including a shell variable such as `${HOME}`. Write a shell variable without braces, for example `$HOME`.

Without `detach`, the action waits for the command to finish. A command that exits with a code other than 0 fails the action, and radenv stops the test with exit code 3.

With `detach: true`, the action returns when the command starts. radenv writes the output of the command to `<log-dir>/<container>.commands.log`. When the command exits with a code other than 0 before the last state ends, radenv stops the test with exit code 1.

### `code`

Runs a block of Python as the body of a function, on the machine that runs radenv. The block does not run in a container.

| Parameter | Description |
|-----------|-------------|
| `block` | The Python code. |

The block can use the names below:

| Name | Value |
|------|-------|
| `source` | The container name of the service that the state lists the action under. |
| `logger` | The logger of the test. |

An exception from the block fails the action. The example below, from `tests/pass-code-action.yml`, sends an Access-Request with `docker exec`:

```
      - code:
          block: |
            from python_on_whales import docker

            logger.info("Executing custom access_request action via code block")

            command = f"echo testpass | radtest testuser testpass freeradius 0 testing123 || true"

            docker.execute(source, ["bash", "-c", command], detach=True)
```

### `packet_loss`

Drops a percentage of the packets that the container sends on an interface. The action runs `tc qdisc replace dev <interface> root netem loss <loss>%` in the container.

| Parameter | Description |
|-----------|-------------|
| `interface` | The network interface in the container, for example `eth0`. |
| `loss` | The percentage of packets to drop, for example `100`. |

When `tc` cannot apply the packet loss, the action fails, and radenv stops the test with exit code 3. The container must have `tc`. In the sample environments, the script `data/freeradius/env-setup.sh` installs `iproute2`, which holds `tc`. The sample environments also give every service the `NET_ADMIN` and `SYS_PTRACE` capabilities.

Send a request to a container before a `packet_loss` action on the container. In the sample environments, a client that has not reached the container before the packet loss starts does not reach the container after the packet loss starts.

### `disconnect`, `network_disconnect`

Disconnects the container from a network.

| Parameter | Description |
|-----------|-------------|
| `network` | The network, for example `default`. |

radenv looks for the network of the environment first. For example, `default` in the project `pass-code-rule-use-files` names the Docker network `pass-code-rule-use-files_default`. When the environment has no network of that name, radenv uses the name as a Docker network name. The action fails when the container is not connected to the network.

### `reconnect`, `network_reconnect`

Connects the container to a network again.

| Parameter | Description |
|-----------|-------------|
| `network` | The network, for example `default`. |

radenv restores the aliases that the container had before `disconnect`, and any fixed IPv4 address that the environment gives the container. Without the aliases, other containers cannot reach the container by the service name. radenv finds the network in the same way as `disconnect`.
