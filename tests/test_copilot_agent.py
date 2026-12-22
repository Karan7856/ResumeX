"""Unit and API tests for ResumeX Career Copilot tools and agent loop (Groq mocked)."""

import importlib.util
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app import copilot_agent, copilot_tools, profile_matching
from test_analysis import make_docx, make_pdf


HAS_API_STACK = all(importlib.util.find_spec(name) for name in ("fastapi", "multipart", "httpx"))
PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

BACKEND_RESUME_LINES = [
    "Priya Sharma",
    "priya.sharma@example.com | +91 98765 43210 | https://github.com/priya-dev",
    "SKILLS",
    "Python, FastAPI, PostgreSQL, SQL, Docker, Git, Redis",
    "PROJECTS",
    "Order Service | GitHub",
    "Built REST APIs using FastAPI and PostgreSQL to process customer orders.",
    "Implemented authentication and authorization with JWT tokens for admin endpoints.",
    "Wrote unit tests and integration tests using pytest for API validation.",
]

RAG_RESUME_LINES = [
    "Arjun Verma",
    "arjun.verma@example.com | +1 555-234-5678 | https://linkedin.com/in/arjun-verma",
    "PROJECTS",
    "Document Assistant | GitHub",
    "Implemented document chunking and ingestion pipeline for PDF manuals.",
    "Implemented vector search for document passages using FAISS and embeddings.",
    "Implemented answer generation that fed vector-retrieved passages into an LLM API.",
    "SKILLS",
    "Python, LangChain, FAISS, OpenAI API",
]


def _make_tool_call(call_id: str, name: str, arguments: dict | str):
    raw_args = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=raw_args),
    )


def _make_response(content: str | None = None, tool_calls=None):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content, tool_calls=tool_calls or [])
            )
        ]
    )


