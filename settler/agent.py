import logging
import time
from enum import Enum
from typing import Callable, Protocol

from settler.github import Check, CheckState, GitHub, GitHubError
from settler.review import Verdict, build_diff, changes_action, has_major_bump

DEPENDABOT_LOGIN = "dependabot[bot]"
REBASE_COMMAND = "@dependabot rebase"
SETTLER_ACTION = "oliverphardman/dependabot-settler"
NO_CHECKS_GRACE_SECONDS = 180
POLL_INTERVAL_SECONDS = 20
MERGEABLE_ATTEMPTS = 5
CHECKS_TIMEOUT_SECONDS = 45 * 60

log = logging.getLogger("settler")


class Outcome(Enum):
    IGNORED = "ignored"
    REBASE_REQUESTED = "rebase requested"
    CHECKS_FAILED = "checks failed"
    CHECKS_TIMED_OUT = "checks timed out"
    MERGEABILITY_UNKNOWN = "mergeability unknown"
    NEEDS_HUMAN = "needs human review"
    MERGED = "merged"


class Reviewer(Protocol):
    def review(self, title: str, body: str, diff: str) -> Verdict: ...


class Settler:
    def __init__(
        self,
        github: GitHub,
        reviewer: Reviewer | None,
        allow_major: bool = False,
        rebase_requester: GitHub | None = None,
        merger: GitHub | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._github = github
        self._reviewer = reviewer
        self._allow_major = allow_major
        self._rebase_requester = rebase_requester or github
        self._merger = merger or github
        self._sleep = sleep
        self._clock = clock

    def settle(self, number: int) -> Outcome:
        pr = self._pull_request(number)
        if pr["user"]["login"] != DEPENDABOT_LOGIN or pr["state"] != "open":
            log.info("PR #%s is not an open Dependabot PR; ignoring", number)
            return Outcome.IGNORED

        head_sha = pr["head"]["sha"]
        if pr["mergeable"] is None:
            log.info("GitHub has not worked out whether PR #%s conflicts; leaving it", number)
            return Outcome.MERGEABILITY_UNKNOWN
        if not pr["mergeable"]:
            self._comment_once(
                self._rebase_requester,
                number,
                REBASE_COMMAND,
                since=self._github.commit_date(head_sha),
            )
            log.info("PR #%s has conflicts; waiting for Dependabot to rebase", number)
            return Outcome.REBASE_REQUESTED

        checks_outcome = self._await_checks(head_sha)
        if checks_outcome is not None:
            return checks_outcome

        concerns = self._concerns(pr, number)
        if concerns:
            return self._leave_for_human(number, concerns)

        self._approve(number)
        try:
            self._merger.merge(number, head_sha, pr["title"])
        except GitHubError as error:
            log.warning("Could not merge PR #%s: %s", number, error)
            return self._leave_for_human(number, [f"GitHub refused the merge: {error}"])
        log.info("PR #%s merged", number)
        return Outcome.MERGED

    def _pull_request(self, number: int) -> dict:
        for _ in range(MERGEABLE_ATTEMPTS - 1):
            pr = self._github.pull_request(number)
            if pr["state"] != "open" or pr["mergeable"] is not None:
                return pr
            self._sleep(POLL_INTERVAL_SECONDS)
        return self._github.pull_request(number)

    def _leave_for_human(self, number: int, concerns: list[str]) -> Outcome:
        self._comment_once(self._github, number, self._needs_review_message(concerns))
        return Outcome.NEEDS_HUMAN

    def _comment_once(self, author: GitHub, number: int, body: str, since: str = "") -> None:
        posted = any(
            comment["body"] == body and comment["created_at"] >= since
            for comment in self._github.comments(number)
        )
        if not posted:
            author.comment(number, body)

    def _await_checks(self, sha: str) -> Outcome | None:
        started = self._clock()
        while True:
            checks = self._github.checks(sha)
            elapsed = self._clock() - started
            if any(check.state is CheckState.FAILURE for check in checks):
                log.error("Failing checks: %s", self._names(checks, CheckState.FAILURE))
                return Outcome.CHECKS_FAILED
            pending = [check for check in checks if check.state is CheckState.PENDING]
            if checks and not pending:
                return None
            if not checks and elapsed >= NO_CHECKS_GRACE_SECONDS:
                log.info("No checks reported after %ss; continuing", NO_CHECKS_GRACE_SECONDS)
                return None
            if elapsed >= CHECKS_TIMEOUT_SECONDS:
                log.error("Timed out waiting for: %s", self._names(checks, CheckState.PENDING))
                return Outcome.CHECKS_TIMED_OUT
            self._sleep(POLL_INTERVAL_SECONDS)

    def _concerns(self, pr: dict, number: int) -> list[str]:
        title, body = pr["title"], pr.get("body") or ""
        concerns = []
        if not self._allow_major and has_major_bump(title, body):
            concerns.append("Contains a major version bump.")
        files = self._github.pull_request_files(number)
        if changes_action(files, SETTLER_ACTION):
            concerns.append("Updates the settler itself.")
        if self._reviewer is None:
            log.info("No AI reviewer configured; skipping analysis")
            return concerns
        try:
            diff = build_diff(files)
            verdict = self._reviewer.review(title, body, diff)
        except (OSError, RuntimeError, ValueError) as error:
            log.warning("AI review unavailable: %s", error)
            return concerns + ["AI review is enabled but unavailable."]
        log.info("AI review: %s", verdict.summary)
        if not verdict.safe:
            concerns.append(verdict.summary)
            concerns.extend(verdict.concerns)
        return concerns

    def _approve(self, number: int) -> None:
        try:
            self._github.approve(number, "Checks passed and review found no issues.")
        except GitHubError as error:
            log.warning("Could not approve PR #%s, merging anyway: %s", number, error)

    @staticmethod
    def _needs_review_message(concerns: list[str]) -> str:
        bullets = "\n".join(f"- {concern}" for concern in concerns)
        return f"Not auto-merged; needs a human look:\n\n{bullets}"

    @staticmethod
    def _names(checks: list[Check], state: CheckState) -> list[str]:
        return [check.name for check in checks if check.state is state]
