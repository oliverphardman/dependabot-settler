import logging
import os
import sys

from settler.agent import Settler
from settler.github import GitHub, GitHubError
from settler.review import AiReviewer
from settler.sweeper import Sweeper


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        token = os.environ["GITHUB_TOKEN"]
        repo = os.environ["GITHUB_REPOSITORY"]
    except KeyError as error:
        logging.error("Missing environment variable: %s", error)
        return 2

    rebase_token = os.environ.get("REBASE_TOKEN") or token
    merge_token = os.environ.get("MERGE_TOKEN") or token
    github = GitHub(token, repo, os.environ.get("GITHUB_JOB"))
    settler = Settler(
        github,
        AiReviewer(token) if os.environ.get("AI_REVIEW") == "true" else None,
        allow_major=os.environ.get("ALLOW_MAJOR") == "true",
        rebase_requester=GitHub(rebase_token, repo),
        merger=GitHub(merge_token, repo),
    )
    try:
        succeeded = Sweeper(github, settler).sweep()
    except (GitHubError, OSError) as error:
        logging.error("Could not list pull requests: %s", error)
        return 1
    return 0 if succeeded else 1


if __name__ == "__main__":
    sys.exit(main())
