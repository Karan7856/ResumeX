import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


class ResumeParserImportSafetyTests(unittest.TestCase):
    def test_import_does_not_run_screening_or_initialize_groq(self):
        groq_module = types.ModuleType("groq")
        groq_module.Groq = Mock(side_effect=AssertionError("Groq must not be initialized"))
        dotenv_module = types.ModuleType("dotenv")
        dotenv_module.load_dotenv = Mock(
            side_effect=AssertionError("dotenv must not be loaded during import")
        )

        with patch.dict(
            sys.modules,
            {"groq": groq_module, "dotenv": dotenv_module},
        ):
            with patch.object(
                Path,
                "iterdir",
                side_effect=AssertionError("resume directories must not be scanned"),
            ), patch("builtins.print") as print_mock:
                module = importlib.import_module("app.resume_parser")
                importlib.reload(module)

        groq_module.Groq.assert_not_called()
        dotenv_module.load_dotenv.assert_not_called()
        print_mock.assert_not_called()
        self.assertTrue(callable(module.run_screening))


if __name__ == "__main__":
    unittest.main()
