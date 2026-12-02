"""Phase 2: role consolidation and company-level majority skill consensus (no API calls)."""

import json

from app import placement_catalogue as catalogue
from app import placement_store as store
from app.placement_cli import run_extraction
from app.placement_documents import scan_documents
from test_placement_phase1 import FakeClient, Fixture, portal_page, req, role, wire, write


class AssignmentRuleTests(Fixture):
    def test_title_and_evidence_assign(self):
        out = catalogue.assign_posting("Python Developer", "technical", "Django REST APIs in Python",
                                       has_role_evidence=True)
        self.assertEqual((out["state"], out["category"]), ("assigned", "python_developer"))

    def test_title_alone_never_assigns(self):
        out = catalogue.assign_posting("Data Analyst", "technical", "", has_role_evidence=False)
        self.assertEqual((out["state"], out["suggested"]), ("held_for_review", "data_analyst"))
        self.assertIn("no_role_specific_evidence", out["reasons"])

    def test_data_roles_are_never_merged(self):
        cases = {"Data Analyst": "data_analyst", "Junior Data Scientist": "data_scientist",
                 "Data Engineer": "data_engineer", "AI Engineer": "ai_ml_engineer"}
        for title, expected in cases.items():
            self.assertEqual(catalogue.title_categories(title), [expected], title)

    def test_ambiguous_titles_are_held(self):
        out = catalogue.assign_posting("Frontend Developer / SDET", "technical", "React", has_role_evidence=True)
        self.assertEqual(out["state"], "held_for_review")
        self.assertIn("title_names_several_role_categories", out["reasons"])
        generic = catalogue.assign_posting("Intern", "technical", "Python SQL React", has_role_evidence=True)
        self.assertEqual(generic["state"], "held_for_review")
        self.assertIn("generic_or_unrecognised_title", generic["reasons"])

    def test_non_technical_and_unclear_roles_are_not_forced_into_technical_categories(self):
        self.assertEqual(catalogue.assign_posting("Business Development Executive", "non_technical", "Excel",
                                                  has_role_evidence=True)["state"], "excluded")
        unclear = catalogue.assign_posting("Research Analyst", "unclear", "Python", has_role_evidence=True)
        self.assertEqual(unclear["state"], "held_for_review")
        self.assertIn("role_type_unclear", unclear["reasons"])
        trainer = catalogue.assign_posting("Python Trainer and Developer", "technical", "Python",
                                           has_role_evidence=True)
        self.assertIn("training_or_teaching_role", trainer["reasons"])

    def test_function_beats_language_and_web_titles_use_layer_evidence(self):
        self.assertEqual(catalogue.title_categories("Python Full-Stack Web Developer"), ["fullstack_developer"])
        self.assertEqual(catalogue.title_categories("Product Engineer (JAVA / Python)"), ["software_engineer"])
        web = catalogue.assign_posting("Web Developer Intern", "technical", "React HTML CSS and REST APIs",
                                       has_role_evidence=True)
        self.assertEqual(web["category"], "fullstack_developer")

    def test_skill_keys(self):
        self.assertEqual(catalogue.skill_key("ReactJS", "specific")[1], "React")
        self.assertEqual(catalogue.skill_key("Strong knowledge of Python programming", "specific")[1], "Python")
        self.assertEqual(catalogue.skill_key("Good Communication Skills", "soft_skill")[:2],
                         ("soft:communication", "Communication"))
        self.assertEqual(catalogue.skill_key("Fluent in English", "language")[2], "language")
        self.assertEqual(catalogue.skill_key("Strong Technical Skills", "generic")[2], "general")
        self.assertEqual(catalogue.skill_key("work independently", "specific", "soft_skill")[2], "soft_skill")
        self.assertEqual(catalogue.company_key("Acme Technologies Pvt. Ltd."), catalogue.company_key("ACME TECHNOLOGIES"))

    def test_classification_rules(self):
        c = catalogue.classify
        self.assertEqual(c(2, 0, False, 3, "technical"), "common_required")
        self.assertEqual(c(1, 0, False, 3, "technical"), "additional_company_specific")
        self.assertEqual(c(3, 0, False, 3, "technical"), "common_required")
        self.assertEqual(c(0, 2, False, 3, "technical"), "common_preferred")
        self.assertEqual(c(1, 1, False, 3, "technical"), "additional_company_specific")  # never merged
        self.assertEqual(c(0, 0, True, 3, "technical"), "mentioned")  # never promoted
        self.assertEqual(c(1, 0, False, 1, "technical"), "company_specific")
        self.assertEqual(c(1, 0, False, 2, "technical"), "additional_company_specific")
        self.assertEqual(c(0, 0, True, 3, "soft_skill"), "mandatory_soft_skill")
        self.assertEqual([catalogue.sample_label(n) for n in (1, 2, 3)],
                         ["insufficient_evidence", "limited_evidence", "majority"])


PROFILE = ("Responsibilities:", "** Present findings using Tableau.", "Requirements:", "{req}",
           "** Good to have: AWS exposure.")


def analyst(skills, tableau=True, aws=False):
    line = f"Strong knowledge of {skills}."
    reqs = [req(s, line) for s in skills.replace(" and ", ", ").split(", ")]
    if aws:
        reqs.append(req("AWS", "Good to have: AWS exposure.", strength="preferred", category="cloud_devops"))
    if tableau:
        reqs.append(req("Tableau", "Present findings using Tableau.", strength="mentioned", category="tool_platform"))
    return reqs, line


