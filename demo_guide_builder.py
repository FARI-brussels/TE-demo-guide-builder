#!/usr/bin/env python3

import argparse
import json
import os
import sys
import textwrap
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests


DEFAULT_BASE_URL = "https://fari-cms.directus.app"
DEMO_GUIDE_ENDPOINT = "/items/demo_guide"
DEMOS_ENDPOINT = "/items/demos"
FILES_ENDPOINT = "/files"
ASSETS_ENDPOINT = "/assets"  # /assets/<file_id>

REQUEST_TIMEOUT_S = 30
PAGE_SIZE = 100

# Footer logos provided by user (Directus file IDs)
FOOTER_LOGO_IDS = [
    "e07663a1-9c8c-4de1-831f-90936871a360",
    "04942aff-035f-49c1-864a-7a6eced99259",
]


@dataclass
class FileAsset:
    file_id: str
    title: Optional[str] = None
    filename_download: Optional[str] = None
    type: Optional[str] = None

    def best_name(self) -> str:
        if self.title:
            return self.title
        if self.filename_download:
            return self.filename_download
        return self.file_id


@dataclass
class DemoTranslation:
    language: str
    title: Optional[str]
    description: Optional[str]
    topic: Optional[str]
    app_url: Optional[str]
    technology: Optional[str]
    research_implementation: Optional[str]
    demonstrator: Optional[str]
    research: Optional[str]
    troubleshooting: Optional[str]


@dataclass
class Demo:
    id: int
    name: Optional[str]
    slug: Optional[str]
    research_head: Optional[str]
    research_lead: Optional[str]
    additional_resources: List[str] = field(default_factory=list)
    repositories: List[str] = field(default_factory=list)
    image: Optional[FileAsset] = None
    banner: Optional[FileAsset] = None
    logos: List[FileAsset] = field(default_factory=list)
    sdg_images: List[FileAsset] = field(default_factory=list)
    translation_en: Optional[DemoTranslation] = None
    

