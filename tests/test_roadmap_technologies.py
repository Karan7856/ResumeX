import unittest

from app.profile_matching import score_text


class RoadmapTechnologyEvidenceTests(unittest.TestCase):
    def test_technology_familiarity_uses_practical_evidence_and_preserves_boundaries(self):
        examples = [
            ("Built a REST API using Java and Spring Boot. Skills: Python, FastAPI.",
             {"Java": "applied", "Spring Boot": "applied", "Python": "listed", "FastAPI": "listed"}),
            ("Developed a service using Python and FastAPI. Skills: MongoDB.",
             {"Python": "applied", "FastAPI": "applied"}),
            ("Built REST endpoints using JavaScript, Node.js and Express.",
             {"JavaScript": "applied", "Node.js": "applied", "Express": "applied"}),
            ("Queried MySQL tables using grouped sales records. Skills: PostgreSQL.",
             {"MySQL": "applied", "PostgreSQL": "listed"}),
            ("Watched a Python lecture. Planned to build a Java application.",
             {"Python": "listed"}),
            ("Built a garden and watched a Python lecture. I express my ideas clearly.",
             {"Python": "listed"}),
        ]
        for text, expected in examples:
            with self.subTest(text=text):
                result = score_text("backend", text)
                self.assertEqual({key: value["status"] for key, value in
                                  result["learning"]["technologies"].items()}, expected)
                self.assertEqual(result["score"], sum(row["points"] for row in result["criteria"]))
