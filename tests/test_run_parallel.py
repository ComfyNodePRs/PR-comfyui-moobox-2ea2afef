"""The --changed selector of run_parallel.py: changed paths in, test plan out. Small made-up test and manager sources, no git."""
import unittest

from run_parallel import EVERY_CHANGE, ROOT_MODULES, SHARED, Plan, select, sources

TESTS = {
    "library_support": "import json\n",
    "sync_support": "from library_support import fixture\nfrom manager.devserver import make_app\n",
    "route_coverage": "ROOT = 1\n",
    "test_manager_sync": "from sync_support import SyncCase\n",
    "test_manager_sync_bulk": "from sync_support import SyncCase\n",
    "test_manager_detail": "from library_support import fixture\nfrom manager.core.previews import save\n",
    "test_manager_route_coverage": "from route_coverage import ROOT\n",
    "test_manager_archive": "x = 1\n",
    "test_manager_routes": "x = 1\n",
    "test_manager_stats_other": "from manager.core import natural, stats\n",
    "test_logic": "import logic\n",
}
CODE = {
    "manager/core/sync.py": "from .previews import save\nfrom . import merge\n",
    "manager/core/previews.py": "import os\n",
    "manager/core/merge.py": "import os\n",
    "manager/core/lonely.py": "import os\n",
    "manager/core/service.py": "from .lonely import x\n",
    "manager/core/stats.py": "import os\n",
    "manager/core/natural.py": "import os\n",
    "manager/http/sync_routes.py": "from ..core.sync import SyncService\n",
}


# Every non-empty plan also runs the text scan of the tracked files.
ONLY = {EVERY_CHANGE}
EVERY = f"every change -> {EVERY_CHANGE}"


def plan(*paths):
    return select(list(paths), TESTS, CODE)


