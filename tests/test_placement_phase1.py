"""Phase 1: placement document ingestion and per-role extraction (Groq always mocked)."""

import io
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

from app import placement_store as store
from app.placement_cli import build_report, report_markdown, run_extraction, select_pilot_documents
from app.placement_documents import SourceImportError, import_zip, read_document, scan_documents
from app.placement_extraction import extract_document, validate, WirePage


def portal_page(company="ACME", titles="Software Engineer", profile=(), skills="Good Communication Skills",
                category="ON CAMPUS Drive"):
    lines = "<br>".join(profile)
    return f"""<html><head><meta charset='utf-8'><title>{category} - {company}</title></head><body>
<div><h2>{company}-{titles}</h2><p>CSE/IT 2027 batch</p><p>Chennai</p>
<div><h4>Drive Code</h4><h5>OC.1.2027.1</h5></div></div>
<div><h6>Eligibility</h6><div>Current 60 Percent and No Standing Arrears</div></div>
<div><h6>Salary Package</h6><div>5 LPA</div></div>
<div><h6>Apply Before</h6><div>Sep 8 2026 10:00AM</div></div>
<div><strong>Job Profile Details:</strong><br>{lines}</div>
<div><strong>Skills Required:</strong><br><span>{skills}</span></div>
<h2>Selection Process</h2><div>Online Test</div></body></html>"""


def write(root: Path, name: str, content) -> Path:
    path = root / name
    path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return path


def req(skill, quote, strength="required", category="programming_language"):
    return {"skill": skill, "category": category, "strength": strength, "quote": quote}


def role(title, requirements=(), role_type="technical", company=None, responsibilities=()):
    return {"company": company, "original_title": title, "role_type": role_type,
            "responsibilities": [{"text": q, "quote": q} for q in responsibilities],
            "requirements": list(requirements), "experience": [], "education": []}


def wire(roles, shared=(), company="ACME", uncertainties=()):
    return {"company_name": company, "roles": list(roles), "shared_requirements": list(shared),
            "uncertainties": list(uncertainties)}


class FakeClient:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls += 1
        self.last_request = kwargs
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        finish_reason = "stop"
        if isinstance(item, tuple):  # (content, finish_reason)
            item, finish_reason = item
        content = item if isinstance(item, str) else json.dumps(item)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content),
                                                        finish_reason=finish_reason)],
                               usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50))


class RateLimit(Exception):
    status_code = 429


class BadRequest(Exception):
    status_code = 400


SINGLE_PROFILE = ("Responsibilities:", "** Build REST APIs using Python and Docker.",
                  "Requirements:", "** Strong knowledge of Python and SQL.", "** Good to have: AWS exposure.")


class Fixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def doc(self, name="a.htm", **page):
        return read_document(write(self.root, name, portal_page(**page)), self.root)

    def extract(self, document, response):
        return extract_document(document, FakeClient(response), model="test-model", sleep=lambda s: None)


