import json
import unittest

from settler.review import (
    AiReviewer,
    build_diff,
    changes_action,
    has_major_bump,
    parse_verdict,
)


class HasMajorBumpTest(unittest.TestCase):
    def test_minor_and_patch_are_not_major(self):
        self.assertFalse(has_major_bump("bump hono from 4.13.12 to 4.13.28 in /apps/api", ""))
        self.assertFalse(has_major_bump("bump the group", "Updates `vite` from 8.3.4 to 8.4.5"))

    def test_major_detected_in_title(self):
        self.assertTrue(has_major_bump("bump vite from 7.9.0 to 8.0.0", ""))

    def test_major_detected_in_group_body(self):
        body = "Updates `a` from 1.2.3 to 1.2.4\r\nUpdates `b` from 2.9.0 to 3.0.0"
        self.assertTrue(has_major_bump("bump the group", body))

    def test_major_detected_in_single_update_body(self):
        body = "Bumps [a](https://example.com/a) from 1.0.0 to 2.0.0."
        self.assertTrue(has_major_bump("bump a", body))

    def test_major_detected_in_summary_table(self):
        body = "| Package | From | To |\r\n| --- | --- | --- |\r\n| [a](url) | `1.9.0` | `2.0.0` |"
        self.assertTrue(has_major_bump("bump the group", body))

    def test_ignores_versions_quoted_from_release_notes(self):
        body = (
            "Updates `a` from 3.4.0 to 3.5.0\n"
            "<li>bump p-retry from 8.0.1 to 9.0.0</li>"
        )
        self.assertFalse(has_major_bump("bump the group", body))

    def test_v_prefixed_versions(self):
        self.assertTrue(has_major_bump("from v3.1.0 to v4.0.0", ""))
        self.assertFalse(has_major_bump("from v3.1.0 to v3.2.0", ""))

    def test_no_versions(self):
        self.assertFalse(has_major_bump("bump the other group with 3 updates", ""))


class BuildDiffTest(unittest.TestCase):
    def test_omits_lockfile_patches(self):
        files = [
            {"filename": "package.json", "status": "modified", "patch": "+new"},
            {"filename": "pnpm-lock.yaml", "status": "modified", "patch": "+huge"},
        ]
        diff = build_diff(files)
        self.assertIn("+new", diff)
        self.assertNotIn("+huge", diff)
        self.assertIn("pnpm-lock.yaml", diff)

    def test_handles_files_without_patch(self):
        self.assertIn("logo.png", build_diff([{"filename": "logo.png", "status": "added"}]))


class ChangesActionTest(unittest.TestCase):
    def test_detects_changed_reference(self):
        files = [{"patch": "@@ -1 +1 @@\n-  uses: o/a@1\n+  uses: o/a@2"}]
        self.assertTrue(changes_action(files, "o/a"))

    def test_ignores_unchanged_context_and_missing_patches(self):
        files = [{"patch": "   uses: o/a@1\n+  uses: o/b@2"}, {"filename": "logo.png"}]
        self.assertFalse(changes_action(files, "o/a"))


class ParseVerdictTest(unittest.TestCase):
    def test_parses_json_wrapped_in_prose(self):
        verdict = parse_verdict('Sure: {"safe": false, "summary": "x", "concerns": ["a"]} done')
        self.assertFalse(verdict.safe)
        self.assertEqual(verdict.concerns, ["a"])

    def test_rejects_reply_without_json(self):
        with self.assertRaises(ValueError):
            parse_verdict("no json here")


class AiReviewerTest(unittest.TestCase):
    def test_sends_prompt_and_returns_verdict(self):
        sent = []

        def transport(request):
            sent.append(request)
            reply = {"choices": [{"message": {"content": '{"safe": true, "summary": "ok"}'}}]}
            return json.dumps(reply).encode()

        verdict = AiReviewer("key", transport).review("title", "body", "diff")

        self.assertTrue(verdict.safe)
        self.assertEqual(sent[0].get_header("Authorization"), "Bearer key")
        self.assertIn("title", json.loads(sent[0].data)["messages"][1]["content"])
