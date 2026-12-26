"""need.js: a page script loaded on first use, once, and again after a failure."""

import json
import shutil
import subprocess

import pytest

from abdoh_core.web import SHARED_WEB_DIR

SCRIPT = """
const made = [];
global.document = { createElement: () => ({ remove() {} }), head: { append: (s) => made.push(s) } };
const need = (0, eval)(require("fs").readFileSync(process.argv[1], "utf8") + "; need");
(async () => {
  const a = need("x.js"), b = need("x.js");
  const same = a === b && made.length === 1;
  made[0].onload(); await a;
  const bad = need("y.js"); made[1].onerror();
  const failed = await bad.then(() => false, () => true);
  const again = need("y.js"); made[2].onload(); await again;
  console.log(JSON.stringify({ same, failed, made: made.map((s) => s.src) }));
})();
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js isn't installed")
def test_a_script_loads_once_and_again_after_a_failure():
    done = subprocess.run(
        ["node", "-e", SCRIPT, str(SHARED_WEB_DIR / "need.js")],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    said = json.loads(done.stdout)
    assert said == {"same": True, "failed": True, "made": ["x.js", "y.js", "y.js"]}
