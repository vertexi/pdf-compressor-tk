# PDF Compressor Tk

A small Windows-friendly PDF compression tool with both a command-line interface and a Tkinter GUI.

## Features

- Compress a single PDF from the command line.
- Use a simple Tkinter UI to select input/output files.
- Prefer Ghostscript when it is installed.
- Fall back to a Python raster backend based on PyMuPDF and Pillow.
- Optionally search for a size under a target MB value.

## Install

Python 3.10+ is recommended.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Ghostscript is optional but recommended for mixed text/image PDFs. If Ghostscript is installed, the tool will use it automatically.

## GUI

```powershell
python app.py
```

## CLI

```powershell
python -m pdf_compressor_tk "input.pdf" -o "input_compressed.pdf" --profile ebook
```

Compress below a target size, for example 3 MB:

```powershell
python -m pdf_compressor_tk "input.pdf" -o "input_under_3mb.pdf" --target-mb 3
```

## Profiles

- `screen`: smallest file, lower visual quality.
- `ebook`: balanced default.
- `printer`: higher visual quality.
- `prepress`: highest quality, usually larger.

## Notes

The Python fallback rasterizes each page before rebuilding the PDF. This is useful for scanned/image PDFs, but it makes selectable text non-selectable. Use Ghostscript for better preservation of text PDFs.

