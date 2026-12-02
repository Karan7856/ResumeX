"""Pydantic taxonomy definitions and hierarchy validation.

This is the taxonomy contract only. Dataset-wide concept consolidation and
promotion workflows are intentionally deferred to a later implementation phase.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


RoleNodeType = Literal["family", "canonical_role", "specialized_subrole"]
RoleLifecycle = Literal["candidate", "approved", "rejected", "retired"]


class TaxonomyRole(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    role_id: str = Field(min_length=1, max_length=80)
    node_type: RoleNodeType
    lifecycle_status: RoleLifecycle
    role_name: str = Field(min_length=2, max_length=120)
    role_category: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=12, max_length=800)
    core_responsibilities: list[str] = Field(default_factory=list, max_length=12)
    distinguishing_skills: list[str] = Field(default_factory=list, max_length=20)

    @property
    def is_assignable_role(self) -> bool:
        return self.node_type in {"canonical_role", "specialized_subrole"} and self.lifecycle_status == "approved"


class TaxonomyRelationship(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    parent_role_id: str = Field(min_length=1, max_length=80)
    child_role_id: str = Field(min_length=1, max_length=80)
    relationship: Literal["contains"] = "contains"


class RoleCatalogEntry(BaseModel):
    """Classifier-facing view; families and unapproved roles are never assignable."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    role_id: str = Field(min_length=1, max_length=80)
    node_type: Literal["canonical_role", "specialized_subrole"] = "canonical_role"
    lifecycle_status: Literal["approved"] = "approved"
    role_name: str = Field(min_length=2, max_length=120)
    role_category: str = Field(min_length=2, max_length=80)
    role_description: str = Field(min_length=12, max_length=800)
    core_responsibilities: list[str] = Field(default_factory=list, max_length=12)
    distinguishing_skills: list[str] = Field(default_factory=list, max_length=20)


class RoleTaxonomySnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    taxonomy_version: str = Field(min_length=1, max_length=80)
    roles: list[TaxonomyRole] = Field(default_factory=list)
    relationships: list[TaxonomyRelationship] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_ids_and_optional_hierarchy(self):
        by_id = {role.role_id: role for role in self.roles}
        if len(by_id) != len(self.roles):
            raise ValueError("role_id values must be unique within a taxonomy version")
        child_ids: set[str] = set()
        edges: dict[str, list[str]] = {}
        for edge in self.relationships:
            parent = by_id.get(edge.parent_role_id)
            child = by_id.get(edge.child_role_id)
            if parent is None or child is None:
                raise ValueError("taxonomy relationship references an unknown stable role ID")
            if parent.node_type not in {"family", "canonical_role"}:
                raise ValueError("only a family or canonical role can be a parent")
            if child.node_type not in {"canonical_role", "specialized_subrole"}:
                raise ValueError("a role family cannot be a child assignment node")
            if parent.role_id == child.role_id:
                raise ValueError("taxonomy hierarchy cannot contain self-links")
            if child.role_id in child_ids:
                raise ValueError("a role node can have at most one parent in a taxonomy version")
            child_ids.add(child.role_id)
            edges.setdefault(parent.role_id, []).append(child.role_id)

        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(role_id: str):
            if role_id in visiting:
                raise ValueError("taxonomy hierarchy cannot contain cycles")
            if role_id in visited:
                return
            visiting.add(role_id)
            for child_id in edges.get(role_id, []):
                visit(child_id)
            visiting.remove(role_id)
            visited.add(role_id)

        for role_id in by_id:
            visit(role_id)
        return self

    def classifier_catalog(self) -> list[RoleCatalogEntry]:
        """Return approved canonical/subrole nodes; families are never job assignments."""
        return [
            RoleCatalogEntry(
                role_id=role.role_id,
                node_type=role.node_type,
                lifecycle_status="approved",
                role_name=role.role_name,
                role_category=role.role_category,
                role_description=role.description,
                core_responsibilities=role.core_responsibilities,
                distinguishing_skills=role.distinguishing_skills,
            )
            for role in self.roles
            if role.is_assignable_role
        ]
