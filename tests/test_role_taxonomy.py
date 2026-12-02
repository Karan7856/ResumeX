import unittest

from pydantic import ValidationError

from app.role_taxonomy import RoleTaxonomySnapshot


def role(role_id, kind, status, name):
    return {
        "role_id": role_id, "node_type": kind, "lifecycle_status": status,
        "role_name": name, "role_category": "Artificial Intelligence",
        "description": f"{name} performs a distinct type of technical work.",
        "core_responsibilities": ["Build and evaluate technical systems"],
        "distinguishing_skills": ["Model evaluation"],
    }


class RoleTaxonomyTests(unittest.TestCase):
    def test_optional_family_hierarchy_uses_stable_ids_and_excludes_family_from_catalog(self):
        snapshot = RoleTaxonomySnapshot.model_validate({
            "taxonomy_version": "tax-v1",
            "roles": [
                role("family-ai", "family", "approved", "Artificial Intelligence"),
                role("role-ml", "canonical_role", "approved", "Machine Learning Engineer"),
                role("role-candidate", "canonical_role", "candidate", "AI Engineer"),
            ],
            "relationships": [{"parent_role_id": "family-ai", "child_role_id": "role-ml"}],
        })
        catalog = snapshot.classifier_catalog()
        self.assertEqual([entry.role_id for entry in catalog], ["role-ml"])

    def test_roles_need_not_be_forced_into_a_hierarchy(self):
        snapshot = RoleTaxonomySnapshot.model_validate({
            "taxonomy_version": "tax-v1",
            "roles": [role("role-data", "canonical_role", "approved", "Data Engineer")],
            "relationships": [],
        })
        self.assertEqual(len(snapshot.classifier_catalog()), 1)

    def test_unknown_ids_and_family_as_child_are_rejected(self):
        with self.assertRaises(ValidationError):
            RoleTaxonomySnapshot.model_validate({
                "taxonomy_version": "tax-v1", "roles": [role("family", "family", "approved", "AI")],
                "relationships": [{"parent_role_id": "family", "child_role_id": "missing"}],
            })
        with self.assertRaises(ValidationError):
            RoleTaxonomySnapshot.model_validate({
                "taxonomy_version": "tax-v1",
                "roles": [role("family-a", "family", "approved", "AI"), role("family-b", "family", "approved", "Software")],
                "relationships": [{"parent_role_id": "family-a", "child_role_id": "family-b"}],
            })

    def test_specialized_roles_cannot_parent_nodes_and_multiple_parents_are_rejected(self):
        with self.assertRaises(ValidationError):
            RoleTaxonomySnapshot.model_validate({
                "taxonomy_version": "tax-v1",
                "roles": [role("role-a", "canonical_role", "approved", "Role A"), role("role-b", "specialized_subrole", "approved", "Role B")],
                "relationships": [
                    {"parent_role_id": "role-a", "child_role_id": "role-b"},
                    {"parent_role_id": "role-b", "child_role_id": "role-a"},
                ],
            })
        with self.assertRaises(ValidationError):
            RoleTaxonomySnapshot.model_validate({
                "taxonomy_version": "tax-v1",
                "roles": [role("family-a", "family", "approved", "Family A"), role("family-b", "family", "approved", "Family B"), role("role", "canonical_role", "approved", "A Role")],
                "relationships": [
                    {"parent_role_id": "family-a", "child_role_id": "role"},
                    {"parent_role_id": "family-b", "child_role_id": "role"},
                ],
            })


if __name__ == "__main__":
    unittest.main()
