"""Private ingestion regression tests. All credentials below are synthetic."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

from repolens.indexer import MAX_FILE, archive_files, bounded, local_files
from repolens.privacy import contains_secret


def zip_bytes(files: list[tuple[str | zipfile.ZipInfo, str | bytes]]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as z:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            for name, value in files:
                # ZipInfo normalizes backslashes on Windows. Set the member
                # name explicitly to construct the same malformed test fixture
                # on every OS, so the reader must reject it.
                if isinstance(name, str) and "\\" in name:
                    info = zipfile.ZipInfo(name)
                    info.filename = name
                    info.orig_filename = name
                    z.writestr(info, value)
                else:
                    z.writestr(name, value)
    return data.getvalue()


class PrivacyIndexTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)

    def put(self, rel: str, data: str | bytes):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, bytes):
            path.write_bytes(data)
        else:
            path.write_bytes(data.encode("utf-8"))
        return path

    def test_nested_git_and_repolens_rules_local_and_zip(self):
        contents = [
            ("keep.py", "print(1)"),
            ("keep.json", "{}"),
            ("hidden.json", "{}"),
            ("only-root.py", "print(1)"),
            ("ignored/allowed.py", "print(1)"),
            ("nested/.gitignore", "*.py\n!nested-keep.py\n!only-root.py\n!keep.json\n"),
            ("nested/.repolensignore", "*.md\n!safe.md\n"),
            ("nested/drop.py", "print(1)"),
            ("nested/nested-keep.py", "print(1)"),
            ("nested/only-root.py", "print(1)"),
            ("nested/keep.json", "{}"),
            ("nested/drop.md", "ignored"),
            ("nested/safe.md", "keep"),
            ("private/keep.py", "print(1)"),
            ("private/drop.py", "print(1)"),
            ("node_modules/forced.py", "print(1)"),
            (".hidden/forced.py", "print(1)"),
            ("#literal.py", "print(1)"),
            ("!literal.py", "print(1)"),
            # These are intentionally after source members in the ZIP.
            (".gitignore", "*.json\n!keep.json\nignored/\n!ignored/allowed.py\n/only-root.py\n\\#literal.py\n\\!literal.py\n"),
            (".repolensignore", "private/*.py\n!private/keep.py\n!ignored/\n!node_modules/\n!.hidden/\n"),
        ]
        for rel, text in contents:
            self.put(rel, text)
        want = {"keep.py", "keep.json", "nested/nested-keep.py", "nested/only-root.py", "nested/keep.json", "nested/safe.md", "private/keep.py"}
        local_report = {}
        local = dict(local_files(self.root, local_report))
        self.assertEqual(set(local), want)
        # Portable fallback (used on Windows) also honors nested policy.
        portable_report = {}
        with patch("repolens.indexer.os.supports_dir_fd", set()):
            portable = dict(local_files(self.root, portable_report))
        self.assertEqual(portable, local)
        zip_report = {}
        archived = dict(archive_files(zip_bytes([("repo/" + rel, text) for rel, text in contents]), zip_report))
        self.assertEqual(archived, local)
        for report in (local_report, portable_report, zip_report):
            self.assertGreater(report["excluded_count"], 0)
            self.assertTrue(any(x["reason"] == "ignored" for x in report["excluded"]))
            self.assertTrue(any(x["reason"] == "blocked-path" for x in report["excluded"]))
            self.assertTrue(report["warnings"])

    def test_secret_values_never_yielded_or_in_report(self):
        # Build provider-shaped strings rather than committing anything that
        # could be mistaken for an actual credential by a host scanner.
        shapes = [
            "gh" + "p_" + "Z" * 36,
            "AK" + "IA" + "Q" * 16,
            "sk" + "-proj-" + "Xy" * 20,
            "x" + "oxb-" + "1234567890-abcdefghijklmnop",
        ]
        generic = "synthetic-not-a-real-credential"
        values = {
            "config.py": f'api_key = "{generic}"\n',
            "settings.json": json.dumps({"client_secret": generic}),
            "service.yml": "client_secret: " + generic,
            "url.py": 'database_url = "https://service:' + generic + '@example.invalid"\n',
            "headers.py": 'Authorization: Bearer ' + generic + "ZZZZZZ",
            "material.txt": "-----BEGIN " + "PRIVATE KEY-----\nSYNTHETIC\n-----END PRIVATE KEY-----\n",
            **{f"case-{i}.py": "value = '" + shape + "'" for i, shape in enumerate(shapes)},
            shapes[0]+".py": "identifier = 1",
        }
        accepted = """token = "word"
