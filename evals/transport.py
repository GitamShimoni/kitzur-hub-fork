"""HTTP transports between the backend's ``AIClient`` and the AI service: the base and record.

The replay side lives in ``evals.replay``. Every transport keeps each request it handles in
``sent``, so a scorer can read what the pipeline sent the model (for example the retrieved
excerpts of an ask-the-lecture call).
"""

import hashlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

import httpx
from kitzur_contracts.ai_routes import HEALTH

from evals import messages
from evals.recording_files import (
    LINE_BREAK,
    RecordingError,
    RecordingKey,
    write_recording,
)
from evals.types import UTF8, RecordedCall, Recording

CONTENT_TYPE = "content-type"
ACCEPT_ENCODING = "accept-encoding"
# Recordings store readable text, so the AI service must not compress its replies.
IDENTITY = "identity"
HEALTHY = {"status": "ok"}


class RecordingNotSaved(RecordingError):
    """A live call failed in transit, so its recording was not written over the committed one."""


class CaseTransport(httpx.BaseTransport):
    """A transport used for one recording; ``finish`` runs once its calls are over."""

    def __init__(self) -> None:
        """Start with no requests seen."""
        self.sent: list[httpx.Request] = []

    def finish(self, *, completed: bool) -> None:
        """Check or save what was done once it is over; the subclass decides which.

        Args:
            completed: False when the pipeline raised, so there is nothing left to check.
        """


@dataclass
class _Capture:
    """One forwarded call; its body fills in as the backend reads the reply."""

    method: str
    path: str
    request_sha256: str
    status: int
    content_type: str
    body: bytearray = field(default_factory=bytearray)

    def recorded(self) -> RecordedCall:
        """Freeze the capture into a recording entry."""
        return RecordedCall(
            method=self.method,
            path=self.path,
            request_sha256=self.request_sha256,
            status=self.status,
            content_type=self.content_type,
            body_lines=bytes(self.body).decode(UTF8).split(LINE_BREAK),
        )


class _TeeStream(httpx.SyncByteStream):
    """Passes a reply through chunk by chunk while keeping a copy, so streaming stays live."""

    def __init__(
        self,
        inner: httpx.SyncByteStream,
        capture: _Capture,
        on_error: Callable[[BaseException], None],
    ) -> None:
        """Wrap ``inner``, copy its bytes into ``capture`` and report a broken stream."""
        self._inner = inner
        self._chunks = iter(inner)
        self._capture = capture
        self._on_error = on_error
        self._errored = False

    def __iter__(self) -> Iterator[bytes]:
        """Yield each chunk as it arrives, keeping a copy.

        Raises:
            BaseException: Whatever broke the stream, after reporting it.
        """
        try:
            for chunk in self._chunks:
                self._capture.body.extend(chunk)
                yield chunk
        except GeneratorExit:
            # The backend stopped reading at the result event: normal, and drained on close.
            raise
        except BaseException as exc:
            self._errored = True
            self._on_error(exc)
            raise

    def close(self) -> None:
        """Read what the backend left unread (it stops at the result event), then close.

        Developer note: draining keeps the recording a faithful copy of the whole reply, so a
        replay serves exactly what the live service sent. A broken stream is not drained, and
        the connection is closed whatever happens.
        """
        try:
            if not self._errored:
                for chunk in self._chunks:
                    self._capture.body.extend(chunk)
        except Exception as exc:
            self._on_error(exc)
            raise
        finally:
            self._inner.close()


class RecordingTransport(CaseTransport):
    """Forwards every call to the AI service and records the exchange for offline replay."""

    def __init__(
        self,
        key: RecordingKey,
        model: str,
        target: Path | None,
        inner: httpx.BaseTransport | None = None,
    ) -> None:
        """Record ``key``'s calls.

        Args:
            key: The recording being made.
            model: The model label stored with the recording.
            target: Recording root to write under; None records only in memory (a live run
                without ``--record``).
            inner: The transport that reaches the AI service; a real HTTP transport by default.
        """
        super().__init__()
        self._key = key
        self._model = model
        self._target = target
        self._inner = inner or httpx.HTTPTransport()
        self._captures: list[_Capture] = []
        self._error: BaseException | None = None
        # Parallel pipeline calls record from several threads.
        self._lock = Lock()

    def _failed(self, exc: BaseException) -> None:
        """Remember the first call that broke in transit."""
        with self._lock:
            if self._error is None:
                self._error = exc

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Forward the call, record its request hash, status, content type and body."""
        if request.url.path == HEALTH.path:
            return self._inner.handle_request(request)
        request.headers[ACCEPT_ENCODING] = IDENTITY
        content = request.read()
        with self._lock:
            self.sent.append(request)
        try:
            response = self._inner.handle_request(request)
        except BaseException as exc:
            self._failed(exc)
            raise
        capture = _Capture(
            method=request.method,
            path=request.url.path,
            request_sha256=hashlib.sha256(content).hexdigest(),
            status=response.status_code,
            content_type=response.headers.get(CONTENT_TYPE, ""),
        )
        with self._lock:
            self._captures.append(capture)
        stream = response.stream
        if not isinstance(stream, httpx.SyncByteStream):
            stream = httpx.ByteStream(response.read())
        return httpx.Response(
            response.status_code,
            headers=response.headers,
            stream=_TeeStream(stream, capture, self._failed),
            extensions=response.extensions,
        )

    def recording(self) -> Recording:
        """Return everything recorded so far."""
        return Recording(
            folder=self._key.folder,
            name=self._key.name,
            model=self._model,
            recorded_at=datetime.now(UTC),
            calls=[capture.recorded() for capture in self._captures],
        )

    def finish(self, *, completed: bool) -> None:
        """Write the recording when a target was given, then close the connection pool.

        A run whose pipeline failed is still written, so offline replays the failure; a run
        where a call broke in transit (timeout, dropped connection) is not.

        Args:
            completed: Ignored: only transport failures stop the write.

        Raises:
            RecordingNotSaved: A call broke in transit, so the old recording was kept.
        """
        del completed
        try:
            if self._target is None:
                return
            if self._error is not None:
                raise RecordingNotSaved(
                    messages.RECORDING_NOT_SAVED.format(key=self._key, error=self._error)
                )
            write_recording(self._key, self._target, self.recording())
        finally:
            self._inner.close()
