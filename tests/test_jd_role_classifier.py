import hashlib
import json
import unittest
from types import SimpleNamespace

from app.jd_role_classifier import (
    PROMPT_VERSION, SCHEMA_VERSION, JDRoleClassification,
    RoleClassifierAPIError, RoleClassifierResponseError,
    RoleCatalogEntry, classification_cache_fingerprint, classify_jd,
)
from app.jd_role_inputs import prepare_jd_evidence


BACKEND = "Designs and maintains backend API services"


def make_packet(text=None, title="Python Developer", *, job_related=True):
    text = text or f"Job Profile Details:\n{BACKEND} using Python."
    return prepare_jd_evidence({
        "source_filename": "backend.htm", "relative_path": "nested/backend.htm",
        "source_sha256": hashlib.sha256(text.encode()).hexdigest(), "source_text": text,
        "job_related": str(job_related), "record_category": "one_year_internship",
        "original_title": title,
    })


def catalog():
    return [RoleCatalogEntry(
        role_id="role-backend-v1", role_name="Backend Developer", role_category="Software Development",
        role_description="Builds and maintains server-side application services and APIs.",
        core_responsibilities=["Design and maintain API services"], distinguishing_skills=["API design"],
    )]


def assignment(decision="existing_role", *, role_id="role-backend-v1", quote=BACKEND, assignment_type="primary"):
    common = {
        "decision": decision, "assignment_type": assignment_type,
        "classification_reason": "The stated responsibilities establish the primary work area.",
        "supporting_evidence": [{"source_field": "source_context", "quote": quote}],
        "core_responsibilities": [quote],
        "responsibility_evidence": [{"source_field": "source_context", "quote": quote}],
        "required_skills": [], "preferred_skills": [],
        "distinguishing_skills": [], "skill_evidence": [],
        "skills_not_specified_reason": "The JD does not specify required or preferred skills.",
        "confidence": 0.8,
    }
    if decision == "existing_role":
        common.update(role_id=role_id, role_name="Backend Developer")
    elif decision == "proposed_role":
        common.update(proposed_role_name="Backend Developer", proposed_role_category="Software Development",
                      proposed_role_description="Builds and maintains server-side application services and APIs.")
    else:
        common.pop("assignment_type")
        common.update(core_responsibilities=[], responsibility_evidence=[], unresolved_reason="The source lacks role-specific work evidence.")
    return common


def payload(*, decision="existing_role", source_quote=BACKEND, scope="single_role", status="classified", role_id="role-backend-v1"):
    a = assignment(decision, role_id=role_id, quote=source_quote)
    if decision == "unresolved":
        status, scope = "unresolved", "ambiguous"
    return {
        "original_title": "Python Developer", "assignments": [a],
        "classification_status": status, "listing_scope": scope,
        "listing_scope_reason": "The source supports this listing-scope decision.",
        "listing_scope_evidence": [{"source_field": "source_context", "quote": source_quote}],
        "classification_reason": "The source responsibilities support this classification outcome.",
        "supporting_evidence": [{"source_field": "source_context", "quote": source_quote}],
    }


class FakeClient:
    def __init__(self, content=None, error=None):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
        self.content, self.error, self.request = content, error, None

    def create(self, **kwargs):
        self.request = kwargs
        if self.error:
            raise self.error
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.content), finish_reason="stop")],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=2, total_tokens=3),
            id="mock-response", model="mock-model",
        )


