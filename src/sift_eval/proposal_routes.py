"""The routes of one eval's proposals: reading them, and the person's answers."""

from __future__ import annotations

import difflib
from collections import Counter
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import TypeAdapter, ValidationError

from sift_eval import api_models as models
from sift_eval import proposals
from sift_eval.card_states import stages_of
from sift_eval.check_answers import look_at, shown_examples
from sift_eval.eval_folders import LOAD_ERRORS
from sift_eval.intent import INTENT_FILE
from sift_eval.models import GraderSpec, SuiteSpec
from sift_eval.picks import Pick
from sift_eval.proposals import (
    FileChange,
    Proposal,
    ProposalConflictError,
    ProposalRefusedError,
    Revision,
)
from sift_eval.regrading import (
    RegradeProgress,
    RegradeScope,
    regrade_progress,
    regrade_scope,
)
from sift_eval.saved_trials import read_text_if_exists
from sift_eval.serve import _ApiError
from sift_eval.serve_http import _Body, _json_object, _json_reply, _load_eval, _param

proposal_router = APIRouter()

_PROPOSAL = "/{proposal_id:segment}"
_PICK_LIST = TypeAdapter(list[Pick])


def _whole_file_diff(change: FileChange) -> str:
    if change.base_text is None:
        lines = change.new_text.removesuffix("\n").split("\n")
        head = ["--- /dev/null", f"+++ {change.path}", f"@@ -0,0 +1,{len(lines)} @@"]
        return "\n".join([*head, *(f"+{line}" for line in lines)])
    old_text, new_text = change.base_text, change.new_text
    # The end of the last line would show as an empty line after it. It stays when only one
    # of the two has it, so that the difference shows.
    if old_text.endswith("\n") and new_text.endswith("\n"):
        old_text, new_text = old_text[:-1], new_text[:-1]
    old, new = old_text.split("\n"), new_text.split("\n")
    lines = difflib.unified_diff(
        old, new, change.path, change.path, n=max(len(old), len(new)), lineterm=""
    )
    return "\n".join(lines)


def _loaded_grader(suite: SuiteSpec, proposal: Proposal) -> GraderSpec | None:
    """None when the grader is gone, or its new text no longer loads in this version of sift."""
    try:
        return proposals.proposed_grader(suite, proposal)
    except (ProposalConflictError, *LOAD_ERRORS):
        return None


def _regrade(
    suite: SuiteSpec, proposal: Proposal, grader: GraderSpec | None
) -> tuple[RegradeScope | None, RegradeProgress | None]:
    """What a regrade takes and how far it is, while this proposal decides the grader."""
    if grader is None or proposal.state in ("rejected", "withdrawn"):
        return None, None
    if proposal.revisions[-1].new_task:
        # What a try would run. No saved trial is of the task, so none is graded again.
        if proposal.state == "accepted":
            return None, None
        return regrade_scope(suite, grader).model_copy(update={"trials": 0}), None
    if proposal.state == "accepted" and not proposals.decides_verdicts(suite, proposal):
        return None, None
    try:
        with proposals.proposed_suite(suite, proposal) as proposed:
            scope = regrade_scope(proposed, grader)
    except ProposalRefusedError:
        # The task or its overlay is gone since.
        return None, None
    # Progress is read from the same grades as the count.
    if proposal.verdicts_before is None or scope.trials is None:
        return scope, None
    try:
        return scope, regrade_progress(suite, grader, proposal.verdicts_before)
    except LOAD_ERRORS:
        # A grade that stopped being readable just now. An answer was saved by now and must
        # not look failed.
        return scope, None


def _in_intent(sentence: str, intent: str) -> bool:
    # A sentence in a file is broken into lines where the agent wrote it in one.
    return " ".join(sentence.split()) in " ".join(intent.split())


def _shown_tryout(proposal: Proposal) -> models.ShownTryout | None:
    latest = proposal.revisions[-1]
    trials = proposals.tryout_trials(latest)
    if not trials:
        return None
    tryout = proposal.tryout_of(latest)
    tried = tryout.tried if tryout else set()
    return models.ShownTryout(
        trials=len(trials),
        remaining=sum(trial.key not in tried for trial in trials),
        allowed_at=tryout.allowed_at if tryout else None,
        nothing_done=tryout.nothing_done if tryout else None,
        reference=tryout.reference if tryout else None,
    )


