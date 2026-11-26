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

"""Module for RADIUS-related events in a multi-server CI environment."""

from collections.abc import Callable
import logging
import re
import threading
from typing import Union

from python_on_whales import Container, docker
from python_on_whales.exceptions import DockerException


ValidContainer = Union[Container, str]

EVENTS_MAP = {}  # A mapping of event names to their functions.


def address(source: ValidContainer, target: ValidContainer) -> str:
    """
    Return the address of target on a network that source shares, or the
    name of target if they share none.  Docker DNS cannot resolve a
    container name longer than 63 characters.
    """
    source_networks = docker.container.inspect(source).network_settings.networks
    target_networks = docker.container.inspect(target).network_settings.networks
    for name, network in target_networks.items():
        if name in source_networks and network.ip_address:
            return network.ip_address
    return str(target)


REPLY = re.compile(r"^Received (\S+)", re.MULTILINE)


def access_request(
    source: ValidContainer,
    target: ValidContainer,
    secret: str,
    username: str,
    password: str,
    logger: logging.Logger,
    report: Callable[[dict], None] | None = None,
) -> None:
    """
    Send an Access-Request with radtest, from source to target.

    radtest runs in the background, so the state carries on while radtest
    waits for the reply.  The action then reports the trigger
    access_request_reply, with the type of the reply (for example
    Access-Accept), or "none" when no reply arrived.

    Args:
        source (ValidContainer): The container that runs radtest.
        target (ValidContainer): The container that receives the request.
        secret (str): The shared secret.
        username (str): The User-Name of the request.
        password (str): The User-Password of the request.
        logger (logging.Logger): Logger for the test.
        report (Callable | None): Adds an event to the events of the test.
    """
    logger.debug(
        "Sending RADIUS access request from %s to %s for user %s",
        source,
        target,
        username,
    )
    command = (f"echo {password} | radtest {username} {password} "
               f"{address(source, target)} 0 {secret} || true")

    if report is None:
        docker.execute(source, ["bash", "-c", command], detach=True)
        return

    threading.Thread(target=report_reply,
                     args=(source, command, report, logger),
                     daemon=True).start()


def report_reply(source: ValidContainer, command: str,
                 report: Callable[[dict], None],
                 logger: logging.Logger) -> None:
    """
    Run radtest, then report the type of the reply as access_request_reply.
    """
    try:
        output = docker.execute(source, ["bash", "-c", command])
    except DockerException as e:
        # Cleanup stops the container while radtest still waits.
        logger.debug("radtest in %s did not finish: %s", source, e)
        return

    match = REPLY.search(output or "")
    report({"trigger": "access_request_reply",
            "msg": match.group(1) if match else "none"})


EVENTS_MAP.update(
    {"access_request": access_request, "radius_request": access_request}
)


def get_events() -> dict[str, callable]:
    """
    Returns a dictionary of available RADIUS events.

    Returns:
        dict[str, callable]: A dictionary mapping event names to their corresponding functions.
    """
    return EVENTS_MAP
