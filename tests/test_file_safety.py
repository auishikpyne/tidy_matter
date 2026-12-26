"""Tests for backend/file_safety.py and the endpoints that use it.

Run from the project root:  python3 -m unittest tests.test_file_safety -v
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from fastapi import FastAPI, File, UploadFile  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import file_safety  # noqa: E402
from file_safety import CASE_DOC_EXTENSIONS, safe_filename, save_upload  # noqa: E402

ATTACK_NAMES = [
    "../../main.py.pdf",
    "..\\..\\windows\\evil.pdf",
    "/etc/passwd.pdf",
    "....//....//x.pdf",
    "%2e%2e%2fsecret.pdf",
]


class SafeFilenameTests(unittest.TestCase):
    def test_strips_folders(self):
        for name in ATTACK_NAMES:
            cleaned = safe_filename(name)
            self.assertNotIn("/", cleaned, name)
            self.assertNotIn("\\", cleaned, name)
            self.assertFalse(cleaned.startswith("."), name)

    def test_keeps_normal_names_readable(self):
        self.assertEqual(safe_filename("Passport Scan (1).PDF"), "Passport_Scan_1_.pdf")

    def test_empty_name_gets_default(self):
        self.assertEqual(safe_filename(""), "upload")
        self.assertEqual(safe_filename(None), "upload")


class SaveUploadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.upload_dir = os.path.join(self.tmp.name, "uploads")
        app = FastAPI()

        @app.post("/up")
        async def up(file: UploadFile = File(...)):
            path, display = await save_upload(file, self.upload_dir, CASE_DOC_EXTENSIONS)
            return {"path": path, "display": display}

        self.client = TestClient(app)

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, name, data=b"%PDF-1.4 test"):
        return self.client.post("/up", files={"file": (name, data, "application/pdf")})

    def test_attack_names_stay_inside_upload_folder(self):
        base = os.path.realpath(self.upload_dir)
        for name in ATTACK_NAMES:
            res = self.post(name)
            self.assertEqual(res.status_code, 200, name)
            saved = os.path.realpath(res.json()["path"])
            self.assertEqual(os.path.dirname(saved), base, name)
        # Nothing was written outside the upload folder
        self.assertEqual(os.listdir(self.tmp.name), ["uploads"])

    def test_same_name_does_not_overwrite(self):
        a = self.post("passport.pdf", b"first").json()["path"]
        b = self.post("passport.pdf", b"second").json()["path"]
        self.assertNotEqual(a, b)
        with open(a, "rb") as f:
            self.assertEqual(f.read(), b"first")

    def test_rejects_disallowed_type(self):
        res = self.post("script.py")
        self.assertEqual(res.status_code, 415)

    def test_rejects_empty_file(self):
        self.assertEqual(self.post("empty.pdf", b"").status_code, 400)
        self.assertEqual(os.listdir(self.upload_dir), [])

    def test_rejects_too_large_and_leaves_no_partial_file(self):
        original = file_safety.MAX_UPLOAD_BYTES
        file_safety.MAX_UPLOAD_BYTES = 10
        try:
            res = self.post("big.pdf", b"x" * 100)
        finally:
            file_safety.MAX_UPLOAD_BYTES = original
        self.assertEqual(res.status_code, 413)
        self.assertEqual(os.listdir(self.upload_dir), [])


class OldEndpointsGoneTests(unittest.TestCase):
    """The old demo endpoints (no sign-in, files on the server's disk) were removed on 2026-12-01.
    Uploads now go through /api/v2 with sign-in and the private bucket (test_verdikt_documents.py)."""

    def test_old_endpoints_do_not_exist(self):
        import main
        client = TestClient(main.app)
        for method, path in [("POST", "/api/upload"), ("POST", "/api/upload-document"), ("POST", "/api/generate-pdf"),
                             ("POST", "/api/chat"), ("GET", "/api/research/sources"), ("POST", "/api/research/upload"),
                             ("POST", "/api/send-invite"), ("POST", "/api/red-team-case"), ("POST", "/api/analyze-strategy")]:
            self.assertEqual(client.request(method, path).status_code, 404, path)


if __name__ == "__main__":
    unittest.main()
