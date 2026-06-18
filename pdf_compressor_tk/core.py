from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Callable


PROFILES = {
    "screen": {
        "gs_setting": "/screen",
        "dpi": 130,
        "quality": 45,
    },
    "ebook": {
        "gs_setting": "/ebook",
        "dpi": 170,
        "quality": 58,
    },
    "printer": {
        "gs_setting": "/printer",
        "dpi": 220,
        "quality": 72,
    },
    "prepress": {
        "gs_setting": "/prepress",
        "dpi": 300,
        "quality": 82,
    },
}


@dataclass(frozen=True)
class CompressionResult:
    input_path: Path
    output_path: Path
    original_bytes: int
    compressed_bytes: int
    backend: str

    @property
    def saved_bytes(self) -> int:
        return self.original_bytes - self.compressed_bytes

    @property
    def ratio(self) -> float:
        if self.original_bytes == 0:
            return 0.0
        return self.compressed_bytes / self.original_bytes


LogFn = Callable[[str], None] | None


def human_size(num_bytes: int) -> str:
    units = ["B", "KB", "MB", "GB"]
    size = float(num_bytes)
    for unit in units:
        if size < 1024 or unit == units[-1]:
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} GB"


def default_output_path(input_path: str | Path) -> Path:
    path = Path(input_path)
    return path.with_name(f"{path.stem}_compressed{path.suffix}")


def compress_pdf(
    input_path: str | Path,
    output_path: str | Path | None = None,
    *,
    profile: str = "ebook",
    target_mb: float | None = None,
    backend: str = "auto",
    log: LogFn = None,
) -> CompressionResult:
    src = Path(input_path).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(src)
    if src.suffix.lower() != ".pdf":
        raise ValueError("Input file must be a PDF.")

    dst = Path(output_path).expanduser().resolve() if output_path else default_output_path(src)
    if dst == src:
        raise ValueError("Output path must be different from input path.")
    dst.parent.mkdir(parents=True, exist_ok=True)

    profile = profile.lower()
    if profile not in PROFILES:
        raise ValueError(f"Unknown profile: {profile}")

    original_bytes = src.stat().st_size
    target_bytes = int(target_mb * 1_000_000) if target_mb else None

    if backend not in {"auto", "ghostscript", "python"}:
        raise ValueError("backend must be auto, ghostscript, or python")

    if backend in {"auto", "ghostscript"}:
        gs = find_ghostscript()
        if gs:
            _log(log, f"Using Ghostscript: {gs}")
            try:
                _compress_with_ghostscript(src, dst, profile)
                if target_bytes and dst.stat().st_size > target_bytes:
                    _log(log, "Ghostscript output is above target; trying stronger settings.")
                    for stronger in _profiles_from_strong_to(profile):
                        _compress_with_ghostscript(src, dst, stronger)
                        if dst.stat().st_size <= target_bytes:
                            break
                return _result(src, dst, original_bytes, "ghostscript")
            except Exception:
                if backend == "ghostscript":
                    raise
                _log(log, "Ghostscript failed; falling back to Python raster backend.")
        elif backend == "ghostscript":
            raise RuntimeError("Ghostscript was not found in PATH.")

    _log(log, "Using Python raster backend.")
    _compress_with_python(src, dst, profile, target_bytes=target_bytes, log=log)
    return _result(src, dst, original_bytes, "python-raster")


def find_ghostscript() -> str | None:
    for name in ("gswin64c", "gswin32c", "gs"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _compress_with_ghostscript(src: Path, dst: Path, profile: str) -> None:
    setting = PROFILES[profile]["gs_setting"]
    cmd = [
        find_ghostscript() or "gswin64c",
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.4",
        f"-dPDFSETTINGS={setting}",
        "-dNOPAUSE",
        "-dQUIET",
        "-dBATCH",
        f"-sOutputFile={str(dst)}",
        str(src),
    ]
    subprocess.run(cmd, check=True)


def _compress_with_python(
    src: Path,
    dst: Path,
    profile: str,
    *,
    target_bytes: int | None,
    log: LogFn,
) -> None:
    try:
        import fitz
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError(
            "Python backend requires PyMuPDF and Pillow. Run: python -m pip install -r requirements.txt"
        ) from exc

    start = PROFILES[profile]
    attempts = [(start["dpi"], start["quality"])]
    if target_bytes:
        attempts.extend(
            [
                (190, 58),
                (170, 54),
                (150, 50),
                (130, 45),
                (110, 40),
                (95, 35),
            ]
        )

    seen: set[tuple[int, int]] = set()
    best_tmp: Path | None = None
    best_size: int | None = None

    with tempfile.TemporaryDirectory(prefix="pdf_compress_") as temp_dir:
        temp_root = Path(temp_dir)
        for dpi, quality in attempts:
            if (dpi, quality) in seen:
                continue
            seen.add((dpi, quality))

            candidate = temp_root / f"candidate_{dpi}_{quality}.pdf"
            _log(log, f"Rendering at {dpi} DPI, JPEG quality {quality}.")
            _raster_rebuild_pdf(src, candidate, dpi=dpi, quality=quality, fitz=fitz, Image=Image)

            size = candidate.stat().st_size
            _log(log, f"Candidate size: {human_size(size)}")
            if best_size is None or size < best_size:
                best_size = size
                best_tmp = candidate
            if target_bytes and size <= target_bytes:
                shutil.copyfile(candidate, dst)
                return

        if best_tmp is None:
            raise RuntimeError("Compression did not produce an output PDF.")
        shutil.copyfile(best_tmp, dst)


def _raster_rebuild_pdf(src: Path, dst: Path, *, dpi: int, quality: int, fitz, Image) -> None:
    source_pdf = fitz.open(src)
    output_pdf = fitz.open()
    zoom = dpi / 72
    matrix = fitz.Matrix(zoom, zoom)

    try:
        for page in source_pdf:
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as image_file:
                image_path = Path(image_file.name)
            try:
                image.save(
                    image_path,
                    "JPEG",
                    quality=quality,
                    optimize=True,
                    progressive=True,
                    subsampling=2,
                    dpi=(dpi, dpi),
                )

                rect = page.rect
                new_page = output_pdf.new_page(width=rect.width, height=rect.height)
                new_page.insert_image(new_page.rect, filename=str(image_path))
            finally:
                image_path.unlink(missing_ok=True)

        output_pdf.save(dst, deflate=True, garbage=4, clean=True)
    finally:
        output_pdf.close()
        source_pdf.close()


def _result(src: Path, dst: Path, original_bytes: int, backend: str) -> CompressionResult:
    return CompressionResult(
        input_path=src,
        output_path=dst,
        original_bytes=original_bytes,
        compressed_bytes=dst.stat().st_size,
        backend=backend,
    )


def _profiles_from_strong_to(profile: str) -> list[str]:
    order = ["screen", "ebook", "printer", "prepress"]
    index = order.index(profile)
    return list(reversed(order[: index + 1]))


def _log(log: LogFn, message: str) -> None:
    if log:
        log(message)

