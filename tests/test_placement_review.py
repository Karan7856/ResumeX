"""Strength rules, specificity, explained review statuses, role-type overrides and replay (Groq mocked)."""

import json
from pathlib import Path

from app import placement_store as store
from app.placement_cli import build_report, replay_run, run_extraction
from app.placement_documents import scan_documents
from app.placement_extraction import classify_specificity
from test_placement_phase1 import SINGLE_PROFILE, FakeClient, Fixture, portal_page, req, role, wire, write
from test_placement_quality import SEVEN_ROLE_PROFILE, SEVEN_TITLES, PerRoleExtractionTests


class StrengthRuleTests(Fixture):
    def test_strength_needs_explicit_wording_or_heading(self):
        document = self.doc(titles="Web Engineers, Backend Engineers", profile=(
            "Web Engineers", "** React.js and TypeScript.",
            "Backend Engineers", "Requirements:", "** Java is required.", "Good to have:", "** Kafka exposure."))
        result = self.extract(document, wire([
            role("Web Engineers", [req("React.js", "React.js and TypeScript.", category="framework_library")]),
            role("Backend Engineers", [req("Java", "Java is required."),
                                       req("Kafka", "Kafka exposure.", strength="required", category="tool_platform")]),
        ]))
        got = {r.skill_text: (r.strength, r.strength_as_extracted, r.flags, r.quote) for r in result.requirements}
        # Listed under a role heading only: mentioned, never inferred as mandatory; model's label preserved.
        self.assertEqual(got["React.js"], ("mentioned", "required", ["strength_not_supported"], "React.js and TypeScript."))
        self.assertEqual(got["Java"][:2], ("required", "required"))
        self.assertEqual(got["Kafka"][:2], ("preferred", "required"))


class SpecificityRuleTests(Fixture):
    def test_labels_for_pilot_phrases(self):
        cases = {
            "Strong problem-solving ability and analytical thinking": "generic",
            "High standards for engineering discipline and product quality": "generic",
            "Strong Technical Skills": "generic",
            "Curiosity to learn new technologies and improve existing systems": "soft_skill",
            "Ability to work with ownership in a fast-moving startup environment": "soft_skill",
            "Clear communication and collaboration across teams": "soft_skill",
            "Meticulous attention to detail in all aspects of content creation": "soft_skill",
            "Ability to prioritize tasks and meet deadlines in a fast-paced environment": "soft_skill",
            "Fluent in written and verbal English": "language",
            "English": "language",
            "Python": "specific", "Core Java": "specific", "Vite/Webpack": "specific", "OOPs": "specific",
            "data structures": "specific", "threat modeling": "specific", "MQTT": "specific",
        }
        self.assertEqual({skill: classify_specificity(skill) for skill in cases}, cases)

    def test_rules_are_not_overly_broad(self):
        for skill in ("Data communication protocols", "Collaboration tools such as Jira", "Serial communication interfaces",
                      "Positive and negative test cases", "Interpersonal skills API"):
            with self.subTest(skill=skill):
                self.assertEqual(classify_specificity(skill), "specific")
        self.assertEqual(classify_specificity("Engineering"), "specific")     # one word, no anchor
        self.assertEqual(classify_specificity("Product Management"), "specific")

    def test_specificity_is_separate_from_category_and_strength(self):
        document = self.doc(profile=("Requirements:", "** Fluent in written and verbal English required."))
        result = self.extract(document, wire([role("Software Engineer", [
            req("English", "Fluent in written and verbal English required.", category="soft_skill")])]))
        (requirement,) = result.requirements
        self.assertEqual((requirement.category, requirement.strength, requirement.specificity),
                         ("soft_skill", "required", "language"))


