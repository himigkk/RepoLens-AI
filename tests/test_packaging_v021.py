import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.package_release import ROOT_FILES, UI_FILES, build


class PackagingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=Path(self.temp.name)
        self.root=self.base/'repo'; self.root.mkdir()
        (self.root/'frontend'/'dist').mkdir(parents=True)
        for name in ROOT_FILES:
            (self.root/name).write_text('fixture')
        for name in UI_FILES:
            (self.root/'frontend'/name).write_text('fixture')
        (self.root/'frontend'/'dist'/'index.html').write_text('<html></html>')
        (self.root/'docs').mkdir()
        (self.root/'docs'/'guide.md').write_text('guide')
        (self.root/'docs'/'model.gguf').write_bytes(b'fake model')
        (self.root/'docs'/'user.sqlite3').write_bytes(b'fake private database')
        (self.root/'docs'/'.env').write_text('private')
        (self.root/'frontend'/'node_modules').mkdir()
        (self.root/'frontend'/'node_modules'/'module.js').write_text('dependency')

    def tearDown(self):
        self.temp.cleanup()

    def test_repeatable_and_allowlisted(self):
        first=self.base/'first.zip';second=self.base/'second.zip'
        self.assertEqual(build(self.root,first),build(self.root,second))
        self.assertEqual(first.read_bytes(),second.read_bytes())
        with zipfile.ZipFile(first) as archive:
            names=archive.namelist()
            self.assertIn('RepoLens-AI/frontend/dist/index.html',names)
            self.assertIn('RepoLens-AI/docs/guide.md',names)
            self.assertFalse(any('gguf' in x or 'sqlite3' in x or '.env' in x or 'node_modules' in x for x in names))
            self.assertIsNone(archive.testzip())

    def test_refuse_nonzip_or_missing_ui(self):
        original=(self.root/'README.md').read_bytes()
        with self.assertRaises(ValueError):
            build(self.root,self.root/'README.md')
        self.assertEqual((self.root/'README.md').read_bytes(),original)
        (self.root/'frontend'/'dist'/'index.html').unlink()
        with self.assertRaises(ValueError):
            build(self.root,self.base/'bad.zip')
        self.assertFalse((self.base/'bad.zip').exists())


if __name__=='__main__':
    unittest.main()
