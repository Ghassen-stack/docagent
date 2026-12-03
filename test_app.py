import os
import unittest

os.environ.pop("GROQ_API_KEY", None)
from fastapi.testclient import TestClient

from app import agents
from app.main import app, hits
from app.samples import SAMPLES

client = TestClient(app)
TEXT = SAMPLES[0]["text"]


class DocAgentTest(unittest.TestCase):
    def setUp(self):
        hits.clear()

    def test_analyze_finds_problems(self):
        data = client.post("/api/analyze", json={"text": TEXT}).json()
        kinds = {i["type"] for i in data["issues"]}
        self.assertIn("contradiction", kinds)
        self.assertIn("manquant", kinds)

    def test_correction_changes_exist_in_text(self):
        data = client.post("/api/chat", json={"text": TEXT, "message": "Corrige les fautes"}).json()
        self.assertTrue(data["changes"])
        for change in data["changes"]:
            self.assertIn(change["original"], TEXT)

    def test_question_and_summary(self):
        data = client.post("/api/chat", json={"text": TEXT, "message": "Que mesure le miroir ?"}).json()
        self.assertIn("6,5", data["reply"])
        data = client.post("/api/chat", json={"text": TEXT, "message": "Fais une synthèse"}).json()
        self.assertTrue(data["report"]["summary"])

    def test_export_then_reimport(self):
        for kind in ("docx", "pdf", "txt"):
            out = client.post("/api/export", json={"text": TEXT, "format": kind})
            self.assertEqual(out.status_code, 200)
            back = client.post("/api/import", files={"file": (f"a.{kind}", out.content)})
            self.assertIn("James Webb", back.json()["text"], kind)
        self.assertEqual(client.post("/api/export", json={"text": TEXT, "format": "json"}).json()["text"], TEXT)

    def test_bad_inputs(self):
        for name in ("a.exe", "a.pdf", "a.docx"):
            self.assertEqual(client.post("/api/import", files={"file": (name, b"abc")}).status_code, 400)
        self.assertEqual(client.post("/api/analyze", json={"text": ""}).status_code, 422)

    def test_overlapping_llm_changes_are_dropped(self):
        data = {"changes": [{"original": "abc def", "replacement": "x"}, {"original": "def", "replacement": "y"},
                            {"original": "absent", "replacement": "z"}]}
        self.assertEqual(len(agents._changes(data, "abc def ghi")), 1)


if __name__ == "__main__":
    unittest.main()
