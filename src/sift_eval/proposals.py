"""Changes to an eval that an agent proposes and a person answers, one JSON file each.

`sift mcp` and `sift serve` are two processes that write the same files. Each change is
made to what the file holds at that moment, with the eval's lock held.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from typing_extensions import Self

from sift_eval.agent_activity import connected_agents, has_left
from sift_eval.canvas_file import canvas_problem, read_canvas
from sift_eval.check_answers import (
    MOST_EXAMPLES,
    Answer,
    Evidence,
    Example,
    TrialName,
    gather_evidence,
)
from sift_eval.file_changes import (
    FileChange,
    ProposalConflictError,
    ProposalRefusedError,
    bytes_of,
    file_sha256,
    holds,
    path_to_change,
    put_back,
    replace_text,
    shown_path,
    with_lf,
)
from sift_eval.hidden_tests import (
    MOST_FILES,
    HiddenTestFile,
    HiddenTests,
    NothingDone,
    changes_of,
    checks_that_run_them,
    suite_with_overlay,
)
from sift_eval.intent import INTENT_FILE, tasks_with_intent
from sift_eval.kept_examples import KeptExamples, keep_examples, keep_reference_patch
from sift_eval.known_effects import KnownEffect, effects_on_known_runs
from sift_eval.known_runs import load_known_runs
from sift_eval.models import GraderSpec, SuiteSpec
from sift_eval.new_tasks import (
    NewTask,
    ReferencePatch,
    changes_of_new_task,
    checked_patch,
    suite_with_task,
    why_taken,
)
from sift_eval.picks import Pick
from sift_eval.proposal_preview import (
    CheckFailedToRunError,
    Preview,
    changed_checks,
    preview_change,
)
from sift_eval.regrading import saved_grades
from sift_eval.saved_trials import TrialAddressError, TrialNotFoundError, find_trial_dir
from sift_eval.store import (
    _validate_name,
    atomic_write_json,
    compute_grader_hash,
    file_lock,
    load_suite,
    make_trial_id,
    retry_while_in_use,
    shows_intent,
    utc_now_iso,
)
from sift_eval.validate import ERROR, grader_from_text, intent_problems
from sift_eval.versions import store_versions

grader_sha256 = file_sha256

_MAX_TEXT_CHARS = 20_000
# About two lines of a card on the Proposals board.
_MAX_TITLE_CHARS = 80
_MOST_PICKS = 50
_MAX_FILE_CHARS = 500_000
# The lock is held to read and write small files, so a longer wait means a stuck process.
_LOCK_WAIT_SECS = 10.0

State = Literal["open", "sent_back", "accepted", "rejected", "withdrawn"]
Event = Literal[
    "asked", "comment", "sent_back", "try_allowed", "accepted", "rejected", "withdrawn"
]


class ProposalNotFoundError(LookupError):
    """The eval has no proposal with this id."""


class ProposalUnreadableError(Exception):
    """A file in `proposals/` does not hold a proposal this version of sift can read."""


class _Saved(BaseModel):
    # A later version's file is refused, not read in part and written back without the rest.
    model_config = ConfigDict(extra="forbid")


class _WithId(_Saved):
    """Has a file of its own, named after the id."""

    id: str


_WithIdT = TypeVar("_WithIdT", bound=_WithId)


class AgentSession(_Saved):
    """One running `sift mcp`. Several can run one program, so the name alone says too little."""

    id: str
    client: str


class CardCopy(_Saved):
    """A canvas card's words as they were when a revision named it."""

    id: str
    title: str
    text: str


class Revision(_Saved):
    created_at: str
    agent: str
    agent_id: str | None = None
    """The session that sent it. A comment with no address goes to it."""
    sentence: str | None = None
    """What the person said a good result is, in their words, which the change is for."""
    title: str | None = None
    """What the change does. A file from before there were titles has none."""
    reason: str
    hidden_tests: HiddenTests | None = None
    """Whose hidden tests `files` are. None for a change of a grader."""
    new_task: NewTask | None = None
    """The task that `files` add: its file, then its hidden tests."""
    # One more than the hidden tests of a new task, which come with its file.
    files: list[FileChange] = Field(min_length=1, max_length=MOST_FILES + 1)
    """Answered as one. A new task, hidden tests, or a grader and after it the intent.md whose
    new line a check of it enforces."""
    preview: Preview
    examples: list[Example] = []
    dropped_examples: list[Example] = []
    """Those that earlier revisions named and this one does not. They are asked about too, so
    that a check cannot be made to look right by leaving out where it is wrong."""
    evidence: Evidence = Evidence()
    known: list[KnownEffect] = []
    """What the change does to each of the eval's known runs."""
    cards: list[CardCopy] = []
    """The canvas cards this revision answers. Kept when the person edits or deletes them."""

    @model_validator(mode="after")
    def _files_of_one_kind(self) -> Self:
        are_intent = [change.path == INTENT_FILE for change in self.files]
        if self.new_task is not None:
            if any(are_intent) or self.hidden_tests is not None:
                raise ValueError("a new task comes with its file and its hidden tests only")
        elif self.hidden_tests is not None:
            if any(are_intent):
                raise ValueError(f"{INTENT_FILE} is no hidden test")
        elif are_intent not in ([False], [False, True]):
            raise ValueError(f"files: it has to be a grader, and after it at most {INTENT_FILE}")
        return self

    @property
    def digest(self) -> str:
        """Names all a person read before an answer. A number would not: the agent can
        edit the file, and the revision would keep its number."""
        # `agent_id` is not something a person reads. The `newer` fields came after saved
        # digests, so an empty one stays out.
        newer = {
            "known": self.known,
            "hidden_tests": self.hidden_tests,
            "new_task": self.new_task,
            "cards": self.cards,
        }
        left_out = {"agent_id"} | {name for name, value in newer.items() if not value}
        read = self.model_dump_json(exclude=left_out)
        return hashlib.sha256(read.encode("utf-8")).hexdigest()


class Resolution(_Saved):
    at: str
    agent: str | None
    """None when the person resolved it."""
    revision: int | None
    """The revision that dealt with it, counted from 1. None for a reply, or the person."""
    note: str = ""


class Resolves(_Saved):
    """A comment that a revision or a reply of an agent deals with."""

    comment: int = Field(description="The number the comment came with")
    note: str = Field(description="One line for the person on how it was dealt with")


class ThreadEntry(_Saved):
    at: str
    author: Literal["person", "agent"]
    agent: str | None = None
    event: Event
    text: str = ""
    picks: list[Pick] = []
    to: AgentSession | None = None
    """The session the person addressed it to."""
    delivered_at: str | None = None
    """When an agent was given it. Stays empty on an agent's own entry."""
    delivered_to: AgentSession | None = None
    """The session that was given it. Empty in a file from before sessions were saved."""
    agents_said_before: int | None = None
    """How many revisions and replies the proposal had when it was given."""
    resolved: Resolution | None = None
    reopened_at: str | None = None
    """When the person last reopened it. Stays empty while no agent has been given it at all."""


