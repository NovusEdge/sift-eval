"""Making an eval from a request: what is refused, and writing it whole or not at all."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path

from sift_eval.agent_runners import AGENTS
from sift_eval.cross_os import command_words, remove_folder
from sift_eval.eval_folders import creatable_folders, find_eval_folders
from sift_eval.new_tasks import _source_and_ref
from sift_eval.store import _validate_name
from sift_eval.validate import _is_a_tree_in
from sift_eval.workspace import _git

TEMPLATES = ("coding-agent", "python-agent", "blank")
# Anything else is read as a folder, so git's other transports (ext::) never reach git.
_URL = re.compile(r"(?:https?|ssh|git|file)://\S+|[\w.-]+@[\w.-]+:\S+")
# Well under the 255 bytes a file system gives one name, and what a sidebar can show.
MAX_NAME_LENGTH = 64
# Windows opens a device for these, with any extension, so no folder can be named so.
_DEVICE_NAMES = frozenset(
    ["con", "prn", "aux", "nul", *(f"{port}{n}" for port in ("com", "lpt") for n in range(10))]
)
# One request at a time looks for the name and then takes it.
_CREATING = threading.Lock()
_CLONE_SECS = 300.0
# Where a git URL is cloned, inside the eval.
_CLONE_FOLDER = "repo"


class NewEvalError(ValueError):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def _name_problem(name: str) -> str | None:
    """Why a new eval cannot have this name, whatever else exists."""
    if len(name) > MAX_NAME_LENGTH:
        return f"A name has at most {MAX_NAME_LENGTH} characters"
    # Before sift's own rule, which would give a trailing space another reason.
    if name.endswith((".", " ")):
        return "A name cannot end with a dot or a space"
    try:
        _validate_name(name, "eval")
    except ValueError:
        return "A name has letters, digits, '.', '_' and '-' only"
    if name.split(".", 1)[0].lower() in _DEVICE_NAMES:
        return f"{name!r} is a device name on Windows"
    return None


def _is_taken(served_paths: Sequence[Path], folder: Path, name: str) -> bool:
    """Whether an eval anywhere under the served paths, or anything in `folder`, has this
    name. Without case, as Windows and macOS compare file names."""
    wanted = name.casefold()
    evals = (entry.name for entry in find_eval_folders(served_paths))
    if any(other is not None and other.casefold() == wanted for other in evals):
        return True
    return any(child.name.casefold() == wanted for child in folder.iterdir())


def split_repository(raw: str) -> tuple[str, str | None, bool]:
    """The repository's source, its ref or None, and whether the source is a git URL."""
    if _URL.fullmatch(raw):
        # An `@` before the path is the user's name, and a ref may hold "/".
        path_at = raw.find("/", raw.index("://") + 3) if "://" in raw else raw.index(":")
        at = raw.rfind("@")
        if 0 <= path_at < at:
            return raw[:at], raw[at + 1 :], True
        return raw, None, True
    return (*_source_and_ref(os.path.expanduser(raw)), False)


def _refused(message: str) -> NewEvalError:
    return NewEvalError(400, "invalid_workspace", message)


def _checked_ref(repo: Path, ref: str | None, shown: str | None = None) -> None:
    # git would read a leading dash as an option.
    if ref is not None and (ref.startswith("-") or not _is_a_tree_in(repo, ref)):
        raise _refused(f"{ref!r} is no ref in {shown or repo}")


def _checked_folder(source: str, ref: str | None) -> str:
    """The eval.toml text for a local repository."""
    folder = Path(source)
    if not folder.is_absolute():
        raise _refused("Give the folder as an absolute path, or one starting with ~")
    if not folder.is_dir():
        raise _refused(f"{folder} is not a folder")
    _checked_ref(folder, ref)
    resolved = str(folder.resolve())
    return resolved if ref is None else f"{resolved}@{ref}"


def _without_userinfo(text: str) -> str:
    """`text` with no user name or password in any URL, which may be a token."""
    return re.sub(r"(?<=://)[^/\s]*@", "", text)


def _clone_env(cwd: Path) -> dict[str, str]:
    """For the one git call that must reach a remote as the person does, so unlike `_git`
    it reads their git config. Nothing may wait for an answer: nobody is asked."""
    # These say which config and which ssh the person uses. The other GIT_* variables
    # can point git at another repository.
    kept = {
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_SYSTEM",
        "GIT_CONFIG_NOSYSTEM",
        "GIT_SSH",
        "GIT_SSH_COMMAND",
    }
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k in kept}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    if "GIT_SSH" in env or "GIT_SSH_COMMAND" in env:
        return env
    configured = subprocess.run(
        ["git", "config", "--get", "core.sshCommand"], cwd=cwd, env=env, capture_output=True
    )
    if configured.returncode != 0:
        # ssh asks for a passphrase or a host key on the terminal, past GIT_TERMINAL_PROMPT.
        env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    return env


