import json
import math
import unittest

from mermaid_projection import projection_bytes, validate_projection


HEAD = "a" * 40
HTML = "b" * 40


def projection() -> dict:
    return {
        "schema": "krr-mermaid-owner-full-score-v1",
        "mermaidCommit": HEAD,
        "htmlCommit": HTML,
        "receiptSha256": "c" * 64,
        "sourceDigest": "d" * 64,
        "languages": [
            {"language": "en", "fixtureCount": 59, "minimumScore": 99.25},
            {"language": "ja", "fixtureCount": 58, "minimumScore": 100},
        ],
    }


class MermaidProjectionTests(unittest.TestCase):
    def test_valid_projection_and_canonical_bytes(self):
        value = validate_projection(projection(), HEAD, HTML)
        self.assertEqual(projection_bytes(value), (json.dumps(projection(), sort_keys=True) + "\n").encode())
        self.assertTrue(projection_bytes(value).endswith(b"\n"))

    def test_rejects_all_invalid_shapes(self):
        cases = [
            {"schema": "wrong"},
            {"mermaidCommit": "a" * 39},
            {"htmlCommit": "b" * 39},
            {"receiptSha256": "x" * 64},
            {"sourceDigest": "x" * 64},
            {"minimumScore": 99},
            {"languages": [{"language": "ja", "fixtureCount": 58, "minimumScore": 99}, {"language": "en", "fixtureCount": 59, "minimumScore": 99}]},
            {"languages": [{"language": "en", "fixtureCount": True, "minimumScore": 99}, {"language": "ja", "fixtureCount": 58, "minimumScore": 99}]},
            {"languages": [{"language": "en", "fixtureCount": 59, "minimumScore": 98}, {"language": "ja", "fixtureCount": 58, "minimumScore": 99}]},
            {"languages": [{"language": "en", "fixtureCount": 59, "minimumScore": math.nan}, {"language": "ja", "fixtureCount": 58, "minimumScore": 99}]},
            {"languages": [{"language": "en", "fixtureCount": 59, "minimumScore": 10**10000}, {"language": "ja", "fixtureCount": 58, "minimumScore": 99}]},
            {"unexpected": 1},
        ]
        for change in cases:
            with self.subTest(change=change):
                candidate = projection()
                candidate.update(change)
                with self.assertRaises(ValueError):
                    validate_projection(candidate, HEAD, HTML)

    def test_projection_bytes_rejects_nan(self):
        with self.assertRaises(ValueError):
            projection_bytes({"score": math.nan})


if __name__ == "__main__":
    unittest.main()
