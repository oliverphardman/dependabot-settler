import unittest
from unittest.mock import MagicMock

from settler.agent import Outcome, Settler
from settler.github import Check, CheckState, GitHubError
from settler.review import Verdict

PASS = Check("ci", CheckState.SUCCESS)


def make_pr(**overrides):
    pr = {
        "user": {"login": "dependabot[bot]"},
        "state": "open",
        "title": "bump hono from 4.13.12 to 4.13.28",
        "body": "Bumps hono.",
        "head": {"sha": "abc"},
        "mergeable": True,
    }
    return {**pr, **overrides}


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def sleep(self, seconds):
        self.now += seconds

    def __call__(self):
        return self.now


def make_settler(github, reviewer=None, allow_major=False):
    clock = FakeClock()
    return Settler(github, reviewer, allow_major, sleep=clock.sleep, clock=clock)


def make_github(pr=None, checks=None, comments=()):
    github = MagicMock()
    github.pull_request.return_value = pr or make_pr()
    github.comments.return_value = list(comments)
    github.commit_date.return_value = "2027-01-01T00:00:00Z"
    github.checks.return_value = [PASS] if checks is None else checks
    github.pull_request_files.return_value = []
    return github


class SettlerTest(unittest.TestCase):
    def test_ignores_non_dependabot_pr(self):
        github = make_github(make_pr(user={"login": "someone"}))
        self.assertEqual(make_settler(github).settle(1), Outcome.IGNORED)
        github.merge.assert_not_called()

    def test_ignores_closed_pr(self):
        github = make_github(make_pr(state="closed"))
        self.assertEqual(make_settler(github).settle(1), Outcome.IGNORED)

    def test_requests_rebase_on_conflicts(self):
        github = make_github(make_pr(mergeable=False))
        self.assertEqual(make_settler(github).settle(7), Outcome.REBASE_REQUESTED)
        github.comment.assert_called_once_with(7, "@dependabot rebase")
        github.merge.assert_not_called()

    def test_rebase_comment_uses_dedicated_requester(self):
        github, requester = make_github(make_pr(mergeable=False)), MagicMock()
        Settler(github, None, rebase_requester=requester).settle(7)
        requester.comment.assert_called_once_with(7, "@dependabot rebase")
        github.comment.assert_not_called()

    def test_does_not_repeat_rebase_request_for_same_head(self):
        comment = {"body": "@dependabot rebase", "created_at": "2027-01-01T01:00:00Z"}
        github = make_github(make_pr(mergeable=False), comments=[comment])
        make_settler(github).settle(7)
        github.comment.assert_not_called()

    def test_requests_rebase_again_after_new_head(self):
        comment = {"body": "@dependabot rebase", "created_at": "2026-12-31T00:00:00Z"}
        github = make_github(make_pr(mergeable=False), comments=[comment])
        make_settler(github).settle(7)
        github.comment.assert_called_once()

    def test_waits_for_mergeability(self):
        github = make_github()
        github.pull_request.side_effect = [make_pr(mergeable=None), make_pr()]
        self.assertEqual(make_settler(github).settle(1), Outcome.MERGED)

    def test_leaves_pr_with_unknown_mergeability(self):
        github = make_github(make_pr(mergeable=None))
        self.assertEqual(make_settler(github).settle(1), Outcome.MERGEABILITY_UNKNOWN)
        github.merge.assert_not_called()

    def test_refused_merge_needs_human(self):
        github = make_github()
        github.merge.side_effect = GitHubError("405 review required")
        self.assertEqual(make_settler(github).settle(1), Outcome.NEEDS_HUMAN)
        self.assertIn("review required", github.comment.call_args.args[1])

    def test_does_not_repeat_needs_human_comment(self):
        pr = make_pr(title="bump vite from 7.0.0 to 8.0.0")
        first = make_github(pr)
        make_settler(first).settle(3)
        posted = {"body": first.comment.call_args.args[1], "created_at": "2027-01-01T01:00:00Z"}
        second = make_github(pr, comments=[posted])
        make_settler(second).settle(3)
        second.comment.assert_not_called()

    def test_merges_with_dedicated_merger(self):
        github, merger = make_github(), MagicMock()
        Settler(github, None, merger=merger).settle(7)
        merger.merge.assert_called_once()
        github.merge.assert_not_called()

    def test_merges_when_checks_pass(self):
        github = make_github()
        self.assertEqual(make_settler(github).settle(7), Outcome.MERGED)
        github.approve.assert_called_once()
        github.merge.assert_called_once_with(7, "abc", "bump hono from 4.13.12 to 4.13.28")

    def test_fails_when_a_check_fails(self):
        github = make_github(checks=[PASS, Check("test", CheckState.FAILURE)])
        self.assertEqual(make_settler(github).settle(1), Outcome.CHECKS_FAILED)
        github.merge.assert_not_called()

    def test_waits_for_pending_checks(self):
        github = make_github()
        github.checks.side_effect = [[Check("ci", CheckState.PENDING)], [PASS]]
        self.assertEqual(make_settler(github).settle(1), Outcome.MERGED)

    def test_times_out_on_stuck_checks(self):
        github = make_github(checks=[Check("ci", CheckState.PENDING)])
        self.assertEqual(make_settler(github).settle(1), Outcome.CHECKS_TIMED_OUT)

    def test_merges_after_grace_period_when_no_checks_exist(self):
        github = make_github(checks=[])
        self.assertEqual(make_settler(github).settle(1), Outcome.MERGED)

    def test_major_bump_needs_human(self):
        github = make_github(make_pr(title="bump vite from 7.0.0 to 8.0.0"))
        self.assertEqual(make_settler(github).settle(3), Outcome.NEEDS_HUMAN)
        github.merge.assert_not_called()
        self.assertIn("major", github.comment.call_args.args[1])

    def test_major_bump_merges_when_allowed(self):
        github = make_github(make_pr(title="bump vite from 7.0.0 to 8.0.0"))
        self.assertEqual(make_settler(github, allow_major=True).settle(3), Outcome.MERGED)

    def test_settler_update_needs_human(self):
        github = make_github()
        patch = "-      - uses: oliverphardman/dependabot-settler@aaa\n+      - uses: oliverphardman/dependabot-settler@bbb"
        github.pull_request_files.return_value = [{"filename": "w.yml", "patch": patch}]
        self.assertEqual(make_settler(github).settle(1), Outcome.NEEDS_HUMAN)
        github.merge.assert_not_called()

    def test_unsafe_ai_verdict_needs_human(self):
        reviewer = MagicMock()
        reviewer.review.return_value = Verdict(False, "Adds install script", ["postinstall"])
        github = make_github()
        self.assertEqual(make_settler(github, reviewer).settle(1), Outcome.NEEDS_HUMAN)
        message = github.comment.call_args.args[1]
        self.assertIn("Adds install script", message)
        self.assertIn("postinstall", message)

    def test_ai_outage_needs_human(self):
        reviewer = MagicMock()
        reviewer.review.side_effect = ValueError("bad reply")
        github = make_github()
        self.assertEqual(make_settler(github, reviewer).settle(1), Outcome.NEEDS_HUMAN)
        github.merge.assert_not_called()

    def test_safe_ai_verdict_merges(self):
        reviewer = MagicMock()
        reviewer.review.return_value = Verdict(True, "Routine bump")
        self.assertEqual(make_settler(make_github(), reviewer).settle(1), Outcome.MERGED)

    def test_approval_failure_does_not_block_merge(self):
        github = make_github()
        github.approve.side_effect = GitHubError("403")
        self.assertEqual(make_settler(github).settle(1), Outcome.MERGED)
        github.merge.assert_called_once()