class ReviewReasonTests(Fixture):
    def test_every_review_condition_is_explained(self):
        document = self.doc(titles="Backend Developer, Frontend Developer", profile=(
            "Requirements:", "** Strong problem solving and Git."))
        result = self.extract(document, wire(
            [role("Backend Developer"), role("Frontend Developer")],
            shared=[req("Git", "Strong problem solving and Git.", category="tool_platform"),
                    req("Rust", "Rust experience preferred.")]))
        self.assertEqual(result.status, "needs_review")
        codes = [r["code"] for r in result.review["review"]]
        self.assertIn("shared_requirements_need_review", codes)
        self.assertIn("some_requirements_rejected", codes)
        self.assertIn("multi_role_notice_without_role_sections", codes)
        self.assertTrue(all(r["explanation"] and r["explanation"] != r["code"] for r in result.review["review"]))
        rejected = next(r for r in result.requirements if r.skill_text == "Rust")
        self.assertEqual((rejected.status, rejected.flags), ("rejected", ["quote_not_found_in_source"]))  # preserved

    def test_harmless_variation_is_informational_only(self):
        document = self.doc(titles="Business Development Executive", profile=(
            "Data Engineer Freshers", "** SQL required.",
            "Business Development Executive", "** CRM tools required."))
        result = self.extract(document, wire(
            [role("Data Engineer Freshers", [req("SQL", "SQL required.", category="database")]),
             role("Business Development Executive", [req("CRM tools", "CRM tools required.", category="tool_platform")],
                  role_type="non_technical")],
            uncertainties=["Education requirements are not stated."]))
        self.assertEqual(result.status, "complete")
        info = {r["code"] for r in result.review["info"]}
        self.assertTrue({"role_not_listed_in_header", "role_sections_from_title_headings", "model_note"} <= info)
        self.assertEqual(result.review["review"], [])

    def test_incomplete_is_distinct_from_needs_review(self):
        document = self.doc(titles="Python Developer, Java Developer", profile=(
            "JD: Python Developer", "** Python.", "JD: Java Developer", "** Java."))
        result = self.extract(document, wire([role("Python Developer", [req("Python", "Python.")])]))
        self.assertEqual(result.status, "incomplete")
        self.assertEqual([r["code"] for r in result.review["incomplete"]], ["roles_missing"])
        self.assertIn("Java Developer", result.review["incomplete"][0]["explanation"])


class OverrideAndReplayTests(Fixture):
    def setup_store(self, profile=SINGLE_PROFILE, titles="Research Analyst"):
        source = self.root / "portal"; source.mkdir()
        write(source, "edu.htm", portal_page(company="EDU", titles=titles, profile=profile))
        db = self.root / "catalogue.sqlite3"
        documents = scan_documents(source)
        store.initialize(db); store.save_documents(db, documents)
        return db, documents

    def test_role_type_override_keeps_model_value_and_blocks_catalogue(self):
        db, documents = self.setup_store()
        with self.assertRaises(ValueError):
            store.set_role_type_override(db, document_id=store.document_id(documents[0]),
                                         original_title="Research Analyst", role_type="unclear", reason=" ")
        store.set_role_type_override(db, document_id=store.document_id(documents[0]), original_title="Research Analyst",
                                     role_type="unclear", reason="Content and teaching duties; human review pending.")
        response = wire([role("Research Analyst", [req("Python", "Strong knowledge of Python and SQL.")])], company="EDU")
        for _ in range(2):  # the override applies to every later run
            run = run_extraction(documents, db=db, client=FakeClient(response), model="m", mode="pilot",
                                 sleep=lambda s: None)
            report = build_report(db, run)
            (document,) = report["documents"]
            (posting,) = document["postings"]
            self.assertEqual((posting["role_type"], posting["model_role_type"], posting["catalogue_eligible"]),
                             ("unclear", "technical", False))
            self.assertEqual(document["status"], "needs_review")
            self.assertIn("role_type_pending_human_review", [r["code"] for r in document["review"]["review"]])
            self.assertEqual([r["skill"] for r in posting["requirements"]], ["Python"])  # source data unchanged

    def test_replay_reuses_stored_responses_without_calls(self):
        db, documents = self.setup_store(profile=SEVEN_ROLE_PROFILE, titles=SEVEN_TITLES)
        responses = PerRoleExtractionTests.responses(None)
        original = run_extraction(documents, db=db, client=FakeClient(*responses), model="m", mode="pilot",
                                  sleep=lambda s: None)
        replayed = replay_run(db, original, documents)
        first, second = build_report(db, original)["documents"][0], build_report(db, replayed)["documents"][0]
        self.assertEqual([p["original_title"] for p in second["postings"]], [p["original_title"] for p in first["postings"]])
        self.assertEqual(sorted(r["skill"] for r in second["shared_requirements"]),
                         sorted(r["skill"] for r in first["shared_requirements"]))
        with store.transaction(db) as connection:
            calls = connection.execute("SELECT COUNT(*) FROM extraction_attempts WHERE run_id=?", (replayed,)).fetchone()[0]
        self.assertEqual(calls, 0)  # replay records no new API attempts
