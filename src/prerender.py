"""prerender.py: render the Preview audio for the cards on the setup screen, ahead of time.

    python src/prerender.py            render whatever is missing or out of date
    python src/prerender.py --force    render everything again

`python src/app.py` does this on its own before the page opens, so you only need this to do
it earlier, for example in a deploy's build step, so the first visitor never waits. The files
go in src/previews/ (override with ECHO_PREVIEW_DIR). They are named after a fingerprint of
the ECHO code and the scene, so changing either renders that preview again.
"""

import argparse

try:
    from echo import previews
except ModuleNotFoundError as exc:
    raise SystemExit(
        f"Missing package: {exc.name}. "
        "Install dependencies with: pip install -r requirements.txt"
    )

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="render every preview again")
    previews.run_cli(force=ap.parse_args().force)
