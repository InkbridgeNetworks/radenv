# Migrate from radenv 1

radenv 2 does not run test files in the radenv 1 format. A radenv 1 test file lists `states` as a map and verifies `triggers`. When radenv 2 loads a radenv 1 test file, radenv 2 stops with exit code 3.

This guide shows what changes when you run radenv 2. The guide also shows how to rewrite radenv 1 test files with `radenv-migrate`, including test files that are Jinja templates. [CHANGELOG.md](../../CHANGELOG.md) lists every change.

The FreeRADIUS configurations do not need to change. radenv 2 still reads event lines in the radenv 1 format. See [The radenv 1 line format](../reference/events.md#the-radenv-1-line-format).

## Install radenv 2

1. Install Python 3.11 or later. radenv 1 needed Python 3.10 or later.
2. Install radenv 2 from https://pypi.inkbridge.io/radenv, or from a source checkout. See the [README](../../README.md#install).
3. If you run radenv from a source checkout, run `python3 -m radenv.multi_server_test` instead of `python3 -m src.multi_server_test`. `make test-framework --` needs no change.

## What changes in an environment

Most radenv 1 environments run under radenv 2 without changes. A radenv 1 environment runs under radenv 2 when the `linelog` configuration of the environment writes to `$ENV{TEST_PROJECT_NAME}.sock` or `$ENV{TEST_PROJECT_NAME}.txt`. Four changes affect some environments:

1. radenv 2 stops a test with exit code 1 when a container exits with a code other than 0, or when a container starts a second time. A test whose container starts a second time could pass under radenv 1, and the test fails under radenv 2. Fix the cause of the exit code or of the second start.
2. To let tests that share an environment run at the same time, radenv 2 adds the project name as a prefix to each `container_name`. For example, in the project `pass-code-rule-use-files`, `container_name: custom-fr` becomes `pass-code-rule-use-files-custom-fr`. Inside the test, `custom-fr` still resolves as a network alias. A script on the host that runs `docker exec custom-fr` must use the prefixed name. See [Let tests run at the same time](write-an-environment.md#let-tests-run-at-the-same-time).
3. The default listener directory is `multi-test` in the system temporary directory, for example `/tmp/multi-test`, instead of `/var/run/multi-test`. An environment that mounts `${LISTENER_DIR}` needs no change. If an environment mounts `/var/run/multi-test` by name, either mount `${LISTENER_DIR}`, or run radenv with `--listener-dir /var/run/multi-test`.
4. radenv 2 waits for each container with a healthcheck to report healthy before the first state. A radenv 1 environment without healthchecks needs no change.

To tag each event with the service that wrote the event, change the `linelog` configuration to write to `$ENV{TEST_LISTENER}`. See [Listeners](write-an-environment.md#listeners).

## What changes on the command line

| radenv 1 | radenv 2 |
|----------|----------|
| `-v` raises the log level. | `-v` lists the events of each check in the results. `-vv` lists every event of each state. Use `-x` for debug logs. |
| Exit code 2 for an unknown or malformed argument | Exit code 3 for an unknown or malformed argument |
| `--project-name` with several tests gives every test the same project. | Exit code 3 for `--project-name` with several tests |
| `--seed 0` picks a random seed. | `--seed 0` shuffles the states with the seed 0. |
| No Test Anything Protocol (TAP) output | `<log-dir>/<test>.tap` for each test. With `--tap`, the results of the run on standard output |
| No setup limit | `--setup-timeout`, 300 seconds by default, and `environment_timeout` in the test file |

The exit codes keep the same numbers: 0 for a pass, 1 for a failure, 2 for a timeout, and 3 for any other error. Code 1 now also covers a container that exits with a code other than 0, and a container that starts a second time. radenv 2 exits with code 3 in more cases, for example for an invalid test file or for an action that fails. In CI, read code 3 as a problem in radenv, in a test file, or in the actions of a test. See [Run radenv in CI](run-in-ci.md).

When `-t` names a directory, one invalid test file stops the whole run before any container starts. Migrate every test file of the directory before the first run.

## Migrate a test file

1. Run `radenv-migrate` on the file, and read the result on stdout:

   ```
   radenv-migrate tests/old-test.yml
   ```

2. Write the migrated file into a new directory, or replace the file:

   ```
   radenv-migrate tests/old-test.yml -o tests-v2/
   radenv-migrate --in-place tests/*.yml
   ```

3. Copy any YAML comments into the migrated file by hand. `radenv-migrate` does not keep comments, and prints a warning for each file that has comments.
4. Run the migrated test with `radenv`. Because `radenv-migrate` copies the actions unchanged, `radenv-migrate` does not check the actions. radenv checks the actions when radenv loads the migrated file.

When a file has a key or a rule that radenv 1 does not know, `radenv-migrate` prints the error, skips the file, and carries on with the other files. See [`radenv-migrate`](../reference/cli.md#radenv-migrate) for the arguments and the exit codes.

## An example

The radenv 1 state below verifies that `request_sent` fires and that `request_complete` never fires:

```
states:
  s1:
    verify:
      trigger_mode: ordered
      triggers:
      - request_sent:
          pattern:
            reg_pattern: (\w+) request sent
      - request_complete:
          fail:
            msg: x
```

`radenv-migrate` writes the state below:

```
states:
- name: s1
  verify:
    check_order: ordered
    checks:
    - name: request_sent
      qualifiers:
        trigger: request_sent
      conditions:
        msg: (\w+) request sent.*
    - name: request_complete
      qualifiers:
        trigger: request_complete
      count: 0
```

## What `radenv-migrate` changes

| radenv 1 | radenv 2 |
|----------|----------|
| `states` as a map | `states` as a list, with the map key as `name` |
| one entry of `triggers` | one check, named after the trigger, with the qualifier `trigger: <name>` |
| a trigger that appears twice | two checks, the second named `<trigger>_2` |
| a rule on the trigger | a condition on `msg` with the same rule |
| `pattern`, `regex` | `pattern`, with `.*` added at the end unless the expression already ends with `$` |
| `all`, `any` | `all`, `any`, with the rules inside converted by this table |
| `json` | one condition for each field, on the path `msg.<field>` |
| `fail`, `never_fire` | `count: 0` |
| `pass`, `fire` | a check without conditions |
| `range`, `code` | unchanged |
| `trigger_mode` | `check_order` |
| `timeout`, `timeout_mode`, and the other keys | unchanged |

`radenv-migrate` adds `.*` to each pattern because radenv 2 matches the whole value, and radenv 1 matched from the start of the value. A pattern that ends with `$` already matches to the end.

`radenv-migrate` converts a `bound` state with a `fail` rule. The check becomes `count: 0`, and radenv 2 watches the check for the whole of `verify.timeout`. See [When a state ends](../concepts.md#when-a-state-ends).

`radenv-migrate` stops on two rules of the same name on one path, which can come from a `json` rule. Migrate such a trigger by hand.

## Change a `window` state to `bound`

`radenv-migrate` keeps the `timeout_mode` of each state. A `window` state runs for the whole of `verify.timeout`, and a `bound` state ends as soon as every check settles. Changing a state to `bound` can shorten a test a lot, but the earlier end changes which state an event belongs to:

1. A `bound` state ends when the checks of the state settle, which can be a fraction of a second after the actions of the state.
2. An event that the actions caused, and that arrives after that moment, belongs to the next state. Examples are the completion of a request, or a reply that arrives late.
3. A check in the next state can then see the event. A `count: 0` check in the next state fails.

Before you change a state to `bound`, add a check for each event that the actions of the state cause, for example the `request_complete` of a request. The state then ends only after the last of those events. Keep `window` for a state whose events you cannot list. On macOS with `--use-files`, a `bound` state runs for the whole of `verify.timeout`, so run the changed test on Linux to see the early end.

## Migrate a Jinja template

A test file that uses Jinja `{% %}` blocks is not valid YAML before rendering. Because of that, `radenv-migrate` cannot read the template. For each template:

1. Render the template into a copy, for example with `radenv-config --aux-file`.
2. Run `radenv-migrate` on the rendered copy.
3. Compare the rendered copy with the migrated copy.
4. Make the same changes to the template by hand.
5. Render the changed template, and run the result with `radenv` to check the changes.

See [`radenv-config`](../reference/cli.md#radenv-config) for the arguments of `--aux-file`.
