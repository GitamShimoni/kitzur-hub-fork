"""The typed errors of AI service calls, raised by ``AIClient`` and mapped to HTTP answers."""


class AIServiceUnavailable(Exception):
    """AI service unreachable, timing out, failing with a 5xx, or reporting a failed run."""


class AIServiceBadOutput(Exception):
    """AI service answered, but not with something the contract allows."""


class AIServiceRejected(AIServiceBadOutput):
    """AI service refused a valid request with 400 (live mode without an OpenRouter key)."""


class AIRouteMismatch(TypeError):
    """A backend call sent a body that is not its AI route's request model (a programming error)."""
