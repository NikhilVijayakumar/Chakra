"""Build the Naradasutra placeholder for Chakra.

    python chakra-build.py --env dev|pre|prp|pro --out <folder>

Naradasutra has no code yet. This writes a tiny static page ("coming soon") and its About files, so Karma can list
the tile and access can be granted in advance. Replace this entry in variants/karma/apps.json with the real app's
build script when it exists.
"""
import argparse
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Naradasutra</title>
<meta name="color-scheme" content="light dark">
<style>
  body { font-family: system-ui, sans-serif; display: grid; place-items: center; min-height: 100vh; margin: 0; }
  main { text-align: center; padding: 2rem; }
  h1 { font-weight: 600; margin: 0 0 .5rem; }
  p { margin: .25rem 0; opacity: .75; }
</style>
</head>
<body>
<main>
  <h1>Naradasutra</h1>
  <p>Coming soon</p>
  <p lang="hi">जल्द आ रहा है</p>
  <p lang="ml">ഉടൻ വരുന്നു</p>
</main>
</body>
</html>
"""

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--env", required=True, choices=["dev", "pre", "prp", "pro"])
ap.add_argument("--out", required=True, type=Path)
a = ap.parse_args()
out = a.out.resolve()
out.mkdir(parents=True, exist_ok=True)
(out / "index.html").write_text(PAGE, encoding="utf-8")
shutil.copytree(HERE / "about", out / "about", dirs_exist_ok=True)
if not (out / "index.html").is_file():
    sys.exit(f"build produced no index.html in {out}")
print(f"built naradasutra placeholder ({a.env}) into {out}")