def _clone(url: str, ref: str | None, target: Path) -> str:
    """Clone into `target` and give the eval.toml text. sift's workspaces are local folders."""
    shown = _without_userinfo(url)
    # autocrlf off, as in a trial's own repository, or Windows would check out CRLF here.
    options = ["-c", "protocol.ext.allow=never", "-c", "core.autocrlf=false"]
    # The clone's remote must be `origin`, which the person's config could rename.
    clone = ["clone", "--quiet", "--origin", "origin", "--", url, str(target)]
    try:
        done = subprocess.run(
            ["git", *options, *clone],
            cwd=target.parent,
            env=_clone_env(target.parent),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=_CLONE_SECS,
        )
    except subprocess.TimeoutExpired as exc:
        message = f"git clone took over {_CLONE_SECS:.0f} seconds"
        raise NewEvalError(400, "clone_failed", message) from exc
    except FileNotFoundError as exc:
        message = "git is not installed, or not on PATH"
        raise NewEvalError(400, "clone_failed", message) from exc
    if done.returncode != 0:
        said = done.stderr.decode("utf-8", "replace").strip()
        message = _without_userinfo(f"git clone {url} failed: {said}")
        raise NewEvalError(400, "clone_failed", message)
    # A token in an http URL would stay in the clone's config. An ssh URL's user name is
    # no secret, and a later fetch logs in as it.
    bare = re.sub(r"^(https?://)[^/\s]*@", r"\1", url)
    if bare != url:
        _git(["remote", "set-url", "origin", bare], cwd=target)
    if ref is None:
        return _CLONE_FOLDER
    if not ref.startswith("-") and not _is_a_tree_in(target, ref):
        # A clone has a local branch for the default one only. A trial reads the ref by name.
        _git(["branch", "--quiet", ref, f"refs/remotes/origin/{ref}"], cwd=target, check=False)
    _checked_ref(target, ref, shown=shown)
    return f"{_CLONE_FOLDER}@{ref}"


def create_eval(
    served_paths: Sequence[Path],
    *,
    folder: str,
    name: str,
    template: str,
    agent: str | None,
    workspace: str | None = None,
    test_command: str | None = None,
) -> Path:
    """Make the eval and return its folder. `folder` must be one `creatable_folders` gives,
    as it gives it: the request names no other path."""
    # Imported here: the command line imports the server, so the other way round waits.
    from sift_eval.cli import init_eval

    offered = {str(path): path for path in creatable_folders(served_paths)}
    if folder not in offered:
        raise NewEvalError(400, "folder_not_offered", "The server does not offer this folder")
    if template not in TEMPLATES:
        raise NewEvalError(400, "invalid_request", f"'template' is one of: {', '.join(TEMPLATES)}")
    if agent is not None:
        if template not in ("coding-agent", "blank"):
            raise NewEvalError(
                400, "agent_not_allowed", "An agent needs the coding-agent or blank template"
            )
        if agent not in AGENTS:
            raise NewEvalError(400, "invalid_request", f"'agent' is one of: {', '.join(AGENTS)}")
    written_workspace = url = ref = None
    if template == "blank":
        if agent is None:
            raise NewEvalError(400, "agent_required", "A blank eval needs an agent")
        test_command = (test_command or "").strip()
        if not test_command:
            raise NewEvalError(
                400,
                "test_command_required",
                "A blank eval needs the command that runs the repository's tests",
            )
        try:
            command_words(test_command)
        except ValueError as exc:
            raise NewEvalError(
                400, "test_command_required", f"The test command does not parse: {exc}"
            ) from exc
        if not workspace:
            raise _refused("A blank eval needs a repository: a folder or a git URL")
        source, ref, is_url = split_repository(workspace)
        if is_url:
            url = source
        else:
            written_workspace = _checked_folder(source, ref)
    elif workspace is not None or test_command is not None:
        raise NewEvalError(
            400, "blank_only", "'workspace' and 'test_command' need the blank template"
        )
    problem = _name_problem(name)
    if problem is not None:
        raise NewEvalError(400, "invalid_name", problem)

    parent = offered[folder]
    target = parent / name
    exists = NewEvalError(409, "eval_exists", f"{name!r} is already used")
    clone_home = None
    try:
        # Before the lock: a clone takes minutes, and other new evals must not wait for it.
        if url is not None:
            # Asked here too, so a taken name does not cost a clone first.
            if _is_taken(served_paths, parent, name):
                raise exists
            clone_home = Path(tempfile.mkdtemp(prefix=".sift-new-", dir=parent))
            written_workspace = _clone(url, ref, clone_home / _CLONE_FOLDER)
        with _CREATING:
            if _is_taken(served_paths, parent, name):
                raise exists
            # Written one level down, where the eval list does not look, and then moved.
            staging = Path(tempfile.mkdtemp(prefix=".sift-new-", dir=parent))
            try:
                init_eval(
                    staging / name,
                    template,
                    [agent] if agent else [],
                    eval_name=name,
                    say=lambda line: None,
                    workspace=written_workspace,
                    test_command=test_command,
                )
                if clone_home is not None:
                    os.rename(clone_home / _CLONE_FOLDER, staging / name / _CLONE_FOLDER)
                    # An eval kept in git would otherwise take in the whole clone.
                    (staging / name / ".gitignore").write_text(
                        f"/{_CLONE_FOLDER}/\n", encoding="utf-8"
                    )
                # Asked again: POSIX would rename over an empty folder made meanwhile.
                if os.path.lexists(target):
                    raise exists
                os.rename(staging / name, target)
            finally:
                # Git's objects are read-only, which rmtree leaves on Windows.
                remove_folder(staging, ignore_errors=True)
    except OSError as exc:
        # The exception's own text names the temporary folder, which the person never asked for.
        reason = exc.strerror or str(exc)
        raise NewEvalError(500, "create_failed", f"Cannot write in {folder}: {reason}") from exc
    finally:
        if clone_home is not None:
            remove_folder(clone_home, ignore_errors=True)
    return target