key = "not-a-credential"
password = "YOUR_PASSWORD"
api_key = os.getenv("API_KEY")
"""
        contents = [*values.items(), ("safe.py", accepted)]
        for rel, text in contents:
            self.put(rel, text)
        for runner in (
            lambda r: local_files(self.root, r),
            lambda r: archive_files(zip_bytes([("root/" + rel, text) for rel, text in contents]), r),
        ):
            report = {}
            rows = dict(runner(report))
            self.assertEqual(rows, {"safe.py": accepted})
            self.assertEqual(report["excluded_count"], len(values))
            serialized = json.dumps(report)
            for secret in [generic, *shapes]:
                self.assertNotIn(secret, serialized)
            self.assertTrue(any(x["path"] == "<redacted>" for x in report["excluded"]))
            self.assertEqual(sum(x["reason"] == "secret-content" for x in report["excluded"]), len(values) - 1)
        self.assertFalse(contains_secret(accepted, "safe.py"))

    def test_ignore_unreadable_or_oversized_is_fail_closed(self):
        self.put("ok.py", "x = 1")
        self.put("sub/.gitignore", ("*.py\n" * 2001))
        self.put("sub/must-not-read.py", "x = 2")
        report = {}
        self.assertEqual(dict(local_files(self.root, report)), {"ok.py": "x = 1"})
        self.assertIn({"path": "sub", "reason": "unsafe-ignore-rules"}, report["excluded"])
        self.assertTrue(any("skipped" in x for x in report["warnings"]))
        result = {}
        files = [("root/ok.py", "x = 1"), ("root/sub/must-not-read.py", "x = 2"),
                 ("root/sub/.gitignore", "*.py\n"), ("root/sub/.gitignore", "!*.py\n")]
        self.assertEqual(dict(archive_files(zip_bytes(files), result)), {"ok.py": "x = 1"})
        self.assertIn({"path": "sub", "reason": "unsafe-ignore-rules"}, result["excluded"])

    def test_local_symlinks_role_binary_and_file_size(self):
        self.put("ok.py", "raise RuntimeError('must never execute')")
        self.put(".env", b"private")
        self.put("blob.txt", b"abc\x00def")
        self.put("bad.txt", b"\xff")
        self.put("oversize.py", b"x" * (MAX_FILE + 1))
        self.put("not-code.bin", b"data")
        try:
            (self.root / "linked.py").symlink_to(self.root / "ok.py")
            (self.root / "linked-dir").symlink_to(self.root, target_is_directory=True)
        except OSError:
            pass  # Some Windows environments cannot create symlinks.
        report = {}
        rows = list(local_files(self.root, report))
        self.assertEqual(rows, [("ok.py", "raise RuntimeError('must never execute')")])
        self.assertEqual(dict(local_files(self.root)), dict(rows))
        reasons = {e["reason"] for e in report["excluded"]}
        self.assertTrue({"binary-or-non-utf8", "too-large", "unsupported-file-type", "blocked-path"}.issubset(reasons))
        self.assertEqual((self.root / "ok.py").read_text(), rows[0][1])

    def test_explicit_protected_or_dependency_root_is_rejected(self):
        for name in (".ssh", ".aws", ".git", "node_modules", ".codex"):
            folder = self.root / name
            (folder / "sub").mkdir(parents=True)
            (folder / "sub" / "app.py").write_text("print(1)")
            with self.assertRaisesRegex(ValueError, "protected"):
                list(local_files(folder / "sub"))
        with self.assertRaisesRegex(ValueError, "protected"):
            list(local_files(Path(self.root.anchor)))

    def test_local_symlink_ignore_does_not_read_external_rules(self):
        self.put("ok.py", "x = 1")
        self.put("sub/foo.py", "x = 2")
        self.put("rules.txt", "!foo.py")
        try:
            (self.root / "sub/.gitignore").symlink_to(self.root / "rules.txt")
        except OSError:
            self.skipTest("symlink creation unavailable")
        report = {}
        self.assertEqual(set(dict(local_files(self.root, report))), {"ok.py", "rules.txt"})
        self.assertIn({"path": "sub", "reason": "unsafe-ignore-rules"}, report["excluded"])

    def test_api_import_does_not_store_or_prompt_with_excluded_values(self):
        from fastapi.testclient import TestClient
        from repolens.main import create_app

        project = self.root / "project"
        project.mkdir()
        (project / "app.py").write_text("class ExampleRepository:\n    pass\n")
        secret = "synthetic-credential-for-api-test"
        ignored_value = "synthetic-ignored-value-for-api-test"
        (project / "config.py").write_text(f'api_key = "{secret}"')
        (project / "not-indexed.py").write_text(f'print("{ignored_value}")')
        (project / ".gitignore").write_text("not-indexed.py\n")
        database = self.root / "db" / "index.sqlite3"
        database.parent.mkdir()
        with TestClient(create_app(database)) as client:
            response = client.post("/api/projects", json={"kind": "local", "source": str(project)})
            self.assertEqual(response.status_code, 200, response.text)
            project_id = response.json()["id"]
            self.assertEqual(response.json()["file_count"], 1)
            rows = client.get(f"/api/projects/{project_id}/files")
            self.assertEqual(rows.status_code, 200, rows.text)
            self.assertEqual([x["path"] for x in rows.json()], ["app.py"])
            for rel in ("config.py", "not-indexed.py"):
                response = client.get(f"/api/projects/{project_id}/file", params={"path": rel})
                self.assertEqual(response.status_code, 404)
            with patch("repolens.models.generate", return_value="Example repository [1]") as model:
                chat = client.post(f"/api/projects/{project_id}/chat", json={"question": "ExampleRepository", "model": "qwen-local"})
                self.assertEqual(chat.status_code, 200, chat.text)
                self.assertTrue(model.called)
                self.assertNotIn(secret, repr(model.call_args))
                self.assertNotIn(ignored_value, repr(model.call_args))
        for file in database.parent.iterdir():
            if file.is_file():
                raw = file.read_bytes()
                self.assertNotIn(secret.encode(), raw)
                self.assertNotIn(ignored_value.encode(), raw)
        self.assertIn(secret, (project / "config.py").read_text())

    def test_archive_unsafe_and_duplicate_entry_paths(self):
        link = zipfile.ZipInfo("repo/linked")
        link.create_system = 3
        link.external_attr = 0o120777 << 16
        fifo = zipfile.ZipInfo("repo/pipe.py")
        fifo.create_system = 3
        fifo.external_attr = 0o010600 << 16
        reparse = zipfile.ZipInfo("repo/reparse.py")
        reparse.create_system = 0
        reparse.external_attr = 0x400
        raw = zip_bytes([
            ("repo/ok.py", "safe"),
            ("repo/../escape.py", "unsafe"),
            ("/repo/absolute.py", "unsafe"),
            ("repo/a/../escape.py", "unsafe"),
            ("repo/./d.py", "unsafe"),
            ("repo//a.py", "unsafe"),
            ("repo/drive:C.py", "unsafe"),
            ("repo/back\\slash.py", "unsafe"),
            ("repo/dup.py", "first"),
            ("repo/dup.py", "second"),
            (link, "outside"),
            ("repo/linked/file.py", "unsafe"),
            (fifo, "not a source"),
            (reparse, "not a source"),
        ])
        report = {}
        self.assertEqual(list(archive_files(raw, report)), [("ok.py", "safe")])
        reasons = {e["reason"] for e in report["excluded"]}
        self.assertTrue({"invalid-archive-path","duplicate-archive-path","symlink-or-reparse-point","non-regular-file"}.issubset(reasons))
        self.assertEqual(list(archive_files(raw)), [("ok.py", "safe")])
        multi = zip_bytes([("repo/file.py", "ok"), ("other/file.py", "also")])
        with self.assertRaises(ValueError):
            list(archive_files(multi))

    def test_archive_symlink_ignore_is_fail_closed(self):
        link = zipfile.ZipInfo("repo/sub/.gitignore")
        link.create_system = 3
        link.external_attr = 0o120777 << 16
        report = {}
        raw = zip_bytes([("repo/ok.py", "ok"), (link, "/external"), ("repo/sub/file.py", "don't read")])
        self.assertEqual(dict(archive_files(raw, report)), {"ok.py": "ok"})
        self.assertIn({"path": "sub", "reason": "unsafe-ignore-rules"}, report["excluded"])

    def test_report_cap_and_budget(self):
        for i in range(205):
            self.put(f"x-{i}.bin", b"abc")
        self.put(".gitignore", "*.py\n")
        report = {}
        self.assertEqual(list(local_files(self.root, report)), [])
        self.assertEqual(report["excluded_count"], 206)
        self.assertEqual(len(report["excluded"]), 200)
        self.assertTrue(any("200" in w for w in report["warnings"]))
        # Rejected content is counted towards uncompressed scanning budget.
        raw = zip_bytes([("repo/example.py", 'api_key = "synthetic-value"')])
        with patch("repolens.indexer.MAX_SCAN_BYTES", 10):
            with self.assertRaisesRegex(ValueError, "safe scanning"):
                list(archive_files(raw))
        with patch("repolens.indexer.MAX_TOTAL", 2):
            with self.assertRaisesRegex(ValueError, "indexing limits"):
                list(bounded([("main.py", "abc")]))

    def test_credential_shape_false_positives(self):
        for text in ['token="compiler-token"', 'api_key = os.getenv("API_KEY")',
                    'auth_token = "your_token"', 'password = "$'+'{ENV_VAR}"',
                    'secret_key = "CHANGE_ME"', 'key = "some-name"']:
            self.assertFalse(contains_secret(text, "main.py"), text)


if __name__ == "__main__":
    unittest.main()
