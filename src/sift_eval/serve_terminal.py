"""What `sift serve` draws on a terminal: a start panel, then a footer that follows the server.

serve.py imports this only when pretty.console_for gave a console, so rich is there.
Text that an agent or a file supplied goes through `_safe`: rich passes control codes on.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from rich import box
from rich.console import Console, Group, RenderableType
from rich.live import Live
from rich.padding import Padding
from rich.panel import Panel
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text

from sift_eval import __version__
from sift_eval.agent_requests import list_requests
from sift_eval.batch_progress import batch_progress, running_batch_ids
from sift_eval.eval_folders import (
    LOAD_ERRORS,
    EvalInvalidError,
    _pass_rate_by_batch,
    find_eval_folders,
    load_eval,
)
from sift_eval.live_routes import look
from sift_eval.metrics import escape_unprintable
from sift_eval.pretty import VERDICT_STYLE
from sift_eval.proposals import list_proposals
from sift_eval.serve_http import ServeState
from sift_eval.store import discover_runs

_ACCENT = "cyan"
_WAITING = VERDICT_STYLE["uncertain"]
_GOOD = VERDICT_STYLE["pass"]
_BAD = VERDICT_STYLE["fail"]

_LOOK_EVERY_SECS = 1.0
_KEPT_EVENTS = 8
_MAX_NAMED_AGENTS = 4
_MAX_SHOWN_BATCHES = 3
_MAX_ABOUT_CHARS = 60
_MAX_FOLDER_CHARS = 36


def _safe(text: str) -> str:
    # escape_unprintable also escapes backslashes, which every Windows path has.
    return "\\".join(escape_unprintable(part) for part in text.split("\\"))


def _short_path(path: Path) -> str:
    home = Path.home()
    if path != home and path.is_relative_to(home):
        path = Path("~") / path.relative_to(home)
    # The two ends tell folders apart; a long middle would wrap the table mid-word.
    if len(str(path)) > _MAX_FOLDER_CHARS and len(path.parts) > 3:
        path = Path(path.parts[0], "...", *path.parts[-2:])
    return _safe(str(path))


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


@dataclass(frozen=True)
class EvalRow:
    name: str
    folder: str
    tasks: int | None = None
    """None when the eval does not load."""
    configs: int | None = None
    newest_pass_rate: float | None = None


def eval_rows(state: ServeState) -> list[EvalRow]:
    """One row per served eval. Reads every saved trial, once, at start."""
    rows = []
    for found in find_eval_folders(state.served_paths):
        name = _safe(found.name or found.path.name)
        folder = _short_path(found.path)
        try:
            suite = load_eval(found.path)
            runs, _ = discover_runs(suite.runs_dir, suite.name)
            # A batch still running has only part of its figure.
            running = running_batch_ids(suite.runs_dir, suite.name)
            rates = _pass_rate_by_batch(
                [(path, run) for path, run in runs if run.batch_id not in running],
                state.grader or suite.default_grader,
            )
        except (EvalInvalidError, *LOAD_ERRORS):
            rows.append(EvalRow(name, folder))
            continue
        rows.append(
            EvalRow(
                name,
                folder,
                len(suite.tasks),
                len(suite.configs),
                rates[-1] if rates else None,
            )
        )
    return rows


def start_panel(
    url: str, rows: list[EvalRow], warnings: list[str], notes: list[str]
) -> Panel:
    title = Text.assemble(("sift", f"bold {_ACCENT}"), " serve ", (__version__, "dim"))
    parts: list[RenderableType] = [
        Text(url, style=f"bold underline {_ACCENT} link {url}"),
        Text(),
    ]
    if rows:
        table = Table(box=None, pad_edge=False, header_style="dim", padding=(0, 2, 0, 0))
        table.add_column("eval", style="bold", overflow="fold")
        table.add_column("tasks", justify="right")
        table.add_column("configs", justify="right")
        table.add_column("last batch", justify="right")
        table.add_column("folder", style="dim", overflow="fold")
        for row in rows:
            if row.tasks is None:
                table.add_row(
                    row.name, "", "", Text("unreadable", style=_BAD), row.folder
                )
                continue
            rate = row.newest_pass_rate
            table.add_row(
                row.name,
                str(row.tasks),
                str(row.configs),
                Text("none", style="dim") if rate is None else Text(f"{rate:.0%}"),
                row.folder,
            )
        parts.append(table)
    else:
        parts.append(Text("No evals found yet.", style="dim"))
    for warning in warnings:
        parts += [Text(), Text(warning, style=_WAITING)]
    for note in notes:
        parts += [Text(), Text(note, style="dim")]
    parts += [Text(), Text("Ctrl-C to stop", style="dim")]
    return Panel(
        Group(*parts),
        title=title,
        title_align="left",
        border_style=_ACCENT,
        box=box.ROUNDED,
        padding=(1, 2),
    )


@dataclass(frozen=True)
class Batch:
    label: str
    state: str
    finished: int
    planned: int


@dataclass(frozen=True)
class Snapshot:
    """What the footer shows. Each dict is by id, so that two of them say what happened."""

    agents: dict[str, str] = field(default_factory=dict)
    """The client's name."""
    requests: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    """State, the request's text, the agent."""
    proposals: dict[str, tuple[str, int, str, str]] = field(default_factory=dict)
    """State, how many revisions, title, agent."""
    batches: dict[str, Batch] = field(default_factory=dict)