class JDClassifierTests(unittest.TestCase):
    def classify(self, data, packet=None, *, catalog_entries=None):
        client = FakeClient(json.dumps(data))
        result = classify_jd(packet or make_packet(), client, catalog() if catalog_entries is None else catalog_entries)
        return result, client

    def test_existing_role_decision_requires_approved_catalog_id(self):
        result, client = self.classify(payload())
        self.assertIsInstance(result, JDRoleClassification)
        self.assertEqual(result.assignments[0].decision, "existing_role")
        self.assertEqual(result.assignments[0].role_id, "role-backend-v1")
        self.assertEqual(client.request["response_format"], {"type": "json_object"})
        self.assertEqual(client.request["temperature"], 0)
        self.assertEqual((PROMPT_VERSION, SCHEMA_VERSION), ("jd-role-classifier-v3", "jd-role-output-v3"))
        bad = payload(role_id="invented-role-id")
        with self.assertRaises(RoleClassifierResponseError):
            self.classify(bad)

    def test_proposed_role_decision_has_grounded_description_and_responsibilities(self):
        result, _ = self.classify(payload(decision="proposed_role"))
        self.assertEqual(result.assignments[0].proposed_role_name, "Backend Developer")
        bad = payload(decision="proposed_role")
        bad["assignments"][0]["core_responsibilities"] = []
        with self.assertRaises(RoleClassifierResponseError):
            self.classify(bad)

    def test_unresolved_decision_is_explicit_and_has_insufficient_evidence_reason(self):
        result, _ = self.classify(payload(decision="unresolved"))
        self.assertEqual(result.classification_status, "unresolved")
        self.assertEqual(result.assignments[0].decision, "unresolved")
        bad = payload(decision="unresolved")
        bad["assignments"][0]["unresolved_reason"] = ""
        with self.assertRaises(RoleClassifierResponseError):
            self.classify(bad)

    def test_missing_or_unsupported_evidence_is_rejected(self):
        bad = payload()
        bad["assignments"][0]["supporting_evidence"] = []
        with self.assertRaises(RoleClassifierResponseError):
            self.classify(bad)
        bad = payload()
        bad["assignments"][0]["supporting_evidence"][0]["quote"] = "A fabricated source quotation"
        with self.assertRaises(RoleClassifierResponseError):
            self.classify(bad)

    def test_contradictory_proposal_fields_are_rejected(self):
        bad = payload()
        bad["assignments"][0]["proposed_role_name"] = "AI Engineer"
        with self.assertRaises(RoleClassifierResponseError):
            self.classify(bad)

    def test_missing_classification_reason_is_rejected(self):
        bad = payload()
        bad["classification_reason"] = ""
        with self.assertRaises(RoleClassifierResponseError):
            self.classify(bad)

    def test_empty_required_and_preferred_skills_are_valid_with_explanation(self):
        result, _ = self.classify(payload())
        self.assertEqual(result.assignments[0].required_skills, [])
        self.assertEqual(result.assignments[0].preferred_skills, [])
        bad = payload()
        bad["assignments"][0]["skills_not_specified_reason"] = ""
        with self.assertRaises(RoleClassifierResponseError):
            self.classify(bad)

    def test_required_skill_must_be_explicit_and_evidenced_in_jd_body(self):
        data = payload()
        a = data["assignments"][0]
        a["required_skills"] = ["Python"]
        a["skill_evidence"] = [{"skill": "Python", "category": "required", "basis": "explicit_required",
                                "source_field": "source_context", "quote": "using Python"}]
        with self.assertRaises(RoleClassifierResponseError):
            self.classify(data)

    def test_explicit_required_skill_can_be_recorded_with_source_evidence(self):
        text = f"{BACKEND}. Required skill: Python."
        data = payload()
        a = data["assignments"][0]
        a["required_skills"] = ["Python"]
        a["skill_evidence"] = [{"skill": "Python", "category": "required", "basis": "explicit_required",
                                "source_field": "source_context", "quote": "Required skill: Python."}]
        result, _ = self.classify(data, make_packet(text))
        self.assertEqual(result.assignments[0].required_skills, ["Python"])

    def test_explicit_preferred_skill_can_be_recorded_with_source_evidence(self):
        text = f"{BACKEND}. Python is a plus."
        data = payload()
        a = data["assignments"][0]
        a["preferred_skills"] = ["Python"]
        a["skill_evidence"] = [{"skill": "Python", "category": "preferred", "basis": "explicit_preferred",
                                "source_field": "source_context", "quote": "Python is a plus."}]
        result, _ = self.classify(data, make_packet(text))
        self.assertEqual(result.assignments[0].preferred_skills, ["Python"])

    def test_separate_openings_keep_distinct_primary_and_secondary_assignments(self):
        text = "We have two openings. Design and maintain backend API services. Build frontend dashboards."
        packet = make_packet(text, "Engineering roles")
        a = assignment("existing_role", quote="Design and maintain backend API services")
        a["role_name"] = "Backend Developer"
        b = assignment("proposed_role", quote="Build frontend dashboards.", assignment_type="secondary")
        b.update(proposed_role_name="Frontend Developer", proposed_role_category="Software Development",
                 proposed_role_description="Builds user-facing web interfaces and frontend experiences.",
                 core_responsibilities=["Build frontend dashboards."])
        data = {
            "original_title": "Engineering roles", "assignments": [a, b], "classification_status": "classified",
            "listing_scope": "separate_openings", "listing_scope_reason": "The source explicitly says there are two openings.",
            "listing_scope_evidence": [{"source_field": "source_context", "quote": "We have two openings."}],
            "classification_reason": "The listing names two distinct openings and their work.",
            "supporting_evidence": [{"source_field": "source_context", "quote": "We have two openings."}],
        }
        result, _ = self.classify(data, packet)
        self.assertEqual(len(result.assignments), 2)

    def test_combined_responsibilities_remain_one_role_assignment(self):
        text = "Build backend APIs and maintain the associated data processing workflows."
        quote = "Build backend APIs and maintain the associated data processing workflows."
        packet = make_packet(text)
        data = payload(source_quote=quote, scope="combined_position")
        result, _ = self.classify(data, packet)
        self.assertEqual(len(result.assignments), 1)

    def test_ambiguous_mixed_responsibilities_are_not_automatically_split(self):
        data = payload(decision="unresolved")
        data["classification_status"] = "ambiguous"
        data["assignments"][0]["unresolved_reason"] = "The listing does not distinguish separate jobs from combined duties."
        result, _ = self.classify(data)
        self.assertEqual(len(result.assignments), 1)
        self.assertEqual(result.listing_scope, "ambiguous")

    def test_malformed_json_is_a_response_error(self):
        with self.assertRaises(RoleClassifierResponseError):
            classify_jd(make_packet(), FakeClient("{broken"), catalog())

    def test_non_job_empty_catalog_and_api_errors(self):
        with self.assertRaises(ValueError):
            classify_jd(make_packet(job_related=False), FakeClient("{}"), catalog())
        with self.assertRaises(ValueError):
            classify_jd(make_packet(), FakeClient("{}"), [])
        with self.assertRaises(RoleClassifierAPIError):
            classify_jd(make_packet(), FakeClient(error=TimeoutError("private transport details")), catalog())

    def test_cache_fingerprint_includes_new_contract_version(self):
        packet = make_packet()
        self.assertEqual(classification_cache_fingerprint(packet, taxonomy_version="tax-v1"),
                         classification_cache_fingerprint(packet, taxonomy_version="tax-v1"))
        self.assertNotEqual(classification_cache_fingerprint(packet, taxonomy_version="tax-v1"),
                            classification_cache_fingerprint(packet, taxonomy_version="tax-v1", prompt_version="old-prompt"))


if __name__ == "__main__":
    unittest.main()
