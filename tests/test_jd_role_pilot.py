import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.jd_role_classifier import DEFAULT_MODEL_NAME
from app.jd_role_inputs import load_jd_evidence_csv
from app.jd_role_pilot import run_pilot, run_quality_retest, select_representative_packets


class MockClient:
    def __init__(self,fail_first=False): self.calls=0; self.fail_first=fail_first
    class Chat:
        pass
    def _create(self, **kwargs):
        self.calls+=1
        if self.fail_first and self.calls==1:
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="{not valid json"))],usage=SimpleNamespace(prompt_tokens=20,completion_tokens=5,total_tokens=25),id="mock-invalid",model="mock-model")
        source=json.loads(kwargs["messages"][1]["content"])["source"]
        quote=source["source_context"][:min(80,len(source["source_context"]))]
        role=source.get("original_title") or "Unspecified role"
        assignment={"decision":"proposed_role","existing_role_id":None,"existing_role_name":None,"proposed_role_name":role,"proposed_role_category":"Job role","proposed_role_description":"Performs the responsibilities described in the source job description.","decision_reason":"Responsibilities in the source support a candidate role proposal.","unresolved_reason":None,"confidence":0.5,"supporting_quotes":[quote],"responsibility_quotes":[quote],"skill_mentions":[]}
        payload={"original_title":source.get("original_title"),"hiring_structure":"single_position","hiring_structure_reason":"The sampled source describes one role.","structure_evidence":[quote],"classification_reason":"Responsibilities in the source support a candidate role proposal.","roles":[assignment]}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)),finish_reason="stop")],usage=SimpleNamespace(prompt_tokens=100,completion_tokens=50,total_tokens=150),id=f"mock-{self.calls}",model=DEFAULT_MODEL_NAME)

    @property
    def chat(self):
        owner=self
        return SimpleNamespace(completions=SimpleNamespace(create=owner._create))


class PilotTests(unittest.TestCase):
    def test_existing_dataset_loads_and_pilot_sample_is_representative(self):
        path=Path("outputs/portal_html_analysis/extracted_jds.csv")
        if not path.is_file(): self.skipTest("portal HTML extraction report is not available")
        packets=load_jd_evidence_csv(path)
        self.assertEqual(len(packets),231)
        sample=select_representative_packets(packets,18)
        titles=" ".join(p.original_title or "" for p in sample).casefold()
        self.assertEqual(len(sample),18)
        self.assertRegex(titles,r"ai|machine learning|\bml\b")
        self.assertRegex(titles,r"backend")
        self.assertRegex(titles,r"frontend|front-end")
        self.assertRegex(titles,r"full[ -]?stack")
        self.assertRegex(titles,r"data")

    def test_mocked_pilot_persists_usage_and_outputs_review_csv(self):
        source=Path("outputs/portal_html_analysis/extracted_jds.csv")
        if not source.is_file(): self.skipTest("portal HTML extraction report is not available")
        with tempfile.TemporaryDirectory() as tmp:
            client=MockClient()
            output=Path(tmp)/"out"
            summary=run_pilot(input_csv=source,output_dir=output,database_path=Path(tmp)/"pilot.sqlite",limit=18,client=client)
            self.assertEqual(summary["selected_records"],18)
            self.assertEqual(summary["classified_records"],18)
            self.assertEqual(client.calls,18)
            self.assertEqual(summary["api_usage"][0]["total_tokens"],2700)
            self.assertTrue(Path(summary["human_review_csv"]).is_file())
            with open(summary["human_review_csv"],encoding="utf-8-sig") as review_file:
                review_rows=list(csv.DictReader(review_file))
            self.assertEqual(len(review_rows),18)
            self.assertEqual(len({r["source_jd"] for r in review_rows}),18)
            self.assertTrue(all(r["responsibilities"] != "[]" for r in review_rows))
            self.assertTrue((output/"pilot_consolidation_review.csv").is_file())
            report=json.loads((output/"pilot_report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["model_name"],DEFAULT_MODEL_NAME)
            self.assertEqual(len(report["records"]),18)

    def test_quality_retest_records_raw_failure_without_deterministic_retry(self):
        source=Path("outputs/portal_html_analysis/extracted_jds.csv")
        previous=Path("outputs/role_intelligence_pilot/pilot_report.json")
        if not source.is_file() or not previous.is_file(): self.skipTest("pilot source reports are not available")
        with tempfile.TemporaryDirectory() as tmp:
            client=MockClient(fail_first=True)
            summary=run_quality_retest(input_csv=source,previous_report=previous,output_dir=Path(tmp)/"phase_3_1",database_path=Path(tmp)/"pilot.sqlite",client=client,request_interval_seconds=0)
            self.assertEqual(summary["selected_records"],10)
            self.assertEqual(sum(o["records"] for o in summary["outcomes_by_status"]),10)
            self.assertEqual(client.calls,10)
            db=sqlite3.connect(Path(tmp)/"pilot.sqlite")
            try:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM classification_outcomes").fetchone()[0],10)
                attempts=db.execute("SELECT response_text,repair_of_attempt_id,error_category FROM classification_attempt_diagnostics ORDER BY created_at").fetchall()
                self.assertEqual(len(attempts),10)
                self.assertTrue(any(row[0]=="{not valid json" and row[2]=="malformed_json" for row in attempts))
                self.assertTrue(all(row[1] is None for row in attempts))
                self.assertEqual(db.execute("SELECT COUNT(*) FROM human_reviews").fetchone()[0],0)
            finally:
                db.close()


if __name__=="__main__": unittest.main()
