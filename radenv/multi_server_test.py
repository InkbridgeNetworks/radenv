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

"""multi_server_test.py
This script is used to run tests for a multi-server setup in a CI environment.
It uses Docker Compose to set up the environment and runs tests against it.
"""

import asyncio
from collections.abc import Callable
import argparse
import os
import signal
import sys
from pathlib import Path

from radenv import DEFAULT_LISTENER_DIR, ExitCodes, logging_helper, tap
from radenv.crash_monitor import CrashMonitor
from radenv.states.state_tools import generate_states
from radenv.custom_test import (
    Test,
    create_test_logger,
)
from radenv.listener import ListenerType

DEBUG_LEVEL = 0
VERBOSE_LEVEL = 0

listener_dir: Path = None
enable_container_logs: bool = True

logging_helper.setup_logging()
logger = logging_helper.get_logger()

codes: list = []
async def cleanup_and_shutdown(task: asyncio.Task | None = None) -> None:
    """
    Clean up the tasks by cancelling them all and waiting for them to finish.
    """
    logger.info("Shutting down the tests...")
    logger.debug("Cleaning up tasks and shutting down the event loop...")
    if task is not None:
        if task.cancelled():
            logger.debug("Task %s was already cancelled.", task.get_name())
            codes.append(ExitCodes.GENERAL_EXCEPTION)
        elif (exc := task.exception()) is not None:
            logger.error("Task %s raised an exception: %s", task.get_name(), exc)
            codes.append(ExitCodes.GENERAL_EXCEPTION)
        else:
            logger.debug("Task %s completed with result: %s", task.get_name(), task.result())
            codes.append(task.result())

    tasks = [
        task
        for task in asyncio.all_tasks()
        if task is not asyncio.current_task()
    ]
    for task in tasks:
        logger.debug("Cancelling task: %s", task.get_name())
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

    logger.debug("Cleanup completed.")

    logger.debug("Stopping the event loop...")

    # Stop the event loop if it's running
    try:
        loop = asyncio.get_running_loop()

        if loop:
            loop.stop()

    except RuntimeError:
        # No running event loop
        pass
    logger.debug("Event loop stopped.")


class ArgumentParser(argparse.ArgumentParser):
    """
    An argument parser that exits with GENERAL_EXCEPTION on a usage error.
    argparse exits with 2, which radenv uses for a timeout.
    """

    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        self.exit(ExitCodes.GENERAL_EXCEPTION, f"{self.prog}: error: {message}\n")


def reporter(loop: asyncio.AbstractEventLoop,
             queue: asyncio.Queue) -> Callable[[dict], None]:
    """
    Return a function that adds an event to queue.  Actions run in executor
    threads, so the function hands the event to the loop.
    """
    return lambda event: loop.call_soon_threadsafe(queue.put_nowait, event)


