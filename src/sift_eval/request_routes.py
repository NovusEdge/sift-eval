"""The routes for what a person asks an agent for, before there is a proposal."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from sift_eval import agent_requests
from sift_eval import api_models as models
from sift_eval.agent_requests import AgentRequest
from sift_eval.proposal_routes import _picks, _string, _to
from sift_eval.serve_http import _Body, _json_object, _json_reply, _load_eval, _param

request_router = APIRouter()


@request_router.get("", response_model=models.AgentRequestList)
def list_requests(request: Request) -> Response:
    found, unreadable = agent_requests.list_requests(_load_eval(request))
    answer = models.AgentRequestList(requests=found, unreadable=unreadable)
    return _json_reply(answer.model_dump())


@request_router.post(
    "", status_code=201, response_model=AgentRequest, openapi_extra=models.REQUEST_BODY
)
def post_request(request: Request, body: _Body) -> Response:
    """Saves it. An agent gets it with its next call to `sift mcp`."""
    suite, data = _load_eval(request), _json_object(request, body)
    asked = agent_requests.ask(
        suite,
        _string(data, "text"),
        picks=_picks(data),
        page=_string(data, "page", default=""),
        to=_to(data),
    )
    return _json_reply(asked.model_dump(), 201)


@request_router.post("/{request_id:segment}/withdraw", response_model=AgentRequest)
def post_request_withdraw(request: Request, body: _Body) -> Response:
    withdrawn = agent_requests.withdraw(_load_eval(request), _param(request, "request_id"))
    return _json_reply(withdrawn.model_dump())
