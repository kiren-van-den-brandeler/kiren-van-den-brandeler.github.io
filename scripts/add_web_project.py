#!/usr/bin/env python3
"""Add a standalone HTML export to the Astro portfolio.

Workflow:
1. Read a standalone HTML file such as "demo.html".
2. Place it as public/projects/<slug>/index.html.
3. Copy local files/directories referenced by the HTML next to it.
4. Create src/content/projects/<slug>.mdx.
5. Create src/components/<PascalSlug>Embed.astro.
6. Inject import, entry hook, and component render hook into [category]/[slug].astro.

Examples:
  python scripts/add_web_project.py demo.html
  python scripts/add_web_project.py demo.html --slug cool-demo --title "Cool Demo"
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlparse
import tkinter as tk
from tkinter import filedialog


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PUBLIC_PROJECTS = PROJECT_ROOT / "public" / "projects"
CONTENT_PROJECTS = PROJECT_ROOT / "src" / "content" / "projects"
COMPONENTS = PROJECT_ROOT / "src" / "components"
SLUG_PAGE = PROJECT_ROOT / "src" / "pages" / "[category]" / "[slug].astro"

PROJECT_CATEGORIES = {"work", "personal", "studies"}


def pascal_case(value: str) -> str:
    parts = re.findall(r"[A-Za-z0-9]+", value)
    name = "".join(part[:1].upper() + part[1:] for part in parts)
    if not name:
        return "WebProject"
    if name[0].isdigit():
        name = "Web" + name
    return name


def slug_case(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-")


def yaml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def insert_once(text: str, needle: str, addition: str) -> tuple[str, bool]:
    if needle not in text:
        raise RuntimeError(f"Expected insertion anchor was not found: {needle!r}")
    if addition.strip() in text:
        return text, False
    return text.replace(needle, addition + needle, 1), True


def local_references(html_text: str) -> set[str]:
    refs: set[str] = set()

    # src and href attributes are the most common dependencies in static exports.
    for match in re.finditer(r"(?is)\b(?:src|href)\s*=\s*[\"']([^\"']+)[\"']", html_text):
        refs.add(html.unescape(match.group(1)))

    # Inline CSS and imported stylesheets may also reference local files.
    for match in re.finditer(r"(?is)url\(\s*[\"']?([^\)\"']+)[\"']?\s*\)", html_text):
        refs.add(html.unescape(match.group(1)))

    clean: set[str] = set()
    for ref in refs:
        ref = ref.strip()
        parsed = urlparse(ref)
        if not parsed.scheme and parsed.path:
            clean.add(unquote(parsed.path))
    return clean


def copy_references(source_html: Path, destination: Path) -> list[str]:
    """Copy local HTML/CSS/JS/media dependencies without following remote URLs."""
    html_text = source_html.read_text(encoding="utf-8", errors="replace")
    pending = list(local_references(html_text))
    copied: list[str] = []
    visited: set[Path] = set()

    while pending:
        ref = pending.pop(0)
        if ref.startswith("/"):
            continue

        source = (source_html.parent / ref).resolve()
        try:
            source.relative_to(source_html.parent.resolve())
        except ValueError:
            continue

        if source in visited:
            continue
        visited.add(source)

        if not source.exists():
            continue

        relative = source.relative_to(source_html.parent.resolve())
        target = destination / relative

        if source.is_dir():
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(source, target)
            copied.extend(str(relative / child.relative_to(source)) for child in source.rglob("*") if child.is_file())
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied.append(str(relative))

            if source.suffix.lower() in {".css", ".html", ".htm"}:
                try:
                    nested_text = source.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                for nested_ref in local_references(nested_text):
                    if nested_ref.startswith("/"):
                        continue
                    nested_source = (source.parent / nested_ref).resolve()
                    try:
                        nested_source.relative_to(source_html.parent.resolve())
                    except ValueError:
                        continue
                    pending.append(str(nested_source.relative_to(source_html.parent.resolve())))

    return copied


def create_component(slug: str, title: str, component_name: str, force: bool) -> bool:
    path = COMPONENTS / f"{component_name}Embed.astro"
    if path.exists() and not force:
        raise RuntimeError(f"Component already exists: {path}. Use --force to replace it.")

    class_name = slug.replace("-", " ")
    content = f'''---
const title = {yaml_string(title)};
const src = '/projects/{slug}/index.html';
---

<section class="{slug}-demo" aria-labelledby="{slug}-demo-title">
  <div class="demo-header">
    <div>
      <p class="demo-kicker">Interactive demo</p>
      <h2 id="{slug}-demo-title">{html.escape(class_name.title())}</h2>
    </div>
    <a class="open-demo" href={{src}} target="_blank" rel="noopener">
      Open full screen
      <span aria-hidden="true">↗</span>
    </a>
  </div>

  <div class="demo-frame">
    <iframe
      src={{src}}
      title={{title}}
      loading="lazy"
      allow="microphone; autoplay; fullscreen"
      allowfullscreen
      referrerpolicy="strict-origin-when-cross-origin"
    ></iframe>
  </div>
</section>

<style>
.{slug}-demo {{
  width: min(1180px, calc(100vw - 2rem));
  margin-left: 50%;
  transform: translateX(-50%);
  margin-top: 2rem;
  margin-bottom: 2.5rem;
}}

.demo-header {{
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: 1rem;
  margin-bottom: 0.75rem;
}}

.demo-header h2 {{
  margin: 0;
  font-size: clamp(1.25rem, 2vw, 1.75rem);
}}

.demo-kicker {{
  margin: 0 0 0.2rem;
  color: var(--accent-regular);
  font-size: 0.75rem;
  font-weight: 700;
  letter-spacing: 0.12em;
  text-transform: uppercase;
}}

.open-demo {{
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  border: 1px solid var(--gray-800);
  border-radius: 999px;
  padding: 0.55rem 0.85rem;
  color: var(--gray-0);
  background: var(--gray-999);
  font-size: 0.85rem;
  text-decoration: none;
}}

.open-demo:hover,
.open-demo:focus-visible {{
  border-color: var(--accent-regular);
}}

.demo-frame {{
  height: clamp(620px, 78vh, 900px);
  min-height: 620px;
  overflow: hidden;
  border: 1px solid var(--gray-800);
  border-radius: 1.25rem;
  background: #05070f;
  box-shadow: 0 18px 50px rgba(2, 6, 23, 0.22);
}}

.demo-frame iframe {{
  display: block;
  width: 100%;
  height: 100%;
  border: 0;
  background: #05070f;
}}

@media (max-width: 49.999em) {{
  .{slug}-demo {{
    width: calc(100vw - 1.5rem);
  }}

  .demo-header {{
    align-items: center;
  }}

  .open-demo {{
    font-size: 0;
  }}

  .open-demo span {{
    font-size: 1.1rem;
  }}
}}
</style>
'''
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def create_mdx(slug: str, title: str, description: str, category: str,
              tags: list[str], cover_image: str, featured: bool,
              featured_order: int | None, force: bool) -> bool:
    validate_project_metadata(
        slug, title, description, category, tags,
        cover_image, featured_order,
    )
    path = CONTENT_PROJECTS / f"{slug}.mdx"
    if path.exists() and not force:
        raise RuntimeError(f"Project content already exists: {path}. Use --force to replace it.")

    tag_lines = "\n".join(f'  - {yaml_string(tag)}' for tag in tags)
    featured_order_line = f"featuredOrder: {featured_order}\n" if featured_order is not None else ""
    content = f'''---
title: {yaml_string(title)}
description: {yaml_string(description)}
category: {yaml_string(category)}
tags:
{tag_lines}
featured: {str(featured).lower()}
{featured_order_line}coverImage: {yaml_string(cover_image)}
date: {date.today().isoformat()}
---

# {title}

Add a project introduction here.

## Highlights

- Interactive browser-based demo
- Embedded as a full-screen project section

## Technologies

- HTML
- CSS
- JavaScript
'''
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def inject_slug_page(slug: str, component_name: str) -> bool:
    """Inject a per-project import, entry condition, and render hook.

    Anchors are tied to stable structural lines in [slug].astro rather than
    THX-specific variable or render markers. The exact generated lines are
    checked first, making repeated runs safe and idempotent.
    """
    text = SLUG_PAGE.read_text(encoding="utf-8")
    changed = False

    import_line = (
        f"import {component_name}Embed from "
        f"'../../components/{component_name}Embed.astro';"
    )
    if import_line not in text:
        import_anchor = "import ContactCTA from '../../components/ContactCTA.astro';"
        if import_anchor not in text:
            raise RuntimeError(
                "Could not find the imports block in [slug].astro: "
                "missing ContactCTA import"
            )
        text = text.replace(import_anchor, import_line + "\n" + import_anchor, 1)
        changed = True

    hook_line = (
        f"const is{component_name} = entry.collection === 'projects' && "
        f"entry.id.replace(/\\.mdx?$/, '') === '{slug}';"
    )
    if hook_line not in text:
        hook_anchor = "const { entry } = Astro.props as Props;"
        if hook_anchor not in text:
            raise RuntimeError(
                "Could not find the entry-hook anchor in [slug].astro: "
                "missing Astro.props entry line"
            )
        text = text.replace(hook_anchor, hook_anchor + "\n" + hook_line, 1)
        changed = True

    render_line = f"{{is{component_name} && <{component_name}Embed />}}"
    if render_line not in text:
        lines = text.splitlines(keepends=True)
        render_index = next(
            (
                index
                for index, line in enumerate(lines)
                if "entry.data.coverImage" in line
                and "<img" in line
            ),
            None,
        )
        if render_index is None:
            raise RuntimeError(
                "Could not find the project-render anchor in [slug].astro: "
                "missing cover-image line"
            )
        indent = re.match(r"[ \t]*", lines[render_index]).group(0)
        newline = "\r\n" if "\r\n" in lines[render_index] else "\n"
        lines.insert(render_index + 1, indent + render_line + newline)
        text = "".join(lines)
        changed = True

    if changed:
        SLUG_PAGE.write_text(text, encoding="utf-8")
    return changed


def validate_project_metadata(
    slug: str,
    title: str,
    description: str,
    category: str,
    tags: list[str],
    cover_image: str,
    featured_order: int | None,
) -> None:
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise RuntimeError(f"Invalid project slug: {slug!r}")
    if not title.strip():
        raise RuntimeError("Project title cannot be empty")
    if not description.strip():
        raise RuntimeError("Project description cannot be empty")
    if category not in PROJECT_CATEGORIES:
        raise RuntimeError(
            f"Invalid category {category!r}; expected one of "
            + ", ".join(sorted(PROJECT_CATEGORIES))
        )
    if not tags:
        tags = ["software"]
    normalized_tags: list[str] = []
    for tag in tags:
        normalized = tag.strip()
        if normalized and normalized not in normalized_tags:
            normalized_tags.append(normalized)
    if not normalized_tags:
        raise RuntimeError("At least one project tag is required")
    tags[:] = normalized_tags
    if not cover_image.strip():
        raise RuntimeError("Cover image cannot be empty")
    if not cover_image.startswith("/") or ".." in cover_image or "\\" in cover_image:
        raise RuntimeError("Cover image must be an absolute portfolio path starting with '/'")
    if featured_order is not None and featured_order < 1:
        raise RuntimeError("featured-order must be a positive integer")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Interactively add a standalone HTML project to the portfolio"
    )
    parser.add_argument("html_file", nargs="?", type=Path,
                        help="Standalone HTML file (opens a picker if omitted)")
    parser.add_argument("--slug", help="Project slug")
    parser.add_argument("--title", help="Project title")
    parser.add_argument("--description", help="Project description")
    parser.add_argument("--category", choices=["work", "personal", "studies"])
    parser.add_argument("--tag", action="append", help="Project tag; repeat for multiple tags")
    parser.add_argument("--featured", action="store_true", help="Mark the project as featured")
    parser.add_argument("--featured-order", type=int, help="Positive featured order")
    parser.add_argument("--cover", help="Cover image Astro path")
    parser.add_argument("--thumbnail", type=Path, help="Local thumbnail image to copy")
    parser.add_argument("--force", action="store_true",
                        help="Replace existing generated files")
    return parser.parse_args()


def copy_thumbnail(slug: str, thumbnail_source: Path, cover_image: str) -> None:
    """Copy a selected thumbnail into public/assets/projects/<slug>."""
    destination = PROJECT_ROOT / "public" / "assets" / "projects" / slug
    destination.mkdir(parents=True, exist_ok=True)
    destination /= Path(cover_image).name
    shutil.copy2(thumbnail_source, destination)


def pick_html_file() -> Path | None:
    """Open a native HTML file picker and return the selected path."""
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askopenfilename(
            title="Select a standalone HTML application",
            filetypes=(("HTML files", "*.html *.htm"),),
        )
        root.destroy()
    except tk.TclError:
        print("ERROR: A native file picker is unavailable. Provide the HTML path as an argument.", file=sys.stderr)
        return None
    return Path(selected).expanduser().resolve() if selected else None


def pick_thumbnail() -> Path | None:
    """Open a native thumbnail image picker; cancellation returns None."""
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askopenfilename(
            title="Select a project thumbnail",
            filetypes=(("Image files", "*.png *.jpg *.jpeg *.webp *.gif"),),
        )
        root.destroy()
    except tk.TclError:
        print("Native thumbnail picker unavailable. Thumbnail selection skipped.", file=sys.stderr)
        return None
    return Path(selected).expanduser().resolve() if selected else None


def read_html_title(html_path: Path) -> str | None:
    """Read the first HTML <title> element for a default project title."""
    text = html_path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"(?is)<title[^>]*>(.*?)</title\s*>", text)
    if not match:
        return None
    title = re.sub(r"\s+", " ", html.unescape(match.group(1))).strip()
    return title or None


def title_from_slug(slug: str) -> str:
    return slug.replace("-", " ").title()


def prompt_title(default_title: str) -> str:
    response = input(f"Project title [{default_title}]: ").strip()
    return response or default_title


def prompt_description(default_description: str) -> str:
    response = input("Project description: ").strip()
    return response or default_description


def prompt_category(default_category: str = "personal") -> str:
    print("Category")
    print("  1. personal")
    print("  2. work")
    print("  3. studies")
    while True:
        response = input("Choose category [personal]: ").strip().lower()
        if not response:
            return default_category
        choices = {
            "1": "personal", "personal": "personal",
            "2": "work", "work": "work",
            "3": "studies", "studies": "studies",
        }
        if response in choices:
            return choices[response]
        print("Please enter personal, work, studies, or 1-3.")


def normalize_tags(values: list[str] | None) -> list[str]:
    """Trim tags, remove duplicates case-insensitively, and apply the default."""
    normalized: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        tag = value.strip()
        key = tag.casefold()
        if tag and key not in seen:
            normalized.append(tag)
            seen.add(key)
    return normalized or ["software"]


def prompt_tags(default_tags: list[str] | None = None) -> list[str]:
    default_text = ", ".join(default_tags or ["software"])
    response = input(f"Tags (comma separated) [{default_text}]: ").strip()
    if not response:
        return normalize_tags(default_tags)
    return normalize_tags(response.split(','))


def prompt_featured() -> tuple[bool, int | None]:
    while True:
        response = input("Featured project? (y/n) [n]: ").strip().lower()
        if not response or response in {"n", "no"}:
            return False, None
        if response in {"y", "yes"}:
            return True, prompt_featured_order()
        print("Please enter y or n.")


def prompt_featured_order(default: int = 1) -> int:
    while True:
        response = input(f"Featured order [{default}]: ").strip()
        if not response:
            return default
        try:
            order = int(response)
        except ValueError:
            print("Featured order must be a positive integer.")
            continue
        if order > 0:
            return order
        print("Featured order must be a positive integer.")


def prompt_cover_image(slug: str, explicit_cover: str | None = None,
                       explicit_thumbnail: Path | None = None) -> tuple[str, Path | None]:
    """Choose a cover path and return an optional source thumbnail for deferred copying."""
    if explicit_cover:
        return explicit_cover, None

    if explicit_thumbnail:
        suffix = explicit_thumbnail.suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
            raise RuntimeError("Thumbnail must be PNG, JPG, JPEG, WEBP, or GIF")
        return f"/assets/projects/{slug}/thumbnail{suffix}", explicit_thumbnail

    response = input("Would you like to select a thumbnail image? (y/n) [n]: ").strip().lower()
    if response in {"y", "yes"}:
        thumbnail = pick_thumbnail()
        if thumbnail:
            suffix = thumbnail.suffix.lower()
            if suffix not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
                print("That file type is not supported. Using /assets/stock-1.jpg.")
                return "/assets/stock-1.jpg", None
            return f"/assets/projects/{slug}/thumbnail{suffix}", thumbnail
        print("Thumbnail selection skipped. Using /assets/stock-1.jpg.")
    return "/assets/stock-1.jpg", None


def show_summary(title: str, slug: str, category: str, tags: list[str],
                 featured: bool, featured_order: int | None, cover_image: str) -> bool:
    print("----------------------------------------")
    print("Project Summary")
    print("----------------------------------------")
    print(f"Title: {title}")
    print(f"Slug: {slug}")
    print(f"Category: {category}")
    print(f"Tags: {', '.join(tags)}")
    print(f"Featured: {'yes' if featured else 'no'}")
    print(f"Featured Order: {featured_order if featured_order is not None else '-'}")
    print(f"Cover Image: {cover_image}")
    response = input("Proceed? (y/n) [y]: ").strip().lower()
    return response in {"", "y", "yes"}


def main() -> int:
    args = parse_args()

    if args.html_file:
        source_html = args.html_file.expanduser().resolve()
    else:
        selected = pick_html_file()
        if selected is None:
            print("No HTML file selected. Nothing was changed.")
            return 0
        source_html = selected

    if not source_html.is_file():
        print(f"ERROR: HTML file not found: {source_html}", file=sys.stderr)
        return 1
    if source_html.suffix.lower() not in {".html", ".htm"}:
        print("ERROR: Please select an .html or .htm file.", file=sys.stderr)
        return 1

    slug = slug_case(args.slug or source_html.stem)
    if not slug:
        print("ERROR: Could not derive a valid project slug.", file=sys.stderr)
        return 1

    detected_title = read_html_title(source_html) or title_from_slug(slug)
    title = args.title.strip() if args.title and args.title.strip() else prompt_title(detected_title)

    description = args.description.strip() if args.description and args.description.strip() else prompt_description(
        "An interactive browser-based web project."
    )

    category = args.category or prompt_category("personal")
    tags = normalize_tags(args.tag) if args.tag else prompt_tags(["software"])

    if args.featured_order is not None:
        if args.featured_order <= 0:
            print("ERROR: Featured order must be a positive integer.", file=sys.stderr)
            return 1
        featured = True
        featured_order = args.featured_order
    elif args.featured:
        featured = True
        featured_order = prompt_featured_order()
    else:
        featured, featured_order = prompt_featured()

    thumbnail_source: Path | None = None
    if args.thumbnail:
        args_thumbnail = args.thumbnail.expanduser().resolve()
        if not args_thumbnail.is_file():
            print(f"ERROR: Thumbnail file not found: {args_thumbnail}", file=sys.stderr)
            return 1
        thumbnail_source = args_thumbnail

    try:
        cover_image, selected_thumbnail = prompt_cover_image(
            slug,
            explicit_cover=args.cover,
            explicit_thumbnail=thumbnail_source,
        )
        thumbnail_source = selected_thumbnail

        validate_project_metadata(
            slug, title, description, category, tags, cover_image,
            featured_order,
        )
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not show_summary(title, slug, category, tags, featured,
                        featured_order, cover_image):
        print("Cancelled. Nothing was created.")
        return 0

    destination = PUBLIC_PROJECTS / slug
    if destination.exists() and not args.force:
        print(f"ERROR: Public project folder already exists: {destination}. Use --force to replace it.", file=sys.stderr)
        return 1

    try:
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_html, destination / "index.html")
        copied = copy_references(source_html, destination)

        if thumbnail_source:
            copy_thumbnail(slug, thumbnail_source, cover_image)

        create_component(slug, title, component_name=pascal_case(slug), force=args.force)
        create_mdx(slug, title, description, category, tags, cover_image,
                   featured, featured_order, args.force)
        inject_slug_page(slug, pascal_case(slug))
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Created project '{title}' ({slug}).")
    print(f"- HTML: public/projects/{slug}/index.html")
    if 'copied' in locals() and copied:
        print(f"- Copied {len(copied)} local asset reference(s).")
    print(f"- Content: src/content/projects/{slug}.mdx")
    print(f"- Embed: src/components/{pascal_case(slug)}Embed.astro")
    print("- Injected import and hooks into src/pages/[category]/[slug].astro")
    print("\nRun: pnpm run build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