def build_tests(
    loop: asyncio.AbstractEventLoop,
    config: Path | dict,
    compose_file: Path,
    seed: int | None = None,
    listener_type: ListenerType = ListenerType.SOCKET,
    force_build: bool = False,
    project_name: str | None = None,
    log_dir: Path = Path("logs"),
    setup_timeout: float = 300.0,
) -> list[Test]:
    """
    Build a list of Test objects from the configuration.

    Args:
        loop (asyncio.AbstractEventLoop): The event loop to use.
        config (Path | dict): Path to the configuration file/directory or a dictionary
          containing the config.
        compose_file (Path): Path to the Docker Compose file.
        seed (int | None): Seed for randomizing test states.
        setup_timeout (float): Longest time in seconds that the setup of
          each test may take, not counting image builds.

    Returns:
        list[Test]: List of Test objects.

    Raises:
        ValueError: If the configuration is invalid.
    """
    logger.debug("Building tests")

    tests = []

    if isinstance(config, Path) and config.is_dir():
        for test_file in config.glob("*.yml"):
            test_name = project_name if project_name else f"{test_file.stem}-{compose_file.stem}"
            test_logger = create_test_logger(test_name, compose_file.stem)

            match listener_type:
                case ListenerType.SOCKET:
                    test_listener_path = Path(
                        listener_dir, test_name + ".sock"
                    )
                case ListenerType.FILE:
                    test_listener_path = Path(
                        listener_dir, test_name + ".txt"
                    )
                case _:
                    raise ValueError(
                        f"Unsupported listener type: {listener_type}"
                    )

            try:
                monitor = CrashMonitor(test_name, loop, test_logger, log_dir)
                queue: asyncio.Queue = asyncio.Queue()
                containers: dict[str, str] = {}
                timeout, environment_timeout, states = generate_states(
                    loop, test_file, test_name, test_logger, seed=seed,
                    monitor=monitor,
                    report=reporter(loop, queue),
                    containers=containers,
                )
                tests.append(
                    Test(
                        name=test_name,
                        states=states,
                        compose_file=compose_file,
                        timeout=timeout,
                        listener_dest=test_listener_path,
                        detail_level=VERBOSE_LEVEL,
                        loop=loop,
                        logger=test_logger,
                        force_build=force_build,
                        project_name=project_name,
                        log_dir=log_dir,
                        monitor=monitor,
                        queue=queue,
                        containers=containers,
                        setup_timeout=(environment_timeout
                                   if environment_timeout is not None
                                   else setup_timeout),
                    )
                )
            except ValueError as e:
                # Stop the run before any container starts, as for a single
                # test file.  Skipping the file would let the run pass
                # without the test.
                raise ValueError(f"Invalid configuration in {test_file}: {e}") from e
    else:
        try:
            if project_name:
                test_name = project_name
            elif isinstance(config, Path) and config.is_file():
                test_name = f"{config.stem}-{compose_file.stem}"
            else:
                test_name = f"custom_test-{compose_file.stem}"
            test_logger = create_test_logger(test_name, compose_file.stem)

            match listener_type:
                case ListenerType.SOCKET:
                    test_listener_path = Path(
                        listener_dir, test_name + ".sock"
                    )
                case ListenerType.FILE:
                    test_listener_path = Path(
                        listener_dir, test_name + ".txt"
                    )
                case _:
                    raise ValueError(
                        f"Unsupported listener type: {listener_type}"
                    )

            monitor = CrashMonitor(test_name, loop, test_logger, log_dir)
            queue: asyncio.Queue = asyncio.Queue()
            containers: dict[str, str] = {}
            timeout, environment_timeout, states = generate_states(
                loop, config, test_name, test_logger, seed=seed,
                monitor=monitor,
                report=reporter(loop, queue),
                containers=containers,
            )
            tests.append(
                Test(
                    name=test_name,
                    states=states,
                    compose_file=compose_file,
                    timeout=timeout,
                    listener_dest=test_listener_path,
                    detail_level=VERBOSE_LEVEL,
                    loop=loop,
                    logger=test_logger,
                    force_build=force_build,
                    project_name=project_name,
                    log_dir=log_dir,
                    monitor=monitor,
                    queue=queue,
                    containers=containers,
                    setup_timeout=(environment_timeout
                                   if environment_timeout is not None
                                   else setup_timeout),
                )
            )
        except ValueError as e:
            raise ValueError(f"Invalid configuration: {e}") from e

    return tests


async def run_tests(tests: list[Test],
                    jobs: asyncio.Semaphore | None = None) -> int:
    """
    Run the tests of one compose file at the same time.  An exception in one
    test stops only that test.  A failed action also stops only the test of
    the action.

    Args:
        tests (list[Test]): List of Test objects to run.
        jobs (asyncio.Semaphore | None): Limits how many tests run at once.
            Every compose file shares the same semaphore, and None means no
            limit.  A test waits for the semaphore before Test.run() starts.
            The wait does not count towards the setup timeout or the test
            timeout.

    Returns:
        int: The worst exit code of the tests.  A test that raised counts as
            GENERAL_EXCEPTION.
    """
    async def run_one(test: Test) -> int:
        if jobs is None:
            return await test.run(enable_container_logs)
        async with jobs:
            return await test.run(enable_container_logs)

    results = await asyncio.gather(*(run_one(test) for test in tests),
                                   return_exceptions=True)
    codes = []
    for test, result in zip(tests, results):
        if isinstance(result, BaseException):
            logger.error("Test %s stopped with an error: %s", test.name, result)
            codes.append(ExitCodes.GENERAL_EXCEPTION)
        else:
            codes.append(result)

    if ExitCodes.GENERAL_EXCEPTION in codes:
        logger.info("Tests completed with errors.")
    else:
        logger.info("All tests completed.")
    return ExitCodes.worst(codes)