class DocumentReadingTests(Fixture):
    def test_template_fields_profile_and_skills_box(self):
        document = self.doc(profile=SINGLE_PROFILE, skills="Python, SQL")
        self.assertEqual((document.status, document.is_job_related, document.company), ("read", True, "ACME"))
        self.assertEqual(document.header_titles, ["Software Engineer"])
        self.assertEqual(document.fields["drive_code"], "OC.1.2027.1")
        self.assertEqual(document.apply_before_date, "2026-09-08")
        self.assertEqual(document.batch_line, "CSE/IT 2027 batch")
        self.assertEqual(document.skills_box, ["Python, SQL"])
        self.assertIn("Strong knowledge of Python and SQL.", document.job_profile)
        self.assertNotIn("Online Test", document.job_profile)

    def test_role_sections_are_split_by_jd_markers(self):
        document = self.doc(titles="Python Developer, Java Developer", profile=(
            "JD: Python Developer", "Requirements:", "** Python and Django.",
            "JD: Java Developer", "Requirements:", "** Core Java and Spring Boot."))
        self.assertEqual([s.title for s in document.role_sections], ["Python Developer", "Java Developer"])
        self.assertIn("Django", document.role_sections[0].text)
        self.assertNotIn("Spring", document.role_sections[0].text)

    def test_multi_title_page_without_sections_is_flagged(self):
        document = self.doc(titles="Backend Developer, Frontend Developer", profile=("** Python and React.",))
        self.assertIn("multiple_titles_without_role_sections", document.flags)

    def test_generic_title_and_non_job_pages(self):
        self.assertIn("generic_title", self.doc(titles="Intern", profile=("** Python",)).flags)
        event = self.doc("e.htm", category="Competitive Event", profile=("** Hackathon",))
        self.assertFalse(event.is_job_related)
        self.assertIn("not_a_job_posting", event.flags)

    def test_unreadable_corrupt_and_unsupported_documents(self):
        cases = [("bad.htm", b"\xff\xfe<html>not utf8\xff"), ("corrupt.pdf", b"%PDF-1.4 broken"),
                 ("corrupt.docx", b"PK\x03\x04 nope"), ("tiny.htm", "<html><body>Hi</body></html>"),
                 ("notes.txt", "plain text")]
        results = {name: read_document(write(self.root, name, content), self.root) for name, content in cases}
        self.assertEqual({name: r.status for name, r in results.items()},
                         {"bad.htm": "unreadable", "corrupt.pdf": "unreadable", "corrupt.docx": "unreadable",
                          "tiny.htm": "unreadable", "notes.txt": "unsupported"})
        self.assertTrue(all(r.error for r in results.values()))

    def test_docx_document_with_two_companies_needs_title_review(self):
        from docx import Document
        doc = Document()
        doc.add_paragraph("Joint drive: Alpha Labs hiring Data Analyst; Beta Systems hiring QA Engineer.")
        doc.add_paragraph("Alpha Labs Data Analyst: SQL and Excel required. Beta Systems QA Engineer: Selenium required.")
        buffer = io.BytesIO(); doc.save(buffer)
        document = read_document(write(self.root, "joint.docx", buffer.getvalue()), self.root)
        self.assertEqual((document.status, document.format), ("read", "docx"))
        self.assertIn("company_and_titles_need_review", document.flags)
        result = self.extract(document, wire([
            role("Data Analyst", [req("SQL", "Alpha Labs Data Analyst: SQL and Excel required")], company="Alpha Labs"),
            role("QA Engineer", [req("Selenium", "Beta Systems QA Engineer: Selenium required", category="tool_platform")],
                 company="Beta Systems"),
        ], company=None))
        self.assertEqual([(p.company, p.original_title) for p in result.postings],
                         [("Alpha Labs", "Data Analyst"), ("Beta Systems", "QA Engineer")])
        self.assertEqual([(r.posting_index, r.skill_text, r.status) for r in result.requirements],
                         [(0, "SQL", "accepted"), (1, "Selenium", "accepted")])