class Acceptance(_Saved):
    started_at: str
    text: str
    picks: list[Pick] = []


class Tryout(_Saved):
    """The person's permission to run the checks of one revision, and what they answered.

    Not part of the revision, whose digest names what the person read.
    """

    digest: str
    allowed_at: str
    answers: list[Answer] = []
    known: list[KnownEffect] = []
    """What grading said of the known runs that were not known."""
    nothing_done: NothingDone | None = None
    """For hidden tests or a new task, what they say of a trial in which the agent did nothing."""
    reference: ReferencePatch | None = None
    """For a new task, what the grader says of its reference patch."""

    @property
    def tried(self) -> set[tuple[str, ...]]:
        """The keys of what needs no further try."""
        keys: set[tuple[str, ...]] = {answer.key for answer in self.answers}
        keys |= {effect.key for effect in self.known}
        keys |= {result.key for result in (self.nothing_done, self.reference) if result}
        return keys


class Proposal(_WithId):
    schema_version: Literal[1] = 1
    created_at: str
    agent: str
    state: State = "open"
    revisions: list[Revision] = Field(min_length=1)
    thread: list[ThreadEntry] = []
    acceptance: Acceptance | None = None
    """Set while an acceptance replaces files. Without it, a grader that an agent edited to
    match its own proposal would look like one a person accepted."""
    verdicts_before: dict[str, str] | None = None
    """The verdicts before the regrade, by task/config_slug/trial_id."""
    tryout: Tryout | None = None
    """The last one that was allowed."""
    kept_examples: KeptExamples | None = None
    """What became of the examples, once the person accepted the change and asked to keep them."""

    def tryout_of(self, revision: Revision) -> Tryout | None:
        if self.tryout is not None and self.tryout.digest == revision.digest:
            return self.tryout
        return None

    def answers_on(self, revision: Revision) -> list[Answer]:
        """What the checks of `revision` answered, when it was written and when it was tried."""
        tryout = self.tryout_of(revision)
        return [*revision.evidence.answers, *(tryout.answers if tryout else [])]

    def known_on(self, revision: Revision) -> list[KnownEffect]:
        """What `revision` does to the known runs, by the try where there was one."""
        tryout = self.tryout_of(revision)
        graded = {effect.key: effect for effect in tryout.known} if tryout else {}
        return [graded.get(effect.key, effect) for effect in revision.known]


def is_comment(entry: ThreadEntry) -> bool:
    """Whether it can be resolved. It is addressed by its place in the thread, counted from 1,
    which holds because the thread is only appended to."""
    said = bool(entry.text or entry.picks)
    return entry.author == "person" and entry.event in ("comment", "sent_back") and said


def awaits_delivery(entry: ThreadEntry) -> bool:
    """Whether an agent still has to be given it."""
    if entry.author != "person" or entry.delivered_at is not None:
        return False
    # A send-back also changed the state, which the agent has to hear of once.
    return entry.resolved is None or (entry.event == "sent_back" and entry.reopened_at is None)


def connected_ids(session_id: str | None) -> set[str]:
    """The sessions that are connected, the calling one among them even when it could not
    write its activity file."""
    own = {session_id} if session_id else set()
    return own | {agent.id for agent in connected_agents(session_id)}


def may_take(session_id: str | None, connected: Collection[str], owner: str | None) -> bool:
    """Whether a session may be given, or answer, a message that is for `owner`."""
    return owner is None or owner == session_id or owner not in connected


def addressee(session_id: str | None) -> AgentSession | None:
    """None for a session that is gone, so that any can take the message."""
    return next(
        (
            AgentSession(id=agent.id, client=agent.client)
            for agent in connected_agents()
            if agent.id == session_id
        ),
        None,
    )


def _agents_said(proposal: Proposal) -> int:
    replies = sum(entry.author == "agent" for entry in proposal.thread)
    return len(proposal.revisions) + replies


def _left_unanswered(proposal: Proposal, entry: ThreadEntry, connected: Collection[str]) -> bool:
    """Whether the session that was given it left before an agent wrote anything more."""
    # Not told by the place in the thread: a comment comes beside the result of a call, which
    # can be a reply that was written without it.
    return (
        proposal.state in ("open", "sent_back")
        and is_comment(entry)
        and entry.resolved is None
        and entry.delivered_to is not None
        and entry.agents_said_before == _agents_said(proposal)
        and has_left(entry.delivered_to.id, connected)
    )


def _is_owed(proposal: Proposal, entry: ThreadEntry, connected: Collection[str]) -> bool:
    return awaits_delivery(entry) or _left_unanswered(proposal, entry, connected)


def _meant_for(proposal: Proposal, entry: ThreadEntry) -> AgentSession | None:
    if entry.to:
        return entry.to
    latest = proposal.revisions[-1]
    return AgentSession(id=latest.agent_id, client=latest.agent) if latest.agent_id else None


def would_be_given(
    proposal: Proposal, session_id: str | None, connected: Collection[str]
) -> list[tuple[int, ThreadEntry]]:
    """The entries that this session's next call is given, each with its place in the thread."""
    return [
        (number, entry)
        for number, entry in enumerate(proposal.thread, 1)
        if _is_owed(proposal, entry, connected)
        and other_owner(proposal, entry, session_id, connected) is None
    ]


def other_owner(
    proposal: Proposal,
    entry: ThreadEntry,
    session_id: str | None,
    connected: Collection[str],
) -> AgentSession | None:
    """The other connected session that has the entry, or will be given it."""
    is_owed = _is_owed(proposal, entry, connected)
    owner = _meant_for(proposal, entry) if is_owed else entry.delivered_to
    if owner is None or may_take(session_id, connected, owner.id):
        return None
    return owner


def _saved_file(suite: SuiteSpec, folder: str, saved_id: str, what: str) -> Path:
    try:
        _validate_name(saved_id, what)
    except ValueError:
        raise ProposalNotFoundError(f"No {what} {saved_id!r}") from None
    return suite.root_dir / folder / f"{saved_id}.json"


def _file_of(suite: SuiteSpec, proposal_id: str) -> Path:
    return _saved_file(suite, "proposals", proposal_id, "proposal")


def _read_saved(path: Path, model: type[_WithIdT], what: str) -> _WithIdT:
    """The `model` that the file holds. `what` names it in an error."""
    try:
        saved = model.model_validate(json.loads(retry_while_in_use(path.read_bytes)))
    except FileNotFoundError:
        raise ProposalNotFoundError(f"No {what} {path.stem!r}") from None
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        raise ProposalUnreadableError(f"{path}: {where}: {first['msg']}") from exc
    except (OSError, ValueError, RecursionError) as exc:
        raise ProposalUnreadableError(f"{path}: {exc}") from exc
    if saved.id != path.stem:
        # A copied file. An answer to it would be written over the one it names.
        raise ProposalUnreadableError(f"{path}: it holds the {what} {saved.id!r}")
    return saved


