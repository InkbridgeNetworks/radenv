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
Events: the JSON objects that containers and actions report to radenv.
"""

import json


def parse_line(line: str | bytes) -> dict | None:
    """
    Turn one line from a listener into an event.

    A line is either a JSON object with a string "trigger", or a line in
    the radenv 1 format, "<trigger> <value>".  A radenv 1 value that is a
    JSON object or array becomes the parsed value of "msg", and any other
    value becomes the text of "msg".

    Args:
        line (str | bytes): One line, with or without the newline.

    Returns:
        dict | None: The event, or None when the line is neither format.
    """
    if isinstance(line, bytes):
        line = line.decode("utf-8", errors="backslashreplace")
    line = line.strip()

    if line.startswith("{"):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            return None
        if isinstance(event, dict) and isinstance(event.get("trigger"), str):
            return event
        return None

    trigger, _, value = line.partition(" ")
    if not trigger or not value:
        return None

    msg = value
    if value.lstrip().startswith(("{", "[")):
        try:
            msg = json.loads(value)
        except json.JSONDecodeError:
            pass
    return {"trigger": trigger, "msg": msg}


def text(value: object) -> str:
    """
    Return the text form of a JSON value: text as it is, and any other
    value as compact JSON, for example 5 as "5".
    """
    if isinstance(value, str):
        return value
    return json.dumps(value, separators=(",", ":"))