class AttributionTests(Fixture):
    def test_single_role_required_preferred_and_mentioned(self):
        document = self.doc(profile=SINGLE_PROFILE)
        result = self.extract(document, wire([role("Software Engineer", [
            req("Python", "Strong knowledge of Python and SQL."),
            req("AWS", "Good to have: AWS exposure.", strength="required", category="cloud_devops"),
            req("Docker", "Build REST APIs using Python and Docker.", category="tool_platform"),
        ])]))
        self.assertEqual(result.attribution_mode, "single_role")
        got = {r.skill_text: (r.scope, r.strength, r.flags) for r in result.requirements}
        self.assertEqual(got["Python"], ("role", "required", []))
        self.assertEqual(got["AWS"], ("role", "preferred", ["strength_corrected_to_preferred"]))
        self.assertEqual(got["Docker"], ("role", "mentioned", ["strength_not_supported"]))
        self.assertEqual(result.status, "complete")

    def test_role_sections_prevent_cross_role_contamination(self):
        document = self.doc(titles="Python Developer, Java Developer", skills="Good Communication Skills", profile=(
            "JD: Python Developer", "Requirements:", "** Python and Django.",
            "JD: Java Developer", "Requirements:", "** Core Java and Spring Boot."))
        result = self.extract(document, wire([
            role("Python Developer", [req("Python", "Python and Django."),
                                      req("Java", "Core Java and Spring Boot.")]),            # from the other section
            role("Java Developer", [req("Spring Boot", "Core Java and Spring Boot.", category="framework_library"),
                                    req("Communication", "Good Communication Skills", category="soft_skill")]),
        ]))
        self.assertEqual(result.attribution_mode, "role_sections")
        rows = {(r.posting_index, r.skill_text): r for r in result.requirements}
        self.assertEqual(rows[(0, "Python")].status, "accepted")
        self.assertEqual((rows[(0, "Java")].status, rows[(0, "Java")].flags), ("rejected", ["quote_from_another_role_section"]))
        self.assertEqual(rows[(1, "Spring Boot")].status, "accepted")
        communication = next(r for r in result.requirements if r.skill_text == "Communication")
        self.assertEqual((communication.scope, communication.posting_index), ("shared", None))
        self.assertIn("moved_to_shared_outside_role_section", communication.flags)

    def test_multi_role_page_without_sections_keeps_page_skills_shared(self):
        document = self.doc(titles="Backend Developer, Frontend Developer", profile=(
            "Requirements:", "** Backend Developer: Java and Spring.", "** Strong problem solving and Git."))
        result = self.extract(document, wire(
            [role("Backend Developer", [req("Java", "Backend Developer: Java and Spring."),
                                        req("Git", "Strong problem solving and Git.", category="tool_platform")]),
             role("Frontend Developer", [req("Git", "Strong problem solving and Git.", category="tool_platform")])],
            shared=[req("problem solving", "Strong problem solving and Git.", category="cs_concept")]))
        self.assertEqual(result.attribution_mode, "shared_page")
        java = next(r for r in result.requirements if r.skill_text == "Java")
        self.assertEqual((java.scope, java.posting_index), ("role", 0))
        self.assertIn("attributed_by_title_in_quoted_line", java.flags)
        role_level_git = [r for r in result.requirements if r.skill_text == "Git" and r.scope == "role"]
        self.assertEqual(role_level_git, [])  # never copied into every role
        self.assertTrue(all("unattributed_shared" in r.flags for r in result.requirements if r.scope == "shared"))
        self.assertTrue(all(p.needs_review for p in result.postings))
        self.assertEqual(result.status, "needs_review")

    def test_title_headings_define_role_sections_and_all_roles_stays_shared(self):
        document = self.doc(titles="Web Engineers, Backend Engineers", profile=(
            "Web Engineers", "** Build UIs with React.js.",
            "Backend Engineers", "** Build services with Java and Spring Boot.",
            "Common Qualities We Value (Applies to All Roles)", "** Strong problem solving with Git.",
            "Salary Description:", "** 6 LPA"))
        result = self.extract(document, wire([
            role("Web Engineers", [req("React.js", "Build UIs with React.js.", category="framework_library"),
                                   req("Java", "Build services with Java and Spring Boot.")]),  # other role's section
            role("Backend Engineers", [req("Java", "Build services with Java and Spring Boot.")]),
        ], shared=[req("Git", "Strong problem solving with Git.", category="tool_platform")]))
        self.assertEqual(result.attribution_mode, "role_sections")
        self.assertIn("role_sections_from_title_headings", result.flags)
        rows = [(r.posting_index, r.skill_text, r.status, r.flags) for r in result.requirements]
        self.assertIn((0, "React.js", "accepted", ["strength_not_supported"]), rows)
        self.assertIn((0, "Java", "rejected", ["strength_not_supported", "quote_from_another_role_section"]), rows)
        self.assertIn((1, "Java", "accepted", ["strength_not_supported"]), rows)
        git = next(r for r in result.requirements if r.skill_text == "Git")
        self.assertEqual(git.scope, "shared")
        self.assertIn("explicitly_applies_to_all_roles", git.flags)

    def test_prefixed_title_headings_and_general_tail_section(self):
        document = self.doc(titles="Backend Engineer, Integration Engineer", profile=(
            "Job Profile: Backend Intern - Java", "** Work on Java microservices.",
            "Job Profile: IoT Intern - MQTT", "** Work with MQTT devices.",
            "Skills:", "** SQL and Git."))
        result = self.extract(document, wire([
            role("Backend Intern - Java", [req("Java", "Work on Java microservices.")]),
            role("IoT Intern - MQTT", [req("MQTT", "Work with MQTT devices.", category="tool_platform"),
                                       req("SQL", "SQL and Git.", category="database")]),
        ]))
        self.assertEqual(result.attribution_mode, "role_sections")
        sql = next(r for r in result.requirements if r.skill_text == "SQL")
        self.assertEqual((sql.scope, sql.posting_index), ("shared", None))  # tail after the last role is not attributed
        self.assertIn("moved_to_shared_outside_role_section", sql.flags)
        mqtt = next(r for r in result.requirements if r.skill_text == "MQTT")
        self.assertEqual((mqtt.scope, mqtt.posting_index, mqtt.status), ("role", 1, "accepted"))

    def test_evidence_must_be_verbatim_and_contain_the_skill(self):
        document = self.doc(profile=SINGLE_PROFILE)
        result = self.extract(document, wire([role("Software Engineer", [
            req("Kubernetes", "Experience with Kubernetes clusters."),        # not in the source
            req("Java", "Strong knowledge of Python and SQL."),               # skill not in its quote
        ])]))
        self.assertEqual([(r.status, r.flags) for r in result.requirements],
                         [("rejected", ["quote_not_found_in_source"]), ("rejected", ["skill_not_in_quote"])])

    def test_duplicates_and_aliases(self):
        document = self.doc(profile=("Requirements:", "** Object Oriented Programming (OOP) concepts.",
                                     "** OOP is required."))
        result = self.extract(document, wire([role("Software Engineer", [
            req("OOP", "Object Oriented Programming (OOP) concepts.", category="cs_concept"),
            req("OOP", "OOP is required.", category="cs_concept"),
            req("Object Oriented Programming", "Object Oriented Programming (OOP) concepts.", category="cs_concept"),
        ])]))
        status = [(r.skill_text, r.status, r.flags) for r in result.requirements]
        self.assertEqual(status[1], ("OOP", "rejected", ["duplicate_requirement"]))
        self.assertEqual(status[2][1], "accepted")  # original wording kept; merging aliases is Phase 2

    def test_missing_ambiguous_and_unverified_titles(self):
        document = self.doc(titles="Intern", profile=("** Python",))
        result = self.extract(document, wire([role("Intern", role_type="unclear"),
                                              role("Senior Architect")]))
        reasons = {p.original_title: p.review_reasons for p in result.postings}
        self.assertIn("generic_title", reasons["Intern"])
        self.assertIn("role_type_unclear", reasons["Intern"])
        self.assertIn("title_not_found_in_source", reasons["Senior Architect"])
        empty = self.extract(self.doc("b.htm", titles="Developer", profile=("** Python",)), wire([]))
        self.assertIn("no_roles_extracted", empty.flags)
        self.assertIn("roles_missing", empty.flags)
        self.assertEqual(empty.status, "incomplete")

    def test_non_technical_roles_are_kept_but_not_catalogue_eligible(self):
        document = self.doc(titles="Business Development Executive", profile=("** Good negotiation skills required.",))
        result = self.extract(document, wire([role("Business Development Executive", [
            req("negotiation", "Good negotiation skills required.", category="soft_skill")], role_type="non_technical")]))
        self.assertEqual(len(result.postings), 1)
        self.assertFalse(result.postings[0].catalogue_eligible)
        self.assertEqual(result.requirements[0].status, "accepted")


