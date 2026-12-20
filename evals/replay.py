"""Replay a recording to the backend's ``AIClient`` offline, call by call."""

import hashlib
from pathlib import Path
from threading import Lock

import httpx
from kitzur_contracts.ai_routes import HEALTH

from evals import messages
from evals.recording_files import LINE_BREAK, RecordingError, RecordingKey, read_recording
from evals.transport import CONTENT_TYPE, HEALTHY, CaseTransport
from evals.types import UTF8, Recording


class ReplayError(RecordingError):
    """A recording no longer matches what the pipeline sends."""


class ReplayTransport(CaseTransport):
    """Answers each AI service call with its recorded reply, checking method and path.

    Developer note: calls a pipeline sends at once (lecture summary chunks) reach the service in
    any order, so a call first takes the unused recorded call with the same method, path and
    request body hash. A call whose body changed falls back to the next unused call on the same
    endpoint, then in recorded order, so a prompt change still replays whichever parallel call
    arrives first, and a call the recording lacks still fails loudly.
    """

    def __init__(self, key: RecordingKey, recording: Recording) -> None:
        """Replay ``recording`` for ``key``.

        Args:
            key: The recording being replayed, for error messages.
            recording: The recorded calls, in order.
        """
        super().__init__()
        self._key = key
        self._calls = recording.calls
        self._unused = list(range(len(recording.calls)))
        self._lock = Lock()

    @classmethod
    def load(cls, key: RecordingKey, root: Path) -> ReplayTransport:
        """Read a recording from ``root``.

        Raises:
            RecordingMissing: The recording file does not exist.
        """
        return cls(key, read_recording(key, root))

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        """Return the next recorded reply; health probes always pass and are never recorded.

        Raises:
            ReplayError: The pipeline made more calls than recorded, or a different one.
        """
        if request.url.path == HEALTH.path:
            return httpx.Response(httpx.codes.OK, json=HEALTHY)
        content = request.read()
        with self._lock:
            self.sent.append(request)
            index = self._take(request, hashlib.sha256(content).hexdigest())
        call = self._calls[index]
        body = LINE_BREAK.join(call.body_lines).encode(UTF8)
        return httpx.Response(call.status, headers={CONTENT_TYPE: call.content_type}, content=body)

    def _take(self, request: httpx.Request, sha256: str) -> int:
        """Pick and use up the recorded call that answers ``request``; the caller holds the lock.

        Raises:
            ReplayError: Every recorded call was used, or the next one is a different call.
        """
        actual = f"{request.method} {request.url.path}"
        if not self._unused:
            raise ReplayError(
                messages.REPLAY_EXHAUSTED.format(
                    key=self._key, count=len(self._calls), actual=actual
                )
            )
        same_path = [
            index
            for index in self._unused
            if f"{self._calls[index].method} {self._calls[index].path}" == actual
        ]
        same_body = [index for index in same_path if self._calls[index].request_sha256 == sha256]
        index = next(iter(same_body or same_path or self._unused))
        call = self._calls[index]
        expected = f"{call.method} {call.path}"
        if expected != actual:
            raise ReplayError(
                messages.REPLAY_MISMATCH.format(
                    key=self._key, index=index + 1, expected=expected, actual=actual
                )
            )
        self._unused.remove(index)
        return index

    def finish(self, *, completed: bool) -> None:
        """Fail when a completed pipeline did not use every recorded call.

        Args:
            completed: False when the pipeline raised; its own error is the one to report.

        Raises:
            ReplayError: Some recorded calls were never made.
        """
        if completed and self._unused:
            raise ReplayError(
                messages.REPLAY_UNUSED.format(key=self._key, unused=len(self._unused))
            )
