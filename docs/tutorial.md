# Write and run your first test

This tutorial installs radenv, builds the FreeRADIUS image, runs a sample test against a sample environment, and reads the results. Then the tutorial runs a test that fails, to show how radenv reports a failure.

## Before you start

You need the items below:

1. Docker, with Docker Compose.
2. Python 3.11 or later.
3. A clone of the FreeRADIUS server repository, to build the FreeRADIUS image.
4. A shell on Linux or macOS.

## Step 1: Install radenv

The sample tests, environments, and data are part of the radenv repository. Install radenv from source, so that you have the samples:

1. Clone the radenv repository from https://github.com/InkbridgeNetworks/radenv, and change to the clone.
2. Run `make configure`. The command creates a Python virtual environment in `.venv`, and installs the dependencies of radenv.
3. Run `source .venv/bin/activate` to activate the virtual environment.

Run every later command of the tutorial from the root of the clone.

## Step 2: Build the FreeRADIUS image

The sample environments run FreeRADIUS from the image `freeradius4-radenv/ubuntu24:latest`. To build the image:

1. Change to the clone of the FreeRADIUS server repository.
2. Run `make docker.radenv.ubuntu24`.
3. Change back to the clone of radenv.

## Step 3: Read the environment

An environment is a Docker Compose file. The tutorial uses `environments/use-files.yml`, which defines three services:

| Service | Role |
|---------|------|
| `mariadb` | A database for the `sql` module of FreeRADIUS. |
| `freeradius` | The FreeRADIUS server under test. |
| `radius-client` | A client container with `radtest`, which sends requests to `freeradius`. |

The `freeradius` service mounts the listener directory, and loads the module `linelog_test_framework`. FreeRADIUS reports each event to radenv through `linelog_test_framework`. [Write an environment](howto/write-an-environment.md) explains each part of the service.

## Step 4: Read the test

A test is a YAML file that lists states. Open `tests/pass-builtin-rules.yml`. The first state sends one Access-Request from `radius-client` to `freeradius`:

```
- name: state_1
  description: Basic access-request test
  host:
    radius-client:
      actions:
      - access_request:
          target: freeradius
          secret: testing123
          username: testuser
          password: testpass
  verify:
    timeout: 15
    check_order: unordered
    checks:
    - name: request_sent
      qualifiers:
        trigger: request_sent
      conditions:
        msg:
          all:
            pattern: (\w+) request sent.*
            range:
              minimum: 4
              maximum: 10
```

The check `request_sent` works in three parts:

1. The qualifier `trigger: request_sent` selects every event whose trigger is `request_sent`.
2. The condition on `msg` requires each selected event to match `(\w+) request sent.*`, and to hold a number between 4 and 10.
3. Because the check has no `count`, the check needs at least one selected event.

The sample `sql` module reports the event as the line `request_sent sql request sent: 5`. radenv turns the line into the event `{"trigger": "request_sent", "msg": "sql request sent: 5"}`. The `range` rule reads the number after the colon, `5`.

The second state drops every packet that `freeradius` sends, then sends another request:

```
- name: state_2
  description: Introduce 100% packet loss on the radius server
  host:
    freeradius:
      actions:
      - packet_loss:
          interface: eth0
          loss: 100
    radius-client:
      actions:
      - access_request:
          target: freeradius
          secret: testing123
          username: testuser
          password: testpass
  verify:
    timeout: 15
    timeout_mode: window
    check_order: unordered
    checks:
    - name: request_complete
      qualifiers:
        trigger: request_complete
      count: 0
```

