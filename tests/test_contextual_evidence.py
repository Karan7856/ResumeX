import unittest

from app.profile_matching import DEFINITIONS, score_text


NLP_PROJECT = """Tokenization: implemented a tokenizer to prepare movie reviews for the model.
Trained an RNN sentiment classifier to classify movie reviews as positive or negative.
Used Python to preprocess reviews and produce sentiment predictions.
Evaluated the model on held-out reviews using accuracy and F1."""

# Each fixture deliberately avoids the corresponding literal criterion label.
EXAMPLES = {
    "full-stack": ("apis", "Implemented GET and POST endpoints for equipment bookings."),
    "sales": ("prospecting", "Sourced 20 prospective customers for a campus event."),
    "backend": ("apis", "Implemented GET and POST endpoints for account records."),
    "qa": ("regression", "Reran the existing tests after code changes to confirm behavior."),
    "data-scientist": ("prep", "Removed missing values and duplicates from the training dataset."),
    "data-analyst": ("analysis", "Compared monthly sales across regions for a retail project."),
    "data-engineer": ("pipelines", "Extracted orders, transformed currency fields and loaded records into a warehouse."),
    "cloud-devops": ("cicd", "Automated the build, test, and deployment on every merge."),
    "frontend": ("responsive", "Implemented card layouts that adapted to mobile and desktop."),
    "ai-ml:applied-ai": ("integration", "Connected the support application to an LLM endpoint."),
    "ai-ml:rag": ("retrieval", "Retrieved the nearest passages using cosine similarity."),
    "ai-ml:agents": ("tools", "Configured the booking assistant to invoke registered functions."),
    "ai-ml:nlp": ("tasks", "Classified movie reviews as positive or negative."),
    "ai-ml:voice": ("asr", "Converted spoken audio into text for meeting records."),
    "ai-ml:vision": ("detection", "Trained a model to locate objects in images of recycling bins."),
    "ai-ml:ml": ("evaluation", "Evaluated the classifier using five stratified folds."),
    "ai-ml:mlops": ("lifecycle", "Assigned version IDs to every trained model."),
}


class ContextualEvidenceTests(unittest.TestCase):
    def test_direct_semantic_evidence_across_all_roles(self):
        self.assertEqual(set(EXAMPLES), set(DEFINITIONS))
        for role, (key, sentence) in EXAMPLES.items():
            with self.subTest(role=role):
                criterion = next(row for row in score_text(role, sentence)["criteria"] if row["id"] == key)
                self.assertEqual(criterion["status"], "applied")
                self.assertEqual(criterion["evidence"], sentence)
                for text in ("Skills: " + sentence, "SKILLS\n" + sentence, "My teammate " + sentence.lower(),
                             "Example: " + sentence, "I did not " + sentence.lower(),
                             "Performed in an unrelated gardening project."):
                    guarded = next(row for row in score_text(role, text)["criteria"] if row["id"] == key)
                    self.assertNotEqual(guarded["status"], "applied", (role, text))
                for text in ("I will " + sentence.lower(), "I would " + sentence.lower(),
                             "I might " + sentence.lower(), "I did not " + sentence.lower()):
                    guarded = next(row for row in score_text(role, text)["criteria"] if row["id"] == key)
                    self.assertEqual(guarded["points"], 0, (role, text))

    def test_nlp_recognizes_direct_work_and_keeps_advanced_gaps(self):
        result = score_text("ai-ml:nlp", NLP_PROJECT)
        skills = {stage["id"] + "/" + skill["id"]: skill["status"]
                  for stage in result["roadmap"] for skill in stage["skills"]}
        for key in ("text/tokenization", "tasks/text-classification", "python/python",
                    "adaptation/held-out-evaluation"):
            self.assertEqual(skills[key], "applied")
        for key in ("adaptation/fine-tuning", "transformers/hugging-face", "python/functions"):
            self.assertEqual(skills[key], "missing")
        self.assertEqual(result["score"], 75)
        self.assertIn("python/functions", result["learning"]["diagnostics"])
        self.assertIn("classifier", result["learning"]["project"]["evidence"])
        equivalent = score_text("ai-ml:nlp", "Classified movie reviews as positive or negative.")
        self.assertIsNone(equivalent["learning"]["project"])
        implemented = score_text("ai-ml:nlp", "Classified movie reviews as positive or negative using a trained model.")
        self.assertIsNotNone(implemented["learning"]["project"])

    def test_using_technology_requires_work_and_preserves_negation(self):
        for text in ("Used Python to watch tutorials.", "I never really used Python to build a tool.",
                     "My teammate used Python to process data."):
            result = score_text("backend", text)
            self.assertNotEqual(result["criteria"][0]["status"], "applied")
