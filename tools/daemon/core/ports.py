"""Adapter interfaces. The core touches the outside world only through these.

A test bench supplies in-memory implementations (in the adapter module beside this package). A real executor would
supply real ones (clock, state file with a lock, process control, git, sender). No real adapter exists here.
"""
from abc import ABC, abstractmethod
from contextlib import nullcontext


class SimulatedCrash(Exception):
    """Raised by a fault-injection point to model a daemon process dying at that point."""


class PreconditionFailed(Exception):
    def __init__(self, failures):
        super().__init__(f"precondition_failed: {failures}")
        self.failures = failures


class SpecGap(Exception):
    """The contract lacks a structured field the core needs. The core stops instead of guessing."""


class IndexLockError(Exception):
    def __init__(self, owner_pid_alive=False):
        super().__init__("index.lock")
        self.owner_pid_alive = owner_pid_alive


class DiskFullError(Exception):
    pass


class CommitFailed(Exception):
    def __init__(self, reason="other"):
        super().__init__(f"commit failed: {reason}")
        self.reason = reason


class PushFailed(Exception):
    """reason in {network, permission_denied, protected_branch, other}"""

    def __init__(self, reason="other"):
        super().__init__(f"push failed: {reason}")
        self.reason = reason


class StaleWrite(PushFailed):
    """The write was rejected because its lease was no longer current, active or unexpired."""

    def __init__(self):
        super().__init__("permission_denied")


class QueryUnavailable(Exception):
    pass


class Clock(ABC):
    @abstractmethod
    def now(self): ...

    @abstractmethod
    def sleep(self, seconds): ...


class Store(ABC):
    @abstractmethod
    def transaction(self, task_id=None, *, lease_changes=True):
        """Commit on normal exit. Without the lease fence, only heartbeat renewal and bookkeeping are allowed."""

    def lease_fence(self, task_id):
        """Serialize changes to lease authority and their cleanup with the receiver's final ref update."""
        return nullcontext()

    @abstractmethod
    def snapshot(self):
        """A deep copy of the committed data."""

    @abstractmethod
    def handoff_lock(self, task_id):
        """Serialize handoff drivers for this task independently of store transactions."""


class Sender(ABC):
    @abstractmethod
    def send(self, task_id, instruction): ...

    @abstractmethod
    def request_stop(self, task_id, builder): ...


class ProcessControl(ABC):
    @abstractmethod
    def alive_count(self, task_id, *, lease_id=None): ...

    @abstractmethod
    def terminate_group(self, task_id, *, lease_id=None): ...


class Credentials(ABC):
    @abstractmethod
    def issue(self, name, task_id, lease_id): ...

    @abstractmethod
    def revoke(self, name, task_id, lease_id): ...


class Worktree(ABC):
    @abstractmethod
    def path_for(self, task_id, lease_id): ...

    @abstractmethod
    def set_readonly(self, path): ...

    @abstractmethod
    def max_mtime(self, path): ...

    @abstractmethod
    def open_write_handles(self, path): ...


class Git(ABC):
    """git_write_tree_oid(worktree, includes, excludes) stages a snapshot and returns its tree OID.
    Its name is read from the rules. The scanner and commit consume that snapshot by OID."""

    @abstractmethod
    def preserve_commit(self, worktree, branch, message, *, tree_oid, parent_sha):
        """Create the preservation commit directly from the supplied tree object."""

    def included_files(self, worktree, excludes=()):
        """{relative path: content} of the files the tree identity function would put into the tree."""
        tree_oid = self.git_write_tree_oid(worktree, excludes=excludes)
        return dict(self.iter_tree_files(worktree, tree_oid))

    @abstractmethod
    def iter_tree_files(self, worktree, tree_oid):
        """Yield (relative path, complete content) from the supplied tree object."""

    @abstractmethod
    def head_sha(self, worktree):
        """Resolve the prospective WIP parent once for both scan and commit."""

    @abstractmethod
    def commit_tree_oid(self, worktree, commit_sha):
        """Read the tree of the exact commit about to be pushed."""

    @abstractmethod
    def history_texts(self, worktree, base_sha, tip):
        """Yield (label, content) for commit metadata, patches and blobs in base_sha..tip."""

    @abstractmethod
    def push(self, branch, sha): ...

    @abstractmethod
    def find_commit_by_tree(self, branch, tree_oid): ...

    @abstractmethod
    def remote_ref(self, branch): ...

    @abstractmethod
    def base_sha(self, task_id): ...

    @abstractmethod
    def changed_paths(self, task_id, base_sha, head_sha):
        """The repository-relative paths of the task's real pull request diff: merge-base(base, head)..head,
        renames as delete+add so both paths are in scope. This is the adapter's ground truth, never the
        builder's reported touched_paths (audit6-daemon-scope-from-real-diff). Raise QueryUnavailable when the
        diff cannot be computed; the core then fails closed (immediate audit required, never docs-only)."""


class GuardChecks(ABC):
    """Lease guards whose kind is `adapter` (they need the outside world). Store and core guards never get here."""

    @abstractmethod
    def check(self, name, info): ...


class BuilderPool(ABC):
    def probed(self):
        """Prepare an operation's availability view before entering a store transaction."""
        return nullcontext()

    @abstractmethod
    def select(self, task_id, reason, previous): ...

    @abstractmethod
    def available(self, which, previous): ...

    @abstractmethod
    def family(self, builder):
        """The provider family of a builder (roles.families in a real executor's configuration)."""


class ReviewerPool(ABC):
    """Reviewer candidates in the configured order: [{name, family, available}]. The core excludes the authors'
    families itself (observation layer)."""

    @abstractmethod
    def candidates(self): ...


class Catalog(ABC):
    @abstractmethod
    def task(self, task_id): ...

    @abstractmethod
    def reply_to(self): ...


class Remote(ABC):
    """A fenced write (push, pull request update), dispatched after a durable claim and a fresh snapshot check.
    The remote must check that the request's authority is still current at acceptance. Credentials must belong
    to request.lease_id. An error leaves that identity claimed to prevent replay of an ambiguous remote write."""

    @abstractmethod
    def execute(self, kind, task_id, request):
        """Return True for an applied write, False when the adapter did not apply it."""


class IdSource(ABC):
    @abstractmethod
    def new_id(self): ...


class Faults(ABC):
    @abstractmethod
    def check(self, point):
        """Raise SimulatedCrash if the process dies at this point."""

    @abstractmethod
    def fails(self, point):
        """True if a write at this point cannot be made (state store write failure). The process stays alive."""


class Ports:
    def __init__(self, clock, store, sender, process, credentials, worktree, git, guards, builders, catalog, ids, faults,
                 remote, reviewers):
        self.clock = clock
        self.store = store
        self.sender = sender
        self.process = process
        self.credentials = credentials
        self.worktree = worktree
        self.git = git
        self.guards = guards
        self.builders = builders
        self.catalog = catalog
        self.ids = ids
        self.faults = faults
        self.remote = remote
        self.reviewers = reviewers