def _shown_revision(
    suite: SuiteSpec, proposal: Proposal, revision: Revision, intent: str
) -> models.ShownRevision:
    answers = proposal.answers_on(revision)
    examples = shown_examples(suite, revision.examples, revision.dropped_examples, answers)
    return models.ShownRevision(
        digest=revision.digest,
        created_at=revision.created_at,
        agent=revision.agent,
        agent_id=revision.agent_id,
        sentence=revision.sentence,
        sentence_in_intent=(
            None if revision.sentence is None else _in_intent(revision.sentence, intent)
        ),
        adds_sentence_to_intent=revision.sentence is not None
        and any(
            change.path == INTENT_FILE
            and _in_intent(revision.sentence, change.new_text)
            and not _in_intent(revision.sentence, change.base_text or "")
            for change in revision.files
        ),
        title=revision.title,
        reason=revision.reason,
        hidden_tests=revision.hidden_tests,
        new_task=revision.new_task,
        files=[
            models.ShownFileChange(path=change.path, diff=_whole_file_diff(change))
            for change in revision.files
        ],
        cards=revision.cards,
        preview=revision.preview,
        examples=examples,
        evidence=revision.evidence.model_copy(update={"answers": answers}),
        known=proposal.known_on(revision),
        # Without the known runs, which the page lists from `known`.
        look_at=look_at(revision.evidence, examples, answers),
    )


def _shown(suite: SuiteSpec, proposal: Proposal) -> Response:
    grader = _loaded_grader(suite, proposal)
    scope, progress = _regrade(suite, proposal, grader)
    intent = read_text_if_exists(suite.root_dir / INTENT_FILE)
    detail = models.ProposalDetail(
        id=proposal.id,
        created_at=proposal.created_at,
        agent=proposal.agent,
        state=proposal.state,
        grader=None if grader is None else grader.name,
        revisions=[
            _shown_revision(suite, proposal, revision, intent) for revision in proposal.revisions
        ],
        thread=proposal.thread,
        outdated=proposals.outdated_files(suite, proposal),
        why_not_acceptable=(
            proposals.why_not_acceptable(suite, proposal) if proposal.state == "open" else None
        ),
        tryout=_shown_tryout(proposal),
        regrade_scope=scope,
        regrade_progress=progress,
        kept_examples=proposal.kept_examples,
    )
    return _json_reply(detail.model_dump())


def _string(body: dict[str, Any], field: str, default: str | None = None) -> str:
    value = body.get(field, default)
    if not isinstance(value, str):
        raise _ApiError(400, "invalid_request", f"Field {field!r} must be a string")
    return value


def _picks(body: dict[str, Any]) -> list[Pick]:
    try:
        return _PICK_LIST.validate_python(body.get("picks", []))
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise _ApiError(
            400, "invalid_request", f"Field 'picks': {where}: {first['msg']}"
        ) from exc


def _to(body: dict[str, Any]) -> str | None:
    """The session that a message is addressed to, when it names one."""
    if "to" not in body:
        return None
    value = _string(body, "to")
    if not value:
        raise _ApiError(400, "invalid_request", "Field 'to' must not be empty")
    return value


def _answered(
    request: Request,
    body: bytes,
    answer: Callable[..., Proposal],
    *,
    addressed: bool = False,
    accepts: bool = False,
) -> Response:
    """Gives the person's answer, one of those that name the revision they read."""
    suite, data = _load_eval(request), _json_object(request, body)
    more: dict[str, Any] = {"to": _to(data)} if addressed else {}
    if accepts:
        more["keep"] = data.get("keep_examples", False)
        if not isinstance(more["keep"], bool):
            raise _ApiError(400, "invalid_request", "Field 'keep_examples' must be true or false")
    proposal = answer(
        suite,
        _param(request, "proposal_id"),
        _string(data, "text", default=""),
        digest=_string(data, "digest"),
        picks=_picks(data),
        **more,
    )
    return _shown(suite, proposal)


def _answer_text(proposal: Proposal) -> str | None:
    texts = (entry.text for entry in reversed(proposal.thread) if entry.event == proposal.state)
    return next(texts, None) or None


