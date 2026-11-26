# radenv

radenv tests FreeRADIUS servers that run in Docker containers. For each test, radenv starts a group of containers from a Docker Compose file, runs the states of the test in order, and checks the events that FreeRADIUS reports in each state. FreeRADIUS reports each event to radenv as one JSON line, through the `linelog` module.

A test run uses three inputs:

1. An environment: a Docker Compose file in `environments/` that describes the containers.
2. A test file: a YAML file in `tests/` that lists the states. Each state lists the actions to run on the containers, and the checks that the events of the state must pass.
3. Data: the files in `data/` that the environments mount into the containers, for example the FreeRADIUS configuration in `data/freeradius/default/`.

The [documentation](docs/README.md) covers radenv in full.

# Install

radenv needs Python 3.11 or later, and Docker with Docker Compose.

## From the package index

Install the `radenv` package from https://pypi.inkbridge.io/radenv. The package installs four commands:

- `radenv` runs tests.
- `radenv-migrate` rewrites radenv 1 test files in the radenv 2 format.
- `radenv-config` renders a Jinja2 template into an environment file and a test file.
- `radenv-setup` creates a working directory with `environments/`, `tests/`, and `data/`.

## From source

1. Clone this repository.
2. Run `make configure` to create a Python virtual environment in `.venv` and install the dependencies.
3. Run `source .venv/bin/activate` to activate the virtual environment.

From a source checkout, run `python3 -m radenv.multi_server_test`, or `make test-framework --`, instead of `radenv`.

## Build the FreeRADIUS image

The sample environments run FreeRADIUS from the image `freeradius4-radenv/ubuntu24:latest`. To build the image:

1. Change to a clone of the FreeRADIUS server repository.
2. Run `make docker.radenv.ubuntu24`.

To run the sample environments against another image, set `FREERADIUS_IMAGE` to the image name before running radenv.

# Quick start

Run a sample test against a sample environment:

```
radenv -v --compose environments/mysql-environment.yml -t tests/pass-builtin-rules.yml
```

From a source checkout:

```
make test-framework -- -v --compose environments/mysql-environment.yml -t tests/pass-builtin-rules.yml
```

With Docker Desktop on macOS, the containers cannot reach a unix socket on the host. Add `--use-files --listener-dir "$PWD/listener"` to read the events from a file in a directory that Docker can mount, instead of from a unix socket.

radenv exits with code 0 when every check passes, and writes the results of each test to `logs/<test>.tap`. [Write and run your first test](docs/tutorial.md) walks through the run and the results.

# Documentation

- [Tutorial: write and run your first test](docs/tutorial.md)
- How-to guides: [write an environment](docs/howto/write-an-environment.md), [migrate from radenv 1](docs/howto/migrate-from-radenv-1.md), and [run radenv in CI](docs/howto/run-in-ci.md)
- [Concepts: how radenv tests a server](docs/concepts.md)
- Reference: [test file](docs/reference/test-file.md), [actions](docs/reference/actions.md), [rules](docs/reference/rules.md), [events](docs/reference/events.md), and [command line](docs/reference/cli.md)
- [Development](docs/development.md): add a rule or an action, and run the unit tests
