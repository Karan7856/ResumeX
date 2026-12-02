import json
import os
from hashlib import sha256
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app import hybrid_roadmap
from app.api import app
from test_analysis import make_docx


class HybridRoadmapTests(TestCase):
    def test_guarded_upload_calls_once_and_keeps_scores(self):
        content = make_docx(["SKILLS", "contact: student@example.com", "PROJECTS", "Inventory | GitHub",
                             "Built a React and FastAPI application to submit inventory forms and display results."])
        path = "/api/placement/skill-profiles/full-stack/analyze"
        files = {"resume": ("fixture.docx", content)}
        client = Mock()

        def decide(**kwargs):
            payload = json.loads(kwargs["messages"][1]["content"])
            self.assertNotIn("student@example.com", json.dumps(payload))
            self.assertLessEqual(kwargs["max_completion_tokens"], 500)
            topic = payload["competencies"][0]
            decision = {"competency_id": topic["id"], "evidence_ids": topic["evidence_ids"],
                        "action": "practice", "reason": "Implemented a form.", "remaining_gap": "Field feedback."}
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop",
                    message=SimpleNamespace(content=json.dumps({"decisions": [decision]})))])

        client.with_options.return_value.chat.completions.create.side_effect = decide
        with (patch.dict(os.environ, {"RESUMEX_CONTEXTUAL_ROADMAP": "1", "RESUMEX_HYBRID_ROADMAP": "1",
                                     "RESUMEX_HYBRID_APPROVED_SHA256": sha256(content).hexdigest()}),
              patch.object(hybrid_roadmap, "_attempted", False),
              patch("app.hybrid_roadmap.analysis.make_client", return_value=client)):
            browser = TestClient(app)
            baseline = browser.post(path, files=files).json()
            other_content = make_docx(["PROJECTS", "Order portal | GitHub",
                                       "Built a React and FastAPI portal to submit orders and display the results."])
            other_response = browser.post(path, files={"resume": ("other.docx", other_content)},
                                          data={"hybrid_opt_in": "true"})
            other_response.raise_for_status()
            other = other_response.json()
            after = browser.post(path, files=files, data={"hybrid_opt_in": "true"}).json()
            repeated = browser.post(path, files=files, data={"hybrid_opt_in": "true"}).json()
        self.assertNotIn("hybrid", other["learning"])
        self.assertEqual(after["learning"]["hybrid"]["status"], "validated")
        self.assertLessEqual(after["learning"]["hybrid"]["request_bytes"], hybrid_roadmap.MAX_BYTES)
        self.assertEqual(repeated["learning"]["hybrid"]["status"], "pilot_budget_used")
        client.with_options.assert_called_with(max_retries=0, timeout=15)
        client.with_options.return_value.chat.completions.create.assert_called_once()
        after["learning"].pop("hybrid")
        self.assertEqual(after, baseline)

    def test_invalid_or_unscoped_decisions_are_rejected(self):
        data = {"competencies": [{"id": "apis/http", "evidence_ids": ["b1"]}]}
        valid = dict(competency_id="apis/http", evidence_ids=["b1"], action="practice",
                     reason="Implemented requests.", remaining_gap="HTTP status codes.")
        self.assertEqual(list(hybrid_roadmap._decisions(json.dumps({"decisions": [valid]}), data)), ["apis/http"])
        for decisions in ([valid, valid], [{**valid, "evidence_ids": ["b9"]}],
                          [{**valid, "competency_id": "security/authentication"}],
                          [{**valid, "action": "skip"}], [{**valid, "hours": 0}]):
            with self.subTest(decisions=decisions), self.assertRaises(ValueError):
                hybrid_roadmap._decisions(json.dumps({"decisions": decisions}), data)