class CMSClient:
    def __init__(self, base_url: str, verbose: bool = False):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.verbose = verbose

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        if self.verbose:
            print(f"GET {url} params={params}")
        r = self.session.get(url, params=params, timeout=REQUEST_TIMEOUT_S)
        r.raise_for_status()
        return r.json()

    def get_demo_guide(self) -> Dict[str, Any]:
        data = self._get(DEMO_GUIDE_ENDPOINT)
        # Directus returns { "data": { ... } }
        return data.get("data") or {}

    def list_demos(self) -> List[Dict[str, Any]]:
        # Fetch all published demos with expanded nested fields
        # We ask for broad fields and filter in code for robustness across schema changes
        fields = [
            "id",
            "status",
            "name",
            "slug",
            "research_head",
            "research_lead",
            "additional_ressources",
            "repositories",
            "image.id",
            "image.title",
            "image.filename_download",
            "image.type",
            "banner.id",
            "banner.title",
            "banner.filename_download",
            "banner.type",
            "video.id",
            "logos.directus_files_id",
            "sdg_images.directus_files_id",
            # translations object contains multiple languages; we'll filter in code
            "translations.languages_code",
            "translations.title",
            "translations.description",
            "translations.topic",
            "translations.app_url",
            "translations.technology",
            "translations.research_implementation",
            "translations.demonstrator",
            "translations.research",
            "translations.troubleshooting",
        ]

        demos: List[Dict[str, Any]] = []
        offset = 0
        while True:
            params = {
                "filter[status][_eq]": "published",
                "limit": PAGE_SIZE,
                "offset": offset,
                "fields": ",".join(fields),
                "sort": "id",
            }
            page = self._get(DEMOS_ENDPOINT, params=params).get("data") or []
            demos.extend(page)
            if len(page) < PAGE_SIZE:
                break
            offset += PAGE_SIZE
        return demos

    def get_file_metadata(self, file_id: str) -> Optional[FileAsset]:
        if not file_id:
            return None
        path = f"{FILES_ENDPOINT}/{file_id}"
        try:
            data = self._get(path).get("data") or {}
            return FileAsset(
                file_id=file_id,
                title=data.get("title"),
                filename_download=data.get("filename_download"),
                type=data.get("type"),
            )
        except Exception as e:
            if self.verbose:
                print(f"Warning: failed to fetch file metadata for {file_id}: {e}")
            return FileAsset(file_id=file_id)

    def download_asset(self, file_id: str, dest_path: Path) -> bool:
        # Directus assets are accessible at /assets/<id>; can add ?download&filename=<name>
        url = f"{self.base_url}{ASSETS_ENDPOINT}/{file_id}"
        if self.verbose:
            print(f"Downloading asset {file_id} -> {dest_path}")
        try:
            with self.session.get(url, stream=True, timeout=REQUEST_TIMEOUT_S) as r:
                r.raise_for_status()
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                with open(dest_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
            return True
        except Exception as e:
            print(f"Error: failed to download asset {file_id}: {e}")
            return False


def coalesce_str(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    return s if s else None


def parse_demo(raw: Dict[str, Any], client: CMSClient, file_cache: Dict[str, FileAsset]) -> Demo:
    def get_or_cache_file(fid: Optional[str]) -> Optional[FileAsset]:
        if not fid:
            return None
        if fid in file_cache:
            return file_cache[fid]
        meta = client.get_file_metadata(fid)
        if meta:
            file_cache[fid] = meta
        return meta

    image_id = (((raw or {}).get("image") or {}).get("id"))
    image_asset = get_or_cache_file(image_id)

    banner_id = (((raw or {}).get("banner") or {}).get("id"))
    banner_asset = get_or_cache_file(banner_id)

    logos_list = []
    for item in (raw.get("logos") or []):
        fid = (item or {}).get("directus_files_id")
        asset = get_or_cache_file(fid)
        if asset:
            logos_list.append(asset)

    sdg_list = []
    for item in (raw.get("sdg_images") or []):
        fid = (item or {}).get("directus_files_id")
        asset = get_or_cache_file(fid)
        if asset:
            sdg_list.append(asset)

    translation_en = None
    for t in (raw.get("translations") or []):
        if (t or {}).get("languages_code") == "en":
            translation_en = DemoTranslation(
                language="en",
                title=coalesce_str(t.get("title")),
                description=coalesce_str(t.get("description")),
                topic=coalesce_str(t.get("topic")),
                app_url=coalesce_str(t.get("app_url")),
                technology=coalesce_str(t.get("technology")),
                research_implementation=coalesce_str(t.get("research_implementation")),
                demonstrator=coalesce_str(t.get("demonstrator")),
                research=coalesce_str(t.get("research")),
                troubleshooting=coalesce_str(t.get("troubleshooting")),
            )
            break

    additional = raw.get("additional_ressources") or []
    # Normalize URLs to strings
    add_res: List[str] = []
    for url in additional:
        s = coalesce_str(url)
        if s:
            add_res.append(s)

    # Repositories (list of URLs/strings)
    repositories = raw.get("repositories") or []
    repos: List[str] = []
    for url in repositories:
        s = coalesce_str(url)
        if s:
            repos.append(s)

    return Demo(
        id=int(raw.get("id")),
        name=coalesce_str(raw.get("name")),
        slug=coalesce_str(raw.get("slug")),
        research_head=coalesce_str(raw.get("research_head")),
        research_lead=coalesce_str(raw.get("research_lead")),
        additional_resources=add_res,
        repositories=repos,
        image=image_asset,
        banner=banner_asset,
        logos=logos_list,
        sdg_images=sdg_list,
        translation_en=translation_en,
    )


def slugify(text: str) -> str:
    import re

    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9\s-]", "", text)
    text = re.sub(r"[\s-]+", "-", text)
    return text


def infer_ext(asset: Optional[FileAsset]) -> str:
    if not asset or not asset.type:
        return ""
    mapping = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/gif": ".gif",
        "image/webp": ".webp",
        "image/svg+xml": ".svg",
    }
    return mapping.get(asset.type, "")