def _read(path: Path) -> Proposal:
    return _read_saved(path, Proposal, "proposal")


def _write(suite: SuiteSpec, proposal: Proposal) -> None:
    atomic_write_json(_file_of(suite, proposal.id), proposal.model_dump())


@contextmanager
def _locked(suite: SuiteSpec) -> Iterator[None]:
    # Beside the trials and not in proposals/, which is kept in git.
    suite.runs_dir.mkdir(parents=True, exist_ok=True)
    try:
        with file_lock(suite.runs_dir / ".proposals.lock", wait_secs=_LOCK_WAIT_SECS):
            yield
    except BlockingIOError:
        raise ProposalConflictError(
            "Another sift process is changing this eval's proposals. Try again."
        ) from None


@contextmanager
def _changing(suite: SuiteSpec, proposal_id: str) -> Iterator[Proposal]:
    """The proposal as it is now, written back when the block ends without an error."""
    with _locked(suite):
        proposal = _read(_file_of(suite, proposal_id))
        _settle_acceptance(suite, proposal)
        yield proposal
        _write(suite, proposal)


def outdated_files(suite: SuiteSpec, proposal: Proposal) -> list[str]:
    """The files that changed since the last revision was written, while it can still be
    accepted. It is then refused until the agent sends a new one."""
    if proposal.state not in ("open", "sent_back"):
        return []
    changes = proposal.revisions[-1].files
    return [change.path for change in changes if not holds(suite, change, change.base_text)]


def decides_verdicts(suite: SuiteSpec, proposal: Proposal) -> bool:
    """Whether the grader, or the hidden tests, are what the last revision proposed. A later
    change ends that."""
    latest = proposal.revisions[-1]
    # A new task has no saved trials whose verdicts it could decide.
    if latest.new_task:
        return False
    # An intent.md beside a grader can change again without making the grader another one.
    changes = latest.files if latest.hidden_tests else latest.files[:1]
    return all(holds(suite, change, change.new_text) for change in changes)


def _settle_acceptance(suite: SuiteSpec, proposal: Proposal) -> None:
    """Record or undo an acceptance whose process stopped in the middle."""
    if proposal.acceptance is None:
        return
    changes = proposal.revisions[-1].files
    if all(holds(suite, change, change.new_text) for change in changes):
        accepted = proposal.acceptance
        _record_answer(proposal, "accepted", "accepted", accepted.text, picks=accepted.picks)
    else:
        put_back(suite, changes)
    proposal.acceptance = None


def read_proposal(suite: SuiteSpec, proposal_id: str) -> Proposal:
    proposal = _read(_file_of(suite, proposal_id))
    if proposal.acceptance is None:
        return proposal
    # Another process may be accepting it at this moment. The lock waits for that.
    with _changing(suite, proposal_id) as settled:
        return settled


def list_proposals(suite: SuiteSpec) -> tuple[list[Proposal], list[str]]:
    """The proposals, newest first, and what is wrong with each file that holds none."""
    found: list[Proposal] = []
    unreadable: list[str] = []
    # An id starts with the time it was made.
    for path in sorted((suite.root_dir / "proposals").glob("*.json"), reverse=True):
        try:
            found.append(read_proposal(suite, path.stem))
        except (ProposalUnreadableError, ProposalNotFoundError) as exc:
            unreadable.append(str(exc))
        except ProposalConflictError as exc:
            # Half accepted, and the lock that settling it needs is held.
            unreadable.append(f"{path}: {exc}")
    return found, unreadable


def _checked_text(text: str, what: str, *, required: bool = True) -> str:
    text = text.strip()
    if required and not text:
        raise ProposalRefusedError(f"The {what} is empty")
    if len(text) > _MAX_TEXT_CHARS:
        raise ProposalRefusedError(f"The {what} is over {_MAX_TEXT_CHARS} characters")
    return _utf8(text, what)


def _checked_title(title: str) -> str:
    title = _checked_text(title, "title")
    if len(title) > _MAX_TITLE_CHARS:
        raise ProposalRefusedError(
            f"The title is over {_MAX_TITLE_CHARS} characters. The reason has room for the rest"
        )
    if len(title.splitlines()) > 1:
        raise ProposalRefusedError("The title has more than one line")
    return title


def _utf8(text: str, what: str) -> str:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ProposalRefusedError(f"The {what} is not valid Unicode text: {exc}") from exc
    return text


def _checked_picks(suite: SuiteSpec, picks: Sequence[Pick]) -> list[Pick]:
    if len(picks) > _MOST_PICKS:
        raise ProposalRefusedError(f"There are more than {_MOST_PICKS} picks")
    for pick in picks:
        for text in (pick.title, pick.detail, pick.name or "", pick.path or "", pick.text or ""):
            _utf8(text, "text of a pick")
        for trial in pick.trials:
            _require_trial(suite, trial)
    return list(picks)


def _require_trial(suite: SuiteSpec, trial: TrialName) -> None:
    try:
        find_trial_dir(suite, *trial.key)
    except (TrialAddressError, TrialNotFoundError) as exc:
        raise ProposalRefusedError(f"There is no trial {'/'.join(trial.key)}") from exc


def _loaded(text: str, path: Path, name: str) -> GraderSpec:
    grader, problems = grader_from_text(text, path)
    errors = [
        f"{problem.file}: {problem.message}" for problem in problems if problem.severity == ERROR
    ]
    if errors or grader is None:
        raise ProposalRefusedError("The new text is not a working grader. " + "; ".join(errors))
    if grader.name != name:
        raise ProposalRefusedError(
            f"The new text changes the grader's name from {name!r} to {grader.name!r}. "
            "Its saved grades are kept under the name."
        )
    try:
        compute_grader_hash(grader)
    except TypeError as exc:
        # A date or a time, which TOML has and a saved grade cannot hold.
        raise ProposalRefusedError(f"A check has a setting sift cannot save: {exc}") from exc
    return grader


def _written_change(
    suite: SuiteSpec, grader_name: str, base_sha256: str, new_text: str
) -> tuple[FileChange, GraderSpec, GraderSpec]:
    """The change to save, the grader as it is, and the grader as it would be."""
    saved = suite.graders.get(grader_name)
    if saved is None or saved.source_path is None:
        there = ", ".join(sorted(suite.graders)) or "none"
        raise ProposalRefusedError(f"The eval has no grader {grader_name!r}. It has: {there}")
    if len(new_text) > _MAX_FILE_CHARS:
        raise ProposalRefusedError(f"The new text is over {_MAX_FILE_CHARS} characters")
    _utf8(new_text, "new text")

    path = saved.source_path
    base = path.read_bytes()
    if file_sha256(base) != base_sha256:
        raise ProposalConflictError(
            f"{shown_path(suite, path)} is not the text with this base_sha256. Read it again, "
            "and write the change against what it holds now."
        )
    base_text, new_text = with_lf(base.decode("utf-8")), with_lf(new_text)
    if new_text == base_text:
        raise ProposalRefusedError("The new text changes nothing")
    new = _loaded(new_text, path, grader_name)
    change = FileChange(path=shown_path(suite, path), base_text=base_text, new_text=new_text)
    # The grader as it is gets no such check: the change can be the repair of a broken one.
    return change, saved, new