def _about(text: str) -> str:
    line = _safe(" ".join(text.split()))
    return line if len(line) <= _MAX_ABOUT_CHARS else line[: _MAX_ABOUT_CHARS - 3] + "..."


def events_between(before: Snapshot, now: Snapshot) -> list[tuple[str, str]]:
    """Style and words for each thing that happened from `before` to `now`."""
    events: list[tuple[str, str]] = []
    for agent_id, client in now.agents.items():
        if agent_id not in before.agents:
            events.append((_GOOD, f"agent connected: {client}"))
    for agent_id, client in before.agents.items():
        if agent_id not in now.agents:
            events.append(("dim", f"agent disconnected: {client}"))
    for request_id, (state, text, agent) in now.requests.items():
        old = before.requests.get(request_id)
        if old is None:
            events.append((_WAITING, f"request asked: {text}"))
        if state == (old[0] if old else "asked"):
            continue
        if state == "taken":
            events.append((_ACCENT, f"request taken by {agent}: {text}"))
        elif state == "answered":
            events.append((_GOOD, f"request answered by {agent}: {text}"))
        elif state == "declined":
            events.append((_BAD, f"request declined by {agent}: {text}"))
    for proposal_id, (state, revisions, title, agent) in now.proposals.items():
        old = before.proposals.get(proposal_id)
        if old is None or revisions > old[1]:
            events.append((_WAITING, f"proposal sent by {agent}: {title}"))
        if state == (old[0] if old else "open"):
            continue
        if state == "accepted":
            events.append((_GOOD, f"proposal accepted: {title}"))
        elif state == "rejected":
            events.append((_BAD, f"proposal rejected: {title}"))
        elif state == "sent_back":
            events.append((_ACCENT, f"proposal sent back: {title}"))
    for batch_id, batch in now.batches.items():
        old = before.batches.get(batch_id)
        if old is None:
            events.append((_ACCENT, f"batch started: {batch.label}"))
        if batch.state != (old.state if old else "running"):
            if batch.state == "finished":
                events.append((_GOOD, f"batch finished: {batch.label}"))
            elif batch.state == "stopped":
                events.append((_BAD, f"batch stopped: {batch.label}"))
    return events


class Watcher:
    """Reads the parts of a snapshot again only where `look`, which the page's event
    stream uses too, says that something changed."""

    def __init__(self, state: ServeState) -> None:
        self._state = state
        self._seen: dict[str, object] = {}
        self.snapshot = Snapshot()

    def poll(self) -> Snapshot:
        seen = look(self._state, with_trials=False)
        changed = {kind for kind in seen if seen[kind] != self._seen.get(kind)}
        old = self.snapshot
        agents, requests = old.agents, old.requests
        proposals, batches = old.proposals, old.batches
        if "agents" in changed:
            agents = {a.id: _safe(a.client) for a in seen["agents"][0]}
        # A running batch moves with no change to its record: a trial's file is written.
        read_batches = "batches" in changed or any(
            batch.state == "running" for batch in batches.values()
        )
        if "proposals" in changed or read_batches:
            suites = []
            for found in find_eval_folders(self._state.served_paths):
                try:
                    suites.append(load_eval(found.path))
                except (EvalInvalidError, OSError):
                    continue
            if "proposals" in changed:
                requests, proposals = {}, {}
                for suite in suites:
                    for r in list_requests(suite)[0]:
                        requests[r.id] = (r.state, _about(r.text), _safe(r.agent or ""))
                    for p in list_proposals(suite)[0]:
                        latest = p.revisions[-1]
                        proposals[p.id] = (
                            p.state,
                            len(p.revisions),
                            _about(latest.title or latest.reason),
                            _safe(latest.agent),
                        )
            if read_batches:
                batches = {}
                for suite in suites:
                    for b in batch_progress(suite.runs_dir, suite.name):
                        label = _safe(f"{suite.name} {b['name'] or b['batch_id']}")
                        batches[b["batch_id"]] = Batch(
                            label, b["state"], b["finished"], b["planned"]
                        )
        # Kept only once everything was read, so that a failed read is tried again.
        self._seen = seen
        self.snapshot = Snapshot(agents, requests, proposals, batches)
        return self.snapshot


