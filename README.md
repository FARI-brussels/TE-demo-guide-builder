# Demo Guide Builder

This tool generates the "Demo tour - Train the trainer" guide by fetching content from the FARI CMS (Directus), assembling a Markdown document, downloading referenced assets (images/logos/SDGs), and exporting to PDF via Pandoc.

- Input: Directus endpoints at `https://fari-cms.directus.app`
- Output:
  - `build/demo_guide.md`
  - `build/assets/` (downloaded images)
  - `build/demo_guide.pdf` (if PDF generation is enabled)

## Features
- Pulls guide metadata (title, introduction, demo tours section) and all published demos
- English-only content for demo details (description, research, technology, research implementation, demonstrator)
- Includes: name, research head, research lead, additional resources, image, logos (with names), SDG images
- Downloads assets and converts WEBP to PNG; attempts SVG to PNG when possible
- Auto-detects available PDF engines (xelatex, lualatex, pdflatex, or wkhtmltopdf)
- Useful CLI flags with verbose logging and graceful fallbacks

## Quickstart

```bash
cd TE-demo-guide-builder
python3 demo_guide_builder.py --verbose --skip-pdf  # build Markdown + assets only
# When dependencies are ready:
python3 demo_guide_builder.py --verbose            # also generate PDF
```

Generated files will be in `TE-demo-guide-builder/build/`.

## CLI

```bash
python3 demo_guide_builder.py [--base-url URL] [--output-dir PATH] [--lang en] \
  [--skip-pdf] [--pandoc-path PATH] [--verbose]
```

- `--base-url`: CMS base URL (default: `https://fari-cms.directus.app`)
- `--output-dir`: Output directory (default: `./build`)
- `--lang`: Language (currently only `en` is supported)
- `--skip-pdf`: Skip PDF generation (still writes Markdown and downloads assets)
- `--pandoc-path`: Path to `pandoc` (auto-detected if available)
- `--verbose`: More logging

## How it works (architecture)
- Fetches guide metadata from `/items/demo_guide`
- Paginates through `/items/demos` (published only) with expanded fields
- Normalizes English translations and core fields per demo
- Downloads assets from `/assets/<file_id>` into `build/assets/`
- Attempts format conversions:
  - WEBP → PNG via Pillow (or `dwebp` if available)
  - SVG → PNG via CairoSVG (or `rsvg-convert` if available)
- Assembles Markdown with relative links to `assets/`
- Exports to PDF with pandoc, auto-selecting the best available PDF engine

## Dependencies

### Python
- Python 3.9+
- Packages: `requests`, `pillow` (installed via pip)
- Optional for SVG conversion: `cairosvg`

Install:
```bash
python3 -m pip install -U requests pillow cairosvg
```

If you cannot install `cairosvg`, you can use the system tool `rsvg-convert` (see below).

### System tools
- Pandoc (required for PDF output)
- One PDF engine:
  - xelatex (preferred), or
  - lualatex, or
  - pdflatex, or
  - wkhtmltopdf (fallback if LaTeX is not available)
- Image helpers (optional but recommended):
  - `librsvg2-bin` (provides `rsvg-convert`) for SVG → PNG
  - `webp` (provides `dwebp`) as a fallback for WEBP → PNG (Pillow usually suffices)

## Install on Linux (Debian/Ubuntu)

```bash
# Core
sudo apt update
sudo apt install -y python3 python3-pip pandoc

# LaTeX engines and fonts (choose one of the options below)
# Option A: Full XeLaTeX stack (best Unicode/font support)
sudo apt install -y texlive-xetex texlive-latex-recommended texlive-fonts-recommended texlive-latex-extra

# Option B: LuaLaTeX
sudo apt install -y texlive-luatex texlive-latex-recommended texlive-fonts-recommended texlive-latex-extra

# Option C: PDFLaTeX (basic)
sudo apt install -y texlive texlive-latex-recommended texlive-fonts-recommended texlive-latex-extra

# Option D: wkhtmltopdf (fallback when LaTeX is not available)
sudo apt install -y wkhtmltopdf

# Image conversion helpers (recommended for SVG/WEBP)
sudo apt install -y librsvg2-bin webp

# Python packages
python3 -m pip install -U requests pillow cairosvg
```

## Install on macOS (Homebrew)

```bash
# Homebrew
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Core
brew install python pandoc

# LaTeX engines (choose one)
# Option A: MacTeX (full, large download)
brew install --cask mactex
# After install, you may need to add TeX Live binaries to PATH, e.g.:
# export PATH="/Library/TeX/texbin:$PATH"

# Option B: BasicTeX (smaller); you may need to add packages later with tlmgr
brew install --cask basictex
# Then:
# sudo tlmgr update --self
# sudo tlmgr install lm xetex xetex-def fontspec geometry latexmk

# wkhtmltopdf (fallback)
brew install wkhtmltopdf

# Image helpers
brew install librsvg webp

# Python packages
python3 -m pip install -U requests pillow cairosvg
```

## Troubleshooting

- Pandoc not found:
  - Install pandoc and ensure it’s on PATH. Verify with `pandoc --version`.

- XeLaTeX/LuaLaTeX/PDFLaTeX not found:
  - Install a TeX distribution. Verify with `xelatex --version` or `lualatex --version`.

- Fonts missing (e.g., `lmroman10-regular` not loadable):
  - Install `texlive-fonts-recommended` (Linux) or ensure the TeX distribution has Latin Modern fonts. For TeX Live: `tlmgr install lm`.

- SVG images do not render in PDF:
  - Install `cairosvg` (`pip install cairosvg`) or `librsvg2-bin` (`rsvg-convert`). The script attempts conversion to PNG.

- WEBP images do not render:
  - Ensure `Pillow` is installed. If it still fails, install `webp` to get `dwebp`.

- PDF still fails on LaTeX engine:
  - Use wkhtmltopdf as a fallback: install `wkhtmltopdf`. The script auto-detects and will use it if LaTeX is unavailable.

- Images missing in PDF:
  - The script sets `--resource-path` to the output folder. Ensure you run pandoc from the script or include `--resource-path ./build` manually if running pandoc yourself.

## Development notes
- Code location: `demo_guide_builder.py`
- Build artifacts: `build/`
- The script is idempotent for downloads; it skips assets that already exist.
- Markdown anchors are generated from demo names for a simple TOC.

## Manual pandoc example

```bash
pandoc build/demo_guide.md -o build/demo_guide.pdf \
  --from=gfm \
  --pdf-engine=xelatex \
  --resource-path build \
  -V geometry:margin=1in
```

If `xelatex` is not installed, try `--pdf-engine=lualatex` or `--pdf-engine=pdflatex`. If LaTeX engines are unavailable, use `wkhtmltopdf` (less precise layout) with `--pdf-engine=wkhtmltopdf`. 