class ModelFailureTests(Fixture):
    def test_invalid_structured_output_fails_without_retry(self):
        document = self.doc(profile=SINGLE_PROFILE)
        for response, category in (("{not json", "malformed_json"), (json.dumps({"roles": []}), "schema_mismatch"),
                                   ("", "empty_response")):
            with self.subTest(category=category):
                client, attempts = FakeClient(response), []
                result = extract_document(document, client, model="m", sleep=lambda s: None,
                                          on_attempt=lambda **f: attempts.append(f))
                self.assertEqual((result.status, result.failure_category, client.calls), ("failed", category, 1))
                self.assertEqual(attempts[0]["status"], "invalid_response")

    def test_transient_errors_retry_and_permanent_errors_do_not(self):
        document = self.doc(profile=SINGLE_PROFILE)
        ok = wire([role("Software Engineer", [req("Python", "Strong knowledge of Python and SQL.")])])
        client, sleeps = FakeClient(RateLimit(), ConnectionError("down"), ok), []
        result = extract_document(document, client, model="m", sleep=sleeps.append)
        self.assertEqual((result.status, client.calls, len(sleeps)), ("complete", 3, 2))
        client = FakeClient(BadRequest())
        result = extract_document(document, client, model="m", sleep=lambda s: None)
        self.assertEqual((result.status, result.failure_category, client.calls), ("failed", "http_api_error", 1))
        client = FakeClient(*[RateLimit() for _ in range(5)])
        result = extract_document(document, client, model="m", sleep=lambda s: None)
        self.assertEqual((result.status, result.failure_category, client.calls), ("failed", "rate_limit", 5))

    def test_rate_limit_waits_do_not_consume_the_json_mode_fallback(self):
        class SchemaRejected(Exception):
            status_code = 400
            body = {"error": {"code": "json_validate_failed"}}
        document = self.doc(profile=SINGLE_PROFILE)
        sparse = {"company_name": "ACME", "shared_requirements": [], "uncertainties": [],
                  "roles": [{"original_title": "Software Engineer", "role_type": "technical",
                             "requirements": [req("Python", "Strong knowledge of Python and SQL.")]}]}
        client = FakeClient(RateLimit(), SchemaRejected(), RateLimit(), RateLimit(), json.dumps(sparse))
        result = extract_document(document, client, model="m", sleep=lambda s: None)
        self.assertEqual((result.status, client.calls), ("complete", 5))  # JSON mode alone is informational
        self.assertIn("extracted_in_json_mode", result.flags)
        self.assertIn("role_fields_defaulted", result.flags)
        self.assertEqual({r["code"] for r in result.review["info"]}, {"extracted_in_json_mode", "role_fields_defaulted"})
        self.assertEqual([r.skill_text for r in result.requirements], ["Python"])
        self.assertEqual(result.postings[0].details, [])  # absent lists are empty, nothing invented

    def test_strict_schema_rejection_retries_once_in_json_mode(self):
        class SchemaRejected(Exception):
            status_code = 400
            body = {"error": {"code": "json_validate_failed", "message": "detail not stored"}}
        document = self.doc(profile=SINGLE_PROFILE)
        ok = wire([role("Software Engineer", [req("Python", "Strong knowledge of Python and SQL.")])])
        client, attempts = FakeClient(SchemaRejected(), ok), []
        result = extract_document(document, client, model="m", sleep=lambda s: None,
                                  on_attempt=lambda **f: attempts.append(f))
        self.assertEqual((result.status, client.calls), ("complete", 2))
        self.assertEqual(client.last_request["response_format"], {"type": "json_object"})
        self.assertEqual(attempts[0]["validation_errors"], [{"error_code": "json_validate_failed", "json_mode": False}])
        client = FakeClient(SchemaRejected(), SchemaRejected())
        result = extract_document(document, client, model="m", sleep=lambda s: None)
        self.assertEqual((result.status, result.failure_category, client.calls), ("failed", "json_validate_failed", 2))

    def test_rate_limit_honours_retry_after(self):
        class Limited(Exception):
            status_code = 429
            response = SimpleNamespace(headers={"retry-after": "7"})
        document = self.doc(profile=SINGLE_PROFILE)
        sleeps = []
        result = extract_document(document, FakeClient(Limited(), wire([role("Software Engineer")])), model="m",
                                  sleep=sleeps.append)
        self.assertEqual((result.status, sleeps), ("complete", [7.0]))

    def test_headings_without_colons_support_required_strength(self):
        document = self.doc(profile=("Key Responsibilities", "** Build APIs with Node.js.",
                                     "Skills Required", "** React.js", "Who Should Apply",
                                     "** Proficiency in Python."))
        result = self.extract(document, wire([role("Software Engineer", [
            req("React.js", "React.js", category="framework_library"),
            req("Python", "Proficiency in Python."),
            req("Node.js", "Build APIs with Node.js.", category="framework_library")])]))
        self.assertEqual({r.skill_text: r.strength for r in result.requirements},
                         {"React.js": "required", "Python": "required", "Node.js": "mentioned"})

    def test_request_uses_strict_schema_and_excludes_contact_sections(self):
        document = self.doc(profile=SINGLE_PROFILE)
        client = FakeClient(wire([role("Software Engineer")]))
        extract_document(document, client, model="m", sleep=lambda s: None)
        fmt = client.last_request["response_format"]
        self.assertEqual((fmt["type"], fmt["json_schema"]["strict"]), ("json_schema", True))
        self.assertNotIn("Selection Process", client.last_request["messages"][1]["content"])
        self.assertEqual(client.last_request["temperature"], 0)


