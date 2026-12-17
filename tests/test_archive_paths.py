import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1] / "scripts/offline_archive/archive-paths"
SCRIPT = """
import plugin from %s;
const [root, calls] = JSON.parse(process.argv[1]);
let handler, options;
plugin.register({
  pluginConfig: {archiveRoot: root},
  config: {memory: {search: {extraPaths: [{path: root + "/core"}, root + "/maps/california"]}}},
  on: (name, fn, opts) => { if (name === "before_tool_call") { handler = fn; options = opts; } },
});
const out = calls.map((params) => handler({toolName: "memory_get", params})?.params ?? null);
console.log(JSON.stringify({matcher: options.matcher, out}));
"""


@unittest.skipUnless(shutil.which("node") and os.name == "posix", "needs node on Linux")
class ArchivePathTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "archive"
        for name in ("core/food/guide.md", "core/food/data.json", "maps/california/README.md",
                     "maps/other/README.md", "software/notes.md"):
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text("text", encoding="utf-8")
        (self.root / "core/link.md").symlink_to(self.root / "software/notes.md")
        (self.root / "core/linked").symlink_to(self.root / "software")

    def call(self, *calls):
        script = SCRIPT % json.dumps((PLUGIN / "index.js").as_uri())
        run = subprocess.run(["node", "--input-type=module", "-e", script,
                              json.dumps([str(self.root), calls])],
                             capture_output=True, text=True, check=True)
        return json.loads(run.stdout)

    def test_completes_the_forms_models_send(self):
        names = ["core/food/guide.md", "./core/food/guide.md", "/archive/core/food/guide.md",
                 "../../../../core/food/guide.md", "memory/../../../../core/food/guide.md"]
        result = self.call(*[{"path": name, "from": 3, "lines": 9} for name in names])
        want = {"path": str(self.root / "core/food/guide.md"), "from": 3, "lines": 9}
        self.assertEqual(result["out"], [want] * len(names))
        self.assertEqual(result["matcher"], ["memory_get"])
        self.assertEqual(self.call({"path": "maps/california/README.md"})["out"],
                         [{"path": str(self.root / "maps/california/README.md")}])

    def test_leaves_everything_else_alone(self):
        names = ["core/food/missing.md", "core/food/data.json", "maps/other/README.md",
                 "software/notes.md", "core/../software/notes.md", "core/link.md",
                 "core/linked/notes.md", "/etc/passwd", "/etc/notes.md", "memory/today.md",
                 "MEMORY.md", "core//food/guide.md", "", None, 5]
        result = self.call(*[{"path": name} for name in names], {})
        self.assertEqual(result["out"], [None] * (len(names) + 1))


if __name__ == "__main__":
    unittest.main()