Because the check `request_complete` has `count: 0`, the check fails when any `request_complete` event arrives. `timeout_mode: window` keeps the state open for all 15 seconds, and every event that arrives in that time counts towards the state. [When a state ends](concepts.md#when-a-state-ends) explains the two timeout modes.

## Step 5: Run the test

Run the test with the command below:

```
python3 -m radenv.multi_server_test -v --use-files --listener-dir "$PWD/listener" \
    --compose environments/use-files.yml -t tests/pass-builtin-rules.yml
```

`python3 -m radenv.multi_server_test` is the `radenv` command of a source checkout. The arguments do the things below:

| Argument | Effect |
|----------|--------|
| `-v` | Lists the events of each check below the check. |
| `--use-files` | Reads the events from a file in the listener directory, instead of from a unix socket. |
| `--listener-dir "$PWD/listener"` | Puts the listener file in `listener/`, beside `data/`. |
| `--compose environments/use-files.yml` | Runs the test against the sample environment. |
| `-t tests/pass-builtin-rules.yml` | Runs the sample test. |

`--use-files` is needed on macOS, because the containers of Docker Desktop on macOS cannot reach a unix socket on the host. A file in a mounted directory works on both Linux and macOS.

`--listener-dir` names a directory that you can write to, and that Docker can mount into the containers. radenv creates the directory, and stops before the test starts when radenv cannot create the directory. Because Docker already mounts the files of `data/` into the containers, Docker can also mount a directory beside `data/`.

radenv builds the image of `radius-client`, starts the containers, and waits until `freeradius` reports healthy. radenv then runs the two states, and removes the containers.

## Step 6: Read the results

radenv prints how each state ended, then the result of each check of the state. With `-v`, radenv also lists the events of each check. The output of `state_1` looks like the text below:

```
State state_1 ended after 0.4 seconds, when every check settled
pass-builtin-rules-use-files, state state_1: 2 of 2 checks passed
    request_sent: passed, 1 event
        event: {"trigger": "request_sent", "msg": "sql request sent: 5", "event_source": {"service": "freeradius", "container": "pass-builtin-rules-use-files-freeradius-1"}}
    request_complete: passed, 1 event
        event: {"trigger": "request_complete", "msg": "sql request complete.", "event_source": {"service": "freeradius", "container": "pass-builtin-rules-use-files-freeradius-1"}}
```

Because a `bound` state ends when every check of the state settles, `state_1` ends as soon as both checks pass. `state_2` is a `window` state, and runs for the whole of `verify.timeout`.

The name `pass-builtin-rules-use-files` is the name of the test: the name of the test file, then the name of the environment file.

radenv also writes the results as Test Anything Protocol (TAP) to `logs/pass-builtin-rules-use-files.tap`. For a test that passes, the file holds the text below:

```
TAP version 14
1..2
# Subtest: state_1
    1..2
    ok 1 - request_sent
    ok 2 - request_complete
ok 1 - state_1
# Subtest: state_2
    1..1
    ok 1 - request_complete
ok 2 - state_2
```

Each state is a subtest, and each check is one test point in the subtest.

Finally, read the exit code of radenv:

```
echo $?
```

The exit code is 0 when every check passed. [The command-line reference](reference/cli.md#exit-codes) lists the other exit codes.

## Step 7: Read a failure

Run `tests/fail-out-of-range.yml`, which requires `msg` to hold a number between 6 and 10:

```
python3 -m radenv.multi_server_test -v --use-files --listener-dir "$PWD/listener" \
    --compose environments/use-files.yml -t tests/fail-out-of-range.yml
```

Because FreeRADIUS reports `sql request sent: 5`, the check `request_sent` fails. When one `request_sent` event arrives, the result of the state looks like the text below:

```
fail-out-of-range-use-files, state state_1: 1 of 2 checks passed
    request_sent: failed, 1 event
        msg: range 6 to 10
            received: sql request sent: 5
        event: {"trigger": "request_sent", "msg": "sql request sent: 5", "event_source": {"service": "freeradius", "container": "fail-out-of-range-use-files-freeradius-1"}}
    request_complete: passed, 1 event
        event: {"trigger": "request_complete", "msg": "sql request complete.", "event_source": {"service": "freeradius", "container": "fail-out-of-range-use-files-freeradius-1"}}
```

The failed check names the path, the rule, and the value that the event held. `logs/fail-out-of-range-use-files.tap` carries the same facts in a YAML block below the failed test point:

```
TAP version 14
1..1
# Subtest: state_1
    1..2
    not ok 1 - request_sent
      ---
      count:
        minimum: 1
        received: 1
      failures:
      - reason: 'msg: range 6 to 10'
        received:
        - 'sql request sent: 5'
      ...
    ok 2 - request_complete
not ok 1 - state_1
```

The failure list holds one entry for each event that failed the condition. The exit code of radenv is 1, because a check failed.

## Next steps

1. Copy `tests/pass-builtin-rules.yml`, and change the checks to test your own FreeRADIUS configuration. [The test file reference](reference/test-file.md) lists every key.
2. Write an environment for your own servers with [Write an environment](howto/write-an-environment.md).
3. Read [How radenv tests a server](concepts.md) to understand states, checks, and timeouts.
