# Changelog

## 2.0.0 (unreleased)

radenv 2 changes the format of test files, and radenv 2 does not run radenv 1 test files. The radenv-migrate command rewrites radenv 1 test files in the radenv 2 format. Most FreeRADIUS configurations of radenv 1 environments keep working. See [Migrate from radenv 1](docs/howto/migrate-from-radenv-1.md).

### Breaking changes

- A test file lists `states` as a list of named states, and verifies each state with `checks` instead of `triggers`. When radenv 2 loads a radenv 1 test file, radenv 2 stops with exit code 3.
- The `pattern` rule matches the whole value. In radenv 1, the `pattern` rule matched from the start of the value. radenv-migrate adds `.*` to each pattern that does not end with `$`.
- The `trigger_mode` key is now `check_order`.
- When radenv loads a test file, radenv rejects an unknown key, action, or rule, an unknown value of `state_order`, and a missing or unknown action parameter. In radenv 1, radenv ignored a misspelt key. When `-t` names a directory, one invalid test file stops the whole run before any container starts.
- radenv stops a test with exit code 1 when a container exits with a code other than 0, or when a container starts a second time. radenv also stops a test with exit code 1 when a `command` action with `detach: true` fails. A container that exits with code 0 is not a failure.
- When an action fails, radenv stops the test that runs the action, with exit code 3. The other tests continue.
- radenv exits with code 3 instead of code 2 on an unknown or malformed argument.
- The `-v` option lists the events of each check in the results, and `-vv` also lists every event of each state. In radenv 1, `-v` raised the log level. Use `-x` for debug logs. Without `-v`, the results list every check of each state.
- To let tests that share an environment run at the same time, radenv adds the project name as a prefix to each `container_name`. For example, in the project `pass-code-rule-use-files`, `container_name: custom-fr` becomes `pass-code-rule-use-files-custom-fr`. Inside the test, `custom-fr` still resolves as a network alias. A script on the host must use the prefixed name.
- radenv rejects `--project-name` when more than one test runs. In radenv 1, every test used the same project, and the tests collided.
- The default listener directory is `multi-test` in the system temporary directory, for example `/tmp/multi-test`, instead of `/var/run/multi-test`.
- radenv needs Python 3.11 or later. radenv 1 needed Python 3.10 or later.
- The Python package is `radenv` instead of `src`. From a source checkout, run `python3 -m radenv.multi_server_test` instead of `python3 -m src.multi_server_test`.

### Added

- An event is a JSON object that must have a `trigger` field. A check selects events with JSONPath qualifiers, and tests any field of an event with rules. radenv still reads event lines in the radenv 1 format.
- A check can require a minimum number of events, an exact number with `count: <n>`, no events with `count: 0`, or a range with `minimum` and `maximum`. Without `count`, a check requires at least one event.
- A rule with one parameter accepts the value of that parameter in place of a map: `pattern: (\w+) request sent.*` means the same as `pattern: {reg_pattern: (\w+) request sent.*}`. This short form works for `pattern`, `regex`, and `code`. radenv-migrate writes the short form.
- `check_order: ordered` makes radenv check that the first event of each check arrives in the order of the checks.
- A `bound` state can hold a check with `count: 0`. radenv watches the check for the whole of `verify.timeout`. radenv 1 rejected a `bound` state with a `fail` rule.
- radenv opens a listener for each service that mounts the listener directory, and passes the name of the listener to the service in `TEST_LISTENER`. When the `linelog` configuration of the service writes to `$ENV{TEST_LISTENER}`, radenv tags each event of the service with `event_source`, which holds the service and the container. A check can select events by `event_source`.
- radenv reports results in Test Anything Protocol (TAP) version 14. radenv writes `<log-dir>/<test>.tap` for each test. With `--tap`, radenv writes the results of the run to standard output.
- The radenv-migrate command rewrites radenv 1 test files in the radenv 2 format.
- radenv waits for each container with a healthcheck to report healthy before the first state.
- The `-j`/`--jobs` option limits how many tests run at once. Without a limit, a large run can make Docker run out of network addresses.
- The `--setup-timeout` option, and the `environment_timeout` key of a test file, limit the setup of a test. Image builds do not count towards the limit.
- The `access_request` action reports the reply of the server as the `access_request_reply` event.
- The `docs/` directory holds a tutorial, how-to guides, a concepts page, and reference pages.

### Fixed

- On macOS, radenv checks each `--use-files` listener file for new lines every 100 milliseconds, because Docker Desktop does not report a write to a file that a container holds open until the container closes the file. A `bound` state on macOS now ends when every check of the state settles, instead of at `verify.timeout`. A test whose late events counted only because the state ran to `verify.timeout` can now fail on macOS. The test already fails on Linux. See [Change a `window` state to `bound`](docs/howto/migrate-from-radenv-1.md#change-a-window-state-to-bound).
- The `packet_loss` action fails the test when radenv cannot apply the loss. In radenv 1, the test continued without the loss.
- A `code` action that raises an exception fails the test.
- The `access_request` action sends the request to the IP address of the target container. In radenv 1, the action sent the request to the host name of the target, which did not resolve for some container names.
- Actions run on the container of the service when the environment sets `container_name`. In radenv 1, the actions ran on `<project>-<service>-1`, which did not exist.
- When a listener socket cannot open, radenv writes an error that gives the path of the socket and names `--listener-dir`.
- With `--seed 0`, radenv shuffles the states with the seed 0. In radenv 1, `--seed 0` picked a random seed.
- `radenv-config -d` sets the data directory. In radenv 1, radenv-config did not recognise `-d`.
- radenv-config rejects the options that apply only with `--aux-file` when `--aux-file` is not set.
- radenv-config keeps the networks and the volumes of `fixtures` in the Compose file.
- An error in one test, for example a failed `docker compose up`, stops only that test. In radenv 1, the error cancelled every other test of the same environment file, and the cancelled tests did not write results.
- radenv runs every environment file before radenv shuts down. radenv then exits with the highest exit code of all the tests.
