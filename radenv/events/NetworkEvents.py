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

"""Network Events for Multi-Server CI tests."""

import logging
from typing import Union

from python_on_whales import Container, docker
from python_on_whales.exceptions import DockerException
from python_on_whales.utils import run

ValidContainer = Union[Container, str]

EVENTS_MAP = {}  # A mapping of event names to their functions.

# The aliases and fixed IPv4 address of each disconnected container,
# keyed by (network, container), for reconnect() to restore.
_endpoints: dict[tuple[str, str], tuple[list[str], str | None]] = {}


def project_network(network: str, test_name: str) -> str:
    """
    Return the name of the test's compose network, or the name as given for
    a network outside the compose project.

    Args:
        network (str): The network, for example "default".
        test_name (str): The test, which names the compose project.

    Returns:
        str: The name of the network in Docker.
    """
    name = f"{test_name}_{network}"
    return name if docker.network.exists(name) else network


def disconnect(network: str, source: str, test_name: str,
               logger: logging.Logger) -> None:
    """
    Disconnect the host container from a network.

    Args:
        network (str): The network, for example "default".
        source (str): The host container.
        test_name (str): The test, which names the compose project.
        logger (logging.Logger): Logger for the test.

    Raises:
        ValueError: If the container is not connected to the network.
    """
    network = project_network(network, test_name)
    endpoints = docker.container.inspect(source).network_settings.networks
    if network not in endpoints:
        raise ValueError(f"{source} is not connected to network {network}")

    endpoint = endpoints[network]
    _endpoints[(network, source)] = (
        [alias for alias in endpoint.aliases or [] if alias != source],
        endpoint.ipam_config.ipv4_address if endpoint.ipam_config else None,
    )
    docker.network.disconnect(network, source)
    logger.info("Disconnected %s from network %s", source, network)


EVENTS_MAP.update({"disconnect": disconnect, "network_disconnect": disconnect})


def reconnect(network: str, source: str, test_name: str,
              logger: logging.Logger) -> None:
    """
    Reconnect the host container to a network, with the aliases and fixed
    address that disconnect() recorded.  Without the aliases, other
    containers cannot resolve the container by its service name.

    Args:
        network (str): The network, for example "default".
        source (str): The host container.
        test_name (str): The test, which names the compose project.
        logger (logging.Logger): Logger for the test.
    """
    network = project_network(network, test_name)
    aliases, address = _endpoints.pop((network, source), ([], None))

    command = docker.client_config.docker_cmd + ["network", "connect"]
    for alias in aliases:
        command += ["--alias", alias]
    if address:
        command += ["--ip", address]
    run(command + [network, source])
    logger.info("Reconnected %s to network %s", source, network)


EVENTS_MAP.update({"reconnect": reconnect, "network_reconnect": reconnect})


def packet_loss(
    source: ValidContainer, interface: str, loss: float, logger: logging.Logger
) -> None:
    """
    Drop a percentage of the packets that the host container sends on an
    interface.

    Args:
        source (ValidContainer): The host container.
        interface (str): The network interface, for example "eth0".
        loss (float): The percentage of packets to drop.
        logger (logging.Logger): Logger for the test.

    Raises:
        ValueError: If tc cannot apply the packet loss.
    """
    command = ["tc", "qdisc", "replace", "dev", interface, "root", "netem",
               "loss", f"{loss}%"]
    try:
        docker.execute(source, command)
    except DockerException as e:
        reason = (e.stderr or e.stdout or "").strip() or f"exit code {e.return_code}"
        raise ValueError(
            f"Could not apply {loss}% packet loss on {source} ({interface}): "
            f"{reason}"
        ) from e

    logger.info("Applied %s%% packet loss on %s (%s)", loss, source, interface)


EVENTS_MAP.update({"packet_loss": packet_loss})


def get_events() -> dict[str, callable]:
    """
    Returns a dictionary of available network events that can be performed on containers.

    Returns:
        dict[str, callable]: A dictionary mapping event names to their corresponding functions.
    """
    return EVENTS_MAP