def ensure_pandoc(pandoc_path: Optional[str] = None) -> Optional[str]:
    if pandoc_path and Path(pandoc_path).exists():
        return pandoc_path
    found = shutil.which("pandoc")
    return found


def _detect_pdf_engine() -> Optional[str]:
    # Prefer xelatex -> lualatex -> pdflatex -> wkhtmltopdf
    for exe in ("xelatex", "lualatex", "pdflatex", "wkhtmltopdf"):
        if shutil.which(exe):
            return exe
    return None


def run_pandoc(md_path: Path, pdf_path: Path, pandoc_path: Optional[str], header_includes: Optional[List[Path]] = None) -> Tuple[bool, str]:
    exe = ensure_pandoc(pandoc_path)
    if not exe:
        return False, "pandoc not found; install pandoc or pass --skip-pdf"

    pdf_engine = _detect_pdf_engine()
    if not pdf_engine:
        return False, (
            "No LaTeX engine found (xelatex/lualatex/pdflatex) and no wkhtmltopdf. "
            "Install texlive-xetex or wkhtmltopdf, or pass --skip-pdf"
        )

    # Ensure resources (images) resolve relative to the markdown location
    resource_path = str(md_path.parent)

    cmd = [
        exe,
        str(md_path),
        "-o",
        str(pdf_path),
        "--from=markdown+link_attributes+raw_tex+raw_html",
        f"--pdf-engine={pdf_engine}",
        "--resource-path",
        resource_path,
        "-V", "geometry:margin=1in",
        "-V", "mainfont:Liberation Serif",
    ]

    if header_includes:
        for hdr in header_includes:
            cmd.extend(["-H", str(hdr)])

    try:
        subprocess.run(cmd, check=True)
        return True, ""
    except subprocess.CalledProcessError as e:
        return False, f"pandoc failed: {e}"


def _convert_svg_to_png(svg_path: Path, png_path: Path, verbose: bool = False) -> bool:
    try:
        import cairosvg  # type: ignore

        if verbose:
            print(f"Converting SVG->PNG via cairosvg: {svg_path} -> {png_path}")
        cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), dpi=300)
        return True
    except Exception as e:
        if verbose:
            print(f"cairosvg failed ({e}), trying rsvg-convert if available")
        if shutil.which("rsvg-convert"):
            try:
                subprocess.run(["rsvg-convert", "-f", "png", "-o", str(png_path), str(svg_path)], check=True)
                return True
            except Exception as e2:
                if verbose:
                    print(f"rsvg-convert failed: {e2}")
        return False


def _convert_webp_to_png(webp_path: Path, png_path: Path, verbose: bool = False) -> bool:
    try:
        from PIL import Image  # type: ignore

        if verbose:
            print(f"Converting WEBP->PNG via Pillow: {webp_path} -> {png_path}")
        with Image.open(webp_path) as im:
            im.convert("RGBA").save(png_path)
        return True
    except Exception as e:
        if verbose:
            print(f"Pillow failed ({e}), trying dwebp if available")
        if shutil.which("dwebp"):
            try:
                subprocess.run(["dwebp", str(webp_path), "-o", str(png_path)], check=True)
                return True
            except Exception as e2:
                if verbose:
                    print(f"dwebp failed: {e2}")
        return False


def maybe_convert_assets(out_dir: Path, demos: List[Demo], verbose: bool = False) -> None:
    assets_dir = out_dir / "assets"
    for d in demos:
        assets_to_check: List[Optional[FileAsset]] = [d.image, d.banner] + d.logos + d.sdg_images
        for asset in assets_to_check:
            if not asset:
                continue
            ext = infer_ext(asset)
            src = assets_dir / f"{asset.file_id}{ext}"
            if not src.exists():
                continue
            if ext == ".svg":
                dst = assets_dir / f"{asset.file_id}.png"
                if not dst.exists():
                    _convert_svg_to_png(src, dst, verbose)
            if ext == ".webp":
                dst = assets_dir / f"{asset.file_id}.png"
                if not dst.exists():
                    _convert_webp_to_png(src, dst, verbose)


