"""Terminal version, handy for testing.

  python cli.py index https://github.com/pallets/flask
  python cli.py ask pallets/flask "where is routing handled?"
"""
import sys

from repochat import rag
from repochat.indexer import index_repo


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    cmd = sys.argv[1]
    if cmd == "index":
        index_repo(sys.argv[2], progress=lambda s, d, t: print(f"  {s}: {d}/{t}"))
    elif cmd == "ask":
        res = rag.answer(sys.argv[2], " ".join(sys.argv[3:]))
        print(res["raw"], "\n\nSources:")
        for s in res["sources"]:
            if s["cited"]:
                print(f"  [S{s['n']}] {s['label']}  {s['url']}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
