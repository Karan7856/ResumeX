"""Sanitized evidence structures reproduced from the architectural investigation."""
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pypdf import PdfWriter

from app import api
from app.candidate_profile import (
    Activity, CandidateProfile, EvidenceRef, EvidenceValidator, TechnologyAssociation, extract_candidate_locally,
)
from app.contextual_personalization import (
    RAG_COMPETENCY, assess_candidate, build_contextual_assessment, validate_learning_assessment,
)
from app.profile_matching import DEFINITIONS, score_text
from app.resume_source import extract_source_blocks
from test_analysis import make_docx, make_pdf


PROJECTS = [
    "Languages: Python, Rust",
    "PROJECTS",
    "Inventory service | FastAPI, Python, Docker | GitHub",
    "Implemented stock update endpoints and validated the request payload.",
    "Question composer | LangChain.js, Gemini API | GitHub",
    "Integrated the Gemini API with LangChain.js to generate responses from external services.",
    "Tech Used: LangChain.js, Gemini API",
    "Loan approval report | GitHub",
    "Analyzed loan approval records and built a report with Pandas.",
    "Python, Docker",
]


class CandidateEvidenceTests(TestCase):
    def test_explicit_stack_before_implementation_keeps_project_evidence(self):
        lines = [
            "Projects", "Invoice Tracker | GitHub", "Tech Stack: PostgreSQL",
            "Built REST endpoints using FastAPI.",
        ]
        for suffix, make in ((".pdf", make_pdf), (".docx", make_docx)):
            with self.subTest(suffix=suffix):
                blocks = extract_source_blocks(make(lines), suffix)
                validator = EvidenceValidator(blocks)
                project, = validator.validate(extract_candidate_locally(blocks)).projects
                self.assertEqual(project.source.excerpt, lines[1])
                activity, = project.demonstrated_capabilities
                self.assertEqual(activity.excerpt, lines[3])
                self.assertEqual({tool.name: (tool.relationship, tool.evidence.block_id, tool.activity)
                                  for tool in project.technologies}, {
                    "PostgreSQL": ("project_stack", blocks[2].id, activity),
                    "FastAPI": ("inline", blocks[3].id, activity),
                })
                self.assertEqual(blocks[3].entry_anchor, blocks[1].id)
                self.assertEqual((blocks[3].page, blocks[3].paragraph),
                                 (1, None) if suffix == ".pdf" else (None, 4))

    def test_stack_first_projects_do_not_share_technology_or_upgrade_mentions(self):
        blocks = extract_source_blocks(make_docx([
            "Projects", "Invoice Tracker | GitHub", "Tech Stack: PostgreSQL",
            "Built REST endpoints using FastAPI.",
            "Report Builder | GitHub", "Tech Stack: MongoDB",
            "Built a report generator using Python.",
            "Prototype | GitHub", "Tech Stack: Docker",
            "Planned to deploy with Docker.", "Did not deploy with Docker.",
            "Stack only | GitHub", "Tech Stack: Git",
            "Skills", "React",
        ]), ".docx")
        profile = EvidenceValidator(blocks).validate(extract_candidate_locally(blocks))
        self.assertEqual(
            [{tool.name for tool in entry.technologies} for entry in profile.projects if entry.demonstrated_capabilities],
            [{"PostgreSQL", "FastAPI"}, {"MongoDB", "Python"}],
        )
        self.assertTrue(all(not entry.technologies for entry in profile.projects
                            if not entry.demonstrated_capabilities))
        prototype = next(entry for entry in profile.projects if entry.source.excerpt == "Prototype | GitHub")
        self.assertEqual({activity.state for activity in prototype.activities}, {"planned", "negated"})
        self.assertFalse(any(entry.source.excerpt == "Stack only | GitHub" for entry in profile.projects))
        self.assertTrue({"Docker", "Git", "React"} <= {tool.name for tool in profile.mentioned_technologies})

    def test_stack_cannot_bridge_page_cell_or_section_boundary(self):
        head = ["Projects", "Invoice Tracker | GitHub", "Tech Stack: PostgreSQL"]
        action = "Built REST endpoints using FastAPI."
        pdf = PdfWriter()
        pdf.append(BytesIO(make_pdf(head)))
        pdf.append(BytesIO(make_pdf([action])))
        pdf_output = BytesIO()
        pdf.write(pdf_output)

        doc = Document()
        cells = doc.add_table(rows=1, cols=2).rows[0].cells
        cells[0].text = "\n".join(head)
        cells[1].text = action
        doc_output = BytesIO()
        doc.save(doc_output)

        for suffix, content in ((".pdf", pdf_output.getvalue()), (".docx", doc_output.getvalue()),
                                (".docx", make_docx([*head, "Skills", action]))):
            with self.subTest(suffix=suffix):
                blocks = extract_source_blocks(content, suffix)
                self.assertIsNone(next(block for block in blocks if block.text == action).entry_anchor)
                profile = EvidenceValidator(blocks).validate(extract_candidate_locally(blocks))
                self.assertTrue(all(entry.source.excerpt != head[1] for entry in profile.projects))

    def setUp(self):
        self.content = make_docx(PROJECTS)
        self.blocks = extract_source_blocks(self.content, ".docx")
        self.validator = EvidenceValidator(self.blocks)
        self.profile = self.validator.validate(extract_candidate_locally(self.blocks))

    def test_project_display_keeps_validated_pdf_line_continuation(self):
        from app.full_stack_preparation import full_stack_evidence

        content = make_pdf([
            "PROJECTS", "Equipment booking tool | GitHub",
            "Integrated a FastAPI backend and React interface to let users submit booking details",
            "and receive a confirmation.",
            "Separate project | GitHub", "Built a tool to compare stock records.",
        ])
        blocks = extract_source_blocks(content, ".pdf")
        profile = extract_candidate_locally(blocks)
        project = full_stack_evidence(profile, blocks)["projects"][0]
        self.assertTrue(project["evidence"].endswith("booking details and receive a confirmation."))
        self.assertNotIn("stock records", project["evidence"])

    def test_heading_trailing_inline_and_separate_stack(self):
        service, assistant, report = self.profile.projects
        self.assertEqual({t.name for t in service.technologies}, {"FastAPI", "Python", "Docker"})
        self.assertEqual({t.relationship for t in service.technologies}, {"project_stack"})
        self.assertEqual({t.name for t in assistant.technologies}, {"LangChain", "Gemini API"})
        self.assertIn("inline", {t.relationship for t in assistant.technologies})
        self.assertIn("project_stack", {t.relationship for t in assistant.technologies})
        self.assertEqual({t.name for t in report.technologies}, {"Python", "Docker", "Pandas"})
        self.assertEqual(self.profile.domains[0].name, "loan approval")
        self.assertIn("AWS Cloud Practitioner", self.profile.certifications[0].excerpt)

    def test_invalid_evidence_and_neighbor_associations_are_rejected(self):
        service, assistant, *others = self.profile.projects
        original = service.technologies[0]
        for evidence in (EvidenceRef(block_id="b999", excerpt="Python"),
                         EvidenceRef(block_id=original.evidence.block_id, excerpt="Invented capability")):
            with self.assertRaises(ValueError):
                self.validator.resolve(evidence)
        unrelated = next(t for t in assistant.technologies if t.name == "Gemini API")
        wrong = unrelated.model_copy(update={"activity": service.activities[0].evidence,
                                             "relationship": "project_stack"})
        with self.assertRaises(ValueError):
            self.validator.validate(self.profile.model_copy(update={
                "projects": (service.model_copy(update={"technologies": (wrong,)}), assistant, *others)
            }))
        # Evidence may still be kept as uncertain, with no learning credit.
        uncertain = wrong.model_copy(update={"relationship": "uncertain"})
        self.validator.validate(self.profile.model_copy(update={"uncertain_associations": (uncertain,)}))
        mention = next(t for t in self.profile.mentioned_technologies if t.name == "Python")
        global_stack = TechnologyAssociation(**mention.model_dump(), relationship="project_stack",
                                             activity=assistant.activities[0].evidence)
        self.assertEqual(mention.evidence.block_id, "b1")
        with self.assertRaises(ValueError):
            self.validator.validate(self.profile.model_copy(update={
                "projects": (assistant.model_copy(update={"technologies": (global_stack,)}),)
            }))

    def test_planned_negated_and_unrelated_lines_cannot_supply_capability(self):
        content = make_docx([
            "PROJECTS", "Tool prototype | GitHub", "Planned to implement a Python API.",
            "Did not integrate the Gemini API.", "Built a timetable. Python is a listed language.",
            "Another project with no clear boundary", "Python, FastAPI",
        ])
        blocks = extract_source_blocks(content, ".docx")
        validator = EvidenceValidator(blocks)
        profile = validator.validate(extract_candidate_locally(blocks))
        project = profile.projects[0]
        self.assertEqual({item.state for item in project.activities}, {"planned", "negated", "implemented"})
        self.assertFalse(project.technologies)
        evidence = next(item.evidence for item in project.activities if item.state == "negated")
        invalid = project.model_copy(update={"activities": (Activity(state="implemented", evidence=evidence),)})
        with self.assertRaises(ValueError):
            validator.validate(profile.model_copy(update={"projects": (invalid,)}))

    def test_assessment_contract_covers_all_roles_and_requires_rag_pipeline_evidence(self):
        for role in DEFINITIONS:
            assessment = assess_candidate(role, self.profile, self.validator)
            self.assertTrue(assessment.competencies)
            self.assertEqual(assessment.role_id, role)
        assessment = assess_candidate("ai-ml:rag", self.profile, self.validator)
        topics = {item.competency_id: item for item in assessment.competencies}
        self.assertEqual(topics["python/functions"].relationship, "transferable")
        self.assertEqual(topics["llm/llm-api"].relationship, "direct")
        self.assertEqual(topics[RAG_COMPETENCY].relationship, "unknown")
        self.assertEqual(topics["retrieval/vector-search"].relationship, "unknown")
        # External-service integration supports the LLM criterion. The same
        # source has no evidence of vector retrieval or a RAG pipeline.
        scores = {row["id"]: (row["status"], row["points"])
                  for row in score_text("ai-ml:rag", "\n".join(PROJECTS))["criteria"]}
        self.assertEqual(scores["llm"], ("applied", 15))
        self.assertEqual(scores["retrieval"], ("missing", 0))
        self.assertEqual(scores["rag"], ("missing", 0))
        unsupported = topics["llm/llm-api"].model_copy(update={"competency_id": RAG_COMPETENCY})
        items = tuple(unsupported if item.competency_id == RAG_COMPETENCY else item
                      for item in assessment.competencies)
        with self.assertRaises(ValueError):
            validate_learning_assessment(assessment.model_copy(update={"competencies": items}),
                                         self.profile, self.validator)
        with self.assertRaises(ValueError):
            validate_learning_assessment(assessment.model_copy(update={"curriculum_version": "obsolete"}),
                                         self.profile, self.validator)
        direct = build_contextual_assessment("ai-ml:rag", make_docx([
            "PROJECTS", "Document assistant | GitHub",
            "Implemented a pipeline that retrieved passages from a vector index and fed them into the LLM.",
        ]), ".docx")
        self.assertEqual(next(item.relationship for item in direct.competencies
                              if item.competency_id == RAG_COMPETENCY), "direct")

    def test_source_order_and_reliable_locations(self):
        writer = PdfWriter()
        writer.append(BytesIO(make_pdf(PROJECTS[1:4])))
        writer.append(BytesIO(make_pdf(PROJECTS[4:7])))
        pdf = BytesIO()
        writer.write(pdf)
        blocks = extract_source_blocks(pdf.getvalue(), ".pdf")
        self.assertEqual([block.page for block in blocks], [1, 1, 1, 2, 2, 2])
        self.assertEqual([block.order for block in blocks], list(range(6)))
        self.assertNotEqual(blocks[2].entry_anchor, blocks[4].entry_anchor)
        doc = Document()
        doc.add_paragraph("First paragraph")
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "Middle table"
        doc.add_paragraph("Last paragraph")
        output = BytesIO()
        doc.save(output)
        blocks = extract_source_blocks(output.getvalue(), ".docx")
        self.assertEqual([block.normalized_text for block in blocks],
                         ["First paragraph", "Middle table", "Last paragraph"])
        self.assertEqual([block.paragraph for block in blocks], [1, 2, 3])
        self.assertTrue(all(block.page is None for block in blocks))

    def test_schema_rejects_score_and_unknown_versions(self):
        with self.assertRaises(ValidationError):
            CandidateProfile.model_validate({"score": 100})
        with self.assertRaises(ValidationError):
            CandidateProfile.model_validate({"schema_version": "candidate-profile/v2"})

    def test_replaceable_extractor_still_requires_grounded_output(self):
        with patch("app.contextual_personalization.extract_source_blocks", return_value=self.blocks):
            with patch("app.analysis.make_client", side_effect=AssertionError("Unexpected provider call")):
                self.assertEqual(build_contextual_assessment(
                    "ai-ml:rag", self.content, ".docx", extractor=lambda blocks: CandidateProfile()
                ).role_id, "ai-ml:rag")
            project = self.profile.projects[0]
            invalid = self.profile.model_copy(update={"projects": (project.model_copy(update={
                "demonstrated_capabilities": (EvidenceRef(block_id="b999", excerpt="Unverified work"),),
            }),)})
            with self.assertRaises(ValueError):
                build_contextual_assessment("ai-ml:rag", self.content, ".docx", extractor=lambda blocks: invalid)

    def test_upload_feature_flag_and_shadow_failure_keep_legacy_response(self):
        client = TestClient(api.app)
        role = "ai-ml:rag"
        path = f"/api/placement/skill-profiles/{role}/analyze"
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        expected = score_text(role, api.analysis.read_resume_text(self.content, ".docx"))
        with patch.dict("os.environ", {"RESUMEX_CONTEXTUAL_SHADOW": "0"}), patch.object(
                api, "run_contextual_shadow") as shadow:
            response = client.post(path, files={"resume": ("fixture.docx", self.content, mime)})
            shadow.assert_not_called()
        self.assertEqual(response.json(), expected)
        with patch.dict("os.environ", {"RESUMEX_CONTEXTUAL_SHADOW": "1"}), patch(
                "app.contextual_personalization.build_contextual_assessment", wraps=build_contextual_assessment) as build:
            response = client.post(path, files={"resume": ("fixture.docx", self.content, mime)})
            build.assert_called_once()
        self.assertEqual(response.json(), expected)
        with patch.dict("os.environ", {"RESUMEX_CONTEXTUAL_SHADOW": "1"}), patch(
                "app.contextual_personalization.build_contextual_assessment", side_effect=ValueError("private text")):
            with self.assertLogs("app.contextual_personalization", level="WARNING") as logged:
                response = client.post(path, files={"resume": ("fixture.docx", self.content, mime)})
        self.assertNotIn("private text", " ".join(logged.output))
        self.assertEqual(response.json(), expected)