async def run_compose_files(test_sets: list[list[Test]], jobs: int = 0) -> int:
    """
    Run the tests of each compose file at the same time.  An exception in
    the tests of one compose file does not stop the others.

    Args:
        test_sets (list[list[Test]]): The tests of each compose file.
        jobs (int): The most tests that run at once, over all compose
            files.  0 means no limit.  Each test has a separate Compose
            network, and Docker runs out of network addresses when too many
            tests run at once.

    Returns:
        int: The worst exit code of all compose files.
    """
    limit = asyncio.Semaphore(jobs) if jobs else None
    results = await asyncio.gather(
        *(run_tests(tests, limit) for tests in test_sets),
        return_exceptions=True,
    )
    return ExitCodes.worst([
        ExitCodes.GENERAL_EXCEPTION if isinstance(r, BaseException) else r
        for r in results
    ])


def main(
    compose_source: Path,
    configs: Path | dict,
    listener_type: ListenerType = ListenerType.SOCKET,
    **kwargs,
) -> int:
    """
    Main function to run the multi-server tests.

    Args:
        compose_source (Path): A Docker Compose file, or a directory whose
            compose files run at the same time.
        configs (Path | dict): Path to the test configuration file or a dictionary
            containing the config.
        **kwargs: Additional keyword arguments.

    Returns:
        int: 0 if all tests passed, non-zero if any test had failures or an error occurred.
    """
    # Run a test in an asynchronous event loop
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    try:
        # Add a signal handler to gracefully handle shutdown
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(
                sig, lambda: asyncio.create_task(cleanup_and_shutdown())
            )

        if compose_source.is_dir():
            compose_files = sorted(compose_source.glob("*.yml"))
        elif compose_source.is_file():
            compose_files = [compose_source]
        else:
            compose_files = []

        if not compose_files:
            logger.error(
                "Invalid compose source: %s. Must be a compose file or a "
                "directory of compose files.",
                compose_source,
            )
            return ExitCodes.GENERAL_EXCEPTION

        test_sets = []
        for compose_file in compose_files:
            logger.info("Running tests for compose file: %s", compose_file)
            test_sets.append(build_tests(
                loop,
                configs,
                compose_file,
                seed=kwargs.get("seed"),
                listener_type=listener_type,
                force_build=kwargs.get("force_build", False),
                project_name=kwargs.get("project_name"),
                log_dir=kwargs.get("log_dir", Path("logs")),
                setup_timeout=kwargs.get("setup_timeout", 300.0),
            ))

        test_count = sum(len(tests) for tests in test_sets)
        if kwargs.get("project_name") and test_count > 1:
            logger.error(
                "--project-name gives every test the same compose project, "
                "but there are %d tests.  Use --project-name with one test "
                "file and one compose file.",
                test_count,
            )
            return ExitCodes.GENERAL_EXCEPTION

        # One task for all compose files, because cleanup_and_shutdown()
        # cancels every other task.
        test_task = loop.create_task(
            run_compose_files(test_sets, kwargs.get("jobs", 0)))
        test_task.add_done_callback(
            lambda task: asyncio.create_task(cleanup_and_shutdown(task))
        )

        # cleanup_and_shutdown() stops the loop once the tests finish.
        loop.run_forever()
    except Exception as e:
        logger.error("An error occurred while running tests: %s", e)
        return ExitCodes.GENERAL_EXCEPTION
    finally:
        logger.debug("Closing the event loop...")
        loop.close()

    logger.info("Multi-server tests completed.")

    if kwargs.get("tap"):
        tests = [test for tests in test_sets for test in tests]
        sys.stdout.write(tap.run_document([
            (test.name, test.tap_body(tap.INDENT),
             test.exit_code == ExitCodes.SUCCESS) for test in tests]))

    # A signal stopped the loop before any run recorded a code.
    if not codes:
        return ExitCodes.GENERAL_EXCEPTION

    return ExitCodes.worst(codes)

def non_negative_int(text: str) -> int:
    """
    Parse a whole number of 0 or more.  Raise argparse.ArgumentTypeError
    for any other text.
    """
    try:
        value = int(text)
    except ValueError:
        value = -1
    if value < 0:
        raise argparse.ArgumentTypeError(f"must be 0 or more, not {text!r}")
    return value