def resolve_asset_rel_path(asset: FileAsset, out_dir: Path, assets_dir_rel: str) -> str:
    # Prefer converted PNG if present, else original
    assets_dir = out_dir / assets_dir_rel
    png = assets_dir / f"{asset.file_id}.png"
    if png.exists():
        return f"{assets_dir_rel}/{asset.file_id}.png"
    return f"{assets_dir_rel}/{asset.file_id}{infer_ext(asset)}"


def build_markdown(
    title: str,
    introduction_md: Optional[str],
    demo_tours_md: Optional[str],
    infrastructure_md: Optional[str],
    demo_tour_program_md: Optional[str],   
    troubleshooting_md: Optional[str],
    demos: List[Demo],
    assets_dir_rel: str,
    out_dir: Path,
) -> str:
    lines: List[str] = []

    # Title
    if title:
        lines.append(f"# {title}")
        lines.append("")
    lines.append("")
    lines.append("\\tableofcontents")
    lines.append("")

    # Intro
    if introduction_md:
        lines.append(introduction_md.strip())
        lines.append("")

    # Demo tours
    if demo_tours_md:
        lines.append(demo_tours_md.strip())
        lines.append("")

    # Infrastructure
    if infrastructure_md:
        lines.append(infrastructure_md.strip())
        lines.append("")

    # Demo tour program

    if demo_tour_program_md:
        lines.append(demo_tour_program_md.strip())
        lines.append("")

    if troubleshooting_md:
        lines.append(troubleshooting_md.strip())
        lines.append("")

    # Summary (clickable TOC with page numbers via LaTeX)
    lines.append("\\newpage")

    

    for d in demos:

            # Page break for LaTeX and HTML engines
        lines.append("\\newpage")
        lines.append('<div style="page-break-before: always;"></div>')
        lines.append("")

        # Banner at top of demo if present (full width)
        if d.banner:
            banner_filename = resolve_asset_rel_path(d.banner, out_dir, assets_dir_rel)
            lines.append(f"![]({banner_filename}){{width=100%}}")
            lines.append("")

        section_name = d.name or (d.translation_en.title if d.translation_en and d.translation_en.title else f"Demo {d.id}")
        lines.append(f"## {section_name}")
        lines.append("")

        # Key fields
        if d.research_head:
            lines.append(f"- **Research head**: {d.research_head}")
        if d.research_lead:
            lines.append(f"- **Research lead**: {d.research_lead}")
        # App URL from English translation
        t = d.translation_en
        if t and t.app_url:
            lines.append(f"- **App URL**: [{t.app_url}]({t.app_url})")
        if d.repositories:
            lines.append("- **Repositories**:")
            for r in d.repositories:
                lines.append(f"  - [{r}]({r})")
        if d.additional_resources:
            lines.append("- **Additional resources**:")
            for u in d.additional_resources:
                lines.append(f"  - {u}")
        if d.logos:
            lines.append("- **Research groups and partners**:")
            lines.append("")
            logo_imgs: List[str] = []
            for lg in d.logos:
                rel = resolve_asset_rel_path(lg, out_dir, assets_dir_rel)
                logo_imgs.append(f"![]({rel}){{width=20mm height=20mm}}")
            if logo_imgs:
                lines.append("  " + " ".join(logo_imgs))
        if d.sdg_images:
            lines.append("- **SDG Images**:")
            lines.append("")
            sdg_imgs: List[str] = []
            for sdg in d.sdg_images:
                rel = resolve_asset_rel_path(sdg, out_dir, assets_dir_rel)
                sdg_imgs.append(f"![]({rel}){{width=20mm height=20mm}}")
            if sdg_imgs:
                lines.append("  " + " ".join(sdg_imgs))

        lines.append("")

        # English-only rich fields
        t = d.translation_en
        if t:
            if t.description:
                lines.append("#### Description")
                lines.append("")
                lines.append(t.description)
                lines.append("")
            if t.research:
                lines.append("#### Research")
                lines.append("")
                lines.append(t.research)
                lines.append("")
            if t.technology:
                lines.append("#### Technology")
                lines.append("")
                lines.append(t.technology)
                lines.append("")
            if t.research_implementation:
                lines.append("#### Research Implementation")
                lines.append("")
                lines.append(t.research_implementation)
                lines.append("")
            if t.demonstrator:
                lines.append("#### Demonstrator")
                lines.append("")
                lines.append(t.demonstrator)
                lines.append("")
            if t.troubleshooting:
                lines.append("#### Troubleshooting")
                lines.append("")
                lines.append(t.troubleshooting)
                lines.append("")

        lines.append("")

    return "\n".join(lines).strip() + "\n"


