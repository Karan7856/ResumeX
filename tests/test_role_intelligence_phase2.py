import csv
import json
import tempfile
import unittest
from pathlib import Path

from app.jd_role_classifier import EvidenceQuote, JDRoleClassification, ProposedRoleDecision, UnresolvedRoleDecision, SkillEvidence
from app.jd_role_inputs import JDEvidencePacket
from app.role_consolidation import consolidate_candidate_mentions
from app.role_intelligence_repository import RoleIntelligenceRepository
from app.role_intelligence_store import initialize_database
from app.role_review import RoleReviewService, export_human_review
from app.role_taxonomy import RoleTaxonomySnapshot, TaxonomyRelationship, TaxonomyRole


def packet(name, title):
    text=f"Job Profile\n{title}\nDesign and build scalable backend services. Develop APIs and maintain server systems."
    import hashlib
    return JDEvidencePacket(document_id=hashlib.sha256(name.encode()).hexdigest(),relative_path=name,source_filename=name,source_content_hash=hashlib.sha256(text.encode()).hexdigest(),extraction_version="extract-v1",record_category="job",job_related=True,original_title=title,source_context=text)


def classification(title, name, responsibilities=None, skills=None):
    resp=responsibilities or ["Design and build scalable backend services", "Develop APIs and maintain server systems"]
    skills=skills or ["APIs"]
    skill_evidence=[SkillEvidence(skill=x,category="distinguishing",basis="responsibility_context",source_field="source_context",quote="Develop APIs") for x in skills]
    evidence=[EvidenceQuote(source_field="source_context",quote="Design and build scalable backend services")]
    responsibility_evidence=evidence + [EvidenceQuote(source_field="source_context",quote="Develop APIs and maintain server systems") for _ in resp[1:]]
    a=ProposedRoleDecision(decision="proposed_role",assignment_type="primary",proposed_role_name=name,proposed_role_category="Software",proposed_role_description="Build and maintain software systems for product teams.",core_responsibilities=resp,responsibility_evidence=responsibility_evidence,distinguishing_skills=skills,skill_evidence=skill_evidence,skills_not_specified_reason="Required and preferred skills were not stated.",confidence=.75,classification_reason="Responsibilities describe the work performed.",supporting_evidence=evidence)
    return JDRoleClassification(original_title=title,assignments=[a],classification_status="classified",listing_scope="single_role",listing_scope_reason="The listing describes one software role.",listing_scope_evidence=evidence,classification_reason="The described responsibilities are the main evidence.",supporting_evidence=evidence)