def parse_args(args=None, prog=__package__) -> argparse.Namespace:
    """
    Parses command line arguments for the main function.

    Args:
        args (list, optional): List of command line arguments. Defaults to None.
        prog (str, optional): Program name. Defaults to __package__.
    Returns:
        argparse.Namespace: Parsed command line arguments.
    """
    parser = ArgumentParser(
        prog=prog,
        description="Run Docker client with specified compose file.",
    )
    parser.add_argument(
        "--compose",
        type=Path,
        dest="compose_source",
        metavar="compose_source",
        help="Path to the Docker Compose file.",
        default=Path(Path.cwd(), "environments"),
    )
    parser.add_argument(
        "-c",
        "--config",
        dest="config_file",
        type=str,
        help="Path to the configuration file.",
        default=None,
    )
    parser.add_argument(
        "-t",
        "--test",
        dest="test",
        type=Path,
        help="Path to the test configuration file.",
        default=Path(Path.cwd(), "tests"),
    )
    parser.add_argument(
        "-d",
        "--data",
        dest="data_path",
        type=Path,
        help="Path to the data directory.",
        default=Path(
            os.getenv("DATA_PATH", str(Path(Path.cwd(), "data")))
        ),  # os.getenv wants a string, we want a Path at the end
    )
    parser.add_argument(
        "--filter",
        dest="filter",
        type=str,
        help="Filter test logs by name. Format is a comma separated list of test names.",
        default=None,
    )
    parser.add_argument(
        "-o",
        "--output",
        dest="output",
        type=str,
        help="Path to output log file.",
        default=Path(Path.cwd(), "multi_server_test.log"),
    )
    parser.add_argument(
        "-s",
        "--seed",
        dest="seed",
        type=int,
        help="Random seed for shuffling test states.",
        default=None,
    )
    parser.add_argument(
        "--listener-dir",
        dest="listener_dir",
        type=Path,
        help="Path to the directory to store listener files.",
        default=DEFAULT_LISTENER_DIR,
    )
    parser.add_argument(
        "--use-files",
        dest="use_files",
        action="store_true",
        help="Use file-based listeners instead of socket-based listeners.",
        default=False,
    )
    parser.add_argument(
        "--debug",
        "-x",
        dest="debug",
        action="count",
        help="Enable debug logging.",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        dest="verbose",
        action="count",
        help="List the events of each check in the results.  Give the flag "
             "twice to also list every event of each state.",
    )
    parser.add_argument(
        "--log-dir",
        dest="log_dir",
        type=Path,
        help="Path to the directory to store test logs.",
        default=Path(Path.cwd(), "logs"),
    )
    parser.add_argument(
        "--force-build",
        dest="force_build",
        action="store_true",
        default=False,
        help="Force building Docker images even if they already exist locally.",
    )
    parser.add_argument(
        "--project-name",
        dest="project_name",
        type=str,
        default=None,
        help="Docker Compose project name. Defaults to <test-name>-<compose-file-stem>.",
    )
    parser.add_argument(
        "--tap",
        dest="tap",
        action="store_true",
        default=False,
        help="Write the results of the run to stdout in TAP version 14, and "
             "write the other output to stderr.",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        dest="jobs",
        type=non_negative_int,
        default=0,
        help="The most tests that run at once, over all environment files.  "
             "0 runs every test at once.  Defaults to 0.",
    )
    parser.add_argument(
        "--setup-timeout",
        dest="setup_timeout",
        type=float,
        default=300.0,
        help="Longest time in seconds that the setup of each test may take, "
             "not counting image builds.  radenv reports a test whose setup "
             "takes longer as a timeout (exit code 2).  Defaults to 300.",
    )
    parser.add_argument(
        "--enable-container-logs",
        dest="enable_container_logs",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Stream per-container logs to <log-dir>/<container>.log.  Use "
             "--no-enable-container-logs to disable.  A failed compose up "
             "always captures container logs regardless of this flag.",
    )
    return parser.parse_args(args)


