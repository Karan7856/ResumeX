import hashlib
import json
import unittest
from types import SimpleNamespace

from app.jd_role_classifier import JDRoleClassification, classification_cache_fingerprint
from app.jd_role_inputs import prepare_jd_evidence
from app.jd_role_strict_classifier import (
    DEFAULT_MODEL_NAME,
    LEGACY_SCHEMA_VERSION,
    PROMPT_VERSION,
    SCHEMA_VERSION,
    STRICT_WIRE_SCHEMA,
    RoleClassifierAPIError,
    RoleClassifierSemanticError,
    RoleClassifierSourceEvidenceError,
    RoleClassifierStructuralError,
    classify_jd,
)
from app.role_taxonomy import RoleCatalogEntry


BODY = "Designs and maintains backend API services using Python."


def packet(text=BODY, title="Backend Developer"):
    return prepare_jd_evidence({
        "source_filename": "backend.htm", "relative_path": "backend.htm",
        "source_sha256": hashlib.sha256(text.encode()).hexdigest(), "source_text": text,
        "job_related": "true", "record_category": "job", "original_title": title,
    })


def catalog():
    return [RoleCatalogEntry(
        role_id="role-backend-v1", role_name="Backend Developer", role_category="Software Development",
        role_description="Builds and maintains server-side application services and APIs.",
        core_responsibilities=["Build APIs"], distinguishing_skills=["API design"],
    )]


def role(decision="proposed_role", *, quote=BODY, name="Backend Developer", skills=None):
    common = {
        "decision": decision, "existing_role_id": None, "existing_role_name": None,
        "proposed_role_name": name, "proposed_role_category": "Software Development",
        "proposed_role_description": "Builds and maintains software services for product teams.",
        "decision_reason": "The responsibilities describe the primary work area.",
        "unresolved_reason": None, "confidence": 0.8, "supporting_quotes": [quote],
        "responsibility_quotes": [quote], "skill_mentions": skills or [],
    }
    if decision == "existing_role":
        common.update(existing_role_id="role-backend-v1", existing_role_name="Backend Developer",
                      proposed_role_name=None, proposed_role_category=None, proposed_role_description=None)
    elif decision == "unresolved":
        common.update(existing_role_id=None, existing_role_name=None, proposed_role_name=None,
                      proposed_role_category=None, proposed_role_description=None,
                      unresolved_reason="The source does not establish a specific role.", responsibility_quotes=[])
    return common


def payload(*, structure="single_position", roles=None, quote=BODY):
    return {
        "original_title": "Backend Developer", "hiring_structure": structure,
        "hiring_structure_reason": "The source describes the hiring structure.",
        "structure_evidence": [quote],
        "classification_reason": "The job responsibilities support this classification.",
        "roles": roles or [role(quote=quote)],
    }


class FakeClient:
    def __init__(self, content=None, error=None):
        self.content, self.error, self.calls, self.request = content, error, 0, None
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls += 1
        self.request = kwargs
        if self.error:
            raise self.error
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.content), finish_reason="stop")],
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50, total_tokens=150),
            id="mock-response", model=DEFAULT_MODEL_NAME,
        )


