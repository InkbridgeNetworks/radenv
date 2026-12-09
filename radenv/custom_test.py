"""Copyright (C) 2026 Network RADIUS SAS (legal@networkradius.com)

This software may not be redistributed in any form without the prior
written consent of Network RADIUS.

THIS SOFTWARE IS PROVIDED BY THE AUTHOR AND CONTRIBUTORS ``AS IS'' AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED.  IN NO EVENT SHALL THE AUTHOR OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS
OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY
OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF
SUCH DAMAGE."""

"""A Test object to manage the multi-server tests."""

import asyncio
from functools import partial
import logging
import os
from pathlib import Path
import re

from python_on_whales import DockerClient
from python_on_whales.exceptions import DockerException
import yaml

from radenv import ExitCodes, logging_helper
from radenv import tap
from radenv.Validator import TimeoutMode
from radenv.crash_monitor import CrashMonitor
from radenv.states.state import State
from radenv.listener import Listener, SocketListener, FileListener


def create_test_logger(name: str, env_name: str) -> logging.Logger:
    """
    Create a logger for the test with the specified name.

    Args:
        name (str): The name of the test.
        env_name (str): The environment name for the test.

    Returns:
        logging.Logger: Configured logger for the test.
    """
    logger = logging.getLogger("Test." + name + "." + env_name)
    main_logger = logging_helper.get_logger()
    logger.setLevel(main_logger.level)

    # Copy any handlers from the main logger to this one
    for h in main_logger.handlers:
        logger.addHandler(h)

    return logger

def create_container_logger(name: str, log_dir: Path = Path("logs")) -> logging.Logger:
    """
    Create a logger for a container

    Args:
        name (str): The name of the container.
        log_dir (Path): The directory where container log files will be located.

    Returns:
        logging.Logger: Configured logger for the container.
    """

    # Set string path for FileHandler
    container_log_file = Path(log_dir, f"{name}.log")

    # Setup logger in dedicated namespace
    logger = logging.getLogger(f"Container.{name}")
    main_logger = logging_helper.get_logger()
    logger.setLevel(main_logger.level)
    # Prevent container log lines from propagating to parent/root handlers
    # (e.g., the console), which would flood the test output.
    logger.propagate = False

    container_file_handler = logging.FileHandler(container_log_file, encoding="utf-8")
    container_file_handler.setLevel(main_logger.level)
    container_file_handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(container_file_handler)

    logger.debug("Created logger for container: %s (log file: %s)", name, container_log_file)

    return logger

# The directory in the containers that holds the listeners.
LISTENER_MOUNT = "/var/run/multi-server"


def container_name(project: str, service: str, config: dict) -> str | None:
    """
    Return the name of the one container of a service, from the raw Compose
    configuration of the service.  Return None for a service that runs
    several containers.  Because the containers share one listener, radenv
    cannot tell which container wrote an event.

    radenv prefixes container_name with the project, because Docker refuses
    a second container with the same name.  See rename_override().
    """
    replicas = config.get("scale") or (config.get("deploy") or {}).get("replicas") or 1
    if replicas != 1:
        return None
    fixed = config.get("container_name")
    return f"{project}-{fixed}" if fixed else f"{project}-{service}-1"


def rename_override(project: str, config: dict) -> dict:
    """
    Return the Compose override that sets the container name that
    container_name() returns.  Return an empty dict when the service does
    not set container_name.

    Because Docker refuses a second container with the same name, two tests
    that share the environment cannot both use the original name.  The
    override adds the original name as an alias on each network of the
    service, so that the other containers reach the service by the original
    name.  A service with network_mode has no networks of its own.  The
    override does not add an alias for that service.
    """
    fixed = config.get("container_name")
    if not fixed:
        return {}
    override = {"container_name": f"{project}-{fixed}"}
    if "network_mode" not in config:
        override["networks"] = {
            network: {"aliases": [fixed]}
            for network in config.get("networks") or {"default": None}
        }
    return override