def interface() -> None:
    """
    Interface function to parse arguments and run the main function.
    """
    parsed_args = parse_args()

    # Default exit code
    ret = ExitCodes.SUCCESS

    if parsed_args.tap:
        logging_helper.send_info_to_stderr()

    if parsed_args.debug:
        logging_helper.add_debug_logging()

        global DEBUG_LEVEL
        DEBUG_LEVEL = parsed_args.debug
        logger.info("Debug mode enabled. Debug level: %d", DEBUG_LEVEL)

    # Set the DATA_PATH environment variable based on the parsed argument
    if not parsed_args.data_path.exists():
        logger.error(
            "Data path %s does not exist.",
            parsed_args.data_path,
        )
        logger.info("Exiting.")
        return ExitCodes.VALIDATION_FAILURE
    logger.debug("Setting DATA_PATH to %s", parsed_args.data_path)
    os.environ["DATA_PATH"] = str(parsed_args.data_path)

    logging_helper.setup_file_logging(parsed_args.output)
    file_logger = logging_helper.get_file_logger()

    if parsed_args.verbose:
        global VERBOSE_LEVEL
        VERBOSE_LEVEL = parsed_args.verbose
        logger.debug("Listing the checks that passed in the results")

    if parsed_args.filter:
        filter_names = [
            f"Test.{name.strip()}" for name in parsed_args.filter.split(",")
        ]

        # Add a filter to the logger to only show messages that contain the filter string
        logger.debug("Adding name filters %s", filter_names)

        logging_helper.add_name_filter(filter_names)
        logging_helper.add_message_filter(filter_names, logger_obj=file_logger)

        logger.info("Filtering logs by name: %s", parsed_args.filter)

    if parsed_args.listener_dir:
        if not parsed_args.listener_dir.exists():
            logger.debug(
                "Listener directory %s does not exist, creating it.",
                parsed_args.listener_dir,
            )
            try:
                parsed_args.listener_dir.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                logger.error(
                    "Stopping, could not create listener directory %s: %s. "
                    "Pass --listener-dir with a directory you can write to",
                    parsed_args.listener_dir, e.strerror,
                )
                return ExitCodes.GENERAL_EXCEPTION

        global listener_dir
        listener_dir = parsed_args.listener_dir

    if parsed_args.use_files:
        listener_type = ListenerType.FILE
    else:
        listener_type = ListenerType.SOCKET

    logger.debug("Using listener directory: %s", listener_dir)
    os.environ["LISTENER_DIR"] = str(listener_dir)

    log_dir = parsed_args.log_dir
    if not log_dir.exists():
        logger.debug("Log directory %s does not exist, creating it.", log_dir)
        log_dir.mkdir(parents=True, exist_ok=True)
    logger.debug("Using log directory: %s", log_dir)

    global enable_container_logs
    enable_container_logs = parsed_args.enable_container_logs
    logger.debug("Container logs enabled: %s", enable_container_logs)

    if parsed_args.config_file:
        try:
            # Generate the compose and test config files
            from radenv.config_builder import (
                generate_configs,
                write_yaml_to_file,
            )

            compose_configs, test_configs = generate_configs(
                Path(parsed_args.config_file)
            )
        except (FileNotFoundError, ValueError) as e:
            logger.error("Error generating config files: %s", e)
            return ExitCodes.GENERAL_EXCEPTION

        if compose_configs:
            write_yaml_to_file(
                compose_configs,
                Path(Path.cwd(), "docker-compose.yml"),
            )
        if test_configs:
            ret = main(
                compose_source=Path(Path.cwd(), "docker-compose.yml"),
                configs=test_configs,
                seed=parsed_args.seed,
                listener_type=listener_type,
                force_build=parsed_args.force_build,
                project_name=parsed_args.project_name,
                log_dir=log_dir,
                setup_timeout=parsed_args.setup_timeout,
                tap=parsed_args.tap,
                jobs=parsed_args.jobs,
            )
        else:
            ret = main(
                compose_source=Path(Path.cwd(), "docker-compose.yml"),
                configs=parsed_args.test,
                seed=parsed_args.seed,
                listener_type=listener_type,
                force_build=parsed_args.force_build,
                project_name=parsed_args.project_name,
                log_dir=log_dir,
                setup_timeout=parsed_args.setup_timeout,
                tap=parsed_args.tap,
                jobs=parsed_args.jobs,
            )

    else:
        ret = main(
            compose_source=parsed_args.compose_source,
            configs=parsed_args.test,
            seed=parsed_args.seed,
            listener_type=listener_type,
            force_build=parsed_args.force_build,
            project_name=parsed_args.project_name,
            log_dir=log_dir,
            setup_timeout=parsed_args.setup_timeout,
            tap=parsed_args.tap,
            jobs=parsed_args.jobs,
        )

    # Return default exit code
    sys.exit(ret)


if __name__ == "__main__":
    sys.exit(interface())