class StoreAndPipelineTests(Fixture):
    def test_import_zip_verifies_and_never_overwrites(self):
        archive = self.root / "jd.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("Job_Descriptions/a.htm", portal_page(profile=SINGLE_PROFILE))
            z.writestr("Job_Descriptions/b.htm", portal_page(company="BETA", profile=SINGLE_PROFILE))
        before = archive.read_bytes()
        dest = self.root / "portal"
        self.assertEqual(import_zip(archive, dest)["copied"], 2)
        self.assertEqual(import_zip(archive, dest)["already_present"], 2)   # idempotent
        (dest / "a.htm").write_text("changed", encoding="utf-8")
        with self.assertRaises(SourceImportError):
            import_zip(archive, dest)
        self.assertEqual((dest / "a.htm").read_text(encoding="utf-8"), "changed")
        self.assertEqual(archive.read_bytes(), before)
        unsafe = self.root / "unsafe.zip"
        with zipfile.ZipFile(unsafe, "w") as z:
            z.writestr("../evil.htm", "x")
        with self.assertRaises(SourceImportError):
            import_zip(unsafe, self.root / "other")

    def test_pipeline_keeps_company_specific_requirements_and_traceable_evidence(self):
        source = self.root / "portal"; source.mkdir()
        write(source, "a.htm", portal_page(company="ALPHA", profile=SINGLE_PROFILE))
        write(source, "b.htm", portal_page(company="BETA", profile=("Requirements:", "** Java and SQL are required.")))
        write(source, "c.htm", portal_page(company="EVENTCO", category="Competitive Event", profile=("** Hackathon",)))
        db = self.root / "catalogue.sqlite3"
        documents = scan_documents(source)
        store.initialize(db)
        self.assertEqual(store.save_documents(db, documents), {"inserted": 3, "already_stored": 0})
        self.assertEqual(store.save_documents(db, documents), {"inserted": 0, "already_stored": 3})
        job_docs = [d for d in documents if d.is_job_related]
        self.assertEqual(len(store.load_document_rows(db)), 2)
        client = FakeClient(
            wire([role("Software Engineer", [req("Python", "Strong knowledge of Python and SQL.")])], company="ALPHA"),
            wire([role("Software Engineer", [req("Java", "Java and SQL are required.")])], company="BETA"))
        run_id = run_extraction(job_docs, db=db, client=client, model="m", mode="pilot", sleep=lambda s: None)
        report = build_report(db, run_id)
        skills = {d["company"]: [r["skill"] for p in d["postings"] for r in p["requirements"]] for d in report["documents"]}
        self.assertEqual(skills, {"ALPHA": ["Python"], "BETA": ["Java"]})
        with store.transaction(db) as connection:
            for row in connection.execute("SELECT r.quote, d.text FROM requirements r JOIN documents d ON d.id = r.document_id "
                                          "WHERE r.status='accepted'"):
                self.assertIn(row["quote"].rstrip("."), row["text"])
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute("INSERT INTO requirements (id, extraction_id, document_id, posting_id, scope, "
                                   "skill_text, category, strength, strength_as_extracted, quote, source_section, "
                                   "status, flags_json, specificity, applicability) VALUES ('x', "
                                   "(SELECT id FROM document_extractions LIMIT 1), (SELECT id FROM documents LIMIT 1), "
                                   "NULL, 'role', 's', 'other', 'required', 'required', 'q', 'job_profile', "
                                   "'accepted', '[]', 'specific', 'role')")
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM extraction_attempts").fetchone()[0], 2)
        markdown = report_markdown(report)
        self.assertIn("Strong knowledge of Python and SQL.", markdown)

    def test_pilot_selection_is_deterministic_and_diverse(self):
        source = self.root / "portal"; source.mkdir()
        write(source, "1.htm", portal_page(company="SECT", titles="Python Developer, Java Developer",
                                           profile=("JD: Python Developer", "** Python", "JD: Java Developer", "** Java")))
        write(source, "2.htm", portal_page(company="MULTI", titles="Backend Developer, QA Engineer", profile=("** SQL",)))
        for index in range(3, 15):
            write(source, f"{index}.htm", portal_page(company=f"CO{index}", profile=("** Python",)))
        documents = scan_documents(source)
        first = select_pilot_documents(documents, 10)
        self.assertEqual([d.file_name for d in first], [d.file_name for d in select_pilot_documents(documents, 10)])
        self.assertEqual(len(first), 10)
        self.assertEqual(len({d.company for d in first}), 10)
        self.assertEqual(first[0].company, "SECT")

    def test_pilot_cli_refuses_more_than_ten_without_approval(self):
        from app.placement_cli import main
        with self.assertRaises(SystemExit):
            main(["--db", str(self.root / "x.sqlite3"), "pilot", "--source", str(self.root), "--limit", "11"])


if __name__ == "__main__":
    unittest.main()
