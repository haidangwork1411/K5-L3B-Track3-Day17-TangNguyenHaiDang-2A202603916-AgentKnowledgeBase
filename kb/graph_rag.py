"""Part 6 — GraphRAG: answer by walking the knowledge graph, not by ranking chunks.

    seeds     entities/symbols named in the question  +  pages BM25 likes best
    expand    breadth-first walk up to `hops`, skipping structural edges and hub nodes
    textualize  typed facts  "head -[REL]-> tail  (source; evidence)"  + best chunk per reached page

Global/community summaries (Edge et al., 2024) are a stretch goal; this is the *local* variant.

    python -m kb.graph_rag "Can I use the 3D view together with map mode?"
    python -m kb.graph_rag --related "map mode"
"""
from __future__ import annotations

import argparse
import re
from collections import Counter, deque
from functools import lru_cache

from . import llm
from .flat_rag import generate
from .graph_build import canon, load
from .retriever import get_retriever, tokenize

SKIP_RELATIONS = {"IN_SECTION", "NEXT", "MEMBER_OF"}   # structural: they connect everything to everything
HUB_DEGREE = 40                                        # do not expand *through* nodes busier than this
MAX_FACTS = 40
MAX_PAGES = 6


@lru_cache(maxsize=1)
def graph():
    return load()


def _label(g, n: str) -> str:
    return g.nodes[n].get("label", n)


# --------------------------------------------------------------------------- seeds
def seeds(question: str, g=None, k_pages: int = 3) -> list[str]:
    """Return seed node ids for the question, most specific first, no duplicates:
      1. every Symbol / Entity node whose canonical label occurs in the question
         (match whole words; for single-word labels require length >= 4 to avoid noise),
      2. the pages of the top-`k_pages` BM25 chunks for the question ("page:<slug>").
    """
    g = graph() if g is None else g
    if not g:
        return []
    query = canon(question)
    candidates = sorted(((n, canon(d.get("label", ""))) for n, d in g.nodes(data=True)
                         if n.startswith(("sym:", "ent:"))), key=lambda pair: (-len(pair[1]), pair[0]))
    result, spans = [], []
    for node, label in candidates:
        if not label or (" " not in label and len(label) < 4):
            continue
        for match in re.finditer(r"(?<!\w)" + re.escape(label) + r"(?!\w)", query):
            if not any(match.start() < end and match.end() > start for start, end in spans):
                result.append(node)
                spans.append(match.span())
                break
    for chunk in get_retriever().search(question, k_pages):
        node = f"page:{chunk['slug']}"
        if node in g and node not in result:
            result.append(node)
    return result


# --------------------------------------------------------------------------- expand
def expand(g, start: list[str], hops: int = 2) -> tuple[set[str], list[tuple]]:
    """Breadth-first walk from the seeds over edges in BOTH directions (g.out_edges and
    g.in_edges), up to `hops` steps. Ignore edges whose relation is in SKIP_RELATIONS.
    A node with total degree > HUB_DEGREE may be reached but is not expanded further
    (seeds are always expanded). Returns (visited nodes, list of traversed edges as
    (u, v, data) tuples, each edge once)."""
    seeds = {n for n in start if n in g}
    visited, queue = set(seeds), deque((n, 0) for n in start if n in seeds)
    edges, seen_edges = [], set()
    while queue:
        node, depth = queue.popleft()
        if depth >= hops or (node not in seeds and g.degree(node) > HUB_DEGREE):
            continue
        adjacent = list(g.out_edges(node, keys=True, data=True)) + list(g.in_edges(node, keys=True, data=True))
        for u, v, key, data in adjacent:
            if data.get("relation") in SKIP_RELATIONS:
                continue
            if (u, v, key) not in seen_edges:
                edges.append((u, v, data))
                seen_edges.add((u, v, key))
            other = v if u == node else u
            if other not in visited:
                visited.add(other)
                queue.append((other, depth + 1))
    return visited, edges


# --------------------------------------------------------------------------- textualize
def _edge_score(d: dict, question_tokens: set[str], g, u, v) -> float:
    """Prefer semantic (llm) edges and edges whose endpoints share words with the question."""
    words = set(tokenize(_label(g, u) + " " + _label(g, v)))
    return {"llm": 3.0, "derived": 1.0}.get(d.get("layer"), 0.5) + len(words & question_tokens)


