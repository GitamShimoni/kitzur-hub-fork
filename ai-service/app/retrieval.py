"""Search v2 endpoints (stage 3.8c): text embeddings and candidate reranking through OpenRouter.

Developer note: both run only in live mode. Offline (``AI_MODEL=test`` or switched by ``PUT /mode``,
and for rerank also with ``RERANK_ENABLED=false``) they answer ``enabled=False`` without any
network call, and the backend falls back to lexical search. The OpenRouter transport is a
dependency so tests swap it without constructing an HTTP client on offline or disabled calls.
"""

from enum import StrEnum
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from kitzur_contracts.ai_routes import EMBEDDINGS, RERANK
from kitzur_contracts.search import EmbedRequest, EmbedResponse, RerankRequest, RerankResponse
from pydantic import BaseModel, Field, ValidationError

from app import messages
from app.mode import is_offline
from app.prompts import RERANK_INSTRUCTIONS, rerank_state
from app.settings import OFFLINE_MODEL, Settings, get_settings

OPENROUTER_API_URL = "https://openrouter.ai/api/v1"
OPENROUTER_EMBEDDINGS_PATH = "/embeddings"
OPENROUTER_DECISIONS_PATH = "/decisions"
AUTHORIZATION = "Authorization"
BEARER = "Bearer {key}"
# The backend waits 15 s for these calls; OpenRouter answers in well under a second.
OPENROUTER_TIMEOUT = httpx.Timeout(10.0, connect=3.0)
# Decision keys d0, d1, ... match the excerpt numbers in the state text.
DECISION_KEY = "d{index}"


class _DecisionType(StrEnum):
    """The reranker's yes/no question type: the answer is a probability that the excerpt helps."""

    NOUL = "noul"


class _EmbeddingsRequest(BaseModel):
    """An OpenRouter embeddings request."""

    model: str
    input: list[str]


class _EmbeddingItem(BaseModel):
    """One vector of an OpenRouter embeddings reply."""

    index: int
    embedding: list[Annotated[float, Field(allow_inf_nan=False)]]


class _EmbeddingsReply(BaseModel):
    """The part of an OpenRouter embeddings reply the service reads."""

    data: list[_EmbeddingItem]


class _Decision(BaseModel):
    """One yes/no question for the reranker."""

    type: _DecisionType = _DecisionType.NOUL
    instructions: str


class _DecisionsRequest(BaseModel):
    """An OpenRouter decisions request: one state, one question per candidate."""

    model: str
    state: str
    questions: dict[str, _Decision]


class _Answer(BaseModel):
    """One reranker answer: the probability that the excerpt helps."""

    noul: Annotated[float, Field(allow_inf_nan=False)]


class _DecisionsReply(BaseModel):
    """The part of an OpenRouter decisions reply the service reads."""

    answers: dict[str, _Answer]


SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_transport() -> httpx.AsyncBaseTransport | None:
    """FastAPI dependency: the OpenRouter transport; None is the real network.

    Returns:
        None; tests override this with ``httpx.MockTransport``.
    """
    return None


TransportDep = Annotated[httpx.AsyncBaseTransport | None, Depends(get_transport)]


def _bad_reply() -> HTTPException:
    """Return the 502 raised when an OpenRouter reply breaks the expected contract."""
    return HTTPException(status.HTTP_502_BAD_GATEWAY, messages.OPENROUTER_BAD_REPLY)


