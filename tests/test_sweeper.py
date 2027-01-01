import unittest
from unittest.mock import MagicMock, call

from settler.agent import Outcome
from settler.github import GitHubError
from settler.sweeper import Sweeper


def pr(number, login="dependabot[bot]"):
    return {"number": number, "user": {"login": login}}


class SweeperTest(unittest.TestCase):
    def setUp(self):
        self.github, self.settler = MagicMock(), MagicMock()
        self.settler.settle.return_value = Outcome.MERGED
        self.sweeper = Sweeper(self.github, self.settler)

    def test_settles_only_dependabot_prs(self):
        self.github.open_pull_requests.return_value = [pr(1), pr(2, "someone"), pr(3)]
        self.assertTrue(self.sweeper.sweep())
        self.assertEqual(self.settler.settle.call_args_list, [call(1), call(3)])

    def test_one_error_does_not_stop_the_sweep(self):
        self.github.open_pull_requests.return_value = [pr(1), pr(2)]
        self.settler.settle.side_effect = [GitHubError("boom"), Outcome.MERGED]
        self.assertFalse(self.sweeper.sweep())
        self.assertEqual(self.settler.settle.call_count, 2)
