from __future__ import annotations

import argparse
import sys

from .core import PROFILES, compress_pdf, default_output_path, human_size


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Compress PDF files.")
    parser.add_argument("input", help="Input PDF path.")
    parser.add_argument(
        "-o",
        "--output",
        help="Output PDF path. Defaults to <input>_compressed.pdf.",
    )
    parser.add_argument(
        "--profile",
        choices=sorted(PROFILES),
        default="ebook",
        help="Compression profile.",
    )
    parser.add_argument(
        "--target-mb",
        type=float,
        help="Try to produce a file below this decimal MB size.",
    )
    parser.add_argument(
        "--backend",
        choices=["auto", "ghostscript", "python"],
        default="auto",
        help="Compression backend.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    output = args.output or default_output_path(args.input)

    try:
        result = compress_pdf(
            args.input,
            output,
            profile=args.profile,
            target_mb=args.target_mb,
            backend=args.backend,
            log=print,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print()
    print(f"Input:  {result.input_path}")
    print(f"Output: {result.output_path}")
    print(f"Backend: {result.backend}")
    print(f"Original:   {human_size(result.original_bytes)}")
    print(f"Compressed: {human_size(result.compressed_bytes)}")
    print(f"Ratio:      {result.ratio:.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

