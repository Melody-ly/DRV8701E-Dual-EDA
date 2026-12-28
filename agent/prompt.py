"""Materialize an input for Codex without submitting it to a service."""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def compose(brief):
    return "\n\n".join([
        (HERE / "extract.txt").read_text(encoding="utf-8").strip(),
        (HERE / "contract.json").read_text(encoding="utf-8").strip(),
        "电气需求原文\n" + brief.strip()
    ]) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", type=Path, help="UTF-8 plain text containing the electrical brief")
    args = parser.parse_args()
    body = args.brief.read_text(encoding="utf-8-sig")
    sys.stdout.buffer.write(compose(body).encode("utf-8"))


if __name__ == "__main__":
    main()