async def _post[R: BaseModel](
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None,
    path: str,
    body: BaseModel,
    reply: type[R],
) -> R:
    """POST JSON to OpenRouter and parse the reply, opening a client only for live calls.

    Args:
        settings: Service settings (supplies the OpenRouter API key).
        transport: Replacement transport, or None for the network.
        path: Endpoint path.
        body: Request body.
        reply: Model of the reply.

    Returns:
        The parsed reply.

    Raises:
        HTTPException: 503 when OpenRouter is unreachable, rate limited or failing; 502 when it
            rejects the request or answers outside its contract.
    """
    key = settings.openrouter_api_key.get_secret_value()
    try:
        async with httpx.AsyncClient(
            base_url=OPENROUTER_API_URL,
            headers={AUTHORIZATION: BEARER.format(key=key)},
            timeout=OPENROUTER_TIMEOUT,
            transport=transport,
        ) as client:
            response = await client.post(path, json=body.model_dump(mode="json"))
    except httpx.HTTPError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, messages.OPENROUTER_UNREACHABLE
        ) from exc
    code = response.status_code
    if httpx.codes.is_server_error(code) or code == status.HTTP_429_TOO_MANY_REQUESTS:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, messages.OPENROUTER_UNREACHABLE)
    if not httpx.codes.is_success(code):
        raise _bad_reply()
    try:
        return reply.model_validate_json(response.content)
    except ValidationError as exc:
        raise _bad_reply() from exc


router = APIRouter(tags=["search"])


@router.post(EMBEDDINGS.path, response_model=EmbedResponse)
async def embeddings(
    body: EmbedRequest, settings: SettingsDep, transport: TransportDep
) -> EmbedResponse:
    """Embed texts with the configured embedding model, or report that embeddings are off.

    Args:
        body: Texts to embed, in order.
        settings: Service settings.
        transport: OpenRouter transport override, or None for the network.

    Returns:
        One vector per text in request order, or ``enabled=False`` offline.

    Raises:
        HTTPException: 503 or 502 when OpenRouter fails (see ``_post``).
    """
    if is_offline(settings):
        return EmbedResponse(enabled=False, model=OFFLINE_MODEL, vectors=[])
    request = _EmbeddingsRequest(model=settings.embedding_model, input=body.texts)
    reply = await _post(settings, transport, OPENROUTER_EMBEDDINGS_PATH, request, _EmbeddingsReply)
    items = sorted(reply.data, key=lambda item: item.index)
    if [item.index for item in items] != list(range(len(body.texts))):
        raise _bad_reply()
    try:
        return EmbedResponse(
            enabled=True, model=settings.embedding_model, vectors=[i.embedding for i in items]
        )
    except ValidationError as exc:
        raise _bad_reply() from exc


@router.post(RERANK.path, response_model=RerankResponse)
async def rerank(
    body: RerankRequest, settings: SettingsDep, transport: TransportDep
) -> RerankResponse:
    """Score each candidate excerpt for the question in one batched reranker call.

    Args:
        body: The question and its candidate excerpts.
        settings: Service settings.
        transport: OpenRouter transport override, or None for the network.

    Returns:
        One score in ``[0, 1]`` per excerpt in request order, or ``enabled=False`` when the
        model is offline or the reranker is switched off.

    Raises:
        HTTPException: 503 or 502 when OpenRouter fails (see ``_post``).
    """
    if is_offline(settings):
        return RerankResponse(enabled=False, model=OFFLINE_MODEL, scores=[])
    if not settings.rerank_enabled:
        return RerankResponse(enabled=False, model=settings.rerank_model, scores=[])
    keys = [DECISION_KEY.format(index=i) for i in range(len(body.documents))]
    request = _DecisionsRequest(
        model=settings.rerank_model,
        state=rerank_state(body.query, body.documents),
        questions={
            key: _Decision(instructions=RERANK_INSTRUCTIONS.format(index=i))
            for i, key in enumerate(keys)
        },
    )
    reply = await _post(settings, transport, OPENROUTER_DECISIONS_PATH, request, _DecisionsReply)
    if any(key not in reply.answers for key in keys):
        raise _bad_reply()
    # Developer note: _Answer validates finiteness before clamping, so NaN/Inf fail as 502 above
    # while tiny finite rounding slips such as 1.0000001 still clamp cleanly into [0, 1].
    scores = [min(1.0, max(0.0, reply.answers[key].noul)) for key in keys]
    try:
        return RerankResponse(enabled=True, model=settings.rerank_model, scores=scores)
    except ValidationError as exc:
        raise _bad_reply() from exc
