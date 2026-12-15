import tempfile
import unittest
from pathlib import Path

from extractors.file_handler import FileHandler


class TestFileHandler(unittest.TestCase):
    def test_validates_existing_supported_file(self):
        handler = FileHandler("sample.pdf")
        self.assertTrue(handler.validate_files())
        self.assertEqual(handler.get_file_name(), "sample.pdf")
        self.assertEqual(handler.get_file_extension(), ".pdf")
        self.assertGreater(handler.get_file_size(), 0)

    def test_missing_and_unsupported_raise(self):
        with self.assertRaises(FileNotFoundError):
            FileHandler("does_not_exist_12345.pdf").validate_files()

        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "archive.bin"
            bad.write_bytes(b"\x00\x01\x02")
            with self.assertRaises(ValueError):
                FileHandler(bad).validate_files()

    def test_provenance_sha256_and_magic_signature(self):
        prov = FileHandler("sample.pdf").build_provenance()
        self.assertEqual(len(prov.sha256), 64)
        self.assertEqual(prov.detected_mime, "application/pdf")
        self.assertTrue(prov.signature_match)

    def test_detects_spoofed_extension_signature(self):
        with tempfile.TemporaryDirectory() as tmp:
            spoofed = Path(tmp) / "fake.png"
            spoofed.write_bytes(b"%PDF-1.4\n%fake")
            mime, match = FileHandler(spoofed).detect_mime_signature()
            self.assertEqual(mime, "application/pdf")
            self.assertFalse(match)


if __name__ == "__main__":
    unittest.main()
