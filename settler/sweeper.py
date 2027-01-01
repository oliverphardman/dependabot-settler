import logging

from settler.agent import DEPENDABOT_LOGIN, Settler
from settler.github import GitHub, GitHubError

log = logging.getLogger("settler")


class Sweeper:
    def __init__(self, github: GitHub, settler: Settler):
        self._github = github
        self._settler = settler

    def sweep(self) -> bool:
        numbers = [
            pr["number"]
            for pr in self._github.open_pull_requests()
            if pr["user"]["login"] == DEPENDABOT_LOGIN
        ]
        log.info("Open Dependabot PRs: %s", numbers)
        succeeded = True
        for number in numbers:
            try:
                log.info("PR #%s: %s", number, self._settler.settle(number).value)
            except (GitHubError, OSError) as error:
                log.error("Could not settle PR #%s: %s", number, error)
                succeeded = False
        return succeeded