def _entry(suite: SuiteSpec, proposal: Proposal) -> models.ProposalEntry:
    latest = proposal.revisions[-1]
    answers = proposal.answers_on(latest)
    examples = shown_examples(suite, latest.examples, latest.dropped_examples, answers)
    changes = Counter((change.before, change.after) for change in latest.preview.changes)
    known = proposal.known_on(latest)
    tryout = proposal.tryout_of(latest)
    return models.ProposalEntry(
        id=proposal.id,
        created_at=proposal.created_at,
        updated_at=max([latest.created_at, *(entry.at for entry in proposal.thread)]),
        agent=proposal.agent,
        state=proposal.state,
        title=latest.title,
        reason=latest.reason,
        paths=[change.path for change in latest.files],
        new_task=latest.new_task.task if latest.new_task else None,
        revisions=len(proposal.revisions),
        compared=latest.preview.compared,
        verdict_changes=None if latest.preview.not_possible else changes.total(),
        pass_to_fail=changes["pass", "fail"],
        fail_to_pass=changes["fail", "pass"],
        signs=len(look_at(latest.evidence, examples, answers, known)),
        answer_text=_answer_text(proposal),
        cards=latest.cards,
        revised_at=latest.created_at,
        stages=stages_of(suite.root_dir, latest),
        nothing_done=tryout.nothing_done.effect if tryout and tryout.nothing_done else None,
        reference=tryout.reference.effect if tryout and tryout.reference else None,
        known_broken=sum(run.effect == "breaks" and not run.suggested for run in known),
    )


@proposal_router.get("", response_model=models.ProposalList)
def list_proposals(request: Request) -> Response:
    suite = _load_eval(request)
    found, unreadable = proposals.list_proposals(suite)
    entries = [_entry(suite, proposal) for proposal in found]
    return _json_reply(
        models.ProposalList(proposals=entries, unreadable=unreadable).model_dump()
    )


@proposal_router.get(_PROPOSAL, response_model=models.ProposalDetail)
def get_proposal(request: Request) -> Response:
    suite = _load_eval(request)
    return _shown(suite, proposals.read_proposal(suite, _param(request, "proposal_id")))


@proposal_router.post(
    _PROPOSAL + "/comment",
    response_model=models.ProposalDetail,
    openapi_extra=models.COMMENT_BODY,
)
def post_proposal_comment(request: Request, body: _Body) -> Response:
    suite, data = _load_eval(request), _json_object(request, body)
    proposal_id = _param(request, "proposal_id")
    text, picks, to = _string(data, "text"), _picks(data), _to(data)
    return _shown(suite, proposals.add_comment(suite, proposal_id, text, picks=picks, to=to))


_COMMENT = _PROPOSAL + "/comments/{comment:segment}"


def _marked(request: Request, mark: Callable[..., Proposal]) -> Response:
    suite = _load_eval(request)
    number = _param(request, "comment")
    # int() also takes signs, spaces and underscores, and refuses very long numbers.
    if not (number.isascii() and number.isdigit() and len(number) < 10):
        raise _ApiError(400, "invalid_request", "A comment is named by a whole number")
    return _shown(suite, mark(suite, _param(request, "proposal_id"), int(number)))


@proposal_router.post(_COMMENT + "/resolve", response_model=models.ProposalDetail)
def post_comment_resolve(request: Request) -> Response:
    return _marked(request, proposals.resolve_comment)


@proposal_router.post(_COMMENT + "/reopen", response_model=models.ProposalDetail)
def post_comment_reopen(request: Request) -> Response:
    """The agent is given the comment again."""
    return _marked(request, proposals.reopen_comment)


@proposal_router.post(
    _PROPOSAL + "/send-back",
    response_model=models.ProposalDetail,
    openapi_extra=models.SEND_BACK_BODY,
)
def post_proposal_send_back(request: Request, body: _Body) -> Response:
    return _answered(request, body, proposals.send_back, addressed=True)


@proposal_router.post(
    _PROPOSAL + "/try",
    response_model=models.ProposalDetail,
    openapi_extra=models.ANSWER_BODY,
)
def post_proposal_try(request: Request, body: _Body) -> Response:
    """Lets the agent's `sift mcp` run the checks that have no answers yet. Runs nothing here."""
    return _answered(request, body, proposals.allow_tryout)


@proposal_router.post(
    _PROPOSAL + "/accept",
    response_model=models.ProposalDetail,
    openapi_extra=models.ACCEPT_BODY,
)
def post_proposal_accept(request: Request, body: _Body) -> Response:
    """Replaces the grader's file."""
    return _answered(request, body, proposals.accept, accepts=True)


@proposal_router.post(
    _PROPOSAL + "/reject",
    response_model=models.ProposalDetail,
    openapi_extra=models.ANSWER_BODY,
)
def post_proposal_reject(request: Request, body: _Body) -> Response:
    return _answered(request, body, proposals.reject)