def build_assets(client: CMSClient, demos: List[Demo], out_dir: Path, verbose: bool = False) -> None:
    assets_dir = out_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    def download(asset: Optional[FileAsset]):
        if not asset:
            return
        # We construct a deterministic filename using id + inferred extension
        ext = infer_ext(asset)
        fname = f"{asset.file_id}{ext}"
        dest = assets_dir / fname
        if dest.exists():
            if verbose:
                print(f"Asset already exists, skipping: {dest}")
            return
        client.download_asset(asset.file_id, dest)

    for d in demos:
        download(d.image)
        download(d.banner)
        for lg in d.logos:
            download(lg)
        for sdg in d.sdg_images:
            download(sdg)

    # After download, try convert problematic formats
    maybe_convert_assets(out_dir, demos, verbose)


def ensure_additional_assets(client: CMSClient, out_dir: Path, verbose: bool = False) -> List[Path]:
    """Download and prepare footer logos; return list of local file Paths (prefer PNG)."""
    prepared: List[Path] = []
    assets_dir = out_dir / "assets"
    for fid in FOOTER_LOGO_IDS:
        meta = client.get_file_metadata(fid)
        if not meta:
            continue
        # Download if needed
        ext = infer_ext(meta)
        src = assets_dir / f"{fid}{ext}"
        if not src.exists():
            client.download_asset(fid, src)
        # Convert to PNG if possible
        dst_png = assets_dir / f"{fid}.png"
        if ext == ".svg" and not dst_png.exists():
            _convert_svg_to_png(src, dst_png, verbose)
        elif ext == ".webp" and not dst_png.exists():
            _convert_webp_to_png(src, dst_png, verbose)
        prepared.append(dst_png if dst_png.exists() else src)
    return prepared


def write_header_tex(out_dir: Path, footer_images: List[Path]) -> Optional[Path]:
    if not footer_images:
        return None
    assets_dir = out_dir / "assets"
    assets_abs = assets_dir.resolve()
    # Use up to two logos
    left = footer_images[0] if len(footer_images) >= 1 else None
    right = footer_images[1] if len(footer_images) >= 2 else None

    header_lines = [
        "\\usepackage{fancyhdr}",
        "\\usepackage{graphicx}",
        f"\\graphicspath{{{{{str(assets_abs)}/}}}}",
        "\\pagestyle{fancy}",
        "\\fancyhf{}",
        "\\renewcommand{\\headrulewidth}{0pt}",
    ]
    if left:
        header_lines.append(f"\\lfoot{{\\includegraphics[height=10mm]{{{left.name}}}}}")
    if right:
        header_lines.append(f"\\rfoot{{\\includegraphics[height=10mm]{{{right.name}}}}}")
    header_lines.append("\\cfoot{\\thepage}")

    header_path = out_dir / "header.tex"
    header_path.write_text("\n".join(header_lines), encoding="utf-8")
    return header_path