class ScriptedGroqClient:
    """Minimal mock mimicking Groq client.chat.completions.create()."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if not self._responses:
            raise RuntimeError("No scripted response left.")
        next_item = self._responses.pop(0)
        if isinstance(next_item, Exception):
            raise next_item
        return next_item


def _backend_ctx():
    text = "\n".join(BACKEND_RESUME_LINES)
    return copilot_tools.CopilotContext(
        resume_text=text,
        resume_bytes=make_pdf(BACKEND_RESUME_LINES),
        resume_suffix=".pdf",
        active_role_id="backend",
    )


def _rag_ctx():
    text = "\n".join(RAG_RESUME_LINES)
    return copilot_tools.CopilotContext(
        resume_text=text,
        resume_bytes=make_pdf(RAG_RESUME_LINES),
        resume_suffix=".pdf",
        active_role_id="ai-ml:rag",
    )


class CopilotToolsTests(unittest.TestCase):
    def test_list_career_roles_all_and_single(self):
        ctx = copilot_tools.CopilotContext()
        all_roles = copilot_tools.list_career_roles(ctx)
        self.assertEqual(all_roles["total_roles"], 17)
        self.assertEqual(len(all_roles["roles"]), 17)

        backend = copilot_tools.list_career_roles(ctx, role_id="backend")
        self.assertEqual(backend["role_id"], "backend")
        self.assertEqual(backend["total_weight"], 100)
        self.assertTrue(len(backend["roadmap_stages"]) >= 1)

        invalid = copilot_tools.list_career_roles(ctx, role_id="nonexistent")
        self.assertEqual(invalid["error"], "unknown_role")

    def test_compare_all_roles_requires_resume_and_ranks_deterministically(self):
        empty = copilot_tools.compare_all_roles(copilot_tools.CopilotContext())
        self.assertEqual(empty["error"], "no_resume_uploaded")

        rag_result = copilot_tools.compare_all_roles(_rag_ctx(), top_n=5)
        self.assertEqual(rag_result["total_roles_evaluated"], 17)
        top_ids = [item["role_id"] for item in rag_result["top_matches"]]
        self.assertIn("ai-ml:rag", top_ids)

        backend_result = copilot_tools.compare_all_roles(_backend_ctx(), top_n=3)
        self.assertEqual(len(backend_result["top_matches"]), 3)
        self.assertIsNotNone(backend_result["active_role_rank"])
        self.assertEqual(backend_result["top_matches"][0]["role_id"], "backend")

    def test_inspect_role_evidence_redacts_pii_and_preserves_epistemic_labels(self):
        noisy_lines = [
            "Riya Patel",
            "riya.patel@example.com | +91 99887 76655 | https://github.com/riya-dev",
            "PROJECTS",
            "Contact riya.patel@example.com - built REST APIs using FastAPI and Python.",
            "SKILLS",
            "SQL, PostgreSQL",
        ]
        ctx = copilot_tools.CopilotContext(
            resume_text="\n".join(noisy_lines),
            resume_bytes=make_pdf(noisy_lines),
            resume_suffix=".pdf",
            active_role_id="backend",
        )
        result = copilot_tools.inspect_role_evidence(ctx)
        serialized = json.dumps(result)
        self.assertNotIn("riya.patel@example.com", serialized)
        self.assertNotIn("99887 76655", serialized)
        self.assertNotIn("github.com/riya-dev", serialized)
        self.assertNotIn("Riya Patel", serialized)

        statuses = {row["status"] for row in result["criteria"]}
        self.assertIn("applied", statuses)
        missing_rows = [row for row in result["criteria"] if row["status"] == "missing"]
        self.assertTrue(any("not found" in row["epistemic_label"].lower() for row in missing_rows))

    def test_simulate_score_upgrade_is_preview_only_and_immutable(self):
        ctx = _backend_ctx()
        before = ctx.score_role("backend")["score"]
        sim = copilot_tools.simulate_score_upgrade(
            ctx,
            role_id="backend",
            upgrades=[
                {"criterion_id": "services", "target_status": "applied"},
                {"criterion_id": "not_a_real_criterion", "target_status": "applied"},
            ],
        )
        after = ctx.score_role("backend")["score"]
        self.assertTrue(sim["preview_only"])
        self.assertEqual(before, after)
        self.assertEqual(sim["current_score"], before)
        self.assertEqual(sim["simulated_score"], round(before + 10.0, 1))
        self.assertEqual(sim["score_delta"], 10.0)
        self.assertEqual(sim["ignored_criteria"], ["not_a_real_criterion"])

    def test_study_and_interview_tools_return_grounded_outputs(self):
        ctx = _rag_ctx()
        plan = copilot_tools.get_study_and_project_plan(ctx, role_id="ai-ml:rag", max_items=5)
        self.assertEqual(plan["role_id"], "ai-ml:rag")
        self.assertLessEqual(len(plan["priority_topics"]), 5)
        self.assertIn("missing_criteria_summary", plan)

        prep = copilot_tools.generate_interview_prep_context(ctx, role_id="ai-ml:rag", focus="mixed")
        self.assertEqual(prep["focus"], "mixed")
        self.assertIn("Only ask project deep-dives", prep["grounding_rule"])
        self.assertTrue(len(prep["probe_targets"]) >= 1)

    def test_execute_tool_handles_unknown_and_malformed_json(self):
        ctx = _backend_ctx()
        out_unknown, trace_unknown = copilot_tools.execute_tool(ctx, "delete_everything", "{}")
        self.assertEqual(out_unknown["error"], "unknown_tool")
        self.assertFalse(trace_unknown["ok"])

        out_bad_json, trace_bad = copilot_tools.execute_tool(ctx, "compare_all_roles", "{not-json")
        self.assertEqual(out_bad_json["error"], "invalid_arguments")
        self.assertFalse(trace_bad["ok"])


class CopilotAgentTests(unittest.TestCase):
    def test_multistep_tool_calling_agent_loop(self):
        ctx = _backend_ctx()
        fake = ScriptedGroqClient([
            _make_response(
                content="",
                tool_calls=[
                    _make_tool_call("call_1", "compare_all_roles", {"top_n": 3}),
                    _make_tool_call("call_2", "simulate_score_upgrade", {"role_id": "backend"}),
                ],
            ),
            _make_response(content="Based on deterministic scoring, Backend Developer is your top match."),
        ])
        result = copilot_agent.run_copilot_agent(
            "Which role fits best and what happens if I fix my top gaps?",
            ctx,
            use_llm=True,
            client=fake,
        )
        self.assertEqual(result["mode"], "agent")
        self.assertIsNone(result["fallback_reason"])
        self.assertEqual(result["steps"], 2)
        self.assertEqual([t["tool"] for t in result["tool_trace"]], ["compare_all_roles", "simulate_score_upgrade"])
        self.assertEqual(len(fake.calls), 2)

        # Verify tool outputs were fed back into the second LLM turn.
        second_turn_messages = fake.calls[1]["messages"]
        tool_msgs = [m for m in second_turn_messages if m.get("role") == "tool"]
        self.assertEqual(len(tool_msgs), 2)
        self.assertIn("total_roles_evaluated", tool_msgs[0]["content"])
        self.assertIn("preview_only", tool_msgs[1]["content"])

    def test_malformed_tool_args_are_handled_gracefully(self):
        ctx = _backend_ctx()
        fake = ScriptedGroqClient([
            _make_response(tool_calls=[_make_tool_call("c1", "inspect_role_evidence", "{bad")]),
            _make_response(content="I could not parse the tool arguments; here is a general overview."),
        ])
        result = copilot_agent.run_copilot_agent("Inspect my evidence", ctx, use_llm=True, client=fake)
        self.assertEqual(result["mode"], "agent")
        self.assertFalse(result["tool_trace"][0]["ok"])

    def test_step_limit_terminates_and_synthesizes(self):
        ctx = _backend_ctx()
        looping_responses = [
            _make_response(tool_calls=[_make_tool_call(f"c{i}", "list_career_roles", {})])
            for i in range(copilot_agent.MAX_AGENT_STEPS)
        ]
        looping_responses.append(_make_response(content="Synthesized final response after reaching step limit."))
        fake = ScriptedGroqClient(looping_responses)

        result = copilot_agent.run_copilot_agent("Tell me about roles", ctx, use_llm=True, client=fake)
        self.assertEqual(result["mode"], "agent")
        self.assertEqual(result["steps"], copilot_agent.MAX_AGENT_STEPS)
        self.assertEqual(len(fake.calls), copilot_agent.MAX_AGENT_STEPS + 1)
        self.assertNotIn("tools", fake.calls[-1])

    def test_local_mode_skips_llm_completely(self):
        ctx = _backend_ctx()
        fake = ScriptedGroqClient([])
        result = copilot_agent.run_copilot_agent(
            "Compare all roles for my resume",
            ctx,
            use_llm=False,
            client=fake,
        )
        self.assertEqual(result["mode"], "local_fallback")
        self.assertEqual(result["fallback_reason"], "local_mode")
        self.assertEqual(fake.calls, [])
        self.assertEqual(result["tool_trace"][0]["tool"], "compare_all_roles")
        self.assertIn("Backend Developer", result["reply"])

    def test_groq_failure_falls_back_to_deterministic_tools(self):
        ctx = _backend_ctx()
        fake = ScriptedGroqClient([RuntimeError("simulated outage")])
        result = copilot_agent.run_copilot_agent(
            "What if I boost my score?",
            ctx,
            use_llm=True,
            client=fake,
        )
        self.assertEqual(result["mode"], "local_fallback")
        self.assertEqual(result["fallback_reason"], "groq_unavailable")
        self.assertEqual(result["tool_trace"][0]["tool"], "simulate_score_upgrade")
        self.assertIn("Hypothetical preview", result["reply"])

    def test_pii_never_reaches_mocked_groq_payload(self):
        ctx = _backend_ctx()
        fake = ScriptedGroqClient([
            _make_response(tool_calls=[_make_tool_call("c1", "inspect_role_evidence", {"role_id": "backend"})]),
            _make_response(content="Summary complete."),
        ])
        copilot_agent.run_copilot_agent(
            "Please review my resume priya.sharma@example.com and +91 98765 43210",
            ctx,
            history=[{"role": "user", "content": "My profile is https://github.com/priya-dev"}],
            use_llm=True,
            client=fake,
        )
        all_sent = json.dumps([c["messages"] for c in fake.calls])
        self.assertNotIn("priya.sharma@example.com", all_sent)
        self.assertNotIn("98765 43210", all_sent)
        self.assertNotIn("github.com/priya-dev", all_sent)
        self.assertNotIn("Priya Sharma", all_sent)

    def test_placement_query_works_locally_and_via_agent_tool(self):
        ctx = copilot_tools.CopilotContext()  # No resume attached.
        fake_stats = {
            "available": True,
            "filters_applied": {"min_lpa": 10.0, "max_lpa": None, "strict_above": True, "role": None, "company": None, "min_stipend": None},
            "corpus_totals": {"total_notices": 231, "unique_companies": 197, "parsed_lpa_notices": 203, "stipend_only_notices": 21, "unparsed_salary_notices": 7},
            "matching_notices_count": 51,
            "unique_companies_count": 42,
            "package_summary": {"parsed_count": 51, "without_lpa_count": 0, "highest_lpa": 40.0, "lowest_lpa": 10.2, "median_lpa": 14.0, "average_lpa": 16.2},
            "package_buckets": [],
            "companies": [
                {"company": "Sample Corp", "titles": ["Software Engineer"], "min_lpa": 40.0, "max_lpa": 40.0, "stipend_monthly_inr": None, "package_status": "parsed_lpa", "raw_salary": "CTC Rs. 40 LPA", "engagement_type": "full-time"},
            ],
        }
        with patch.object(copilot_tools, "query_placement_stats", return_value=fake_stats) as mocked:
            local = copilot_agent.run_copilot_agent(
                "How many companies came with package above 10 LPA?",
                ctx,
                use_llm=False,
            )
        self.assertEqual(local["mode"], "local_fallback")
        self.assertEqual(local["tool_trace"][0]["tool"], "query_campus_placements")
        self.assertIn("42 unique companies", local["reply"])
        self.assertIn("| Company | Package | Role |", local["reply"])
        self.assertEqual(mocked.call_args.kwargs["min_lpa"], 10.0)
        self.assertTrue(mocked.call_args.kwargs["strict_above"])

        fake_llm = ScriptedGroqClient([
            _make_response(tool_calls=[_make_tool_call("p1", "query_campus_placements", {"role_query": "data analyst"})]),
            _make_response(content="7 unique companies came for Data Analyst roles."),
        ])
        with patch.object(copilot_tools, "query_placement_stats", return_value=fake_stats):
            agent_res = copilot_agent.run_copilot_agent(
                "How many companies came for Data Analyst?",
                ctx,
                use_llm=True,
                client=fake_llm,
            )
        self.assertEqual(agent_res["mode"], "agent")
        self.assertEqual(agent_res["tool_trace"][0]["tool"], "query_campus_placements")

    def test_lowest_salary_query_uses_lowest_sort(self):
        ctx = copilot_tools.CopilotContext()
        fake_lowest = {
            "available": True,
            "filters_applied": {"min_lpa": None, "max_lpa": None, "strict_above": False, "role": None, "company": None, "min_stipend": None, "sort_by": "lowest"},
            "corpus_totals": {"total_notices": 231, "unique_companies": 197, "parsed_lpa_notices": 202, "stipend_only_notices": 22, "unparsed_salary_notices": 7},
            "matching_notices_count": 231,
            "unique_companies_count": 197,
            "package_summary": {
                "parsed_count": 202,
                "without_lpa_count": 29,
                "highest_lpa": 40.0,
                "lowest_lpa": 3.0,
                "median_lpa": 8.0,
                "average_lpa": 9.41,
                "lowest_offers": [{"company": "Floor Tech", "min_lpa": 3.0, "max_lpa": 3.0, "titles": ["GET"], "raw_salary": "CTC Rs. 3 LPA"}],
                "highest_offers": [{"company": "Top Corp", "min_lpa": 30.0, "max_lpa": 40.0, "titles": ["SDE"], "raw_salary": "CTC Rs. 30 to 40 LPA"}],
            },
            "package_buckets": [],
            "companies": [
                {"company": "Floor Tech", "titles": ["GET"], "min_lpa": 3.0, "max_lpa": 3.0, "stipend_monthly_inr": None, "package_status": "parsed_lpa", "raw_salary": "CTC Rs. 3 LPA", "engagement_type": "full-time"},
            ],
        }
        with patch.object(copilot_tools, "query_placement_stats", return_value=fake_lowest) as mocked:
            res = copilot_agent.run_copilot_agent(
                "What is the lowest salary package offered?",
                ctx,
                use_llm=False,
            )
        self.assertEqual(mocked.call_args.kwargs["sort_by"], "lowest")
        self.assertIn("3 LPA", res["reply"])
        self.assertIn("Floor Tech", res["reply"])

    def test_missing_company_query_surfaces_coverage_note(self):
        ctx = copilot_tools.CopilotContext()
        empty_stats = {
            "available": True,
            "coverage_note": "No notice matching 'TCS' was found in the 231 locally saved placement notices.",
            "filters_applied": {"min_lpa": None, "max_lpa": None, "strict_above": False, "role": None, "company": "TCS", "min_stipend": None, "sort_by": "highest"},
            "corpus_totals": {"total_notices": 231, "unique_companies": 197, "parsed_lpa_notices": 202, "stipend_only_notices": 22, "unparsed_salary_notices": 7},
            "matching_notices_count": 0,
            "unique_companies_count": 0,
            "package_summary": {"parsed_count": 0, "without_lpa_count": 0, "highest_lpa": None, "lowest_lpa": None, "median_lpa": None, "average_lpa": None, "lowest_offers": [], "highest_offers": []},
            "package_buckets": [],
            "companies": [],
        }
        with patch.object(copilot_tools, "query_placement_stats", return_value=empty_stats) as mocked:
            res = copilot_agent.run_copilot_agent("Did TCS come to campus?", ctx, use_llm=False)
        self.assertEqual(mocked.call_args.kwargs["company_query"], "TCS")
        self.assertIn("No notice matching 'TCS'", res["reply"])

    def test_rate_limit_fails_over_across_models_and_compacts_payload(self):
        class RateLimitErr(Exception):
            status_code = 429

        ctx = _backend_ctx()
        fake = ScriptedGroqClient([
            RateLimitErr("429 Rate limit reached on primary"),
            _make_response(tool_calls=[_make_tool_call("t1", "query_campus_placements", {"limit": 50})]),
            _make_response(content="<think>hidden</think>Clean answer from failover model."),
        ])
        many_companies = [
            {
                "company": f"Corp {i}",
                "titles": [f"Software Engineer Role {i}", "Extra Title"],
                "min_lpa": 10.0,
                "max_lpa": 12.0,
                "stipend_monthly_inr": None,
                "package_status": "parsed_lpa",
                "raw_salary": "10-12 LPA very long text",
                "engagement_type": "full-time",
            }
            for i in range(40)
        ]
        big_stats = {
            "available": True,
            "filters_applied": {"min_lpa": 10.0, "max_lpa": None, "strict_above": False, "role": None, "company": None, "min_stipend": None, "sort_by": "highest"},
            "corpus_totals": {"total_notices": 757, "unique_companies": 564},
            "matching_notices_count": 40,
            "unique_companies_count": 40,
            "package_summary": {"parsed_count": 40, "without_lpa_count": 0, "highest_lpa": 12.0, "lowest_lpa": 10.0, "median_lpa": 11.0, "average_lpa": 11.0},
            "companies": many_companies,
        }
        with patch.object(copilot_tools, "query_placement_stats", return_value=big_stats):
            res = copilot_agent.run_copilot_agent(
                "How many companies came above 10 LPA?",
                ctx,
                use_llm=True,
                client=fake,
            )
        self.assertEqual(res["mode"], "agent")
        self.assertEqual(res["model_used"], "openai/gpt-oss-20b")
        self.assertEqual(res["reply"], "Clean answer from failover model.")
        self.assertEqual(fake.calls[0]["model"], "openai/gpt-oss-120b")
        self.assertEqual(fake.calls[1]["model"], "openai/gpt-oss-20b")
        self.assertEqual(fake.calls[2]["model"], "openai/gpt-oss-20b")
        # Compacted tool output keeps at most 8 rows even when limit=50 was requested.
        tool_payload = json.loads(fake.calls[2]["messages"][-1]["content"])
        self.assertEqual(len(tool_payload["companies"]), 8)
        self.assertEqual(tool_payload["omitted_company_rows"], 32)


@unittest.skipUnless(HAS_API_STACK, "install FastAPI, python-multipart, and httpx to run API tests")
class CopilotApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from app import analysis, api
        cls.analysis, cls.api = analysis, api
        cls.client = TestClient(api.app)

    def test_chat_without_resume_lists_roles_locally(self):
        response = self.client.post(
            "/api/copilot/chat",
            data={"message": "What skills matter for Backend Developer?", "use_llm": "false"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["mode"], "local_fallback")
        self.assertFalse(body["has_resume"])
        self.assertEqual(body["tool_trace"][0]["tool"], "list_career_roles")

    def test_chat_with_pdf_and_docx_uploads(self):
        for content, filename, mime in (
            (make_pdf(BACKEND_RESUME_LINES), "cv.pdf", PDF_MIME),
            (make_docx(BACKEND_RESUME_LINES), "cv.docx", DOCX_MIME),
        ):
            with self.subTest(filename=filename):
                fake = ScriptedGroqClient([
                    _make_response(tool_calls=[_make_tool_call("c1", "compare_all_roles", {"top_n": 3})]),
                    _make_response(content="Backend Developer is your closest fit."),
                ])
                with patch.object(self.analysis, "make_client", return_value=fake):
                    response = self.client.post(
                        "/api/copilot/chat",
                        files={"resume": (filename, content, mime)},
                        data={"message": "Which role fits best?", "active_role_id": "backend", "use_llm": "true"},
                    )
                self.assertEqual(response.status_code, 200, response.text)
                body = response.json()
                self.assertEqual(body["mode"], "agent")
                self.assertTrue(body["has_resume"])
                self.assertEqual(body["tool_trace"][0]["tool"], "compare_all_roles")

    def test_chat_rejects_invalid_inputs_before_llm(self):
        fake = ScriptedGroqClient([])
        with patch.object(self.analysis, "make_client", return_value=fake):
            r_ext = self.client.post(
                "/api/copilot/chat",
                files={"resume": ("notes.txt", b"plain text", "text/plain")},
                data={"message": "Analyze me"},
            )
            self.assertEqual(r_ext.status_code, 415)

            r_size = self.client.post(
                "/api/copilot/chat",
                files={"resume": ("big.pdf", b"%PDF-" + b"0" * (10 * 1024 * 1024), PDF_MIME)},
                data={"message": "Analyze me"},
            )
            self.assertEqual(r_size.status_code, 413)

            r_history = self.client.post(
                "/api/copilot/chat",
                data={"message": "Hello", "history": "{bad-json"},
            )
            self.assertEqual(r_history.status_code, 422)

            r_empty = self.client.post(
                "/api/copilot/chat",
                data={"message": "   "},
            )
            self.assertEqual(r_empty.status_code, 422)

        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()