class SetupTimeoutError(Exception):
    """
    Setup of a test did not finish within the setup timeout of the test.
    """


class Test:
    """
    A class to represent a multi-server test.
    """

    listener: Listener

    def __init__(
        self,
        name: str,
        states: list[State],
        compose_file: Path,
        timeout: float,
        listener_dest: Path,
        detail_level: int,
        loop: asyncio.AbstractEventLoop,
        logger: logging.Logger = None,
        force_build: bool = False,
        project_name: str | None = None,
        log_dir: Path = Path("logs"),
        monitor: CrashMonitor | None = None,
        setup_timeout: float = 300.0,
        queue: asyncio.Queue | None = None,
        containers: dict[str, str] | None = None,
    ) -> None:
        self.name = name
        self.states = states
        self.compose_file = compose_file
        self.timeout = timeout
        self.loop = loop
        self.logger = logger or create_test_logger(name, compose_file.stem)
        self.detail_level = detail_level
        self.force_build = force_build
        self.log_dir = log_dir
        self.setup_timeout = setup_timeout
        self.queue: asyncio.Queue = queue or asyncio.Queue()
        # The checks of each state that ended, and why the test stopped
        # early, for the TAP output.
        self.ended_states: dict[str, list] = {}
        self.stop_reason: str | None = None
        self.exit_code: int | None = None
        self.listener_task: asyncio.Task = None
        if project_name is None:
            project_name = self.name
        self.project_name = project_name
        # The container name of each service, which the actions read.
        self.containers = containers if containers is not None else {}
        # The listener of each service that mounts the listener directory.
        self.service_listeners: list[tuple[Listener, asyncio.Task]] = []
        self.client = DockerClient(
            compose_files=[self.compose_file], compose_project_name=project_name
        )
        self.monitor = monitor or CrashMonitor(
            project_name, self.loop, self.logger, self.log_dir
        )
        self.__ready_future: asyncio.Future = self.loop.create_future()
        match listener_dest.suffix:
            case ".sock":
                self.listener = SocketListener(
                    listener_dest, self.queue, self.__ready_future, self.logger
                )
            case ".txt":
                self.listener = FileListener(
                    listener_dest, self.queue, self.__ready_future, self.logger
                )

        # Set the environment variable for the listener config to use
        os.environ["TEST_LOGGER_CONFIG"] = str(self.listener.listener_fr_config)

        self.logging_task: asyncio.Task = None
        self.container_logging_tasks = []
        self.validation_task: asyncio.Task = None

    async def __start_listener(self) -> None:
        """
        Start the shared listener, and wait until the listener is ready.
        """
        self.listener_task = await self.__start_one(self.listener,
                                                    self.__ready_future)

    async def __start_one(self, listener: Listener,
                          ready: asyncio.Future) -> asyncio.Task:
        """
        Start a listener, and wait until the listener is ready.

        Returns:
            asyncio.Task: The task that runs the listener.

        Raises:
            RuntimeError: If the listener stops before the listener is ready.
            Exception: Any error that the listener stored in the ready future.
        """
        task = self.loop.create_task(listener.start())
        await asyncio.wait((ready, task), return_when=asyncio.FIRST_COMPLETED)
        if not ready.done():
            raise RuntimeError(
                f"Listener on {listener.listener_dest} stopped before "
                "it was ready"
            ) from task.exception()
        ready.result()
        return task

    async def __start_service_listeners(self, config, names: dict) -> dict:
        """
        Start one listener for each service that mounts the listener
        directory.  The listener tags each event with the service, and with
        the container name from names (service to container_name() result)
        when the service has one container.

        Returns:
            dict: The Compose override for each service.  The override sets
                TEST_LISTENER to the name of the listener of the service, so
                that the environment file does not name the listener.
        """
        services = [
            name for name, service in config.services.items()
            if any(getattr(volume, "target", None) == LISTENER_MOUNT
                   for volume in service.volumes or [])
        ]
        overrides = {}
        shared = self.listener.listener_dest
        for service in services:
            dest = shared.with_name(f"{self.name}-{service}{shared.suffix}")
            ready = self.loop.create_future()
            source = {"service": service}
            if name := names.get(service):
                source["container"] = name
            listener = type(self.listener)(dest, self.queue, ready, self.logger,
                                           source=source)
            task = await self.__start_one(listener, ready)
            self.service_listeners.append((listener, task))
            overrides[service] = {"environment": {"TEST_LISTENER": dest.name}}
        return overrides

    def __apply_override(self, overrides: dict) -> None:
        """
        Write the overrides to <log-dir>/<test>.compose-override.yml, and
        make every later Compose call of the test use the file.  Do nothing
        when overrides is empty.
        """
        if not overrides:
            return
        override = Path(self.log_dir, f"{self.name}.compose-override.yml")
        override.write_text(yaml.safe_dump({"services": overrides}),
                            encoding="utf-8")
        self.client = DockerClient(
            compose_files=[self.compose_file, override],
            compose_project_name=self.project_name,
        )

    async def __setup_test(self, log_containers: bool) -> None:
        """
        Set up the test within the setup timeout, not counting image builds.

        Raises:
            SetupTimeoutError: If setup takes longer than the setup timeout.
        """
        try:
            async with asyncio.timeout(self.setup_timeout) as deadline:
                await self.__start_environment(log_containers, deadline)
        except TimeoutError as e:
            if not deadline.expired():
                raise
            raise SetupTimeoutError(
                f"Stopping test {self.name}, setup did not finish within "
                f"{self.setup_timeout:g} seconds.  Raise environment_timeout "
                "in the test file, or --setup-timeout"
            ) from e

    async def __start_environment(self, log_containers: bool,
                                  deadline: asyncio.Timeout) -> None:
        """
        Sets up the test by initializing necessary resources.

        Args:
            log_containers (bool): When True (the default), per-container logs
                are streamed to `log_dir/<container>.log`.  The compose-up
                error path captures logs unconditionally so a failed start
                still leaves a diagnostic trail; the flag only controls the
                steady-state streaming on a healthy start.
            deadline (asyncio.Timeout): The setup timeout, which image
                builds extend.
        """
        self.logger.info("Setting up test: %s", self.name)

        await self.__start_listener()

        self.logger.info(
            "Listener is ready. Beginning test setup for %s.", self.name
        )

        config = self.client.compose.config()
        raw = self.client.compose.config(return_json=True)
        raw_services = raw.get("services", {}) if isinstance(raw, dict) else {}
        names, overrides = {}, {}
        for service in config.services:
            settings = raw_services.get(service, {})
            names[service] = container_name(self.project_name, service,
                                            settings)
            self.containers[service] = (names[service]
                                        or f"{self.project_name}-{service}-1")
            if rename := rename_override(self.project_name, settings):
                overrides[service] = rename
        for service, listener in (
                await self.__start_service_listeners(config, names)).items():
            overrides.setdefault(service, {}).update(listener)
        self.__apply_override(overrides)

        # Build Docker Compose services only if forced or if any
        # service defines a build context.
        buildable = [
            name for name, svc in config.services.items()
            if svc.build is not None
        ]
        if self.force_build or buildable:
            self.logger.info("Building images: %s", ", ".join(buildable) if buildable else "all")
            build_started = self.loop.time()
            self.client.compose.build(buildable if buildable else None, quiet=True)
            deadline.reschedule(
                deadline.when() + self.loop.time() - build_started
            )

        await self.monitor.watch()

        # Start the Docker Compose services.
        #
        # Wrap the up() call so that if it fails part-way (e.g. a
        # dependency became unhealthy), we still enumerate whatever
        # containers compose DID create and capture their logs.  The
        # exit state of a crashed container is the main thing an
        # operator needs to diagnose the failure; letting the exception
        # propagate with no log files leaves them blind.
        up_exc: Exception | None = None
        try:
            await self.__compose_up()
        except Exception as e:
            up_exc = e
            self.logger.error("docker compose up failed: %s", e)

        # Enumerate every container compose is aware of - including
        # stopped / exited ones - so a container that crashed on
        # startup still gets its final output captured.
        containers = self.client.compose.ps(all=True)

        # Stream container logs when requested OR when compose up
        # failed (in which case we override `log_containers` so the
        # operator always has something to diagnose from).
        do_stream = log_containers or up_exc is not None

        for container in containers:
            if do_stream:
                # One log file per container, in `self.log_dir`.
                container_logger = create_container_logger(container.name, self.log_dir)

                async def stream_container_logs(container_name=container.name, container_logger=container_logger) -> None:
                    container_logger.info("Starting log stream for container: %s", container_name)
                    try:
                        proc = await asyncio.create_subprocess_exec(
                            "docker", "logs", "-f", container_name,
                            stdout=asyncio.subprocess.PIPE,
                            stderr=asyncio.subprocess.STDOUT,
                        )
                        while True:
                            line = await proc.stdout.readline()
                            if not line:
                                break
                            container_logger.info(line.rstrip(b"\n").decode("utf-8", errors="backslashreplace"))
                    except Exception as e:
                        container_logger.error("Error while streaming logs for container %s: %s", container_name, e)

                task = self.loop.create_task(stream_container_logs())
                self.container_logging_tasks.append(task)

            self.logger.debug("Container %s is running.", container.name)

        # If compose up failed, propagate the error now that per-container
        # log files have been seeded with whatever `docker logs` will
        # yield.  Yield briefly first so the streaming tasks can flush
        # any already-buffered output before teardown cancels them.
        if up_exc is not None:
            await asyncio.sleep(0.5)
            raise up_exc

        # Containers with a healthcheck may still be starting their
        # servers, so wait for them before the first state.
        checked = {
            container.name for container in containers
            if container.config.healthcheck
            and container.config.healthcheck.test not in (None, ["NONE"])
        }
        if checked:
            self.logger.info("Waiting for %s to become healthy.",
                             ", ".join(sorted(checked)))
            await self.monitor.wait_healthy(checked)

    async def __compose_up(self) -> None:
        """
        Run `docker compose up --detach`, and kill it if cancelled.

        python_on_whales would run it in an executor thread, which cannot be
        stopped and keeps radenv from exiting after the setup timeout.

        Raises:
            DockerException: If `docker compose up` fails.
        """
        args = [
            str(arg) for arg in
            self.client.client_config.docker_compose_cmd + ["up", "--detach"]
        ]
        process = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await process.communicate()
        except BaseException:
            if process.returncode is None:
                process.kill()
                await process.wait()
            raise

        if process.returncode != 0:
            raise DockerException(args, process.returncode, stdout, stderr)

    async def __teardown_test(self) -> None:
        """
        Cleans up resources used by the test, such as the listener task and socket file.
        """
        self.logger.info("Cleaning up test: %s", self.name)

        await self.monitor.stop()

        if self.logging_task:
            self.logging_task.cancel()
            try:
                await self.logging_task
            except asyncio.CancelledError:
                pass

        if self.validation_task:
            self.validation_task.cancel()
            try:
                await self.validation_task
            except asyncio.CancelledError:
                pass

        # Tear down the containers
        compose_down = partial(
            self.client.compose.down,
            volumes=True,
            remove_orphans=True,
            quiet=True,
        )
        await self.loop.run_in_executor(None, compose_down)

        # Ensure all containers are stopped
        containers = self.client.compose.ps()
        if containers:
            for container in containers:
                self.logger.warning(
                    "Container %s is still running during teardown.",
                    container.name,
                )
        else:
            self.logger.debug("All containers have been stopped.")

        if self.listener_task:
            self.listener_task.cancel()
            try:
                await self.listener_task
            except asyncio.CancelledError:
                pass

        for listener, task in self.service_listeners:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            await listener.stop()

        # Shut down the listener
        await self.listener.stop()

        self.logger.info("Cleanup complete for test: %s", self.name)

        # Clean up any container logging tasks
        for task in self.container_logging_tasks:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def run(self, log_containers: bool = True) -> int:
        """
        Runs the test by orchestrating the execution of states and managing resources.

        Args:
            log_containers (bool): Whether to stream container logs to
                per-container files under `log_dir`.  Defaults to True.
                A failed compose-up forces streaming on regardless, so
                the operator always has a diagnostic trail.

        Returns:
            int: exit code based on ExitCodes enum indicating the result of the test execution.

        Raises:
            Exception: Any unexpected exception raised during setup, execution, or teardown
                of the test is propagated to the caller, after the test writes
                its TAP file with the exception as the reason.
        """
        try:
            await self.__setup_test(log_containers)
            exit_code = await self.__run_until_done()
        except SetupTimeoutError as e:
            self.stop_reason = str(e)
            self.logger.error("%s", e)
            exit_code = ExitCodes.TIMEOUT
        except BaseException as e:
            try:
                await self.__teardown_test()
            except Exception as cleanup:
                self.logger.error("Cleanup of test %s failed: %s", self.name, cleanup)
            # A signal stops the run by cancelling the tests.  Because a
            # cancelled test did not fail, the test writes no results.
            if isinstance(e, Exception):
                self.stop_reason = self.stop_reason or f"the test stopped: {e}"
                self.exit_code = ExitCodes.GENERAL_EXCEPTION
                self.__write_tap()
            raise

        await self.__teardown_test()

        self.exit_code = exit_code
        self.__write_tap()
        return exit_code

    def tap_body(self, indent: str = "") -> list[str]:
        """
        Return the TAP plan and state subtests of the test.
        """
        states = [(state.name, self.ended_states.get(state.name))
                  for state in self.states]
        return tap.test_body(states, self.stop_reason, indent)

    def __write_tap(self) -> None:
        """
        Write the TAP document of the test to <log_dir>/<name>.tap.
        """
        path = Path(self.log_dir, f"{self.name}.tap")
        try:
            path.write_text(tap.document(self.tap_body()), encoding="utf-8")
        except OSError as e:
            self.logger.error("Could not write the TAP file %s: %s", path, e)

    async def __run_until_done(self) -> int:
        """
        Run the states until they finish, the monitor records a failure, or
        the test times out.

        Returns:
            int: The states' exit code, VALIDATION_FAILURE, or TIMEOUT.
        """
        test_task = self.loop.create_task(self.__run())
        failed = self.monitor.failed

        done, _ = await asyncio.wait(
            (test_task, failed),
            timeout=self.timeout,
            return_when=asyncio.FIRST_COMPLETED,
        )

        if test_task not in done:
            test_task.cancel()
            # Wait for the cancellation without raising CancelledError.
            await asyncio.wait((test_task,))

        if failed.done():
            self.stop_reason = f"a container or background command failed: {failed.result()}"
            self.logger.error(
                "Stopped test %s, a container or background command "
                "failed: %s", self.name, failed.result()
            )
            if not test_task.cancelled() and test_task.exception():
                self.logger.error(
                    "Test %s also raised: %s", self.name, test_task.exception()
                )
            return ExitCodes.VALIDATION_FAILURE

        if test_task not in done:
            self.stop_reason = f"the test timed out after {self.timeout:g} seconds"
            self.logger.error(
                "Test %s timed out after %.2f seconds", self.name, self.timeout
            )
            return ExitCodes.TIMEOUT

        # An action that fails stops this test only.  Raising would end the
        # task group in run_tests(), which cancels the other tests.
        if test_task.exception() is not None:
            self.stop_reason = f"a state failed: {test_task.exception()}"
            self.logger.error("Stopped test %s, a state failed: %s",
                              self.name, test_task.exception())
            return ExitCodes.GENERAL_EXCEPTION

        return test_task.result()

    async def __run(self) -> int:
        """
        Internal method to run the test states sequentially.

        Returns:
            int: exit code based on ExitCodes enum indicating the result of the test execution.
        """
        self.logger.info("Starting test: %s", self.name)

        self.logger.info("Starting test states for %s.", self.name)
        test_results = []
        test_has_failures = []
        for state in self.states:
            self.logger.debug(
                "Processing state: %s - %s", state.name, state.description
            )

            # Register new validator for the current state.  The queue is
            # empty, because the state before this one took every message
            # that had arrived when the state ended.
            self.logger.debug("Setting up validator for state: %s", state.name)
            self.validation_task = self.loop.create_task(
                state.validator.start_validating(self.queue)
            )

            # Now, enter the state
            self.logger.debug("Entering state: %s", state.name)
            started = self.loop.time()
            await state.enter_state()

            # Wait for the state to complete
            self.logger.debug("Waiting for state completion: %s", state.name)
            await state.wait_for_completion()

            validator = state.validator
            if validator.timeout_mode is TimeoutMode.WINDOW:
                how = "at the end of its window"
            elif validator.satisfied:
                how = "when every check settled"
            else:
                how = "at its timeout"
            self.logger.info("State %s ended after %.1f seconds, %s",
                             state.name, self.loop.time() - started, how)

            # The watcher reports a change after the change happened, so a
            # trigger can arrive during the state without the validator of
            # the state having seen it.  Stop the validator, then hand it
            # every message that arrived while the state ran, so that a
            # trigger belongs to the state it arrived in.  This leaves the
            # queue empty for the next state.
            self.validation_task.cancel()
            try:
                await self.validation_task
            except asyncio.CancelledError:
                pass

            await self.listener.catch_up()
            for listener, _ in self.service_listeners:
                await listener.catch_up()
            while not self.queue.empty():
                state.validator.validate(self.queue.get_nowait())

            # Get the results string and code from the validator
            result_str = state.validator.get_results_str(
                f"{self.name}, state {state.name}", self.detail_level)
            test_results.append(result_str)

            # Determine if there were any failures, add to state failures array
            self.ended_states[state.name] = state.validator.checks
            test_state_has_failures = state.validator.has_failures()
            test_has_failures.append(test_state_has_failures)

            self.logger.info("%s", result_str.rstrip("\n"))

        self.logger.info("Test completed: %s", self.name)

        # Remove the coloring from the test results before logging to file
        def strip_ansi(text):
            ansi_escape = re.compile(r"\x1B\[[0-?]*[ -/]*[@-~]")

            color_prefixes = {
                "31": "[Failed]",
                "32": "[Passed]",
                "33": "[Mixed]",
            }

            formatted_text = ""

            for line in text.splitlines():
                prefix = ""

                # Detect color codes and replace with text prefixes to the line
                for code, label in color_prefixes.items():
                    if f"\x1b[{code}m" in line:
                        prefix = label + " "
                        break

                clean_line = ansi_escape.sub("", line)
                if prefix:
                    formatted_text += f"{prefix}{clean_line}\n"
                else:
                    formatted_text += clean_line + "\n"

            return formatted_text

        test_results = [strip_ansi(r) for r in test_results]

        file_logger = logging_helper.get_file_logger()
        for result in test_results:
            file_logger.info(
                "%s %s", f"Test.{self.name}.{self.compose_file.stem}", result
            )

        return ExitCodes.VALIDATION_FAILURE if (True in test_has_failures) else ExitCodes.SUCCESS
