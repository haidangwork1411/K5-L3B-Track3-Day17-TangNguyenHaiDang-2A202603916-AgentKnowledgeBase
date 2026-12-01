"""Part 2a — Chunking.

Two strategies so you can *measure* the difference in the benchmark:

  fixed    - sliding window of N characters (the naive baseline, provided)
  heading  - one chunk per markdown section, prefixed with a breadcrumb
             "Page title > H2 > H3" so a chunk still makes sense out of context (you write it)

Every chunk is a dict:
    {"id": "graph-nexus-features-pdf-export#3", "slug": ..., "title": ..., "section": ...,
     "breadcrumb": "PDF Export > Dependencies", "text": "PDF Export > Dependencies\n\nNone. ..."}
"""
from __future__ import annotations

import re

from .crawl import load_pages

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_FENCE = re.compile(r"^```")


def fixed_chunks(page: dict, size: int = 1200, overlap: int = 200) -> list[dict]:
    """Naive baseline: cut the page body every `size` characters with `overlap`."""
    body = page["markdown"]
    out, start, i = [], 0, 0
    while start < len(body):
        text = body[start:start + size]
        out.append(_chunk(page, i, page["title"], text))
        i += 1
        start += size - overlap
    return out


def heading_chunks(page: dict, max_chars: int = 2000) -> list[dict]:
    """One chunk per section, text prefixed with its breadcrumb.

    Rules:
      * A heading line (`## Foo`) starts a new section. Lines inside ``` code fences are
        never headings (code comments often start with '#').
      * The breadcrumb is the page title followed by the *current* H2/H3/... path, e.g.
        "Combos > Arrangements > Lens". The H1 is the page title, do not repeat it.
      * Skip sections whose body (without the breadcrumb) is empty.
      * If a section is longer than `max_chars`, split it on blank lines into pieces of at
        most ~max_chars, each piece keeping the same breadcrumb.
      * Chunk text = breadcrumb + "\\n\\n" + body. Use _chunk() to build the dict.
    """
    chunks, path, blocks, block = [], [], [], []
    in_code = False

    def flush_block():
        text = "\n".join(block).strip()
        while len(text) > max_chars > 0 and "```" not in text:
            split = max(text.rfind("\n", 0, max_chars + 1), text.rfind(" ", 0, max_chars + 1))
            if split <= 0:
                split = max_chars
            blocks.append(text[:split].rstrip())
            text = text[split:].lstrip()
        if text:
            blocks.append(text)
        block.clear()

    def flush_section():
        flush_block()
        breadcrumb = " > ".join([page["title"]] + [text for _, text in path])
        piece = ""
        for text in blocks:
            if piece and len(piece) + 2 + len(text) > max_chars:
                chunks.append(_chunk(page, len(chunks), breadcrumb, breadcrumb + "\n\n" + piece))
                piece = ""
            piece = piece + "\n\n" + text if piece else text
        if piece:
            chunks.append(_chunk(page, len(chunks), breadcrumb, breadcrumb + "\n\n" + piece))
        blocks.clear()

    for line in page["markdown"].splitlines():
        if _FENCE.match(line):
            in_code = not in_code
            block.append(line)
        elif not in_code and (heading := _HEADING.match(line)):
            flush_section()
            level, text = len(heading.group(1)), heading.group(2).strip()
            path = [(n, name) for n, name in path if n < level]
            if level > 1:
                path.append((level, text))
        elif not in_code and not line.strip():
            flush_block()
        else:
            block.append(line)
    flush_section()
    return chunks


def _chunk(page: dict, i: int, breadcrumb: str, text: str) -> dict:
    return {"id": f"{page['slug']}#{i}", "slug": page["slug"], "title": page["title"],
            "section": page.get("section", ""), "breadcrumb": breadcrumb, "text": text}


def build_chunks(strategy: str = "heading", pages: list[dict] | None = None) -> list[dict]:
    pages = pages if pages is not None else load_pages()
    fn = heading_chunks if strategy == "heading" else fixed_chunks
    return [c for p in pages for c in fn(p)]


if __name__ == "__main__":
    for strategy in ("fixed", "heading"):
        chunks = build_chunks(strategy)
        sizes = sorted(len(c["text"]) for c in chunks)
        print(f"{strategy:8s} {len(chunks):5d} chunks, median {sizes[len(sizes) // 2]} chars, max {sizes[-1]}")
    sample = [c for c in build_chunks("heading") if c["slug"].endswith("pdf-export")][:3]
    for c in sample:
        print("\n---", c["id"], "|", c["breadcrumb"], "\n", c["text"][:300])
