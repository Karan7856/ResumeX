"""Phase 1 quality-control fixes: truncation, strict fields, per-role calls, completeness, specificity."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import placement_store as store
from app.placement_extraction import classify_specificity, extract_document
from test_placement_phase1 import (SINGLE_PROFILE, FakeClient, Fixture, RateLimit, portal_page, req, role, wire,
                                   write)


SEVEN_ROLE_PROFILE = (
    "Web Engineers", "** Build UIs with React.js.",
    "Backend Engineers", "** Build services with Java and Spring Boot.",
    "DevOps Engineers", "** Run Kubernetes clusters on GCP.",
    "Data Security Engineers", "** Harden systems with IAM policies.",
    "Common Qualities We Value (Applies to All Roles)", "** Strong problem solving with Git.",
    "Salary Description:", "** 6 LPA",
)
SEVEN_TITLES = "Web Engineers, Backend Engineers, DevOps Engineers, Data Security Engineers"


def one_role(title, skill, quote, category="framework_library"):
    return wire([role(title, [req(skill, quote, strength="mentioned", category=category)])])


class TruncationAndFieldTests(Fixture):
    def test_output_limit_is_never_accepted(self):
        document = self.doc(profile=SINGLE_PROFILE)
        truncated = (wire([role("Software Engineer", [req("Python", "Strong knowledge of Python and SQL.")])]), "length")
        client, attempts = FakeClient(truncated), []
        result = extract_document(document, client, model="m", sleep=lambda s: None,
                                  on_attempt=lambda **f: attempts.append(f))
        self.assertEqual((result.status, result.failure_category, client.calls), ("incomplete", "output_truncated", 1))
        self.assertEqual((result.postings, result.requirements), ([], []))
        self.assertEqual((attempts[0]["status"], attempts[0]["finish_reason"]), ("invalid_response", "length"))
        self.assertEqual(client.last_request["max_completion_tokens"], 8192)

    def test_missing_top_level_fields_make_the_result_incomplete(self):
        class SchemaRejected(Exception):
            status_code = 400
            body = {"error": {"code": "json_validate_failed"}}
        document = self.doc(profile=SINGLE_PROFILE)
        partial = {"company_name": "ACME", "roles": [role("Software Engineer")]}  # no shared_requirements/uncertainties
        result = extract_document(document, FakeClient(SchemaRejected(), json.dumps(partial)), model="m",
                                  sleep=lambda s: None)
        self.assertEqual((result.status, result.failure_category), ("incomplete", "response_incomplete"))
        self.assertEqual(result.postings, [])

    def test_finish_reason_is_stored_with_each_attempt(self):
        source = self.root / "portal"; source.mkdir()
        write(source, "a.htm", portal_page(profile=SINGLE_PROFILE))
        from app.placement_cli import run_extraction
        from app.placement_documents import scan_documents
        db = self.root / "c.sqlite3"
        documents = scan_documents(source)
        store.initialize(db); store.save_documents(db, documents)
        run_extraction(documents, db=db, client=FakeClient(wire([role("Software Engineer")])), model="m",
                       mode="pilot", sleep=lambda s: None)
        with store.transaction(db) as connection:
            self.assertEqual(connection.execute("SELECT finish_reason FROM extraction_attempts").fetchone()[0], "stop")
            self.assertEqual(connection.execute("SELECT status FROM document_extractions").fetchone()[0], "complete")


class PerRoleExtractionTests(Fixture):
    def responses(self):
        return [
            one_role("Web Engineers", "React.js", "Build UIs with React.js."),
            one_role("Backend Engineers", "Java", "Build services with Java and Spring Boot.", "programming_language"),
            one_role("DevOps Engineers", "Kubernetes", "Run Kubernetes clusters on GCP.", "cloud_devops"),
            one_role("Data Security Engineers", "IAM policies", "Harden systems with IAM policies.", "tool_platform"),
            wire([], shared=[req("Git", "Strong problem solving with Git.", category="tool_platform"),
                             req("Communication", "Good Communication Skills", category="soft_skill")]),
        ]

    def test_each_role_and_the_common_section_are_extracted_separately(self):
        document = self.doc(titles=SEVEN_TITLES, profile=SEVEN_ROLE_PROFILE)
        client, contexts = FakeClient(*self.responses()), []
        original = client.create
        client.chat.completions.create = lambda **kw: (contexts.append(kw["messages"][1]["content"]), original(**kw))[1]
        result = extract_document(document, client, model="m", sleep=lambda s: None)
        self.assertEqual(client.calls, 5)
        self.assertEqual(result.attribution_mode, "per_role_calls")
        self.assertIn("React.js", contexts[0]); self.assertNotIn("Spring Boot", contexts[0])
        self.assertNotIn("React.js", contexts[1])
        self.assertIn("Applies to All Roles", contexts[4]); self.assertNotIn("Kubernetes", contexts[4])
        self.assertEqual([p.original_title for p in result.postings],
                         ["Web Engineers", "Backend Engineers", "DevOps Engineers", "Data Security Engineers"])
        by_skill = {r.skill_text: r for r in result.requirements}
        self.assertEqual((by_skill["Java"].posting_index, by_skill["Java"].applicability), (1, "role"))
        self.assertEqual(by_skill["Java"].source_section, "role:Backend Engineers")
        self.assertEqual((by_skill["Git"].scope, by_skill["Git"].applicability), ("shared", "all_roles"))
        self.assertEqual(by_skill["Communication"].applicability, "unattributed")   # from the skills box
        self.assertEqual(sum(1 for r in result.requirements if r.skill_text == "Git"), 1)  # stored once
        self.assertEqual(result.completeness["missing_roles"], [])
        self.assertEqual(result.status, "needs_review")  # a shared, unattributed item needs review

    def test_a_failed_role_call_makes_the_notice_incomplete(self):
        document = self.doc(titles=SEVEN_TITLES, profile=SEVEN_ROLE_PROFILE)
        responses = self.responses()
        responses[2] = (responses[2], "length")       # DevOps output truncated
        result = extract_document(document, FakeClient(*responses), model="m", sleep=lambda s: None)
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.completeness["missing_roles"], ["DevOps Engineers"])
        self.assertNotIn("Kubernetes", [r.skill_text for r in result.requirements])

    def test_pauses_between_calls_within_a_notice(self):
        document = self.doc(titles=SEVEN_TITLES, profile=SEVEN_ROLE_PROFILE)
        sleeps = []
        extract_document(document, FakeClient(*self.responses()), model="m", sleep=sleeps.append, call_interval=9)
        self.assertEqual(sleeps, [9, 9, 9, 9])


class CompletenessTests(Fixture):
    def test_valid_json_with_a_missing_role_is_incomplete(self):
        document = self.doc(titles="Python Developer, Java Developer", profile=(
            "JD: Python Developer", "** Python.", "JD: Java Developer", "** Java."))
        result = self.extract(document, wire([role("Python Developer", [req("Python", "Python.")])]))
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(result.completeness["missing_roles"], ["Java Developer"])
        self.assertEqual(result.completeness["found_roles"], 1)

    def test_differently_named_but_verified_titles_are_not_missing(self):
        document = self.doc(titles="Backend Engineer and IOT, Integration Engineer", profile=(
            "Job Profile: Backend Intern - Java", "** Work on Java microservices.",
            "Job Profile: IoT Intern - MQTT", "** Work with MQTT devices."))
        result = self.extract(document, wire([role("Backend Intern - Java"), role("IoT Intern - MQTT")]))
        self.assertEqual(result.completeness["missing_roles"], [])
        self.assertEqual(len(result.completeness["title_differences"]), 2)
        self.assertIn("title_differs_from_header", result.flags)
        self.assertEqual(result.status, "complete")  # a verified title difference alone is informational
        self.assertIn("title_differs_from_header", [r["code"] for r in result.review["info"]])
        self.assertEqual(result.review["review"], [])

    def test_extra_verified_role_not_in_header(self):
        document = self.doc(titles="Business Development Executive", profile=(
            "Data Engineer Freshers", "** SQL and Python required.",
            "Business Development Executive", "** Negotiation skills required."))
        result = self.extract(document, wire([
            role("Data Engineer Freshers", [req("SQL", "SQL and Python required.", category="database")]),
            role("Business Development Executive", role_type="non_technical")]))
        self.assertEqual(result.completeness["missing_roles"], [])
        self.assertEqual(result.completeness["roles_not_in_header"], ["Data Engineer Freshers"])
        self.assertIn("role_not_listed_in_header", result.flags)

    def test_failed_extraction_status(self):
        document = self.doc(profile=SINGLE_PROFILE)
        result = extract_document(document, FakeClient("{bad"), model="m", sleep=lambda s: None)
        self.assertEqual(result.status, "failed")


class SpecificityTests(Fixture):
    def test_labels(self):
        cases = {
            "Strong Technical Skills": "generic", "Good Technical Skills": "generic", "Technical Skills": "generic",
            "Good Communication and Technical Skills": "generic", "Excellent Aptitude & Reasoning Skills": "generic",
            "Basic Programming Skills": "generic",
            "Good Communication Skills": "soft_skill", "Good communication and interpersonal skill": "soft_skill",
            "Problem-solving and teamwork": "soft_skill", "Willingness to travel": "soft_skill",
            "Python": "specific", "OOPs": "specific", "PostgreSQL": "specific", "REST APIs": "specific",
            "Data Structures": "specific", "Spring Boot": "specific",
        }
        self.assertEqual({skill: classify_specificity(skill) for skill in cases}, cases)

    def test_labels_never_change_wording_category_or_strength(self):
        document = self.doc(profile=("Requirements:", "** Strong Technical Skills required.",
                                     "** Good Communication Skills required.", "** Python required."))
        result = self.extract(document, wire([role("Software Engineer", [
            req("Strong Technical Skills", "Strong Technical Skills required.", category="soft_skill"),
            req("Good Communication Skills", "Good Communication Skills required.", category="soft_skill"),
            req("Python", "Python required.")])]))
        rows = [(r.skill_text, r.category, r.strength, r.status, r.specificity) for r in result.requirements]
        self.assertEqual(rows, [
            ("Strong Technical Skills", "soft_skill", "required", "accepted", "generic"),
            ("Good Communication Skills", "soft_skill", "required", "accepted", "soft_skill"),
            ("Python", "programming_language", "required", "accepted", "specific")])


V1_SCHEMA_TABLES = {
    "documents": store.SCHEMA.split("CREATE TABLE IF NOT EXISTS documents (")[1].split(");")[0],
}


class StoreMigrationTests(unittest.TestCase):
    def test_v1_store_is_upgraded_keeping_every_row(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "v1.sqlite3"
            v1 = (store.SCHEMA
                  .replace(", 'succeeded'))", ", 'succeeded_placeholder'))")
                  .replace("status IN ('complete', 'incomplete', 'needs_review', 'failed', 'succeeded_placeholder')",
                           "status IN ('succeeded', 'needs_review', 'failed')")
                  .replace(",\n    completeness_json TEXT NOT NULL DEFAULT '{}'", "")
                  .replace(", finish_reason TEXT", "")
                  .replace(",\n    specificity TEXT CHECK (specificity IN ('specific', 'soft_skill', 'generic', 'language'))", "")
                  .replace(",\n    review_json TEXT NOT NULL DEFAULT '{}'", "")
                  .replace(",\n    model_role_type TEXT", "")
                  .replace(",\n    applicability TEXT CHECK (applicability IN ('role', 'unattributed', 'all_roles'))", "")
                  .replace(",\n    CHECK ((scope = 'role') = (applicability = 'role'))", ""))
            connection = sqlite3.connect(db)
            connection.executescript(v1)
            connection.executescript("""
                INSERT INTO schema_info VALUES (1);
                INSERT INTO documents VALUES ('d1','a.htm','a.htm','html','h',1,'read',NULL,'t','on_campus_drive',1,
                    'ACME','[]',NULL,NULL,'{}',NULL,'[]','p','[]','text','[]','now');
                INSERT INTO extraction_runs VALUES ('r1','pilot','m','v','s','now','now','completed');
                INSERT INTO extraction_attempts (run_id, document_id, attempt, status, created_at)
                    VALUES ('r1','d1',1,'success','now');
                INSERT INTO document_extractions VALUES ('e1','r1','d1','succeeded','single_role','ACME','[]','[]',NULL,'now');
                INSERT INTO postings VALUES ('p1','e1','d1','ACME','Engineer',1,'technical',1,0,'[]',0);
                INSERT INTO requirements VALUES ('q1','e1','d1','p1','role','Python','programming_language','required',
                    'required','Python','job_profile','accepted','[]');
                INSERT INTO requirements VALUES ('q2','e1','d1',NULL,'shared','Good Technical Skills','other','required',
                    'required','Good Technical Skills','skills_box','accepted','["unattributed_shared"]');
                INSERT INTO requirements VALUES ('q3','e1','d1',NULL,'shared','Git','tool_platform','required',
                    'required','Git','job_profile','accepted','["explicitly_applies_to_all_roles","unattributed_shared"]');
            """)
            connection.close()
            store.initialize(db)
            store.initialize(db)  # idempotent
            with store.transaction(db) as c:
                self.assertEqual(c.execute("SELECT version FROM schema_info").fetchone()[0], store.SCHEMA_VERSION)
                self.assertEqual(c.execute("SELECT model_role_type FROM postings").fetchone()[0], "technical")
                self.assertEqual(c.execute("SELECT status FROM document_extractions").fetchone()[0], "succeeded")
                rows = {r["id"]: (r["specificity"], r["applicability"]) for r in c.execute("SELECT * FROM requirements")}
                self.assertEqual(rows, {"q1": ("specific", "role"), "q2": ("generic", "unattributed"),
                                        "q3": ("specific", "all_roles")})
                self.assertEqual(c.execute("SELECT COUNT(*) FROM postings").fetchone()[0], 1)
                self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertIn("finish_reason", {r[1] for r in c.execute("PRAGMA table_info(extraction_attempts)")})
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("INSERT INTO requirements (id, extraction_id, document_id, posting_id, scope, skill_text, "
                              "category, strength, strength_as_extracted, quote, source_section, status, flags_json, "
                              "specificity, applicability) VALUES ('x','e1','d1',NULL,'shared','s','other','required',"
                              "'required','q','job_profile','accepted','[]','specific','role')")


if __name__ == "__main__":
    unittest.main()
