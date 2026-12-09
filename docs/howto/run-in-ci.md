# Run radenv in CI

This guide shows how to run radenv in a CI job: how to read the exit code, how to collect the results as Test Anything Protocol (TAP), how to size the setup timeout, how to pick the FreeRADIUS image, and which files to keep as artifacts.

## Run the tests

1. Build or pull the FreeRADIUS image, and set `FREERADIUS_IMAGE` when the image is not `freeradius4-radenv/ubuntu24:latest`:

   ```
   export FREERADIUS_IMAGE=<image>
   ```

2. Run radenv with a directory of tests, a directory of environments, and a log directory for the artifacts:

   ```
   radenv --compose environments/ -t tests/ --log-dir logs/ --tap > results.tap
   ```

3. Keep the log directory, `results.tap`, and `multi_server_test.log` as artifacts of the job, whatever the exit code.
4. Fail the job when the exit code is not 0.

The sample environments read the image name from `FREERADIUS_IMAGE`, with `freeradius4-radenv/ubuntu24:latest` as the default. An environment that you write reads `FREERADIUS_IMAGE` only when the environment names the image as `${FREERADIUS_IMAGE:-<default>}`. See [The variables that radenv sets](write-an-environment.md#the-variables-that-radenv-sets).

## Exit codes

When several tests run, radenv exits with the highest code of all the tests. A higher code is a worse outcome.

| Code | Meaning |
|------|---------|
| 0 | Every check passed. |
| 1 | A check failed, a container or background command failed, or the data directory does not exist. |
| 2 | A test ran longer than `timeout`, or the setup of a test ran longer than `environment_timeout` or `--setup-timeout`. |
| 3 | radenv failed for another reason, for example an action failed, or a test file is invalid. |

radenv also exits with code 2 on an unknown or malformed argument, before any test runs, and prints a usage message to stderr.

When `-t` names a directory and one test file in the directory is invalid, radenv stops the whole run with exit code 3 before any container starts, and logs `Invalid configuration in <file>`. Because of that, a job cannot pass while a test file fails to load.

## TAP output

radenv writes the results of each test to `<log-dir>/<test>.tap`, in TAP version 14. Each state is a subtest, and each check is one test point in the subtest. A failed check carries a YAML block with the count and the reasons for the failure:

```
TAP version 14
1..1
# Subtest: send_request
    1..2
    ok 1 - query_sent
    not ok 2 - request_complete
      ---
      message: expected at least 1 event, received 0
      count:
        minimum: 1
        received: 0
      ...
not ok 1 - send_request
```

The YAML block holds the keys below:

| Key | Present when | Value |
|-----|--------------|-------|
| `message` | The check received fewer events than the minimum. | The expected and received counts, as text. |
| `count` | The check failed. | `minimum`, `received`, and `maximum` when the check has a maximum. |
| `failures` | The check failed a condition, the maximum, or the order. | A list of entries, each with a `reason`, and with the `received` values for a failed condition. |

A state that did not end, because the test stopped or timed out, is a single `not ok` test point without a subtest, with the reason in the YAML block.

With `--tap`, radenv also writes one TAP document for the whole run to stdout, with each test as a subtest, and writes every other line of output to stderr. Pass stdout to a TAP reader, or redirect stdout to a file.

## Size the setup timeout

The setup of a test starts the listeners, builds the images, starts the containers, and waits for each container with a healthcheck to become healthy. radenv stops a test whose setup takes longer than the setup timeout, with exit code 2. Image builds do not count towards the setup timeout.

The setup timeout defaults to 300 seconds. Change the setup timeout in either of two places:

1. `--setup-timeout` sets the setup timeout of every test of the run.
2. `environment_timeout` in a test file sets the setup timeout of that test, and overrides `--setup-timeout`.

Image pulls and the commands of each entrypoint count towards the setup timeout. The sample environments run `apt-get update` and install packages each time a FreeRADIUS container starts.

## Artifacts

Keep the files below as artifacts of the job:

| File | Content |
|------|---------|
| `<log-dir>/<test>.tap` | The results of each test, in TAP version 14. |
| `<log-dir>/<container>.log` | The output of each container. When `docker compose up` fails, radenv writes the container logs, even with `--no-enable-container-logs`. |
| `<log-dir>/<container>.commands.log` | The output of each `command` action with `detach: true`. |
| `<log-dir>/<test>.compose-override.yml` | The Compose override file of the test. See [Output files](../reference/cli.md#output-files). |
| `multi_server_test.log`, or the file of `-o` | The results of every state of every test. |
| `<listener-dir>/*.txt.bak` | With `--use-files`, the event lines that each listener file received. |

`--no-enable-container-logs` turns off the container logs of a test whose containers start. Leave the container logs on in CI. In the sample environments, the container log of FreeRADIUS holds the debug output of `radiusd -X`.

## Run tests at the same time

radenv runs every pair of a test and an environment at the same time. Each pair has a separate Docker Compose project with a separate Docker network. When too many pairs run at once, Docker runs out of network addresses. Then `docker compose up` fails with "all predefined address pools have been fully subnetted", and the test of that pair stops with exit code 3. Limit the number of pairs that run at once with `--jobs`, for example `--jobs 8`. A pair waits for a free slot before the pair starts. The wait does not count towards the setup timeout or the test timeout.

Two radenv runs on one Docker host must not run the same pair at the same time, because the two runs would use the same project name. Give one of the runs a different name with `--project-name`, which takes one test file and one environment file only.

Two runs that share a listener directory also share listener names for the same pair. Give each run a separate `--listener-dir`.
