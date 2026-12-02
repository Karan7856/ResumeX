import unittest

from app.skill_normalizer import (
    AliasConfigurationError,
    _build_alias_index,
    get_canonical_skill,
    match_skills,
    normalize_skill,
    normalize_skill_list,
)


class SkillNormalizerTests(unittest.TestCase):
    def test_case_whitespace_unicode_and_harmless_punctuation_normalize(self):
        self.assertEqual(normalize_skill("  ＰＹＴＨＯＮ   "), "python")
        self.assertEqual(normalize_skill("version-control"), "version control")
        self.assertEqual(normalize_skill("React . JS"), "react.js")

    def test_aliases_match_and_report_method_and_original_evidence(self):
        matches = match_skills(
            ["Python", "React", "Node.js"],
            ["PYTHON", "React.js", "NodeJS"],
        )
        self.assertEqual([item.match_method for item in matches], ["exact", "alias", "alias"])
        self.assertEqual([item.canonical_skill for item in matches], ["Python", "React", "Node.js"])
        self.assertEqual([item.resume_evidence for item in matches], ["PYTHON", "React.js", "NodeJS"])

    def test_exact_match_and_duplicate_empty_evidence(self):
        evidence = [" Python ", "PYTHON", "", " "]
        matches = match_skills(["Python", "Python", ""], evidence)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].match_method, "exact")
        self.assertEqual(normalize_skill_list(evidence), ["python"])
        self.assertEqual(normalize_skill_list(["React", "React.js"]), ["react"])
        self.assertEqual(evidence, [" Python ", "PYTHON", "", " "])

    def test_technology_punctuation_and_distinct_names_are_preserved(self):
        distinct = ["C", "C++", "C#", "Java", "JavaScript"]
        canonical = [get_canonical_skill(value) for value in distinct]
        self.assertEqual(len(set(canonical)), len(distinct))
        self.assertEqual(match_skills(["Java"], ["JavaScript"]), [])
        self.assertEqual(match_skills(["C++"], ["C"]), [])

    def test_configured_aliases_do_not_collapse_unrelated_technologies(self):
        self.assertEqual(match_skills(["PostgreSQL"], ["SQL"]), [])
        self.assertEqual(match_skills(["FastAPI"], ["Django"]), [])
        self.assertEqual(match_skills(["JavaScript"], ["Java"]), [])
        self.assertEqual(match_skills(["CustomTool"], ["Custom Tool"]), [])

    def test_ambiguous_short_names_are_not_configured(self):
        self.assertEqual(match_skills(["Go"], ["Golang"]), [])
        self.assertEqual(match_skills(["R"], ["Ruby"]), [])

    def test_conflicting_alias_mapping_is_rejected(self):
        with self.assertRaises(AliasConfigurationError):
            _build_alias_index({"Python": ["Python", "Py"], "PyTorch": ["PyTorch", "Py"]})
        with self.assertRaises(AliasConfigurationError):
            _build_alias_index({"Python": ["Python", ""]})


if __name__ == "__main__":
    unittest.main()
