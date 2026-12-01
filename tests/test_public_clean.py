"""The tracked text files hold no local user paths, no pointers to private design documents and no mentions of the project that
inspired MooBox LM outside the credits and the code that imports its data."""
import fnmatch
import re
import subprocess
import unittest
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
SELF = "tests/test_public_clean.py"

FORBIDDEN = {
    "build notes": re.compile(r"clean[\s-]?room", re.I),
    # A user folder in a path; the placeholder users of the tests (a, u, sampleuser) are fine.
    "local path": re.compile(r"(?:\b[A-Za-z]:[\\/]{1,2}|(?<![\w:])/)Users[\\/]{1,2}(?!(?:a|u|sampleuser)\b)\w|\b[A-Za-z]:[\\/]+Dev[\\/]|k[o]etje", re.I),
    "private spec": re.compile(r"\bspecs/|\bspecs? \d{1,2}\b|\bS\d{1,2} \d+\.\d+|§", re.I),
}
ORIGINAL = re.compile(r"willmiao|lora[ _-]?manager", re.I)
# The credit line may stand anywhere; the files below may name the original project for the credits or to import its data.
CREDIT = "MooBox LM was inspired by ComfyUI-Lora-Manager by willmiao."
ALLOWED = [
    "ui/src/config/credits.ts",           # the About dialog's credit
    "ui/tests/rail.test.ts",              # tests that credit
    "ui/dist/assets/credits-*.js",        # its build
    "manager/core/legacy.py",             # imports the settings and usage of a previous installation
    "tests/test_manager_legacy.py",
    "migrate_workflow.py",                # converts saved workflows that use the older loader nodes
    "tests/test_logic.py",
    "image_metadata.py",                  # reads the prompt and LoRAs of those loader nodes for Save Image metadata
    "tests/test_save_image.py",
]


def tracked() -> tuple[dict[str, str], list[str]]:
    """The text of every tracked text file, and the source files that hold a NUL byte (they would be skipped as binary)."""
    names = subprocess.run(["git", "ls-files", "-z"], cwd=PACK, capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    texts, broken = {}, []
    for name in filter(None, names):
        path = PACK / name
        if name == SELF or not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" not in data[:8192]:
            texts[name] = data.decode("utf-8", errors="replace")
        elif name.endswith((".py", ".js", ".mjs", ".cjs", ".ts", ".vue", ".json", ".md", ".css", ".html")):
            broken.append(name)
    return texts, broken


class PublicClean(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.texts, cls.broken = tracked()

    def hits(self, pattern, allowed=()) -> list[str]:
        found = []
        for name, text in self.texts.items():
            if any(fnmatch.fnmatch(name, glob) for glob in allowed) or not pattern.search(text):
                continue
            for number, line in enumerate(text.splitlines(), 1):
                if pattern.search(line.replace(CREDIT, "")):
                    found.append(f"{name}:{number}: {line.strip()[:120]}")
        return found

    def test_scans_the_tracked_files(self):
        self.assertIn("README.md", self.texts)
        self.assertGreater(len(self.texts), 100)
        self.assertEqual(self.broken, [], "source files with a NUL byte")

    def test_no_build_notes_local_paths_or_spec_pointers(self):
        for kind, pattern in FORBIDDEN.items():
            with self.subTest(kind):
                self.assertEqual(self.hits(pattern), [])

    def test_original_project_only_in_the_credits_and_the_import_code(self):
        self.assertEqual(self.hits(ORIGINAL, ALLOWED), [])
        self.assertTrue(all(CREDIT in self.texts[name] for name in ("README.md", "THIRD_PARTY.md")), "the credit line is missing")

    def test_every_allowed_file_exists(self):
        for glob in ALLOWED:
            with self.subTest(glob):
                self.assertTrue(fnmatch.filter(self.texts, glob), "an allowlist entry that matches no file can go")


if __name__ == "__main__":
    unittest.main()
