import io
import json
import os
from contextlib import redirect_stdout
from unittest import TestCase
from unittest.mock import patch

import rank


class RankingTest(TestCase):
    def setUp(self):
        self.pool = json.loads(rank.DEFAULT_POOL.read_text())
        self.docs = rank.selectors(self.pool)

    def test_pool(self):
        self.assertEqual(len(self.docs), 36)
        self.assertTrue(all(key.startswith("io.kestra.plugin.mongodb.LoadExtendedJsonTest.")
                            for key in self.docs))

    def test_two_reports_same_pool(self):
        base = rank.bm25("A null inside an Extended JSON wrapper should report the record and field", self.docs)
        side = rank.bm25("A null next to a wrapper was silently dropped", self.docs)
        self.assertTrue(base[0][0].endswith("WrapperHoldsNull"))
        self.assertTrue(side[0][0].endswith("NullSitsNextToExtendedJsonWrapper"))
        self.assertEqual(set(dict(base)), set(dict(side)))

    def test_invalid_pool(self):
        for methods in [[], ["run", "run"], ["not a method"], ["run()"]]:
            with self.assertRaises(ValueError):
                rank.selectors({"selector_prefix": "org.Tests", "methods": methods})

    def test_no_symptom(self):
        with self.assertRaises(ValueError):
            rank.bm25("  ", self.docs)

    def test_no_sie_call_by_default(self):
        out = io.StringIO()
        with patch("sys.argv", ["rank.py", "null field"]), patch("rank.urlopen") as client, redirect_stdout(out):
            self.assertEqual(rank.main(), 0)
        client.assert_not_called()
        result = json.loads(out.getvalue())
        self.assertEqual(result["verdict"], "unverified")
        self.assertEqual(result["tests_executed"], 0)
        self.assertNotIn("sie", result)

    def test_missing_key(self):
        with patch.dict(os.environ, {}, clear=True), patch("rank.urlopen") as client:
            with self.assertRaises(ValueError):
                rank.sie("null", self.docs)
            client.assert_not_called()

    def test_stubbed_sie_mapping(self):
        response = {"model": "test-only", "scores": [
            {"item_id": "a", "score": 0.05}, {"item_id": "b", "score": 0.95}]}
        with patch.dict(os.environ, {"SIE_API_KEY": "fixture"}), patch("rank.urlopen") as client:
            client.return_value = io.BytesIO(json.dumps(response).encode())
            model, rows = rank.sie("null", {"a": "text", "b": "other"})
            self.assertEqual(model, "test-only")
            self.assertEqual(rows[0], ("b", 0.95))
            request = client.call_args.args[0]
            self.assertIn("Qwen%2FQwen3-Reranker-4B", request.full_url)
            self.assertEqual(json.loads(request.data)["items"][0]["id"], "a")

    def test_invalid_scores(self):
        row = {"item_id": "a", "score": 0.2}
        for results in [[], [row, row], [{"item_id":"x", "score":3.0}],
                        [{"item_id":"a", "score":float("nan")}], [{"item_id":"a"}]]:
            with self.assertRaises(ValueError):
                rank.validate_scores({"scores": results}, {"a": "example"})

    def test_manifest(self):
        cases = json.loads((rank.DEFAULT_POOL.parents[1]/"docs"/"cases.json").read_text())
        self.assertEqual(len(cases), 5)
        for case in cases:
            for field in ("baseline", "candidate"):
                self.assertRegex(case[field], "^[0-9a-f]{40}$")
            self.assertNotEqual(case["baseline"], case["candidate"])