class ConsensusTests(Fixture):
    def setUp(self):
        super().setUp()
        source = self.root / "portal"; source.mkdir()
        plan = [("a.htm", "ACME", "Python, SQL and Excel", True),
                ("b.htm", "BETA", "Python, SQL and Excel", False),
                ("b2.htm", "BETA", "Python", False),            # second BETA posting: counted once
                ("c.htm", "GAMMA", "SQL, Excel and Power BI", False),
                ("d.htm", "DELTA", "Kotlin", False)]            # truncated: not evidence
        responses = []
        for name, company, skills, aws in plan:
            reqs, line = analyst(skills, aws=aws)
            profile = tuple(x.replace("{req}", "** " + line) for x in PROFILE)
            write(source, name, portal_page(company=company, titles="Data Analyst", profile=profile, skills="SQL"))
            response = wire([role("Data Analyst", reqs, responsibilities=["Present findings using Tableau."])],
                            company=company)
            responses.append((response, "length") if company == "DELTA" else response)
        self.db = self.root / "c.sqlite3"
        self.documents = scan_documents(source)
        store.initialize(self.db); store.save_documents(self.db, self.documents)
        order = {d.file_name: d for d in self.documents}
        run_extraction([order[p[0]] for p in plan], db=self.db, client=FakeClient(*responses), model="m",
                       mode="extract-all", sleep=lambda s: None)

    def consensus(self):
        with store.transaction(self.db) as db:
            return {r["skill_name"]: dict(r) for r in db.execute("SELECT * FROM skill_consensus "
                                                                 "WHERE category_id='data_analyst'")}

    def test_majority_counts_distinct_companies(self):
        catalogue.build_catalogue(self.db)
        c = self.consensus()
        self.assertEqual((c["SQL"]["required_companies"], c["SQL"]["usable_companies"]), (3, 3))
        self.assertEqual(c["SQL"]["consensus_class"], "common_required")
        self.assertEqual(c["Excel"]["consensus_class"], "common_required")
        self.assertEqual((c["Python"]["required_companies"], c["Python"]["consensus_class"]), (2, "common_required"))
        self.assertEqual((c["Power BI"]["required_companies"], c["Power BI"]["consensus_class"]),
                         (1, "additional_company_specific"))
        self.assertEqual((c["Tableau"]["mentioned_companies"], c["Tableau"]["consensus_class"]), (3, "mentioned"))
        self.assertEqual((c["AWS"]["preferred_companies"], c["AWS"]["required_companies"]), (1, 0))
        self.assertNotIn("Kotlin", c)  # the truncated notice contributes nothing
        with store.transaction(self.db) as db:
            stats = db.execute("SELECT * FROM category_stats WHERE category_id='data_analyst'").fetchone()
            self.assertEqual((stats["companies"], stats["usable_companies"], stats["postings"]), (3, 3, 4))
            self.assertEqual(stats["sample_label"], "majority")
            evidence = db.execute("SELECT * FROM skill_company_evidence WHERE skill_key='tech:python' AND "
                                  "company_key='beta'").fetchone()
            self.assertEqual(len(json.loads(evidence["requirement_ids_json"])), 2)  # both postings kept as evidence
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_company_specific_layer_and_unusable_notices_are_reported(self):
        catalogue.build_catalogue(self.db)
        exported = catalogue.export_catalogue(self.db)
        role_entry = next(r for r in exported["roles"] if r["role_id"] == "data_analyst")
        self.assertEqual(len(role_entry["company_requirements"]), 4)
        self.assertTrue(all(c["requirements"] for c in role_entry["company_requirements"]))
        self.assertEqual([o["company"] for o in exported["opportunities_without_usable_extraction"]], ["DELTA"])
        self.assertEqual([s["skill"] for s in role_entry["mentioned_skills"]], ["Tableau"])

    def test_adding_or_removing_a_company_recalculates(self):
        catalogue.build_catalogue(self.db)
        gamma = next(d for d in self.documents if d.file_name == "c.htm")
        catalogue.record_review(self.db, document_id=store.document_id(gamma), original_title="Data Analyst",
                                decision="hold", reviewer="tester", reason="check scope")
        catalogue.build_catalogue(self.db)
        c = self.consensus()
        self.assertEqual((c["SQL"]["required_companies"], c["SQL"]["usable_companies"]), (2, 2))
        self.assertNotIn("Power BI", c)
        with store.transaction(self.db) as db:
            row = db.execute("SELECT state, review_status FROM role_assignments WHERE document_id=?",
                             (store.document_id(gamma),)).fetchone()
            self.assertEqual(tuple(row), ("held_for_review", "human_decision"))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM role_assignment_reviews").fetchone()[0], 1)

    def test_rebuild_is_deterministic_and_has_no_duplicates(self):
        catalogue.build_catalogue(self.db)
        first = self.consensus()
        catalogue.build_catalogue(self.db)
        second = self.consensus()
        strip = lambda d: {k: {f: v for f, v in r.items() if f != "build_id"} for k, r in d.items()}
        self.assertEqual(strip(first), strip(second))
        with store.transaction(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM skill_company_evidence").fetchone()[0],
                             db.execute("SELECT COUNT(*) FROM (SELECT DISTINCT category_id, skill_key, company_key "
                                        "FROM skill_company_evidence)").fetchone()[0])
            # pilot-style evidence is untouched by builds
            self.assertGreater(db.execute("SELECT COUNT(*) FROM requirements").fetchone()[0], 0)