def live_frame(snapshot: Snapshot, events: list[tuple[str, str, str]]) -> Group:
    """`events` are time, style and words, oldest first."""
    status = Table.grid(padding=(0, 2))
    status.add_column(style="dim")
    status.add_column(overflow="fold")

    names = sorted(snapshot.agents.values())
    if names:
        shown = ", ".join(names[:_MAX_NAMED_AGENTS])
        if len(names) > _MAX_NAMED_AGENTS:
            shown += f" and {len(names) - _MAX_NAMED_AGENTS} more"
        agents = Text.assemble((f"{len(names)} connected", _GOOD), f"  {shown}")
    else:
        agents = Text("none connected", style="dim")
    status.add_row("agents", agents)

    open_requests = sum(r[0] in ("asked", "taken") for r in snapshot.requests.values())
    open_proposals = sum(p[0] == "open" for p in snapshot.proposals.values())
    waiting = []
    if open_requests:
        waiting.append(_plural(open_requests, "open request"))
    if open_proposals:
        waiting.append(f"{_plural(open_proposals, 'proposal')} to review")
    status.add_row(
        "waiting",
        Text(", ".join(waiting), style=_WAITING) if waiting else Text("nothing", style="dim"),
    )

    running = [b for b in snapshot.batches.values() if b.state == "running"]
    for batch in running[:_MAX_SHOWN_BATCHES]:
        line = Table.grid(padding=(0, 2))
        line.add_row(
            ProgressBar(
                total=max(batch.planned, 1),
                completed=batch.finished,
                width=24,
                complete_style=_ACCENT,
                finished_style=_GOOD,
            ),
            Text(f"{batch.finished}/{batch.planned} trials"),
        )
        status.add_row("running", Group(Text(batch.label), line))

    parts: list[RenderableType] = [Text(), status]
    if events:
        log = Text()
        for at, style, words in events:
            log.append(f"{at}  ", style="dim")
            log.append(f"{words}\n", style=style)
        log.rstrip()
        # One line each, so that the footer keeps its height.
        log.no_wrap, log.overflow = True, "ellipsis"
        parts += [Text(), log]
    return Group(*(Padding(part, (0, 2)) for part in parts))


class Footer:
    """The live part under the start panel, on a thread that sleeps between looks."""

    def __init__(self, console: Console, state: ServeState) -> None:
        self._watcher = Watcher(state)
        self._events: deque[tuple[str, str, str]] = deque(maxlen=_KEPT_EVENTS)
        self._stop = threading.Event()
        self._live = Live(console=console, auto_refresh=False, transient=False)
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._live.start()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)
        self._live.stop()

    def _run(self) -> None:
        shown: tuple[Snapshot, int] | None = None
        happened = 0
        while True:
            before = self._watcher.snapshot
            try:
                now = self._watcher.poll()
            except (*LOAD_ERRORS, EvalInvalidError):
                # A file caught halfway through a write reads well on the next look.
                now = before
            else:
                # The first look finds what was there already, which is not news.
                if shown is not None:
                    at = datetime.now().strftime("%H:%M:%S")
                    for style, words in events_between(before, now):
                        self._events.append((at, style, words))
                        happened += 1
                if (now, happened) != shown:
                    shown = (now, happened)
                    self._live.update(
                        live_frame(now, list(self._events)), refresh=True
                    )
            if self._stop.wait(_LOOK_EVERY_SECS):
                return