class StrictClassifierTests(unittest.TestCase):
    def classify(self, data, source_packet=None, *, entries=None):
        client = FakeClient(json.dumps(data))
        result = classify_jd(source_packet or packet(), client, catalog() if entries is None else entries)
        return result, client

    def test_strict_schema_uses_supported_closed_required_constructs(self):
        allowed = {"type", "properties", "required", "additionalProperties", "items", "enum", "anyOf", "$defs", "$ref", "description"}

        def inspect(node):
            if isinstance(node, dict):
                self.assertTrue(set(node).issubset(allowed), set(node) - allowed)
                if node.get("type") == "object" or "properties" in node:
                    self.assertIs(node.get("additionalProperties"), False)
                    self.assertEqual(set(node.get("properties", {})), set(node.get("required", [])))
                for key, value in node.items():
                    if key in {"$defs", "properties"}:
                        for definition in value.values():
                            inspect(definition)
                    else:
                        inspect(value)
            elif isinstance(node, list):
                for value in node:
                    inspect(value)

        inspect(STRICT_WIRE_SCHEMA)
        legacy_schema = JDRoleClassification.model_json_schema()
        legacy_features = set()

        def collect_features(node):
            if isinstance(node, dict):
                legacy_features.update(node)
                for value in node.values():
                    collect_features(value)
            elif isinstance(node, list):
                for value in node:
                    collect_features(value)

        collect_features(legacy_schema)
        self.assertTrue({"oneOf", "discriminator"}.issubset(legacy_features))
        self.assertEqual((PROMPT_VERSION, SCHEMA_VERSION), ("jd-role-classifier-v4-strict", "jd-role-wire-v1"))
        result, client = self.classify(payload())
        self.assertEqual(client.request["response_format"]["type"], "json_schema")
        self.assertIs(client.request["response_format"]["json_schema"]["strict"], True)
        self.assertEqual(result.listing_scope, "single_role")

    def test_all_three_role_decisions_project_to_internal_models(self):
        result, _ = self.classify(payload(roles=[role("existing_role")]))
        self.assertEqual(result.assignments[0].decision, "existing_role")
        result, _ = self.classify(payload())
        self.assertEqual(result.assignments[0].decision, "proposed_role")
        unresolved = payload(structure="uncertain", roles=[role("unresolved")])
        result, _ = self.classify(unresolved)
        self.assertEqual(result.assignments[0].decision, "unresolved")
        self.assertEqual(result.classification_status, "unresolved")

    def test_existing_role_id_must_be_in_approved_catalog(self):
        data = payload(roles=[role("existing_role")])
        data["roles"][0]["existing_role_id"] = "invented-id"
        with self.assertRaisesRegex(RoleClassifierSemanticError, "approved catalog"):
            self.classify(data)

    def test_skill_strengths_are_projected_conservatively(self):
        text = "Required skill: Python. Preferred: SQL. Work with Git and Kubernetes. Build services using Git."
        skills = [
            {"skill_name": "Python", "source_quote": "Required skill: Python.", "requirement_strength": "required"},
            {"skill_name": "SQL", "source_quote": "Preferred: SQL.", "requirement_strength": "preferred"},
            {"skill_name": "Git", "source_quote": "Work with Git", "requirement_strength": "mentioned"},
            {"skill_name": "Kubernetes", "source_quote": "Work with Git and Kubernetes", "requirement_strength": "unclear"},
        ]
        data = payload(quote="Build services using Git.", roles=[role(quote="Build services using Git.", skills=skills)])
        result, _ = self.classify(data, packet(text))
        assignment = result.assignments[0]
        self.assertEqual(assignment.required_skills, ["Python"])
        self.assertEqual(assignment.preferred_skills, ["SQL"])
        self.assertEqual(assignment.distinguishing_skills, ["Git"])
        self.assertNotIn("Kubernetes", assignment.required_skills + assignment.preferred_skills + assignment.distinguishing_skills)

    def test_missing_or_fabricated_evidence_is_reported_separately(self):
        data = payload(quote="invented quote")
        metadata = {}
        with self.assertRaises(RoleClassifierSourceEvidenceError):
            classify_jd(packet(), FakeClient(json.dumps(data)), catalog(), on_response_metadata=metadata.update)
        self.assertEqual(metadata["validation_stage"], "source_evidence")

        missing = payload()
        missing["roles"][0]["supporting_quotes"] = []
        with self.assertRaisesRegex(RoleClassifierSourceEvidenceError, "supporting source evidence"):
            self.classify(missing)

    def test_unicode_and_whitespace_normalization_preserves_source_check(self):
        source = "Builds APIs with Python—FastAPI."
        quote = "Builds APIs with Python -\n FastAPI."
        data = payload(quote=quote)
        result, _ = self.classify(data, packet(source))
        self.assertEqual(result.supporting_evidence[0].quote, quote)

    def test_single_separate_and_combined_position_rules(self):
        single, _ = self.classify(payload())
        self.assertEqual(single.listing_scope, "single_role")

        source = "We have two separate positions. Build backend APIs. Build frontend dashboards."
        q1, q2, openings = "Build backend APIs.", "Build frontend dashboards.", "two separate positions"
        roles = [role("existing_role", quote=q1), role("proposed_role", quote=q2, name="Frontend Developer")]
        data = payload(structure="separate_positions", quote=openings)
        data["roles"] = roles
        data["structure_evidence"] = [openings]
        data["classification_reason"] = "The source lists separate openings and work areas."
        result, _ = self.classify(data, packet(source))
        self.assertEqual(result.listing_scope, "separate_openings")
        self.assertEqual(len(result.assignments), 2)
        self.assertEqual([item.assignment_type for item in result.assignments], ["primary", "secondary"])

        combined_source = "Build backend APIs and maintain data workflows."
        combined = payload(structure="combined_position", quote=combined_source)
        combined["roles"][0]["responsibility_quotes"] = ["Build backend APIs", "maintain data workflows"]
        result, _ = self.classify(combined, packet(combined_source))
        self.assertEqual(result.listing_scope, "combined_position")
        self.assertEqual(len(result.assignments), 1)

    def test_multiple_responsibility_groups_do_not_prove_separate_openings(self):
        source = "Build backend APIs. Build frontend dashboards."
        data = payload(structure="separate_positions", quote="Build backend APIs.")
        data["roles"] = [role(quote="Build backend APIs."), role(quote="Build frontend dashboards.", name="Frontend Developer")]
        with self.assertRaisesRegex(RoleClassifierSemanticError, "multiple openings"):
            self.classify(data, packet(source))

    def test_uncertain_structure_is_routed_to_human_review(self):
        result, _ = self.classify(payload(structure="uncertain", roles=[role("unresolved")]))
        self.assertEqual(result.classification_status, "unresolved")
        self.assertEqual(result.listing_scope, "ambiguous")

        result, _ = self.classify(payload(roles=[role("unresolved")]))
        self.assertEqual(result.classification_status, "unresolved")
        self.assertEqual(result.listing_scope, "single_role")

    def test_malformed_or_incomplete_wire_response_is_structural_error(self):
        with self.assertRaises(RoleClassifierStructuralError):
            classify_jd(packet(), FakeClient("{broken"), catalog())
        incomplete = payload()
        del incomplete["hiring_structure"]
        with self.assertRaises(RoleClassifierStructuralError):
            classify_jd(packet(), FakeClient(json.dumps(incomplete)), catalog())

    def test_cache_contract_version_invalidates_historical_keys(self):
        evidence = packet()
        legacy = classification_cache_fingerprint(evidence, taxonomy_version="tax-v1", schema_version=LEGACY_SCHEMA_VERSION)
        current = classification_cache_fingerprint(evidence, taxonomy_version="tax-v1", schema_version=SCHEMA_VERSION)
        self.assertNotEqual(legacy, current)

    def test_transient_errors_are_classified_for_bounded_caller_retry(self):
        with self.assertRaises(RoleClassifierAPIError) as error:
            classify_jd(packet(), FakeClient(error=ConnectionError("offline")), catalog())
        self.assertTrue(error.exception.transient)
        self.assertEqual(error.exception.error_category, "connection_error")
        with self.assertRaises(RoleClassifierAPIError) as error:
            classify_jd(packet(), FakeClient(error=RuntimeError("bad request")), catalog())
        self.assertFalse(error.exception.transient)

        class RateLimitFailure(Exception):
            status_code = 429

        class ServerFailure(Exception):
            status_code = 503
            body = {"error": {"message": "temporarily unavailable"}}

        class BadRequestFailure(Exception):
            status_code = 400

        metadata = {}
        with self.assertRaises(RoleClassifierAPIError) as error:
            classify_jd(packet(), FakeClient(error=RateLimitFailure()), catalog(), on_response_metadata=metadata.update)
        self.assertTrue(error.exception.transient)
        self.assertEqual(error.exception.error_category, "rate_limit")
        self.assertEqual(metadata["error_category"], "rate_limit")

        with self.assertRaises(RoleClassifierAPIError) as error:
            classify_jd(packet(), FakeClient(error=ServerFailure()), catalog(), on_response_metadata=metadata.update)
        self.assertTrue(error.exception.transient)
        self.assertEqual(error.exception.error_category, "http_api_error")
        self.assertIn("temporarily unavailable", metadata["api_error_body"])

        with self.assertRaises(RoleClassifierAPIError) as error:
            classify_jd(packet(), FakeClient(error=BadRequestFailure()), catalog())
        self.assertFalse(error.exception.transient)
        self.assertEqual(error.exception.error_category, "http_api_error")


if __name__ == "__main__":
    unittest.main()