def textualize(g, question: str, nodes: set[str], edges: list[tuple]) -> tuple[str, list[str]]:
    """Turn the subgraph into LLM context. Returns (context text, page slugs used).

    * Facts: keep llm-layer and RELATED/LINKS_TO/MENTIONS edges, rank them with _edge_score,
      keep the top MAX_FACTS, one line each:
          Chart.layout -[REQUIRES]-> chart.load   [graph-nexus-api-chart-layout] "evidence..."
      (llm edges carry an evidence quote; other edges just the source slug).
    * Passages: for the reached pages (page:<slug> nodes), rank them by how many kept facts
      cite them, keep MAX_PAGES, and add the best BM25 chunk *from that page* for the question.
      Format passages as "[slug] text" so generate() can cite them.
    """
    eligible = [(u, v, d) for u, v, d in edges if d.get("layer") == "llm"
                or d.get("relation") in {"RELATED", "LINKS_TO", "MENTIONS"}]
    words = set(tokenize(question))
    facts = sorted(eligible, key=lambda edge: -_edge_score(edge[2], words, g, edge[0], edge[1]))[:MAX_FACTS]
    lines, counts = [], Counter()
    for u, v, data in facts:
        source = data.get("source", "")
        line = f"{_label(g, u)} -[{data.get('relation', '')}]-> {_label(g, v)}   [{source}]"
        if data.get("evidence"):
            line += f' "{data["evidence"]}"'
        lines.append(line)
        if f"page:{source}" in nodes:
            counts[source] += 1
        for node in (u, v):
            if node.startswith("page:") and node in nodes:
                counts[node[5:]] += 1
    pages = sorted((n[5:] for n in nodes if n.startswith("page:")), key=lambda s: (-counts[s], s))[:MAX_PAGES]
    attached = []
    if pages:
        retriever = get_retriever()
        scores = retriever.bm25.scores(tokenize(question))
        for slug in pages:
            candidates = [(scores[i], c) for i, c in enumerate(retriever.chunks) if c["slug"] == slug]
            if candidates:
                best = max(candidates, key=lambda item: item[0])[1]
                lines.append(f"[{slug}] {best['text']}")
                attached.append(slug)
    cited = list(dict.fromkeys([d.get("source") for _, _, d in facts if f"page:{d.get('source')}" in g] + attached))
    return "\n\n".join(lines), cited


# --------------------------------------------------------------------------- answer
def answer(question: str, hops: int = 2, hybrid: bool = False) -> dict:
    """GraphRAG answer. hybrid=True also appends the flat-RAG top-4 chunks (graph + text)."""
    g = graph()
    start = seeds(question, g)
    nodes, edges = expand(g, start, hops)
    context, pages = textualize(g, question, nodes, edges)
    if hybrid:
        extra = [c for c in get_retriever().search(question, 4) if c["slug"] not in pages]
        context += "\n\n" + "\n\n".join(f"[{c['slug']}] {c['text']}" for c in extra)
        pages += list(dict.fromkeys(c["slug"] for c in extra))
    return {"answer": generate(question, context), "pages": pages, "seeds": start[:10],
            "subgraph": {"nodes": len(nodes), "edges": len(edges)},
            "context_tokens": llm.approx_tokens(context)}


def related(entity: str, g=None) -> list[str]:
    """Every semantic (llm-layer) edge touching an entity, for exploration in class."""
    g = g or graph()
    key = canon(entity)
    nodes = [n for n, d in g.nodes(data=True) if canon(d.get("label", "")) == key]
    out = []
    for n in nodes:
        for u, v, d in list(g.out_edges(n, data=True)) + list(g.in_edges(n, data=True)):
            if d.get("layer") == "llm":
                out.append(f"{_label(g, u)} -[{d['relation']}]-> {_label(g, v)}  [{d['source']}]")
    return sorted(set(out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("question", nargs="*")
    ap.add_argument("--related")
    ap.add_argument("--hybrid", action="store_true")
    args = ap.parse_args()
    if args.related:
        print("\n".join(related(args.related)) or "(no semantic edges: did you build with the LLM layer?)")
    else:
        q = " ".join(args.question) or "Can I use the 3D view together with map mode?"
        out = answer(q, hybrid=args.hybrid)
        print(out["answer"], "\n\npages:", ", ".join(out["pages"]))
        print("seeds:", out["seeds"], "| subgraph:", out["subgraph"])
