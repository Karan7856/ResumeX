"""MVP compatibility snapshot at the original Phase 2A fixture path.

The curriculum, score results and PDF fingerprints incorporate the approved
quality pass, scoring corrections and PDF cleanup. Weight, provenance,
manual-JD and reviewed scoring fingerprints retain their original values.
"""
import hashlib
import json
from pathlib import Path
import subprocess
from unittest import TestCase
from unittest.mock import patch

from app import analysis, placement_scoring
from app.placement_skill_profiles import _campus_skills
from app.profile_matching import DEFINITIONS, WEIGHTS, curriculum, score_text
from test_analysis import JD, RESUME_LINES, make_pdf, pipeline_client, resume_model
from test_universal_roadmaps import FIXTURES


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def snapshot():
    scored = {
        role: [score_text(role, text) for text in (
            "", f"Skills: {first}, {second}.", f"Built a {artifact} using {first}.",
            f"Built a {artifact}. Implemented {first}. Tested {second}.",
            "Organized a community poetry reading.",
        )]
        for role, (artifact, first, second) in FIXTURES.items()
    }
    profile_cases = {role: curriculum(role, definition) for role, definition in DEFINITIONS.items()}
    notice = {"label": "Fixture title", "sources": [{
        "company": "Example Employer", "filename": "fixture.htm", "drive_code": "TEST",
        "skills": ["Build REST APIs in Python and validate SQL queries."], "profile": "",
    }]}
    content = make_pdf(RESUME_LINES)
    fake = pipeline_client()
    manual = analysis.analyze(content, ".pdf", "Backend Developer", JD, client=fake)
    reviewed = {"version": "fixture-checklist", "criteria": [
        {"id": "language", "skill": "Python", "options": [{"label": "Python", "citations": [
            {"drive_code": "TEST", "filename": "fixture.htm", "quote": notice["sources"][0]["skills"][0]},
        ]}]},
        {"id": "database", "skill": "SQL"},
    ]}
    with patch.object(analysis, "make_client"), patch.object(analysis, "extract_resume", return_value=resume_model()):
        placement = placement_scoring.analyze_checklist(content, ".pdf", reviewed)
    planned = subprocess.run(
        ["node", "--input-type=module", "-e", """
        import {readFileSync} from 'node:fs'
        import {preparationForProfile} from './frontend/src/preparationPlans.js'
        import {schedulePreparation} from './frontend/src/preparationSchedule.js'
        import {preparationDocument} from './frontend/src/preparationPdf.js'
        const cases = JSON.parse(readFileSync(0, 'utf8'))
        console.log(JSON.stringify(Object.entries(cases).map(([id, result]) => {
          const profile = {id, label: id, roadmap: result.roadmap}
          const config = preparationForProfile(profile, result.learning.technologies, result.learning)
          return [id, [4,12].map(hours => {
            const plan = schedulePreparation(config.modules, result.roadmap, {}, hours, result.learning)
            const pdf = preparationDocument(profile, plan, config)
            return [plan, pdf.content, pdf.header(2), pdf.footer(2, 3)]
          })]
        })))
        """],
        input=json.dumps({role: cases[3] for role, cases in scored.items()}),
        capture_output=True, check=True, text=True, encoding="utf-8",
        cwd=Path(__file__).resolve().parents[1],
    )
    return {
        "role_count": len(profile_cases),
        "weight_count": sum(len(weights) for weights in WEIGHTS.values()),
        "curricula_and_definitions": fingerprint([profile_cases, DEFINITIONS]),
        "weights": fingerprint(WEIGHTS),
        "legacy_scoring_and_analysis": fingerprint(scored),
        "university_evidence_contract": fingerprint(_campus_skills(DEFINITIONS["backend"], [notice])),
        "weekly_scheduling_and_pdf": fingerprint(json.loads(planned.stdout)),
        "manual_jd_mocked": fingerprint([manual, len(fake.requests)]),
        "reviewed_placement_mocked": fingerprint(placement),
    }


class Phase2ABaselineTests(TestCase):
    def test_existing_contracts(self):
        expected = Path(__file__).with_name("fixtures") / "phase2a_baseline.json"
        self.assertEqual(snapshot(), json.loads(expected.read_text(encoding="utf-8")))


if __name__ == "__main__":
    print(json.dumps(snapshot(), indent=2, sort_keys=True))
