import unittest
from unittest.mock import patch

from settler.github import CheckState, GitHub


def run(name, id=1, status="in_progress", conclusion=None):
    return {"id": id, "name": name, "status": status, "conclusion": conclusion}


class ChecksTest(unittest.TestCase):
    def checks(self, own_job_name):
        responses = [
            {"check_runs": [run("settle"), run("ci")]},
            {"statuses": []},
        ]
        with patch.object(GitHub, "_request", side_effect=responses):
            return GitHub("t", "o/r", own_job_name).checks("sha")

    def test_excludes_own_job(self):
        checks = self.checks("settle")
        self.assertEqual([c.name for c in checks], ["ci"])
        self.assertEqual(checks[0].state, CheckState.PENDING)

    def test_includes_everything_without_job_name(self):
        self.assertEqual(len(self.checks(None)), 2)

    def test_only_latest_run_of_each_check_counts(self):
        responses = [
            {"check_runs": [run("ci", 1, "completed", "cancelled"), run("ci", 2, "completed", "success")]},
            {"statuses": []},
        ]
        with patch.object(GitHub, "_request", side_effect=responses):
            checks = GitHub("t", "o/r").checks("sha")
        self.assertEqual([c.state for c in checks], [CheckState.SUCCESS])
