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

"""
Detect when a container or background command of a test fails, and when
the containers of a test become healthy.
"""

import asyncio
import json
import logging
import signal
from pathlib import Path


def describe_exit(code: int) -> str:
    """
    Describe an exit code, naming the signal if the code reports one.
    `docker exec` reports signal N as 128 + N, and asyncio as -N.

    Args:
        code (int): The exit code.

    Returns:
        str: For example "code 139 (SIGSEGV)" or "signal SIGSEGV".
    """
    try:
        if code < 0:
            return f"signal {signal.Signals(-code).name}"
        return f"code {code} ({signal.Signals(code - 128).name})"
    except ValueError:
        return f"code {code}"


class CrashMonitor:
    """
    Record the first failure of a test's containers or background commands.

    A failure is a non-zero exit, or a container starting a second time,
    since a restart policy hides the exit.  Exit code 0 is not a failure:
    FreeRADIUS exits 0 when its load generator completes.

    Also record which containers have become healthy, or have exited.
    """

    def __init__(self, project: str, loop: asyncio.AbstractEventLoop,
                 logger: logging.Logger, log_dir: Path) -> None:
        self.project = project
        self.loop = loop
        self.logger = logger
        self.log_dir = log_dir

        self.failed: asyncio.Future = loop.create_future()

        self.watching = False
        self.started: set[str] = set()
        self.healthy: set[str] = set()
        self.exited: set[str] = set()
        self.changed = asyncio.Event()
        self.events_process: asyncio.subprocess.Process = None
        self.events_task: asyncio.Task = None
        self.commands: list[asyncio.subprocess.Process] = []
        self.command_tasks: list[asyncio.Task] = []

    def __fail(self, reason: str) -> None:
        """
        Record a failure, unless stopped or a failure is already recorded.

        Args:
            reason (str): A description of the failure.
        """
        if not self.watching or self.failed.done():
            return
        self.logger.error("%s", reason)
        self.failed.set_result(reason)
        self.changed.set()

    async def watch(self) -> None:
        """
        Start watching the project's containers.  Call before they start,
        so that a restart can be told apart from the first start.

        Raises:
            RuntimeError: If `docker system info` fails.
        """
        info = await asyncio.create_subprocess_exec(
            "docker", "system", "info", "--format", "{{.SystemTime}}",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
        )
        since, _ = await info.communicate()
        if info.returncode != 0:
            raise RuntimeError(
                "Could not read the time of the Docker daemon, "
                "docker system info failed"
            )

        self.watching = True
        # --since compares against the daemon's clock, not ours.
        self.events_process = await asyncio.create_subprocess_exec(
            "docker", "events",
            "--since", since.decode().strip(),
            "--format", "{{json .}}",
            "--filter", "type=container",
            "--filter", f"label=com.docker.compose.project={self.project}",
            "--filter", "event=start",
            "--filter", "event=die",
            "--filter", "event=health_status",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
        )
        self.events_task = self.loop.create_task(self.__read_events())

    async def __read_events(self) -> None:
        """
        Record a failure for a non-zero container exit or a restart, and
        record healthy and exited containers.
        """
        async for line in self.events_process.stdout:
            event = json.loads(line)
            action = event.get("Action")
            attributes = event.get("Actor", {}).get("Attributes", {})
            name = attributes.get("name", "unknown")

            match action:
                case "start":
                    if name in self.started:
                        self.__fail(f"Container {name} restarted")
                    self.started.add(name)
                case "health_status: healthy":
                    self.healthy.add(name)
                case "die":
                    self.exited.add(name)
                    code = int(attributes.get("exitCode", 0))
                    if code != 0:
                        self.__fail(
                            f"Container {name} exited with {describe_exit(code)}"
                        )
                    else:
                        self.logger.info("Container %s exited with code 0", name)
            self.changed.set()

    async def wait_healthy(self, containers: set[str]) -> None:
        """
        Wait until each container is healthy or has exited, or a failure
        is recorded.  An exited container counts, since a load generator
        exits when it completes.

        Args:
            containers (set[str]): The names of the containers.
        """
        while not (containers <= self.healthy | self.exited
                   or self.failed.done()):
            self.changed.clear()
            await self.changed.wait()

    def run_detached(self, container: str, command: str) -> None:
        """
        Start a command in a container, and record a failure if it exits
        non-zero.  Called from action threads; blocks until the command has
        started, so must not be called from the event loop thread.

        Args:
            container (str): The name of the container.
            command (str): The command, which bash runs.
        """
        asyncio.run_coroutine_threadsafe(
            self.__start_command(container, command), self.loop
        ).result()

    async def __start_command(self, container: str, command: str) -> None:
        """
        Start a command, logging its output to
        `<log_dir>/<container>.commands.log`.

        Args:
            container (str): The name of the container.
            command (str): The command, which bash runs.
        """
        with open(Path(self.log_dir, f"{container}.commands.log"), "ab") as log:
            process = await asyncio.create_subprocess_exec(
                "docker", "exec", container, "bash", "-c", command,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=log,
                stderr=asyncio.subprocess.STDOUT,
            )
        self.commands.append(process)
        self.command_tasks.append(
            self.loop.create_task(self.__wait_command(container, command, process))
        )

    async def __wait_command(self, container: str, command: str,
                             process: asyncio.subprocess.Process) -> None:
        """
        Record a failure if a background command exits non-zero.
        """
        code = await process.wait()

        last_line = command.strip().splitlines()[-1].strip()
        if code != 0:
            self.__fail(
                f"Background command in {container} exited with "
                f"{describe_exit(code)}: {last_line}"
            )
        else:
            self.logger.info(
                "Background command in %s exited with code 0: %s",
                container, last_line,
            )

    async def stop(self) -> None:
        """
        Stop watching, and terminate `docker events` and the background
        commands.  Call before cleanup stops the containers.
        """
        self.watching = False

        processes = list(self.commands)
        if self.events_process:
            processes.append(self.events_process)
        for process in processes:
            if process.returncode is None:
                process.terminate()

        tasks = list(self.command_tasks)
        if self.events_task:
            tasks.append(self.events_task)
        await asyncio.gather(*tasks, return_exceptions=True)