class Phase2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=Path(self.tmp.name)/"roles.sqlite"
        initialize_database(self.db)
        self.repo=RoleIntelligenceRepository(self.db)
        self.repo.create_taxonomy_version("tax-v1")
        self.repo.create_run("run-v1",model_name="mock-model",prompt_version="prompt-v1",taxonomy_version="tax-v1",extraction_version="extract-v1",schema_version="schema-v1",status="running")
    def tearDown(self):
        self.tmp.cleanup()
    def save(self,pkt,res):
        return self.repo.save_classification(pkt,"run-v1",res)

    def test_interrupted_run_recovery_is_explicit_and_idempotent(self):
        self.repo.mark_run_interrupted("run-v1", "Stopped during test recovery.")
        self.repo.mark_run_interrupted("run-v1", "Stopped during test recovery.")
        import sqlite3
        db = sqlite3.connect(self.db)
        try:
            row = db.execute("SELECT status,recovery_status,recovery_note,completed_at FROM classification_runs WHERE run_id='run-v1'").fetchone()
        finally:
            db.close()
        self.assertEqual(row[0:3], ("partial", "interrupted", "Stopped during test recovery."))
        self.assertTrue(row[3])

    def test_new_contract_run_preserves_historical_classification(self):
        pkt = packet("history.htm", "Backend Engineer")
        old_id = self.save(pkt, classification("Backend Engineer", "Backend Engineer"))
        self.repo.create_run("run-v2", model_name="mock-model", prompt_version="prompt-v3",
                             taxonomy_version="tax-v1", extraction_version="extract-v1",
                             schema_version="jd-role-output-v3", status="running")
        new_id = self.repo.save_classification(pkt, "run-v2", classification("Backend Engineer", "Backend Engineer"))
        import sqlite3
        db = sqlite3.connect(self.db)
        try:
            rows = db.execute("SELECT classification_id,run_id FROM jd_classifications WHERE document_id=? ORDER BY run_id", (pkt.document_id,)).fetchall()
        finally:
            db.close()
        self.assertNotEqual(old_id, new_id)
        self.assertEqual(rows, [(old_id, "run-v1"), (new_id, "run-v2")])

    def test_unresolved_decision_persists_as_human_review_work(self):
        pkt = packet("unresolved.htm", "Intern")
        evidence = [EvidenceQuote(source_field="source_context", quote="Design and build scalable backend services")]
        unresolved = UnresolvedRoleDecision(
            decision="unresolved",
            classification_reason="The title and listing do not provide enough evidence for a role.",
            unresolved_reason="The source does not describe a separable role or responsibilities.",
            supporting_evidence=evidence, skills_not_specified_reason="No usable skills are specified.", confidence=.3,
        )
        result = JDRoleClassification(
            original_title="Intern", assignments=[unresolved], classification_status="unresolved", listing_scope="ambiguous",
            listing_scope_reason="The listing does not establish a specific job role.", listing_scope_evidence=evidence,
            classification_reason="The source does not support a reliable role assignment.", supporting_evidence=evidence,
        )
        cid = self.repo.save_classification(pkt, "run-v1", result)
        import sqlite3
        db = sqlite3.connect(self.db)
        try:
            cls_status = db.execute("SELECT status FROM jd_classifications WHERE classification_id=?", (cid,)).fetchone()[0]
            assignment_row = db.execute("SELECT match_status,role_id,mention_id FROM role_assignments WHERE classification_id=?", (cid,)).fetchone()
        finally:
            db.close()
        self.assertEqual(cls_status, "needs_review")
        self.assertEqual(assignment_row, ("needs_review", None, None))

    def test_dataset_consolidation_same_work_different_titles_and_review_approval(self):
        self.save(packet("a.html","Backend Engineer"),classification("Backend Engineer","Backend Engineer"))
        self.save(packet("b.html","Software Developer"),classification("Software Developer","Software Developer"))
        ids=consolidate_candidate_mentions(self.repo,"run-v1",batch_id="batch-v1",taxonomy_version="tax-v1")
        self.assertEqual(len(ids),1)
        out=Path(self.tmp.name)/"review.csv"
        self.assertEqual(export_human_review(self.repo,out,batch_id="batch-v1"),2)
        with out.open(encoding="utf-8-sig") as f: self.assertEqual(len(list(csv.DictReader(f))),2)
        review=RoleReviewService(self.repo).decide(concept_id=ids[0],reviewer_id="reviewer",decision="approve_new_role",rationale="Reviewed responsibilities match.",taxonomy_version="tax-v1",stable_role_id="role-backend")
        self.assertTrue(review)
        with self.repo.transaction() as c:
            self.assertEqual(c.execute("SELECT lifecycle_status FROM role_concepts WHERE concept_id=?",(ids[0],)).fetchone()[0],"approved")
            self.assertEqual(c.execute("SELECT COUNT(*) FROM human_reviews").fetchone()[0],1)

    def test_related_distinct_specialists_stay_separate(self):
        self.save(packet("a.html","ML Engineer"),classification("ML Engineer","ML Engineer",["Train and evaluate machine learning models","Deploy models"],["APIs"]))
        self.save(packet("b.html","Data Engineer"),classification("Data Engineer","Data Engineer",["Build reliable data pipelines","Model warehouse data"],["APIs"]))
        ids=consolidate_candidate_mentions(self.repo,"run-v1",batch_id="batch-v2",taxonomy_version="tax-v1")
        self.assertEqual(len(ids),2)
        with self.repo.transaction() as c:
            self.assertEqual(c.execute("SELECT recommendation FROM consolidation_comparisons WHERE batch_id='batch-v2'").fetchone()[0],"related_but_distinct")

    def test_reject_and_hierarchy_family_not_assignable_and_cycle(self):
        self.save(packet("c.html","Generic Intern"),classification("Generic Intern","Intern"))
        ids=consolidate_candidate_mentions(self.repo,"run-v1",batch_id="batch-v3",taxonomy_version="tax-v1")
        RoleReviewService(self.repo).decide(concept_id=ids[0],reviewer_id="r",decision="reject",rationale="Title is too generic.")
        self.assertEqual(RoleTaxonomySnapshot(taxonomy_version="t",roles=[TaxonomyRole(role_id="fam",node_type="family",lifecycle_status="approved",role_name="Software Development",role_category="family",description="A broad family grouping software development work.")]).classifier_catalog(),[])
        with self.assertRaises(ValueError):
            RoleTaxonomySnapshot(taxonomy_version="bad",roles=[TaxonomyRole(role_id="fam",node_type="family",lifecycle_status="approved",role_name="Software Development",role_category="family",description="A broad family grouping software development work."),TaxonomyRole(role_id="role",node_type="canonical_role",lifecycle_status="approved",role_name="Developer",role_category="software",description="Build software products and services for users.")],relationships=[TaxonomyRelationship(parent_role_id="fam",child_role_id="role"),TaxonomyRelationship(parent_role_id="role",child_role_id="fam")])

    def test_cache_hit_invalidation_and_historical_classification(self):
        pkt=packet("a.html","Backend Engineer"); cid=self.save(pkt,classification("Backend Engineer","Backend Engineer"))
        _,cached=self.repo.get_cached_classification(pkt,model_name="mock-model",prompt_version="prompt-v1",taxonomy_version="tax-v1",schema_version="schema-v1")
        self.assertIsNotNone(cached)
        _,miss=self.repo.get_cached_classification(pkt,model_name="other-model",prompt_version="prompt-v1",taxonomy_version="tax-v1",schema_version="schema-v1")
        self.assertIsNone(miss)
        self.repo.create_run("run-v2",model_name="mock-model",prompt_version="prompt-v1",taxonomy_version="tax-v1",extraction_version="extract-v1",schema_version="schema-v1")
        self.assertEqual(self.repo.register_cache_hit("run-v2",pkt,model_name="mock-model",prompt_version="prompt-v1",taxonomy_version="tax-v1",schema_version="schema-v1"),cid)
        with self.repo.transaction() as c:
            self.assertEqual(c.execute("SELECT run_id FROM jd_classifications WHERE classification_id=?",(cid,)).fetchone()[0],"run-v1")
            self.assertEqual(c.execute("SELECT cache_hit FROM classification_run_items WHERE run_id='run-v2'").fetchone()[0],1)

    def test_transaction_rollback_and_idempotent_source_write(self):
        pkt=packet("a.html","Backend Engineer")
        self.assertEqual(self.repo.save_source(pkt),self.repo.save_source(pkt))
        with self.assertRaises(RuntimeError):
            with self.repo.transaction() as c:
                c.execute("INSERT INTO source_documents VALUES('x','x','x','hash','v','job',1,'x','now')")
                raise RuntimeError("rollback")
        with self.repo.transaction() as c: self.assertEqual(c.execute("SELECT COUNT(*) FROM source_documents WHERE document_id='x'").fetchone()[0],0)

    def test_attempt_diagnostics_preserve_response_but_filter_secret_metadata_and_record_outcome(self):
        pkt=packet("diagnostic.html","Backend Engineer")
        attempt_id=self.repo.record_attempt_diagnostic(run_id="run-v1",packet=pkt,attempt=1,metadata={"status":"invalid_response","response_text":"{original model response}","response_id":"resp-1","prompt_tokens":12,"error_category":"missing_fields","validation_errors":[{"loc":["primary_role"],"type":"missing","msg":"Field required"}],"api_key":"never-persist-this"})
        result=classification("Backend Engineer","Backend Engineer")
        cid=self.repo.save_classification(pkt,"run-v1",result)
        self.repo.record_classification_outcome(run_id="run-v1",packet=pkt,status="classified",reason="Role grounded in responsibilities.",attempts=2,classification_id=cid)
        with self.repo.transaction() as c:
            row=c.execute("SELECT response_text,response_metadata_json,validation_errors_json FROM classification_attempt_diagnostics WHERE attempt_id=?",(attempt_id,)).fetchone()
            self.assertEqual(row["response_text"],"{original model response}")
            self.assertNotIn("api_key",row["response_metadata_json"])
            self.assertIn("missing",row["validation_errors_json"])
            self.assertEqual(c.execute("SELECT status FROM classification_outcomes WHERE run_id='run-v1'").fetchone()[0],"classified")


if __name__=="__main__": unittest.main()