def generate_guide(
    base_url: str,
    output_dir: Path,
    language: str = "en",
    skip_pdf: bool = False,
    pandoc_path: Optional[str] = None,
    verbose: bool = False,
) -> None:
    if language != "en":
        print("Warning: only English is supported; defaulting to English.")
        language = "en"

    client = CMSClient(base_url=base_url, verbose=verbose)

    # 1) Fetch guide metadata
    guide = client.get_demo_guide()
    title = coalesce_str(guide.get("Title")) or "Demo tour - Train the trainer"
    intro = coalesce_str(guide.get("Introduction"))
    demo_tours_md = coalesce_str(guide.get("demo_tours"))
    infrastructure_md = coalesce_str(guide.get("infrastructure"))
    demo_tour_program_md = coalesce_str(guide.get("demo_tour_program"))
    troubleshooting_md = coalesce_str(guide.get("troubleshooting"))
    # 2) Fetch demos
    raw_demos = client.list_demos()
    file_cache: Dict[str, FileAsset] = {}
    demos: List[Demo] = []
    for rd in raw_demos:
        try:
            demos.append(parse_demo(rd, client, file_cache))
        except Exception as e:
            print(f"Warning: failed to parse demo id={rd.get('id')}: {e}")

    # Sort by name then id for stable ordering
    demos.sort(key=lambda d: (d.name or "", d.id))

    # 3) Download and convert assets
    output_dir.mkdir(parents=True, exist_ok=True)
    build_assets(client, demos, output_dir, verbose)

    # Ensure footer logos exist and are converted
    footer_imgs = ensure_additional_assets(client, output_dir, verbose)
    header_path = write_header_tex(output_dir, footer_imgs)

    # 4) Build markdown
    assets_rel = "assets"
    md_content = build_markdown(title, intro, demo_tours_md, infrastructure_md, demo_tour_program_md, troubleshooting_md, demos, assets_rel, output_dir)

    md_path = output_dir / "demo_guide.md"
    pdf_path = "demo_guide.pdf"

    md_path.write_text(md_content, encoding="utf-8")
    if verbose:
        print(f"Wrote Markdown: {md_path}")

    # 5) Generate PDF
    if skip_pdf:
        print("Skipping PDF generation as requested (--skip-pdf).")
        return

    header_includes = [header_path] if header_path else None
    ok, err = run_pandoc(md_path, pdf_path, pandoc_path, header_includes=header_includes)
    if ok:
        print(f"PDF generated: {pdf_path}")
    else:
        print(f"PDF generation failed: {err}")
        print("You can manually run pandoc, e.g.:")
        print(f"  pandoc {md_path} -o {pdf_path} --from=markdown+link_attributes+raw_tex+raw_html --pdf-engine=xelatex --resource-path {md_path.parent} -H {header_path}")


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build the 'Train the Trainer' demo guide from the CMS and export PDF via pandoc.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help="Directus CMS base URL",
    )
    default_out = Path(__file__).resolve().parent / "build"
    parser.add_argument(
        "--output-dir",
        default=str(default_out),
        help="Output directory for the generated files",
    )
    parser.add_argument(
        "--lang",
        default="en",
        help="Language for content (only 'en' supported)",
    )
    parser.add_argument(
        "--skip-pdf",
        action="store_true",
        help="Skip PDF generation (write Markdown only)",
    )
    parser.add_argument(
        "--pandoc-path",
        default=None,
        help="Path to pandoc executable (auto-detected if not provided)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    try:
        generate_guide(
            base_url=args.base_url,
            output_dir=Path(args.output_dir),
            language=args.lang,
            skip_pdf=args.skip_pdf,
            pandoc_path=args.pandoc_path,
            verbose=args.verbose,
        )
        return 0
    except requests.HTTPError as e:
        print(f"HTTP error: {e}")
        return 2
    except Exception as e:
        print(f"Unexpected error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
