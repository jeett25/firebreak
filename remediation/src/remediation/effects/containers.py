"""Restarting a container, through the Docker Engine API over the mounted socket.

Why the raw API rather than the `docker` SDK: the SDK is synchronous and would need a thread
for every call, and it pulls in a dependency tree to use three endpoints. httpx speaks to a
unix socket directly with `AsyncHTTPTransport(uds=...)`, which is one argument.

Why only three endpoints: `GET /containers/{id}/json` to establish that the container exists
and is running (the precondition), `POST /containers/{id}/restart`, and `GET /_ping` for
health. There is deliberately no create, no exec and no remove -- the surface is what the
action catalog needs and not one call more, because this process holds the socket.

A note on the trust boundary, said plainly because it is the sharpest edge in the system: the
Docker socket is root on the host. The container name that reaches `restart` has been through
the policy's allow-list and deny-list first, and the API is addressed by name in a path
segment that is percent-encoded. It is still the thing to look at first in a review.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

# Docker's API version. Pinned rather than negotiated: an unpinned path resolves to whatever
# the daemon considers current, which is a different shape on a different machine.
API = "v1.44"


class DockerUnavailable(RuntimeError):
    """No socket, or the daemon did not answer. Reported, never guessed around."""


class ContainerUnknown(RuntimeError):
    """No container by that name. Not created: this service restarts, it does not deploy."""


@dataclass(frozen=True)
class ContainerState:
    name: str
    status: str
    running: bool
    started_at: str
    image: str


class ContainerControl:
    """Injected into the runner, so a dry run can inspect without a restart being possible."""

    def __init__(self, socket_path: str, timeout: float = 60.0) -> None:
        self.socket_path = socket_path
        self._timeout = timeout
        self._client: httpx.AsyncClient | None = None

    @property
    def configured(self) -> bool:
        """Whether a socket is even mounted. Checked before anything promises a restart."""
        try:
            return Path(self.socket_path).is_socket()
        except OSError:
            return False

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            if not self.configured:
                raise DockerUnavailable(
                    f"no Docker socket at {self.socket_path}, so this service cannot restart "
                    "containers. Mount it to enable restart_service."
                )
            self._client = httpx.AsyncClient(
                transport=httpx.AsyncHTTPTransport(uds=self.socket_path),
                # The host part is ignored for a unix socket but httpx requires one.
                base_url="http://docker",
                timeout=self._timeout,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _request(self, method: str, path: str) -> httpx.Response:
        try:
            response = await self._http().request(method, f"/{API}{path}")
        except httpx.HTTPError as exc:
            raise DockerUnavailable(
                f"the Docker daemon did not answer: {type(exc).__name__}"
            ) from exc
        if response.status_code == 404:
            raise ContainerUnknown(response.text.strip()[:200] or "no such container")
        if response.is_error:
            raise DockerUnavailable(
                f"Docker answered {response.status_code}: {response.text.strip()[:200]}"
            )
        return response

    async def reachable(self) -> bool:
        """For /health. Information, not liveness: a lab that is down is not a broken
        remediation service, it is a remediation service with nothing to remediate."""
        if not self.configured:
            return False
        try:
            await self._request("GET", "/_ping")
        except (DockerUnavailable, ContainerUnknown):
            return False
        return True

    async def inspect(self, name: str) -> ContainerState:
        response = await self._request("GET", f"/containers/{quote(name, safe='')}/json")
        body: dict[str, Any] = response.json()
        state = body.get("State") or {}
        return ContainerState(
            name=str(body.get("Name", "")).lstrip("/") or name,
            status=str(state.get("Status", "unknown")),
            running=bool(state.get("Running")),
            started_at=str(state.get("StartedAt", "")),
            image=str((body.get("Config") or {}).get("Image", "")),
        )

    async def restart(self, name: str, stop_timeout_seconds: int = 10) -> ContainerState:
        """Restart, then read the state back. The read is the point: a 204 from Docker means
        the request was accepted, not that the container came back."""
        await self._request(
            "POST", f"/containers/{quote(name, safe='')}/restart?t={stop_timeout_seconds}"
        )
        logger.info("restarted container", extra={"fields": {"container": name}})
        return await self.inspect(name)