class Select(unittest.TestCase):
    def assertFull(self, result: Plan):
        self.assertIsNone(result.python)
        self.assertTrue(result.js and result.typecheck and result.dist_check)
        self.assertEqual(result.vitest, ["*"])
        self.assertIn("full suite", result.reasons[0])

    def test_no_changes_run_nothing(self):
        result = plan()
        self.assertEqual((result.python, result.js, result.vitest, result.typecheck, result.dist_check, result.reasons), (set(), False, [], False, False, []))

    def test_docs_only_run_nothing(self):
        result = plan("docs/verify-in-comfyui.md", "ui/README.md")
        self.assertEqual((result.python, result.js, result.vitest), (ONLY, False, []))
        self.assertEqual(result.reasons, ["docs only, no tests: docs/verify-in-comfyui.md, ui/README.md", EVERY])

    def test_readme_and_its_sources_run_the_readme_check(self):
        result = plan("README.md")
        self.assertEqual((result.python, result.js, result.vitest), ({"test_readme_sync"} | ONLY, False, []))
        self.assertEqual(result.reasons, ["README with generated parts -> test_readme_sync: README.md", EVERY])
        for path in ("scripts/update_readme.py", "compare.py", "save_image.py", "ui/src/router.ts", "ui/src/config/libraries.ts", "ui/src/i18n/libraryMessages.ts"):
            with self.subTest(path):
                self.assertIn("test_readme_sync", plan(path).python)
        for path in ("nodes.py", "logic.py", "__init__.py", "package.json", "ui/package.json"):
            with self.subTest(path):
                self.assertFull(plan(path))

    def test_every_shared_file_runs_everything(self):
        for path in sorted(SHARED) + ["tests/manager/fixtures/library/tree.json", "ui/scripts/source-hash.cjs"]:
            with self.subTest(path):
                self.assertFull(plan(path))

    def test_one_shared_file_among_others_runs_everything(self):
        result = plan("README.md", "manager/core/sync.py", "manager/core/db.py")
        self.assertFull(result)
        self.assertEqual(result.reasons, ["full suite (shared file or no rule places it): manager/core/db.py"])

    def test_unknown_files_run_everything(self):
        for path in ("example_workflows/basic.json", "tests/format_cases.json", "new_node.py", ".gitignore", "manager/core/nested/deep.py"):
            with self.subTest(path):
                self.assertFull(plan(path))

    def test_manager_file_runs_named_tests_and_tests_of_its_importers(self):
        self.assertEqual(plan("manager/core/sync.py").python, {"test_manager_sync", "test_manager_sync_bulk"} | ONLY)
        # previews: imported by a test directly and by sync.py, and through sync_routes.py nothing more
        self.assertEqual(plan("manager/core/previews.py").python, {"test_manager_detail", "test_manager_sync", "test_manager_sync_bulk"} | ONLY)
        self.assertEqual(plan("manager/core/merge.py").python, {"test_manager_sync", "test_manager_sync_bulk"} | ONLY)
        self.assertEqual(plan("manager/http/sync_routes.py").python, {"test_manager_sync", "test_manager_sync_bulk"} | ONLY)
        self.assertEqual(plan("manager/core/stats.py").python, {"test_manager_stats_other"} | ONLY)
        self.assertEqual(plan("manager/core/natural.py").python, {"test_manager_stats_other"} | ONLY)

    def test_manager_file_no_test_reaches_runs_everything(self):
        # lonely.py is imported only by a shared hub, which the chain does not follow
        self.assertFull(plan("manager/core/lonely.py"))

    def test_python_plan_has_no_ui_steps(self):
        result = plan("manager/core/sync.py")
        self.assertEqual((result.js, result.vitest, result.typecheck, result.dist_check), (False, [], False, False))
        self.assertEqual(result.reasons, ["manager code -> test_manager_sync, test_manager_sync_bulk: manager/core/sync.py", EVERY])

    def test_test_modules_and_helpers(self):
        self.assertEqual(plan("tests/test_logic.py").python, {"test_logic"} | ONLY)
        self.assertEqual(plan("tests/sync_support.py").python, {"test_manager_sync", "test_manager_sync_bulk"} | ONLY)
        self.assertEqual(plan("tests/library_support.py").python, {"test_manager_sync", "test_manager_sync_bulk", "test_manager_detail"} | ONLY)
        self.assertFull(plan("tests/unused_support.py"))

    def test_javascript(self):
        result = plan("tests/seeds.test.mjs")
        self.assertEqual((result.js, result.python), (True, ONLY))
        result = plan("web/seeds.js")
        self.assertTrue(result.js)
        self.assertEqual(result.python, {"test_manager_route_coverage"} | ONLY, "route_coverage reads web/")

    def test_ui_styles_and_text_only(self):
        result = plan("ui/src/styles/app.css", "ui/src/i18n/en.ts")
        self.assertEqual((result.python, result.js), ({"test_readme_sync"} | ONLY, False), "the README's page names come from ui/src/i18n/")
        self.assertEqual(result.vitest, ["src/i18n/en.ts", "src/styles/app.css"])
        self.assertTrue(result.typecheck and result.dist_check)
        self.assertTrue(result.reasons[0].startswith("ui styles or text: vitest related, typecheck, ui/dist source-hash check"))

    def test_ui_components(self):
        result = plan("ui/src/components/Grid.vue")
        self.assertEqual((result.python, result.vitest, result.typecheck, result.dist_check), (ONLY, ["src/components/Grid.vue"], True, True))
        self.assertTrue(result.reasons[0].startswith("ui code:"))

    def test_ui_files_read_by_python_tests(self):
        self.assertEqual(plan("ui/src/api/client.ts").python, {"test_manager_route_coverage"} | ONLY)
        self.assertEqual(plan("ui/src/i18n/b2bMessages.ts").python, {"test_manager_archive", "test_readme_sync"} | ONLY)
        result = plan("ui/dist/index.html")
        self.assertEqual((result.python, result.dist_check, result.vitest), ({"test_manager_routes"} | ONLY, True, []))

    def test_ui_tests(self):
        result = plan("ui/tests/grid.test.ts")
        self.assertEqual((result.vitest, result.typecheck, result.dist_check, result.python), (["tests/grid.test.ts"], True, False, ONLY))
        self.assertFull(plan("ui/tests/setup.ts"))

    def test_node_files_outside_the_shared_set(self):
        for path, modules in ROOT_MODULES.items():
            self.assertEqual(plan(path).python, set(modules) | ONLY)

    def test_plan_for_the_real_pack(self):
        # Every manager module reaches at least one test or falls back to the full suite; none raises.
        tests, code = sources()
        for path in code:
            with self.subTest(path):
                result = select([path], tests, code)
                self.assertTrue(result.python is None or result.python, result.reasons)
        self.assertIn("test_manager_sync", select(["manager/core/sync.py"], tests, code).python)


if __name__ == "__main__":
    unittest.main()
