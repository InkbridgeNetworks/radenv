# Command-line reference

The `radenv` package installs four commands:

| Command | Purpose |
|---------|---------|
| [`radenv`](#radenv) | Runs tests. |
| [`radenv-migrate`](#radenv-migrate) | Rewrites radenv 1 test files in the radenv 2 format. |
| [`radenv-config`](#radenv-config) | Renders a Jinja2 template into an environment file and a test file. |
| [`radenv-setup`](#radenv-setup) | Creates a working directory for tests. |

## `radenv`

```
radenv [options]
```

From a source checkout, run `python3 -m radenv.multi_server_test [options]`, or `make test-framework -- [options]`, instead of `radenv`.

radenv runs every test file against every environment file, and runs all of the pairs at the same time. With `--jobs N`, radenv runs at most N pairs at a time. Each pair is one test, named `<test>-<environment>` after the stems of the test file name and the environment file name. Each test runs in a separate Docker Compose project, with the name of the test as the project name. For example, `tests/pass-code-rule.yml` and `environments/use-files.yml` run in the project `pass-code-rule-use-files`.

### Arguments

| Argument | Default | Description |
|----------|---------|-------------|
| `-h`, `--help` | | Show the help text. |
| `--compose` | `environments/` | The environment file, or a directory. radenv runs every `*.yml` file of a directory. |
| `-t`, `--test` | `tests/` | The test file, or a directory. radenv runs every `*.yml` file of a directory. |
| `-c`, `--config` | none | A YAML or Jinja2 file that holds test configuration, environment configuration, or both. See [`--config`](#--config). |
| `-d`, `--data` | `$DATA_PATH`, or `data/` when `DATA_PATH` is not set | The data directory. radenv passes the directory to the environment as `DATA_PATH`. |
| `--listener-dir` | `multi-test` in the system temporary directory, for example `/tmp/multi-test` | The directory for the listener sockets or files. radenv creates the directory. |
| `--use-files` | off | Read events from files instead of unix sockets. See [Listeners](../howto/write-an-environment.md#listeners). |
| `--log-dir` | `logs/` | The directory for the log files, the Test Anything Protocol (TAP) files, and the Compose override files. radenv creates the directory. |
| `--enable-container-logs`, `--no-enable-container-logs` | on | Write the output of each container to `<log-dir>/<container>.log`. When `docker compose up` fails, radenv writes the container logs, even with `--no-enable-container-logs`. |
| `-j`, `--jobs` | `0` | The most tests that run at once, over all environment files. `0` runs every test at once. A test waits for a free slot before the test starts. The wait does not count towards the setup timeout or the test timeout. See [Run tests at the same time](../howto/run-in-ci.md#run-tests-at-the-same-time). |
| `--setup-timeout` | `300` | The longest time, in seconds, that the setup of each test may take, not counting image builds. `environment_timeout` in a test file overrides the argument for the test. |
| `--tap` | off | Write the results of the run to stdout as TAP version 14, and write the other output to stderr. |
| `--project-name` | `<test>-<environment>` | The Docker Compose project name. Use the argument with one test file and one environment file only. |
| `--force-build` | off | Build the images of the environment even when the images exist. |
| `--filter` | none | Show only the log lines of the named tests. Takes a comma-separated list of test names, for example `pass-code-rule-use-files`. |
| `-o`, `--output` | `multi_server_test.log` | The file for the test results. |
| `-s`, `--seed` | random | The seed for shuffling the states of a test with `state_order: random`. |
| `-v`, `--verbose` | off | List the events of each check in the results. Give `-v` twice to also list every event of each state, including events that no check selected. |
| `-x`, `--debug` | off | Log debug output to stderr. |

The relative defaults are relative to the current directory.

### Setup

The setup of a test covers the steps below:

1. radenv opens the listeners.
2. radenv builds the images of the environment, when a service has a `build` section, or with `--force-build`.
3. radenv runs `docker compose up`.
4. radenv waits until each container with a healthcheck reports healthy, or exits.

The time of step 2 does not count towards `--setup-timeout` or `environment_timeout`.

### Output files

| File | Content |
|------|---------|
| `<log-dir>/<test>.tap` | The results of the test, in TAP version 14. See [TAP output](../howto/run-in-ci.md#tap-output). |
| `<log-dir>/<container>.log` | The output of each container, unless `--no-enable-container-logs` is set. |
| `<log-dir>/<container>.commands.log` | The output of each `command` action with `detach: true`. |
| `<log-dir>/<test>.compose-override.yml` | The Compose override file of the test. The file sets `TEST_LISTENER` for each service that mounts the listener directory. For each service with a `container_name`, the file sets the prefixed name and the network aliases. See [Let tests run at the same time](../howto/write-an-environment.md#let-tests-run-at-the-same-time). |
| `<output>` | The results of every state of every test. |
| `<listener-dir>/<listener>.txt.bak` | With `--use-files`, the events that each listener file received. |

### Exit codes

When several tests run, radenv exits with the highest code of all the tests.

| Code | Meaning |
|------|---------|
| 0 | Every check passed. |
| 1 | A check failed, a container or background command failed, or the data directory does not exist. |
| 2 | A test ran longer than `timeout`, or the setup of a test ran longer than `environment_timeout` or `--setup-timeout`. |
| 3 | radenv failed for another reason. For example, an action failed, a test file is invalid, the listener directory cannot be created, or `--project-name` is set for more than one test. |

A container or background command fails in any of the cases below:

1. A container exits with a code other than 0.
2. A container starts a second time. Because a restart policy hides the exit of the container, radenv treats the restart as a failure.
3. A `command` action with `detach: true` exits with a code other than 0.

A container that exits with code 0 is not a failure, because FreeRADIUS exits with code 0 when a load generator (`proto_load`) finishes.

An unknown or malformed argument stops radenv before any test runs, with code 3 and a usage message on stderr.

An error while a test runs, for example a failed `docker compose up`, stops only that test, with exit code 3. The other tests of the run continue. The stopped test writes a TAP file that states the error as the reason.

When `-t` names a directory, one invalid test file stops the whole run with exit code 3, before any container starts. See [Checks when radenv loads a test file](test-file.md#checks-when-radenv-loads-a-test-file).

### `--config`

`--config` takes a `.yml` file or a `.j2` Jinja2 template. radenv renders the template, then splits the result in two:

1. The key `fixtures` holds the environment. radenv writes the services under `fixtures.services` or `fixtures.hosts` to `docker-compose.yml` in the current directory, and adds the `NET_ADMIN` and `SYS_PTRACE` capabilities to each service.
2. Every other key is test configuration, in the format of a test file.

radenv then runs the test configuration against `docker-compose.yml` in the current directory, and ignores `--compose`. When the file holds no test configuration, radenv runs the tests of `-t`. The test runs in the project `custom_test-docker-compose`, unless `--project-name` is set.

radenv replaces any `docker-compose.yml` in the current directory. The template can call the Python module `os`, for example `os.getenv("DATA_PATH", "")`.

## `radenv-migrate`

```
radenv-migrate [-o OUTPUT_DIR | --in-place] FILE [FILE ...]
```

Rewrites each radenv 1 test file in the radenv 2 format. See [Migrate from radenv 1](../howto/migrate-from-radenv-1.md).

| Argument | Default | Description |
|----------|---------|-------------|
| `FILE` | none, required | One or more radenv 1 test files. |
| `-o`, `--output-dir` | none | Write each migrated file into the directory, with the name of the source file. radenv-migrate creates the directory. |
| `--in-place` | off | Replace each file with the migrated file. |
| `-h`, `--help` | | Show the help text. |

`-o` and `--in-place` exclude each other. Without either argument, radenv-migrate writes each migrated file to stdout.

radenv-migrate exits with code 0 when every file migrates, and with code 2 for an unknown argument. When a file cannot be read or converted, radenv-migrate prints the error to stderr, carries on with the other files, and exits with code 3.

## `radenv-config`

```
radenv-config [options] CONFIG_FILE
```

Renders a `.yml` file or a `.j2` Jinja2 template into an environment file and a test file, in the format that [`radenv --config`](#--config) reads. radenv-config writes the environment to `--compose_output`, and the test configuration to `--test_output`.

| Argument | Default | Description |
|----------|---------|-------------|
| `CONFIG_FILE` | none, required | The file to render. |
| `--compose_output` | `environments/docker-compose.yml` | The file for the environment. |
| `--test_output` | `tests/test_configs.yml` | The file for the test configuration. |
| `-d`, `--data_path` | `$DATA_PATH`, or `data/` when `DATA_PATH` is not set | The data directory. radenv-config creates the directory, and sets `DATA_PATH` for the template. |
| `--socket-dir` | `multi-test` in the system temporary directory | The listener directory. radenv-config creates the directory, and sets `LISTENER_DIR` for the template. |
| `--aux-file` | off | Render a `.j2` template as the template is, without splitting the result. Without `--aux-file`, radenv-config rejects the arguments below that apply only with `--aux-file`, and exits with code 1. |
| `--vars-file` | none | With `--aux-file`, a YAML file of template variables. |
| `-D`, `--define` | none | With `--aux-file`, one template variable as `NAME=VALUE`. Repeat the argument for more variables. A variable from `-D` replaces the same variable from `--vars-file`. |
| `--include-path` | none | With `--aux-file`, one more directory to search for included templates. Repeat the argument for more directories. |
| `--output-path` | the template name without `.j2` | With `--aux-file`, the file for the rendered template. |
| `--process-volumes` | off | With `--aux-file`, read the rendered Compose file, and copy each `${DATA_PATH}/...` volume source into the directory of `--output-path`. radenv-config renders a source that has a `.j2` file beside the source. Requires `--volume-src` and `--output-path`. |
| `--volume-src` | none | With `--process-volumes`, the directory that `${DATA_PATH}` stands for. |
| `-h`, `--help` | | Show the help text. |

The relative defaults are relative to the current directory.

radenv-config exits with code 0 on success. radenv-config exits with code 1 when the file does not exist, the file type is not `.yml` or `.j2`, a template fails to render, a `-D` value has no `=`, or `--process-volumes` lacks `--volume-src` or `--output-path`. radenv-config exits with code 2 on an unknown argument.

## `radenv-setup`

```
radenv-setup
```

`radenv-setup` takes no arguments, and works in the current directory. radenv-setup takes the steps below:

1. When `.venv` does not exist, radenv-setup creates a Python virtual environment in `.venv`, and installs the packages of `requirements.txt` into the virtual environment. radenv-setup writes the log of the install to `config.log`.
2. radenv-setup creates the directories `data/`, `tests/`, and `environments/`.
3. radenv-setup writes the script `data/freeradius/env-setup.sh`, and replaces any existing script. See [The test subnet](../howto/write-an-environment.md#the-test-subnet).

When `.venv` does not exist, step 1 needs `requirements.txt` in the current directory.
