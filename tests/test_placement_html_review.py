"""Source-excerpt regression tests for the offline correction pass."""
import unittest

from app.placement_documents import PlacementDocument
from app.placement_html_review import correct, inspect_line


def notice(titles, profile, box=()):
    document = PlacementDocument("test.htm", "test.htm", "html", "test", 0,
                                 header_titles=titles, job_profile=profile, skills_box=list(box))
    return correct(document, {"roles": [], "evidence": []})


def hits(text):
    return {r["skill"]: r for r in inspect_line(text, "mentioned", [])}


class HtmlCorrectionTests(unittest.TestCase):
    def test_prm_digital(self):
        result = notice(["Content Writer"], "Role: Content Writer\nSkills:\n** Research\n"
                        "Role: SEO Executive\nSkills:\n** Knowledge of on-page, off-page, and technical SEO")
        seo = [r for r in result["evidence"] if r["skill"] == "SEO"]
        self.assertEqual([r["role"] for r in seo], ["SEO Executive"])
        self.assertEqual(seo[0]["line"], 6)

    def test_datazip(self):
        result = notice(["DevRel Intern – Data Engineering"], "Responsibilities:\n"
                        "** Write technical blogs around data engineering, Apache Iceberg, CDC, ingestion\n"
                        "** Create step-by-step tutorials and playground guides for developers")
        self.assertIsNone(result["roles"][0]["suggested_category"])
        self.assertTrue(result["roles"][0]["duties"])

    def test_vimaan(self):
        r = hits("Scripting: Bash / Shell scripting (mandatory), Python basics (advantage)")
        self.assertEqual(r["Bash / Shell scripting"]["strength"], "required")
        self.assertEqual(r["Python"]["strength"], "preferred")
        self.assertEqual(r["Python"]["strength_wording"], ["advantage"])

    def test_ctruh(self):
        result = notice(["HR Intern","Enterprise Sales Intern"], "Job Profile: Enterprise Sales Intern\n"
                        "** Strong verbal and written communication skills (mandatory)")
        row, = result["evidence"]
        self.assertEqual((row["role"], row["skill"], row["strength"]),
                         ("Enterprise Sales Intern", "Communication", "required"))
        self.assertIn("verbal and written", row["quote"])

    def test_moveinsync(self):
        rows = hits("Familiarity with Xcode, Swift, and/or SwiftUI.")
        self.assertEqual(set(rows), {"Xcode", "Swift", "SwiftUI"})
        for r in rows.values():
            self.assertEqual((r["relationship"], r["strength"]), ("alternative","mentioned"))
            self.assertEqual(r["alternative_expression"], "Xcode, Swift, and/or SwiftUI")

    def test_reachinbox_mixed_box(self):
        text = "MUST HAVE SKILLS React.js or Next.js Tailwind CSS GOOD TO HAVE Experience with cloud platforms like AWS"
        rows = hits(text)
        self.assertEqual(rows["AWS"]["strength"], "preferred")
        self.assertEqual(rows["React"]["relationship"], "alternative")
        self.assertEqual(rows["Tailwind CSS"]["relationship"], "independent")

    def test_generic_shared_eligibility_and_ambiguous(self):
        result = notice(["Frontend Developer","Backend Developer"], "Responsibilities:\n** SQL\n"
                        "Role: Frontend Developer\nResponsibilities:\n** Develop with React\n"
                        "Common Skills (Applies to All Roles):\n** Git\nCompany-wide eligibility:\n** Java\n"
                        "General Skills:\n** Docker", ["Communication"])
        rows = {r["skill"]:r for r in result["evidence"]}
        self.assertEqual(rows["Git"]["attribution"], "shared")
        self.assertEqual(rows["React"]["role"], "Frontend Developer")
        self.assertEqual(rows["SQL"]["attribution"], "ambiguous")
        self.assertEqual(rows["Docker"]["attribution"], "ambiguous")
        self.assertEqual(rows["Communication"]["attribution"], "ambiguous")
        self.assertNotIn("Java", rows)
        self.assertEqual(len(result["roles"]), 2)

    def test_unfamiliar_tools(self):
        rows = hits("Tools: QuuxDB, novalib, ZetaMesh")
        self.assertEqual(set(rows), {"QuuxDB","novalib","ZetaMesh"})
        self.assertTrue(all(r["needs_skill_review"] for r in rows.values()))

    def test_mixed_and_optional(self):
        rows = hits("Python is required, Java is preferred")
        self.assertEqual([rows[n]["strength"] for n in ("Python","Java")], ["required","preferred"])
        self.assertEqual(hits("Docker (optional)")["Docker"]["relationship"], "optional")

    def test_merkle_science(self):
        result = notice(["Frontend Developer / SDET"], "Role: Frontend Developer\n** Build with HTML\n"
                        "Role: SDET\n** Design tests with Playwright")
        self.assertEqual([r["role"] for r in result["evidence"]], ["Frontend Developer","SDET"])

    def test_instructor_and_content_work(self):
        for name, duty in [("Game Development Instructor Intern","Teach game development using Unity and Roblox"),
                           ("Research Analyst","Write technical blogs for our Content Team")]:
            result = notice([name], "Responsibilities:\n** " + duty)
            self.assertEqual(result["roles"][0]["status"], "held_for_review")

    def test_fischerjordan(self):
        result = notice(["Data Analyst"],"Requirements:\n** Preference will be given to candidates who can do a part-time internship during the school year")
        self.assertFalse(result["evidence"])
        self.assertEqual(result["unparsed_lines"][0]["reason"], "availability preference")

    def test_agastyai_preserves_source_backed_shared_phrases(self):
        phrase = "Ability to work with ownership in a fast-moving startup environment"
        doc = PlacementDocument("a.htm","a.htm","html","hash",1,header_titles=["A","B"],
                                job_profile="Common Qualities We Value (Applies to All Roles)\n** "+phrase)
        result = correct(doc, {"roles": [], "evidence": [
            dict(quote=phrase, skill=phrase, method="saved extraction")]})
        row, = result["evidence"]
        self.assertEqual((row["skill"],row["attribution"],row["strength"]), (phrase,"shared","mentioned"))

    def test_datazip_tool_list(self):
        rows = hits("Frontend: React 18, TypeScript, Tailwind CSS, Zustand, Ant Design, Vite, ESLint, Prettier, Playwright")
        self.assertTrue({"Zustand","Ant Design","Vite","ESLint","Prettier","Playwright"} <= rows.keys())
        self.assertNotIn("CSS", rows)

