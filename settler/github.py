import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import Enum

API_ROOT = "https://api.github.com"
REQUEST_TIMEOUT_SECONDS = 30


class CheckState(Enum):
    PENDING = "pending"
    SUCCESS = "success"
    FAILURE = "failure"


@dataclass(frozen=True)
class Check:
    name: str
    state: CheckState


class GitHubError(RuntimeError):
    pass


_PASSING_CONCLUSIONS = {"success", "neutral", "skipped"}
_PASSING_STATUSES = {"success"}
_PENDING_STATUSES = {"pending"}


class GitHub:
    def __init__(self, token: str, repo: str, own_job_name: str | None = None):
        self._token = token
        self._repo = repo
        self._own_job_name = own_job_name

    def pull_request(self, number: int) -> dict:
        return self._request("GET", f"/pulls/{number}")

    def open_pull_requests(self) -> list[dict]:
        return self._request("GET", "/pulls?state=open&per_page=100")

    def commit_date(self, sha: str) -> str:
        return self._request("GET", f"/commits/{sha}")["commit"]["committer"]["date"]

    def pull_request_files(self, number: int) -> list[dict]:
        return self._request("GET", f"/pulls/{number}/files?per_page=100")

    def comments(self, number: int) -> list[dict]:
        return self._request("GET", f"/issues/{number}/comments?per_page=100")

    def comment(self, number: int, body: str) -> None:
        self._request("POST", f"/issues/{number}/comments", {"body": body})

    def checks(self, sha: str) -> list[Check]:
        runs = self._request("GET", f"/commits/{sha}/check-runs?per_page=100")["check_runs"]
        statuses = self._request("GET", f"/commits/{sha}/status")["statuses"]
        return [self._check_from_run(run) for run in self._latest_runs(runs)] + [
            self._check_from_status(status) for status in statuses
        ]

    def approve(self, number: int, body: str) -> None:
        self._request("POST", f"/pulls/{number}/reviews", {"event": "APPROVE", "body": body})

    def merge(self, number: int, sha: str, title: str) -> None:
        self._request(
            "PUT",
            f"/pulls/{number}/merge",
            {"merge_method": "squash", "sha": sha, "commit_title": title},
        )

    def _latest_runs(self, runs: list[dict]) -> list[dict]:
        latest: dict[str, dict] = {}
        for run in sorted(runs, key=lambda run: run["id"]):
            if run["name"] != self._own_job_name:
                latest[run["name"]] = run
        return list(latest.values())

    @staticmethod
    def _check_from_run(run: dict) -> Check:
        if run["status"] != "completed":
            return Check(run["name"], CheckState.PENDING)
        passed = run["conclusion"] in _PASSING_CONCLUSIONS
        return Check(run["name"], CheckState.SUCCESS if passed else CheckState.FAILURE)

    @staticmethod
    def _check_from_status(status: dict) -> Check:
        state = status["state"]
        if state in _PASSING_STATUSES:
            return Check(status["context"], CheckState.SUCCESS)
        if state in _PENDING_STATUSES:
            return Check(status["context"], CheckState.PENDING)
        return Check(status["context"], CheckState.FAILURE)

    def _request(self, method: str, path: str, body: dict | None = None):
        request = urllib.request.Request(
            f"{API_ROOT}/repos/{self._repo}{path}",
            method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={
                "Authorization": f"Bearer {self._token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")
            raise GitHubError(f"{method} {path} failed: {error.code} {detail}") from error
