import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from app import api
from app.placement_scoring import REVIEWED_ROLES
from app.placement_catalogue_reader import PHASE_F, PlacementCatalogue, ROOT
from app.placement_review_store import ReviewStore, verify_source
from test_analysis import make_docx, make_pdf

SKILLS = (("JavaScript", "React", "Git"), ("SQL", "Python", "ETL"),
          ("SQL", "Query performance diagnosis", "Communication"), ("Python", "SDLC", "Debugging"))


@unittest.skipUnless((ROOT / PHASE_F / "build-manifest.json").is_file(),
                     "Authorized placement publication is not installed")
class PlacementScoringTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = ReviewStore(Path(temp.name) / "isolated.sqlite3")
        self.catalogue = PlacementCatalogue(ROOT)
        for name, value in (("review_store", self.store), ("placement_catalogue", self.catalogue)):
            mock = patch.object(api, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        self.client = TestClient(api.app)

    def save(self, rid, row, publication=None, decision="approved", revision=None):
        src = verify_source(self.catalogue.source_root, self.catalogue.notices[row["notice_id"]], row)
        return self.store.record(row, "fixture", decision, "required" if decision == "approved" else None,
                                 "test fixture", revision, publication or self.catalogue.publication_id, source=src)

    def rows(self, rid, names):
        return [next(r for r in self.catalogue.observations[rid] if r["normalized_skill"] == skill
                     and r["strength"] == "required") for skill in names]

    def test_four_uploads_provenance_and_scores(self):
        for rid, names in zip(REVIEWED_ROLES, SKILLS):
            path = "/api/placement/roles/" + rid
            for row in self.rows(rid, names):
                self.save(rid, row)
            checklist = self.client.get(path).json()["checklist"]
            self.assertEqual({c["skill"] for c in checklist["criteria"]}, set(names))
            resume = Mock()
            resume.model_dump.return_value = {"skills": [names[0]], "projects": ["Built software using " + names[1]]}
            content = make_docx(["Test resume describing project work and engineering experience. " * 3])
            with patch.object(api.analysis, "make_client"), patch.object(api.analysis, "extract_resume", return_value=resume):
                response = self.client.post(path + "/analyze", files={"resume": ("sample.docx", content)},
                                            data={"checklist_version": checklist["version"]})
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            self.assertEqual(result["score"], 50)
            self.assertEqual({c["status"] for c in result["criteria"]}, {"matched", "partial", "not_found"})
            for criterion in result["criteria"]:
                option = criterion["options"][0]
                self.assertTrue(option["citations"][0]["quote"])
                self.assertGreater(option["approval_revision"], 0)
        eligible = self.client.get("/api/placement/reviewed-roles").json()["roles"]
        self.assertEqual({r["role_id"] for r in eligible}, set(REVIEWED_ROLES))

    def test_target_roles_and_uploads(self):
        path = "/api/placement/target-roles"
        initial = self.client.get(path).json()
        self.assertEqual(initial["roles"], [])
        expected_sources = {"Backend Developer": 3, "DevOps Engineer": 3,
                            "AI / Machine Learning Engineer": 3, "Sales & Business Development": 3,
                            "Technical Sales Engineer": 1}
        self.assertEqual({r["label"] for r in initial["preparation_roles"]}, set(expected_sources))
        for profile in initial["preparation_roles"]:
            self.assertEqual(len(profile["evidence"]), expected_sources[profile["label"]])
            response = self.client.post(path + "/" + profile["id"] + "/analyze",
                                        files={"resume": ("sample.pdf", b"%PDF-")},
                                        data={"checklist_version": "unsupported"})
            self.assertEqual(response.status_code, 409)
        for rid, names in zip(REVIEWED_ROLES, SKILLS):
            for row in self.rows(rid, names):
                self.save(rid, row)
        targets = self.client.get(path).json()["roles"]
        self.assertEqual(len(targets), 4)
        self.assertNotIn("TREVEL", {target["company"] for target in targets})
        for target in targets:
            checklist = target["checklist"]
            rid = checklist["role_id"]
            names = SKILLS[REVIEWED_ROLES.index(rid)]
            self.assertEqual({c["skill"] for c in target["reviewed_checklist"]["criteria"]}, set(names))
            self.assertEqual(target["supporting_companies"], 1)
            benchmark = checklist.get("kind") == "role_benchmark"
            if target["id"] == "data_analytics":
                self.assertEqual(target["label"], "Data Analyst")
                self.assertEqual(len(checklist["criteria"]), 9)
            elif target["id"] == "data_engineering":
                self.assertEqual(target["label"], "Data Engineer")
                self.assertEqual(len(checklist["criteria"]), 7)
                self.assertEqual(sum(c["weight"] for c in checklist["criteria"]), 100)
                self.assertTrue(any("Spark" in item for item in checklist["good_to_have"]))
                self.assertFalse(any("Spark" in c["skill"] or "Airflow" in c["skill"] for c in checklist["criteria"]))
            elif target["id"] == "frontend":
                self.assertEqual(target["label"], "Frontend Developer")
                self.assertEqual(len(checklist["criteria"]), 10)
                self.assertEqual(sum(c["weight"] for c in checklist["criteria"]), 100)
                self.assertTrue(any("Next.js" in item for item in checklist["good_to_have"]))
            elif target["id"] == "quality_engineering":
                self.assertEqual(target["label"], "Quality Engineer")
                self.assertEqual([c["weight"] for c in checklist["criteria"]], [25, 20, 15, 10, 15, 10, 5])
                self.assertTrue(any("SQL" in item for item in checklist["good_to_have"]))
            resume = Mock()
            evidence = [c["skill"].split(" or ")[-1] for c in checklist["criteria"]]
            resume.model_dump.return_value = {"skills": evidence}
            lines = ["Test resume describing project work and engineering experience."] * 3
            for filename, content in (("sample.pdf", make_pdf(lines)), ("sample.docx", make_docx(lines))):
                with patch.object(api.analysis, "make_client"), patch.object(api.analysis, "extract_resume", return_value=resume):
                    response = self.client.post(path + "/" + target["id"] + "/analyze",
                                                files={"resume": (filename, content)},
                                                data={"checklist_version": checklist["version"]})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["score"], 100)
                for criterion in response.json()["criteria"]:
                    if benchmark:
                        self.assertTrue(criterion["rationale"])
                    else:
                        self.assertTrue(criterion["options"][0]["citations"][0]["quote"])

    def test_data_analyst_weights_and_alternatives(self):
        from app.role_benchmarks import data_analyst_benchmark

        checklist = data_analyst_benchmark({"role_id": "fixture", "version": "fixture"})
        self.assertEqual(sum(c["weight"] for c in checklist["criteria"]), 100)
        resume = Mock()
        resume.model_dump.return_value = {
            "skills": ["MySQL", "Tableau", "R", "EDA", "Data cleaning", "Google Sheets", "Teamwork", "Leadership"],
            "projects": ["Built a dashboard with Power BI"],
        }
        with patch.object(api.analysis, "read_resume_text"), patch.object(api.analysis, "make_client"), patch.object(api.analysis, "extract_resume", return_value=resume):
            result = api.placement_scoring.analyze_checklist(b"", ".pdf", checklist)
        points = {c["skill"]: c["weighted_points"] for c in result["criteria"]}
        self.assertEqual(points["SQL or MySQL"], 25)
        self.assertEqual(points["Power BI"], 12.5)
        self.assertEqual(points["Python"], 0)
        self.assertEqual(points["Data validation"], 0)
        self.assertEqual(points["Exploratory data analysis or EDA"], 5)
        self.assertEqual(next(value for skill, value in points.items() if skill.startswith("Communication or ")), 10)
        self.assertEqual(result["score"], 65)
        self.assertEqual(result["possible"], 100)

    def test_target_roles_refuse_changed_publication(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / api.PHASE_F / "build-manifest.json"
            manifest.parent.mkdir(parents=True)
            manifest.write_bytes(b'{"changed": true}')
            with patch.object(api, "ROOT", root), patch.object(api.analysis, "make_client") as provider:
                self.assertEqual(self.client.get("/api/placement/target-roles").status_code, 503)
                response = self.client.post("/api/placement/target-roles/frontend/analyze",
                                            files={"resume": ("sample.pdf", b"%PDF-")},
                                            data={"checklist_version": "stale"})
                self.assertEqual(response.status_code, 503)
                provider.assert_not_called()

    def test_stale_rejected_and_changed_checklist(self):
        rid = REVIEWED_ROLES[0]
        path = "/api/placement/roles/" + rid
        rows = self.rows(rid, SKILLS[0])
        for row in rows[:2]:
            self.save(rid, row)
        old = self.save(rid, rows[2], publication="0" * 64)
        self.assertIsNone(self.client.get(path).json()["checklist"])
        fresh = self.save(rid, rows[2], revision=old["revision"])
        version = self.client.get(path).json()["checklist"]["version"]
        self.save(rid, rows[2], decision="rejected", revision=fresh["revision"])
        self.assertIsNone(self.client.get(path).json()["checklist"])
        response = self.client.post(path + "/analyze", files={"resume": ("sample.pdf", b"%PDF-")},
                                    data={"checklist_version": version})
        self.assertEqual(response.status_code, 409)
        target_path = "/api/placement/target-roles/" + self.catalogue.roles[rid]["family_id"] + "/analyze"
        with patch.object(api.analysis, "make_client") as provider:
            response = self.client.post(target_path, files={"resume": ("sample.pdf", b"%PDF-")},
                                        data={"checklist_version": version})
        self.assertEqual(response.status_code, 409)
        provider.assert_not_called()

    def test_partial_complete_and_broken_or_at_scoring_boundary(self):
        from hashlib import sha256
        from app.placement_catalogue_reader import bind_choices, criterion_index

        rid = REVIEWED_ROLES[0]
        template = self.rows(rid, SKILLS[0])[0]
        lines = ["SQL is required.", "Python is required.", "Java or Kotlin is required."]
        folder = self.store.path.parent
        source = folder / "choices.htm"
        source.write_text("".join(f"<p>{line}</p>" for line in lines))
        digest = sha256(source.read_bytes()).hexdigest()
        self.catalogue.source_root = folder
        self.catalogue.notices[template["notice_id"]]["source_identity"] = {"filename":source.name, "sha256":digest}
        rows = []
        for name, number in (("SQL", 1), ("Python", 2), ("Java", 3), ("Kotlin", 3)):
            rows.append({**template, "raw_text":name, "normalized_skill":name, "observation_id":name,
                         "source_sha256":digest, "alternative_group_id":"languages" if number == 3 else None,
                         "alternative_branch":name if number == 3 else None,
                         "relationship":"alternative" if number == 3 else "independent",
                         "citations":[{"quote":lines[number-1], "start_line":number, "end_line":number}]})
        bind_choices(rows)
        self.catalogue.observations[rid] = rows
        self.catalogue.criteria[rid] = criterion_index(rows)
        for row in rows[:3]:
            self.save(rid, row)
        path = "/api/placement/roles/" + rid
        self.assertIsNone(self.client.get(path).json()["checklist"])
        self.save(rid, rows[3])
        criteria = self.client.get(path).json()["checklist"]["criteria"]
        self.assertEqual([c["skill"] for c in criteria], ["SQL", "Python", "Java or Kotlin"])
        self.assertEqual(len(criteria[-1]["options"]), 2)
        rows[-1]["alternative_branch"] = None
        bind_choices(rows)
        self.catalogue.criteria[rid] = criterion_index(rows)
        self.assertIsNone(self.client.get(path).json()["checklist"])