def _intent_change(
    suite: SuiteSpec, new_text: str | None, base_sha256: str | None, revised: Proposal | None
) -> FileChange | None:
    """The change of intent.md to save beside the grader's, or None when it stays as it is.

    Without `new_text`, a revision keeps what the one before it had.
    """
    raw = bytes_of(suite.root_dir / INTENT_FILE)
    if new_text is None:
        kept = [c for c in revised.revisions[-1].files if c.path == INTENT_FILE] if revised else []
        if kept and not holds(suite, kept[0], kept[0].base_text):
            raise ProposalConflictError(
                f"{INTENT_FILE} changed after the last revision. Read it again, and send "
                "new_intent against what it holds now."
            )
        return kept[0] if kept else None
    if len(new_text) > _MAX_FILE_CHARS:
        raise ProposalRefusedError(f"The new intent is over {_MAX_FILE_CHARS} characters")
    _utf8(new_text, "new intent")
    if base_sha256 != (None if raw is None else file_sha256(raw)):
        raise ProposalConflictError(
            f"{INTENT_FILE} is not the text with this base_intent_sha256. Read it again, and "
            "write the change against what it holds now."
        )
    try:
        base_text = None if raw is None else with_lf(raw.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise ProposalRefusedError(f"{INTENT_FILE} is not UTF-8 text: {exc}") from exc
    new_text = with_lf(new_text)
    if new_text == base_text:
        return None
    if not new_text.strip():
        raise ProposalRefusedError("The new intent is empty")
    # Without the "line 7: " in front: a line added above moves a problem that was there.
    had = {
        problem.message.partition(": ")[2] for problem in intent_problems(base_text or "", suite)
    }
    brings = [
        problem.message
        for problem in intent_problems(new_text, suite)
        if problem.message.partition(": ")[2] not in had
    ]
    if brings:
        raise ProposalRefusedError(f"The new intent would not work: {'; '.join(brings)}")
    return FileChange(path=INTENT_FILE, base_text=base_text, new_text=new_text)


def _with_changed_intent(suite: SuiteSpec, changes: Sequence[FileChange]) -> SuiteSpec:
    for change in changes:
        if change.path == INTENT_FILE:
            text = change.new_text.removeprefix("\ufeff")
            return replace(suite, tasks=tasks_with_intent(suite.tasks, text))
    return suite


@dataclass(frozen=True)
class _Change:
    """What a revision changes, and which saved answers that makes worthless."""

    files: list[FileChange]
    old: GraderSpec
    new: GraderSpec
    asked_anew: frozenset[str] = frozenset()
    """The checks that a file other than the grader's makes answer anew."""
    hidden_tests: HiddenTests | None = None
    new_task: NewTask | None = None


def _change_of_grader(
    suite: SuiteSpec,
    revised: Proposal | None,
    *,
    grader: str,
    base_sha256: str,
    new_text: str,
    new_intent: str | None,
    base_intent_sha256: str | None,
) -> _Change:
    change, old, new = _written_change(suite, grader, base_sha256, new_text)
    if revised is not None:
        _require_same_subject(revised, [change], None)
    of_intent = _intent_change(suite, new_intent, base_intent_sha256, revised)
    files = [change] if of_intent is None else [change, of_intent]
    intent_changed = _with_changed_intent(suite, files).tasks != suite.tasks
    shown = [check.name for check in new.checks if intent_changed and shows_intent(check)]
    return _Change(files, old, new, asked_anew=frozenset(shown))


def _has_known_good(suite: SuiteSpec, task: str, grader: str) -> bool:
    try:
        known_runs = load_known_runs(suite)
    except ValueError:
        # One that cannot be read is listed with the known runs of the proposal.
        return False
    return any(
        known.task == task
        and known.verdict == "pass"
        and not known.suggested
        and known.grader in (None, grader)
        for known in known_runs
    )


def _change_of_hidden_tests(
    suite: SuiteSpec, task: str, grader_name: str | None, files: Sequence[HiddenTestFile]
) -> _Change:
    grader = suite.graders.get(grader_name or suite.default_grader)
    if grader is None:
        there = ", ".join(sorted(suite.graders)) or "none"
        raise ProposalRefusedError(f"The eval has no grader {grader_name!r}. It has: {there}")
    changes = changes_of(suite, task, files)
    run_them = checks_that_run_them(grader)
    if not run_them:
        raise ProposalRefusedError(
            f"No check of the grader {grader.name!r} runs in the task's workspace, so nothing "
            "would run a hidden test"
        )
    subject = HiddenTests(
        task=task, grader=grader.name, has_known_good=_has_known_good(suite, task, grader.name)
    )
    return _Change(
        changes, grader, grader, asked_anew=frozenset(run_them), hidden_tests=subject
    )


def _change_of_new_task(
    suite: SuiteSpec,
    name: str,
    prompt: str,
    workspace: str,
    files: Sequence[HiddenTestFile],
    patch: str,
    grader_name: str | None,
) -> _Change:
    grader = suite.graders.get(grader_name or suite.default_grader)
    if grader is None:
        there = ", ".join(sorted(suite.graders)) or "none"
        raise ProposalRefusedError(f"The eval has no grader {grader_name!r}. It has: {there}")
    prompt = _checked_text(prompt, "prompt")
    changes = changes_of_new_task(suite, name, prompt, workspace, files)
    if files and not checks_that_run_them(grader):
        raise ProposalRefusedError(
            f"No check of the grader {grader.name!r} runs in the task's workspace, so nothing "
            "would run a hidden test"
        )
    subject = NewTask(task=name, grader=grader.name, patch=checked_patch(patch))
    return _Change(changes, grader, grader, new_task=subject)


def _require_examples_that_show_something(
    suite: SuiteSpec, examples: Sequence[Example], changed: Collection[str]
) -> None:
    if len(examples) > MOST_EXAMPLES:
        raise ProposalRefusedError(f"There are more than {MOST_EXAMPLES} examples")
    for example in examples:
        _checked_text(example.why, "reason of an example")
        if example.check not in changed:
            raise ProposalRefusedError(
                f"The check {example.check!r} is not new or changed, so an example of it shows "
                "nothing about this change"
            )
        _require_trial(suite, example)


def _dropped_examples(
    earlier: Sequence[Revision], examples: Sequence[Example], changed: Collection[str]
) -> list[Example]:
    """What `earlier` revisions named and this one does not.

    An example of a check that is gone stays too, unless the same trial is named with the same
    answer for another one. A new name is no way to hide where a check was wrong.
    """

    def named(example: Example) -> tuple[object, ...]:
        # With the answer, so that turning it around is no way to make an example right.
        return example.key, example.check, example.expected

    before = {named(example): example for revision in earlier for example in revision.examples}
    now = {named(example) for example in examples}
    asked = {(example.key, example.expected) for example in examples}
    return [
        example
        for name, example in before.items()
        if name not in now
        and (example.check in changed or (example.key, example.expected) not in asked)
    ]


def _comment(proposal: Proposal, number: int) -> ThreadEntry:
    numbers = [n for n, entry in enumerate(proposal.thread, 1) if is_comment(entry)]
    if number not in numbers:
        there = ", ".join(map(str, numbers)) or "none"
        raise ProposalRefusedError(
            f"There is no comment {number}. The numbers of the comments are: {there}"
        )
    return proposal.thread[number - 1]


def _checked_resolves(resolves: Sequence[Resolves]) -> list[Resolves]:
    checked = []
    for one in resolves:
        note = _checked_text(one.note, "note of a resolved comment")
        if len(note.splitlines()) > 1:
            raise ProposalRefusedError("The note of a resolved comment has more than one line")
        checked.append(Resolves(comment=one.comment, note=note))
    return checked


def _entries_to_resolve(
    proposal: Proposal, resolves: Sequence[Resolves], agent_id: str | None
) -> list[tuple[ThreadEntry, str]]:
    """Each comment with the note on it, once this session may resolve them all."""
    entries = [(_comment(proposal, one.comment), one.note) for one in resolves]
    connected = connected_ids(agent_id) if entries else ()
    for one, (entry, _) in zip(resolves, entries, strict=True):
        owner = other_owner(proposal, entry, agent_id, connected)
        if owner is not None and entry.resolved is None:
            raise ProposalConflictError(
                f"Comment {one.comment} is for {owner.client}, in another session that is "
                "connected. Leave it out of resolves."
            )
    return entries


def _resolve(
    proposal: Proposal,
    resolves: Sequence[Resolves],
    *,
    agent: str | None,
    agent_id: str | None,
    revision: int | None,
) -> None:
    for entry, note in _entries_to_resolve(proposal, resolves, agent_id):
        # The person can have resolved or reopened it while the agent worked. The agent has
        # not dealt with a reopening that it was not told of.
        was_told = entry.reopened_at is None or entry.delivered_at is not None
        if entry.resolved is None and was_told:
            entry.resolved = Resolution(
                at=utc_now_iso(), agent=agent, revision=revision, note=note
            )


def propose_change(
    suite: SuiteSpec,
    *,
    grader: str,
    base_sha256: str,
    new_text: str,
    new_intent: str | None = None,
    base_intent_sha256: str | None = None,
    **about: Any,
) -> Proposal:
    """Propose a grader's new text. `about` is what `_propose` takes.

    A revision without a `new_intent` keeps that of the one before it.
    """

    def change(revised: Proposal | None) -> _Change:
        return _change_of_grader(
            suite,
            revised,
            grader=grader,
            base_sha256=base_sha256,
            new_text=new_text,
            new_intent=new_intent,
            base_intent_sha256=base_intent_sha256,
        )

    return _propose(suite, change, **about)


def propose_hidden_tests(
    suite: SuiteSpec,
    *,
    task: str,
    files: Sequence[HiddenTestFile],
    grader: str | None = None,
    **about: Any,
) -> Proposal:
    """Propose files for a task's overlay. A revision names all of them again. `about` is
    what `_propose` takes."""

    def change(revised: Proposal | None) -> _Change:
        made = _change_of_hidden_tests(suite, task, grader, files)
        if revised is not None:
            _require_same_subject(revised, made.files, made.hidden_tests)
        return made

    return _propose(suite, change, **about)


def propose_task(
    suite: SuiteSpec,
    *,
    name: str,
    prompt: str,
    workspace: str,
    patch: str,
    files: Sequence[HiddenTestFile] = (),
    grader: str | None = None,
    **about: Any,
) -> Proposal:
    """Propose a new task. A revision names all of it again. `about` is what `_propose` takes."""

    def change(revised: Proposal | None) -> _Change:
        made = _change_of_new_task(suite, name, prompt, workspace, files, patch, grader)
        if revised is not None:
            _require_same_subject(revised, made.files, None, made.new_task)
        return made

    return _propose(suite, change, **about)


def _propose(
    suite: SuiteSpec,
    change_against: Callable[[Proposal | None], _Change],
    *,
    title: str,
    reason: str,
    agent: str,
    sentence: str | None = None,
    examples: Sequence[Example] = (),
    proposal_id: str | None = None,
    asked: ThreadEntry | None = None,
    resolves: Sequence[Resolves] = (),
    preview_secs: float = 30.0,
    agent_id: str | None = None,
    cards: Sequence[str] | None = None,
) -> Proposal:
    """Save a new proposal, or a new revision of the one with `proposal_id`.

    A revision without a `sentence` or without `cards` keeps those of the one before it.
    `asked` is the request that the change answers. `resolves` names comments that this
    revision deals with.
    """
    title = _checked_title(title)
    reason = _checked_text(reason, "reason")
    if sentence is not None:
        sentence = _checked_text(sentence, "sentence")
    # Before the preview, so that a wrong id is refused at once.
    copied = None if cards is None else _copied_cards(suite, cards)
    revised = None if proposal_id is None else read_proposal(suite, proposal_id)
    if revised is not None:
        # Before the preview, which can take its whole time.
        _require_state(revised, "open", "sent_back")
    change = change_against(revised)
    old, new, asked_anew = change.old, change.new, change.asked_anew
    only_task = change.hidden_tests.task if change.hidden_tests else None
    changed = {check.name for check in changed_checks(old, new, asked_anew=asked_anew)}
    _require_examples_that_show_something(suite, examples, changed)
    if only_task and any(example.task != only_task for example in examples):
        raise ProposalRefusedError(f"The hidden tests of {only_task!r} run on no other task")
    dropped: list[Example] = []
    resolves = _checked_resolves(resolves)
    if revised is None:
        if resolves:
            raise ProposalRefusedError("A new proposal has no comments to resolve")
    else:
        _entries_to_resolve(revised, resolves, agent_id)
        dropped = _dropped_examples(revised.revisions, examples, changed)
        sentence = sentence or revised.revisions[-1].sentence
        if copied is None:
            copied = revised.revisions[-1].cards
    # A new task changes no answer on a saved trial, and has none yet.
    preview, evidence, known = Preview(), Evidence(), []
    if change.new_task is None:
        stop_at = time.monotonic() + preview_secs
        try:
            preview = preview_change(
                suite, old, new, give_up_after=preview_secs, asked_anew=asked_anew
            )
            evidence = gather_evidence(
                suite,
                old,
                new,
                [*examples, *dropped],
                preview,
                give_up_after=max(1.0, stop_at - time.monotonic()),
                asked_anew=asked_anew,
                only_task=only_task,
            )
            known = effects_on_known_runs(
                suite, old, new, asked_anew=asked_anew, only_task=only_task
            )
        except CheckFailedToRunError as exc:
            raise ProposalRefusedError(f"The new text is not a working grader: {exc}") from exc
    now = utc_now_iso()
    revision = Revision(
        created_at=now,
        agent=agent,
        agent_id=agent_id,
        sentence=sentence,
        title=title,
        reason=reason,
        hidden_tests=change.hidden_tests,
        new_task=change.new_task,
        files=change.files,
        preview=preview,
        examples=list(examples),
        dropped_examples=dropped,
        evidence=evidence,
        known=known,
        cards=copied or [],
    )
    requests = [asked] if asked else []
    if proposal_id is None:
        proposal = Proposal(
            id=make_trial_id(),
            created_at=now,
            agent=agent,
            revisions=[revision],
            thread=requests,
        )
        with _locked(suite):
            _write(suite, proposal)
        return proposal
    with _changing(suite, proposal_id) as proposal:
        _require_state(proposal, "open", "sent_back")
        # Counted here: another revision can have come during the preview. Resolved before this
        # one is added, which would make its session the one that comments are for.
        number = len(proposal.revisions) + 1
        _resolve(proposal, resolves, agent=agent, agent_id=agent_id, revision=number)
        proposal.revisions.append(revision)
        proposal.thread += requests
        proposal.state = "open"
    return proposal


def _copied_cards(suite: SuiteSpec, ids: Sequence[str]) -> list[CardCopy]:
    wanted = list(dict.fromkeys(ids))
    canvas = read_canvas(suite.root_dir)
    on_canvas = {card["id"]: card for card in canvas["cards"]} if canvas else {}
    unknown = [card_id for card_id in wanted if card_id not in on_canvas]
    if unknown:
        problem = canvas_problem(suite.root_dir)
        where = f"{problem}, so it holds" if problem else "canvas.sift holds"
        raise ProposalRefusedError(f"{where} no card {', '.join(unknown)}")
    return [
        CardCopy(id=card_id, title=on_canvas[card_id]["title"], text=on_canvas[card_id]["text"])
        for card_id in wanted
    ]


def _require_state(proposal: Proposal, *states: State) -> None:
    if proposal.state not in states:
        raise ProposalConflictError(f"The proposal is already {proposal.state.replace('_', ' ')}")


def _require_as_read(proposal: Proposal, digest: str) -> None:
    if proposal.revisions[-1].digest != digest:
        raise ProposalConflictError(
            "The proposal is not what was read: it has a newer revision, or its file was "
            "edited. Read it again."
        )


def _why_outdated(suite: SuiteSpec, proposal: Proposal) -> str | None:
    outdated = outdated_files(suite, proposal)
    if not outdated:
        return None
    return (
        f"{', '.join(outdated)} changed after this was proposed. "
        "The agent has to send a new revision."
    )


def _require_same_subject(
    proposal: Proposal,
    files: Sequence[FileChange],
    hidden_tests: HiddenTests | None,
    new_task: NewTask | None = None,
) -> None:
    latest = proposal.revisions[-1]
    if latest.new_task or new_task:
        is_same = bool(latest.new_task and new_task) and latest.new_task.task == new_task.task
    elif latest.hidden_tests is None or hidden_tests is None:
        is_same = latest.hidden_tests is hidden_tests and latest.files[0].path == files[0].path
    else:
        earlier = latest.hidden_tests
        is_same = (earlier.task, earlier.grader) == (hidden_tests.task, hidden_tests.grader)
    if not is_same:
        raise ProposalRefusedError(
            "A revision changes the same grader, the hidden tests of the same task, or the same "
            "new task. Make a new proposal"
        )


def why_not_acceptable(suite: SuiteSpec, proposal: Proposal) -> str | None:
    """What keeps an open proposal from being accepted as it is, or None."""
    outdated = _why_outdated(suite, proposal)
    latest = proposal.revisions[-1]
    if latest.new_task is not None:
        return outdated or _why_not_a_task(suite, proposal, latest.new_task)
    if outdated or latest.hidden_tests is None:
        return outdated
    tryout = proposal.tryout_of(latest)
    if tryout is None:
        return "Hidden tests are accepted only after they were tried. Allow a try first."
    if tryout.nothing_done is None or tryout_left(proposal):
        return "Hidden tests are accepted only after they were tried, and the try is not finished."
    if tryout.nothing_done.effect == "passes":
        return (
            "A trial in which the agent did nothing passes these tests, so they measure "
            "nothing. Send the proposal back."
        )
    return None


def _why_not_a_task(suite: SuiteSpec, proposal: Proposal, subject: NewTask) -> str | None:
    latest = proposal.revisions[-1]
    taken = why_taken(suite, subject.task, has_hidden_tests=len(latest.files) > 1)
    if taken:
        return taken
    if subject.grader not in suite.graders:
        return f"The eval has no grader {subject.grader!r} any more"
    tryout = proposal.tryout_of(latest)
    if tryout is None:
        return "A new task is accepted only after it was tried. Allow a try first."
    nothing_done, reference = tryout.nothing_done, tryout.reference
    if nothing_done is None or reference is None:
        return "A new task is accepted only after it was tried, and the try is not finished."
    if nothing_done.effect == "passes":
        return (
            "A trial in which the agent did nothing passes this task, so it measures nothing. "
            "Send the proposal back."
        )
    if nothing_done.effect == "not_known":
        return (
            "It is not known whether a trial in which nothing was done fails this task: "
            f"{nothing_done.says}. Send the proposal back."
        )
    if reference.effect == "fails":
        return f"The reference patch does not pass: {reference.says}. Send the proposal back."
    if reference.effect == "not_known":
        return (
            f"It is not known whether the reference patch passes: {reference.says}. Send the "
            "proposal back."
        )
    return None


def _record_answer(
    proposal: Proposal,
    event: Event,
    state: State,
    text: str,
    agent: str | None = None,
    picks: Sequence[Pick] = (),
    to: AgentSession | None = None,
) -> None:
    author: Literal["person", "agent"] = "person" if agent is None else "agent"
    proposal.thread.append(
        ThreadEntry(
            at=utc_now_iso(),
            author=author,
            agent=agent,
            event=event,
            text=text,
            picks=list(picks),
            to=to,
        )
    )
    proposal.state = state


def add_comment(
    suite: SuiteSpec,
    proposal_id: str,
    text: str,
    *,
    agent: str | None = None,
    agent_id: str | None = None,
    picks: Sequence[Pick] = (),
    resolves: Sequence[Resolves] = (),
    to: str | None = None,
) -> Proposal:
    """Add a comment by `agent`, or by the person when it is None. The state stays.

    `resolves` names comments that the agent's reply deals with. `to` is the session that the
    person's comment is for.
    """
    text = _checked_text(text, "comment")
    picks = _checked_picks(suite, picks)
    resolves = _checked_resolves(resolves)
    with _changing(suite, proposal_id) as proposal:
        _resolve(proposal, resolves, agent=agent, agent_id=agent_id, revision=None)
        _record_answer(proposal, "comment", proposal.state, text, agent, picks, addressee(to))
    return proposal


def resolve_comment(suite: SuiteSpec, proposal_id: str, comment: int) -> Proposal:
    """The person marks a comment as dealt with."""
    with _changing(suite, proposal_id) as proposal:
        _require_state(proposal, "open", "sent_back")
        entry = _comment(proposal, comment)
        if entry.resolved is not None:
            raise ProposalConflictError(f"Comment {comment} is resolved already")
        entry.resolved = Resolution(at=utc_now_iso(), agent=None, revision=None)
    return proposal


def reopen_comment(suite: SuiteSpec, proposal_id: str, comment: int) -> Proposal:
    """The person says a resolved comment still stands. An agent is given it again."""
    with _changing(suite, proposal_id) as proposal:
        _require_state(proposal, "open", "sent_back")
        entry = _comment(proposal, comment)
        if entry.resolved is None:
            raise ProposalConflictError(f"Comment {comment} is not resolved")
        entry.resolved = None
        if entry.delivered_at or entry.reopened_at:
            entry.reopened_at = utc_now_iso()
        entry.delivered_at = None
        entry.delivered_to = None
    return proposal


def withdraw(suite: SuiteSpec, proposal_id: str, text: str, *, agent: str) -> Proposal:
    text = _checked_text(text, "comment", required=False)
    with _changing(suite, proposal_id) as proposal:
        _require_state(proposal, "open", "sent_back")
        _record_answer(proposal, "withdrawn", "withdrawn", text, agent)
    return proposal


def send_back(
    suite: SuiteSpec,
    proposal_id: str,
    text: str,
    *,
    digest: str,
    picks: Sequence[Pick] = (),
    to: str | None = None,
) -> Proposal:
    """`digest`, here and in the other answers, is that of the revision the person read."""
    text = _checked_text(text, "comment")
    picks = _checked_picks(suite, picks)
    with _changing(suite, proposal_id) as proposal:
        _require_state(proposal, "open")
        _require_as_read(proposal, digest)
        _record_answer(proposal, "sent_back", "sent_back", text, picks=picks, to=addressee(to))
    return proposal


def reject(
    suite: SuiteSpec, proposal_id: str, text: str = "", *, digest: str, picks: Sequence[Pick] = ()
) -> Proposal:
    text = _checked_text(text, "comment", required=False)
    picks = _checked_picks(suite, picks)
    with _changing(suite, proposal_id) as proposal:
        _require_state(proposal, "open", "sent_back")
        _require_as_read(proposal, digest)
        _record_answer(proposal, "rejected", "rejected", text, picks=picks)
    return proposal


def _keep_versions(suite: SuiteSpec, why: str, proposal_id: str | None = None) -> None:
    """Store the eval's versions as they are on disk now. A failure stops no answer."""
    try:
        now = load_suite(suite.root_dir, runs_dir_override=suite.runs_dir)
        store_versions(now, list(now.tasks.values()), why, proposal_id=proposal_id)
    except (OSError, ValueError) as exc:
        print(f"Warning: the eval's files could not be kept: {exc}", file=sys.stderr)


def accept(
    suite: SuiteSpec,
    proposal_id: str,
    text: str = "",
    *,
    digest: str,
    picks: Sequence[Pick] = (),
    keep: bool = False,
) -> Proposal:
    """Put the new text in place, and with `keep` make its examples known runs, or the
    reference patch of a new task."""
    text = _checked_text(text, "comment", required=False)
    picks = _checked_picks(suite, picks)
    # The version that is about to be replaced, which no batch may have run.
    _keep_versions(suite, "hand edit")
    with _changing(suite, proposal_id) as proposal:
        _require_state(proposal, "open")
        _require_as_read(proposal, digest)
        changes = proposal.revisions[-1].files
        targets = [(path_to_change(suite, change), change) for change in changes]
        # Of every file, before the first is written.
        problem = why_not_acceptable(suite, proposal)
        if problem:
            raise ProposalConflictError(problem)
        proposed_grader(suite, proposal)

        # The task's file last, so that a half written task is none that sift loads.
        if proposal.revisions[-1].new_task:
            targets.reverse()
        proposal.acceptance = Acceptance(started_at=utc_now_iso(), text=text, picks=list(picks))
        _write(suite, proposal)
        try:
            for path, change in targets:
                replace_text(path, change.new_text)
        except OSError:
            put_back(suite, changes)
            # Left there, it would turn a later edit by the agent into an accepted one.
            proposal.acceptance = None
            _write(suite, proposal)
            raise
        proposal.acceptance = None
        _record_answer(proposal, "accepted", "accepted", text, picks=picks)
    latest = proposal.revisions[-1]
    _keep_versions(suite, latest.sentence or latest.title or latest.reason, proposal.id)
    if not keep:
        return proposal
    subject = proposal.revisions[-1].new_task
    if subject is not None:
        # Outside the lock: the task's workspace is copied, which can take long.
        as_accepted = load_suite(suite.root_dir, runs_dir_override=suite.runs_dir)
        kept = keep_reference_patch(as_accepted, subject.task, subject.grader, subject.patch)
        with _changing(suite, proposal_id) as proposal:
            proposal.kept_examples = kept
        return proposal
    # Apart, so that the acceptance is on disk before trials are copied.
    with _changing(suite, proposal_id) as proposal:
        latest = proposal.revisions[-1]
        as_accepted = load_suite(suite.root_dir, runs_dir_override=suite.runs_dir)
        proposal.kept_examples = keep_examples(
            as_accepted,
            proposed_grader(as_accepted, proposal).name,
            latest.examples,
            proposal.answers_on(latest),
        )
    return proposal


ToTry = TrialName | KnownEffect | NothingDone | ReferencePatch


def tryout_trials(revision: Revision) -> list[ToTry]:
    """The trials to try the checks of `revision` on, then the known runs that only a grading
    can tell about. None when it has no check to try. For hidden tests, a trial in which the
    agent did nothing comes first: when it passes them, the rest matters little."""
    if revision.new_task:
        task = revision.new_task.task
        return [NothingDone(task=task), ReferencePatch(task=task)]
    if not revision.evidence.not_run:
        return []
    subject = revision.hidden_tests
    nothing_done = [NothingDone(task=subject.task)] if subject else []
    wanted = [*revision.examples, *revision.dropped_examples, *revision.evidence.picks]
    by_key = {trial.key: trial for trial in wanted}
    trials = [
        TrialName(task=task, config_slug=config_slug, trial_id=trial_id)
        for task, config_slug, trial_id in by_key
    ]
    not_known = [effect for effect in revision.known if effect.effect == "not_known"]
    return [*nothing_done, *trials, *not_known]


def allow_tryout(
    suite: SuiteSpec, proposal_id: str, text: str = "", *, digest: str, picks: Sequence[Pick] = ()
) -> Proposal:
    """Let the agent's server run the checks that a proposal comes without answers for."""
    text = _checked_text(text, "comment", required=False)
    picks = _checked_picks(suite, picks)
    with _changing(suite, proposal_id) as proposal:
        _require_state(proposal, "open")
        _require_as_read(proposal, digest)
        outdated = _why_outdated(suite, proposal)
        if outdated:
            raise ProposalConflictError(outdated)
        latest = proposal.revisions[-1]
        if not tryout_trials(latest):
            raise ProposalConflictError(
                "There is nothing to try: each check was run already, or no trial is named"
            )
        if proposal.tryout_of(latest) is not None and tryout_left(proposal):
            raise ProposalConflictError("Trying this revision is allowed already")
        # Allowed again after it has ended, it starts over: a judge may not have answered.
        proposal.tryout = Tryout(digest=digest, allowed_at=utc_now_iso())
        _record_answer(proposal, "try_allowed", "open", text, picks=picks)
    return proposal


def tryout_left(proposal: Proposal) -> list[ToTry]:
    """What is still to be tried. Refused unless the person allowed the last revision."""
    _require_state(proposal, "open")
    latest = proposal.revisions[-1]
    tryout = proposal.tryout_of(latest)
    if tryout is None:
        raise ProposalConflictError(
            "The person has not allowed this revision to be tried. They do that in sift serve"
        )
    return [trial for trial in tryout_trials(latest) if trial.key not in tryout.tried]


def save_tryout_answers(
    suite: SuiteSpec,
    proposal_id: str,
    digest: str,
    answers: Sequence[Answer] = (),
    known: Sequence[KnownEffect] = (),
    nothing_done: NothingDone | None = None,
    reference: ReferencePatch | None = None,
) -> Proposal:
    """`digest` is that of the revision whose checks gave the answers."""
    with _changing(suite, proposal_id) as proposal:
        tryout = proposal.tryout
        if tryout is None or tryout.digest != digest:
            raise ProposalConflictError("Trying this revision is no longer allowed")
        tried = tryout.tried
        tryout.answers += [answer for answer in answers if answer.key not in tried]
        tryout.known += [effect for effect in known if effect.key not in tried]
        tryout.nothing_done = tryout.nothing_done or nothing_done
        tryout.reference = tryout.reference or reference
    return proposal


def take_undelivered(
    suite: SuiteSpec, session: AgentSession | None = None
) -> list[tuple[str, int, ThreadEntry]]:
    """What the person said that `session` is to be given, each with its proposal and its
    place in the thread. It counts as given to it now.

    What cannot be marked as given is left for a later call, so that an error for one
    proposal does not lose the answers already marked in others.
    """
    session_id = session.id if session else None

    def waiting(proposal: Proposal) -> list[tuple[int, ThreadEntry]]:
        return would_be_given(proposal, session_id, connected_ids(session_id))

    taken: list[tuple[str, int, ThreadEntry]] = []
    for proposal_id in [p.id for p in reversed(list_proposals(suite)[0]) if waiting(p)]:
        try:
            with _changing(suite, proposal_id) as proposal:
                # Who is connected is read again under the lock: a session that has just
                # connected can have been given one of these.
                entries = waiting(proposal)
                for _, entry in entries:
                    entry.delivered_at = utc_now_iso()
                    entry.delivered_to = session
                    entry.agents_said_before = _agents_said(proposal)
        except (
            OSError,
            ProposalConflictError,
            ProposalNotFoundError,
            ProposalUnreadableError,
        ):
            continue
        taken.extend((proposal_id, number, entry) for number, entry in entries)
    return taken


def proposed_grader(suite: SuiteSpec, proposal: Proposal) -> GraderSpec:
    """The grader as the last revision has it. For hidden tests or a new task, the one that
    grades them."""
    latest = proposal.revisions[-1]
    subject = latest.hidden_tests or latest.new_task
    if subject is not None:
        if subject.grader not in suite.graders:
            raise ProposalConflictError(f"The eval has no grader {subject.grader!r} any more")
        return suite.graders[subject.grader]
    change = proposal.revisions[-1].files[0]
    path = path_to_change(suite, change)
    name = next(g.name for g in suite.graders.values() if g.source_path == path)
    return _loaded(change.new_text, path, name)


@contextmanager
def proposed_suite(suite: SuiteSpec, proposal: Proposal) -> Iterator[SuiteSpec]:
    """The eval with the intent, hidden tests or task that the last revision has, for as long as
    the block runs. Its graders are those of `suite`.

    Once accepted, they are the eval's own, and a person can have changed them since.
    """
    latest = proposal.revisions[-1]
    if proposal.state == "accepted":
        yield suite
    elif latest.new_task is not None:
        with suite_with_task(suite, latest.new_task.task, latest.files) as changed:
            yield changed
    elif latest.hidden_tests is None:
        yield _with_changed_intent(suite, latest.files)
    else:
        texts = {change.path: change.new_text for change in latest.files}
        with suite_with_overlay(suite, latest.hidden_tests.task, texts) as changed:
            yield changed


def start_regrade(suite: SuiteSpec, proposal_id: str) -> Proposal:
    """Keep the verdicts that grading again will replace, the first time it is asked for.

    Only the text that a person accepted is graded with, since its checks can run commands.
    """
    with _changing(suite, proposal_id) as proposal:
        if proposal.state != "accepted":
            raise ProposalConflictError(
                f"Only an accepted proposal is regraded. This one is "
                f"{proposal.state.replace('_', ' ')}"
            )
        if proposal.revisions[-1].new_task:
            raise ProposalConflictError(
                "A new task makes no saved grade stale, so there is nothing to regrade"
            )
        if not decides_verdicts(suite, proposal):
            changes = proposal.revisions[-1].files
            changed = [c.path for c in changes if not holds(suite, c, c.new_text)]
            raise ProposalConflictError(
                f"{', '.join(changed)} changed after this was accepted. Regrade with the proposal that "
                "changed it, or ask the person to run sift grade --regrade"
            )
        if proposal.verdicts_before is None:
            proposal.verdicts_before = {
                saved.key: saved.grade.verdict
                for saved in saved_grades(suite, proposed_grader(suite, proposal))
                if not saved.is_current
            }
    return proposal
