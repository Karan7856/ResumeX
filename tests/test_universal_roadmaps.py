"""Run the universal scheduler against 85 deterministic résumé fixtures."""
import json
from pathlib import Path
import subprocess
from unittest import TestCase
from unittest.mock import patch

from app.profile_matching import DEFINITIONS, score_text
from app.contextual_personalization import contextual_roadmap_learning
from test_analysis import make_docx
from test_contextual_evidence import NLP_PROJECT
from test_learning_assessment import RECENT_ANALYST, REFERENCE


# One practical artifact and two independently named competencies per role.
FIXTURES = {
    "full-stack": ("web application", "React", "PostgreSQL"),
    "sales": ("outreach campaign", "lead generation", "sales reports"),
    "backend": ("REST API", "FastAPI", "pytest"),
    "qa": ("automated test suite", "Playwright", "test cases"),
    "data-scientist": ("predictive model", "data cleaning", "cross-validation"),
    "data-analyst": ("Power BI dashboard", "SQL", "pivot tables"),
    "data-engineer": ("ETL pipeline", "SQL", "Airflow"),
    "cloud-devops": ("deployment pipeline", "Docker", "Terraform"),
    "frontend": ("React application", "JavaScript", "media queries"),
    "ai-ml:applied-ai": ("LLM-powered application", "Python", "evals"),
    "ai-ml:rag": ("RAG system", "document chunking", "vector search"),
    "ai-ml:agents": ("agent workflow", "function calling", "state management"),
    "ai-ml:nlp": ("text classifier", "tokenization", "Hugging Face"),
    "ai-ml:voice": ("voice assistant", "Whisper", "speech synthesis"),
    "ai-ml:vision": ("object detector", "OpenCV", "mean average precision"),
    "ai-ml:ml": ("machine learning model", "feature engineering", "cross-validation"),
    "ai-ml:mlops": ("model deployment pipeline", "Docker", "model drift"),
}
CHECK = Path(__file__).with_name("universal_roadmaps.mjs")


def check_roadmaps():
    assert set(FIXTURES) == set(DEFINITIONS)
    matrix = {}
    contextual_matrix = {}
    for role, (artifact, first, second) in FIXTURES.items():
        fixtures = {
            "beginner": "",
            "listed": f"Skills: {artifact}, {first}, {second}, {first}, {second}.",
            "partial": f"Built a {artifact} for a class project and documented its behavior.",
            "strong": f"Built a {artifact} for a class project. Implemented {first} for the project. Tested {second} on sample inputs.",
            "unrelated": "Built a model railway and organized a community poetry reading.",
        }
        matrix[role] = {}
        contextual_matrix[role] = {}
        for name, text in fixtures.items():
            result = score_text(role, text)
            with patch("app.profile_matching.learning_context", return_value={}):
                baseline = score_text(role, text)
            assert result["score"] == baseline["score"]
            assert result["criteria"] == baseline["criteria"]
            assert result["roadmap"] == baseline["roadmap"]
            matrix[role][name] = result
            lines = (["SKILLS", text] if name == "listed" else
                     ["PROJECTS", "Sample work | GitHub", *text.split(". ")] if text else
                     ["EDUCATION", "Completed general coursework."])
            learning = contextual_roadmap_learning(role, make_docx(lines), ".docx", result["learning"])
            assert learning is not None, (role, name)
            contextual_matrix[role][name] = {**result, "learning": learning}
    transfers = {}
    for role, resume in {
        "ai-ml:rag": NLP_PROJECT.replace(
            "Used Python to preprocess reviews and produce sentiment predictions.",
            "Python was the implementation language for my RNN sentiment classifier.",
        ) + "\nGenerated sentence embeddings to compare movie reviews.",
        "ai-ml:applied-ai": "Built a REST API for equipment bookings. Implemented JSON responses and tested invalid requests.",
        "data-engineer": "Cleaned duplicate rows and fixed missing values in sales data. Queried SQL to reconcile reporting totals.",
    }.items():
        result = score_text(role, resume)
        with patch("app.learning_assessment.TRANSFER_CHECKS", ()):
            prior = score_text(role, resume)
        assert result["score"] == prior["score"]
        assert result["criteria"] == prior["criteria"]
        assert result["roadmap"] == prior["roadmap"]
        transfers[role] = {"current": result, "prior": prior}
    project_stacks = (
        """PROJECTS
Sentiment classification | Link
• Developed a sentiment classifier to categorize comments.
• Trained and evaluated the model using a recurrent network with
embedding layers.
Tools & Technologies: Python, TensorFlow, Keras, NumPy""",
        """Languages: Python, Java
Document assistant (in progress) | GitHub
• Developed an AI-powered document screening application.
• Integrated LLM-based information extraction to generate structured
responses for users.
Tech Used: Python, FastAPI, Groq LLM API, Pydantic, pypdf""",
    )
    project_results = [score_text("ai-ml:rag", resume) for resume in project_stacks]
    for result in project_results:
        assert "python/functions" in result["learning"]["diagnostics"]
        assert "python/exception-handling" in result["learning"]["diagnostics"]
        assert "retrieval/vector-search" not in result["learning"]["diagnostics"]
    assert project_results[1]["learning"]["project"]["kind"] == "llm-app"
    assert "ingestion/document-parsing" in project_results[1]["learning"]["diagnostics"]
    assert "ingestion/document-chunking" not in project_results[1]["learning"]["diagnostics"]
    negative = score_text("ai-ml:rag", """Built a classifier for a class project.
Separate project | GitHub
• Planned to develop an LLM-based document extraction application.
Tech Used: Python, Groq LLM API, pypdf""")
    assert not negative["learning"]["diagnostics"]
    assert negative["learning"]["project"] is None
    domain_resume = """PROJECTS
Loan risk model | GitHub
• Trained multiple loan approval models, achieving 90% accuracy.
• Integrated model outputs with confusion matrices and accuracy comparison.
Tech Used: Python, Pandas, scikit-learn"""
    domain_case = score_text("ai-ml:rag", domain_resume)
    assert domain_case["learning"]["project_domain"] == "finance"
    assert "eval/experiment-baseline" in domain_case["learning"]["diagnostics"]
    assert "eval/retrieval-relevance" not in domain_case["learning"]["diagnostics"]
    assert "eval/groundedness" not in domain_case["learning"]["diagnostics"]
    run = subprocess.run(
        ["node", str(CHECK)],
        input=json.dumps({"matrix": matrix, "contextualMatrix": contextual_matrix,
                          "reference": score_text("data-analyst", REFERENCE),
                          "recent": score_text("data-analyst", RECENT_ANALYST), "transfers": transfers,
                          "nlp": score_text("ai-ml:nlp", NLP_PROJECT), "domain_case": domain_case}),
        text=True, encoding="utf-8", capture_output=True,
    )
    if run.returncode:
        raise AssertionError(run.stderr)
    return run.stdout


class UniversalRoadmapTests(TestCase):
    def test_five_profiles_per_role(self):
        self.assertIn("85 contextual fixtures passed", check_roadmaps())


if __name__ == "__main__":
    print(check_roadmaps(), end="")
