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
    Simulate packet loss on specified containers.

    Args:
        targets (list[ValidContainer]): List of valid containers to apply packet loss.
        interface (str): The network interface to apply packet loss on.
        loss (float): Percentage of packet loss to simulate.
    """
    docker.execute(
        source,
        [
            "bash",
            "-c",
            f"tc qdisc replace dev {interface} root netem loss {loss}%",
        ],
        detach=True,
    )

    # Verify that the packet loss is applied
    result = docker.execute(
        source,
        ["tc", "qdisc", "show", "dev", interface],
        detach=False,
    )

    if f"loss {loss}%" not in result:
        logger.error(
            f"Failed to verify packet loss on {source} ({interface})."
        )
        logger.debug(f"tc output:\n{result}")
        return

    logger.debug(f"Applied {loss}% packet loss on {source} ({interface})")
    return


EVENTS_MAP.update({"packet_loss": packet_loss})


def get_events() -> dict[str, callable]:
    """
    Returns a dictionary of available network events that can be performed on containers.

    Returns:
        dict[str, callable]: A dictionary mapping event names to their corresponding functions.
    """
    return EVENTS_MAP
