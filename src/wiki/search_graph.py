"""Permission-aware symptom/task search, similarity matching, and knowledge graph traversal.

# [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
# [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
"""

from __future__ import annotations

import re
from collections import Counter, deque
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from wiki.auth import AccessRule, Action, PageAccessContext, Principal, evaluate_access
from wiki.contract import extract_all_relations, iter_all_blocks
from wiki.storage import PageSummary, QueryStore, StoredPageState, WikiStorage

_WORD_RE = re.compile(r"[a-z0-9_./:-]+|[\u4e00-\u9fff]+", re.IGNORECASE)


def tokenize_text(raw: str) -> set[str]:
    """Tokenize mixed English/Chinese text into searchable terms and CJK bigrams."""
    tokens: set[str] = set()
    for match in _WORD_RE.findall(raw.lower()):
        if re.match(r"^[\u4e00-\u9fff]+$", match):
            tokens.add(match)
            if len(match) >= 2:
                for i in range(len(match) - 1):
                    tokens.add(match[i : i + 2])
            else:
                tokens.add(match)
        else:
            tokens.add(match)
    return tokens


def _page_context(state: StoredPageState) -> PageAccessContext:
    payload = state.latest_payload
    return PageAccessContext(
        page_id=state.page_id,
        policy_ref=state.policy_ref,
        categories=frozenset(str(c) for c in payload["categories"]),
        tags=frozenset(str(t) for t in payload["tags"]),
        read_restricted=state.read_restricted,
    )


def _filter_readable_pages(
    pages: Sequence[StoredPageState],
    rules: Sequence[AccessRule],
    principal: Principal,
    source_ip: str | None,
) -> list[StoredPageState]:
    """Filter candidate pages through Action.READ authorization before any scoring or output."""
    return [
        state
        for state in pages
        if evaluate_access(rules, principal, Action.READ, _page_context(state), source_ip).allowed
    ]


def _extract_field_texts(payload: Mapping[str, Any]) -> dict[str, str]:
    """Collect weighted searchable text buckets from a converged 36-field flat v1 Wiki version."""
    symptoms_text = " ".join(str(item) for item in payload.get("symptoms", []))
    phrases_text = " ".join(str(item) for item in payload.get("search_phrases", []))
    tags_text = " ".join(str(item) for item in payload.get("tags", []))
    prereqs_text = " ".join(str(item) for item in payload.get("prerequisites", []))
    constraints_text = " ".join(str(item) for item in payload.get("constraints", []))
    decisions_text = " ".join(str(item) for item in payload.get("decisions", []))
    blocks_text = " ".join(
        str(b.get("text") or b.get("code") or "")
        for b in iter_all_blocks(payload)
        if b.get("kind") in {"text", "code"}
    )
    return {
        "title": str(payload.get("title", "")),
        "symptoms": symptoms_text,
        "search_phrases": phrases_text,
        "tags": tags_text,
        "summary": str(payload.get("summary", "")),
        "prerequisites": prereqs_text,
        "constraints": constraints_text,
        "decisions": decisions_text,
        "blocks": blocks_text,
    }


_FIELD_WEIGHTS: dict[str, float] = {
    "symptoms": 4.0,
    "search_phrases": 3.0,
    "title": 3.0,
    "tags": 2.5,
    "summary": 2.0,
    "prerequisites": 1.5,
    "constraints": 1.5,
    "decisions": 1.5,
    "blocks": 1.0,
}


def _extract_field_data(payload: Mapping[str, Any]) -> dict[str, tuple[str, set[str]]]:
    """Precompute each searchable bucket's lowercased text and token set once.

    A request scores every candidate page and then compares every result against
    every other page; tokenizing each bucket once per page (instead of once per
    comparison) removes the quadratic re-tokenization.
    """
    buckets = _extract_field_texts(payload)
    return {name: (content.lower(), tokenize_text(content)) for name, content in buckets.items()}


def _similar_tokens(field_data: dict[str, tuple[str, set[str]]]) -> set[str]:
    """Token set of the title/tags/search-phrases buckets used for similarity."""
    return field_data["title"][1] | field_data["tags"][1] | field_data["search_phrases"][1]


def _score_page_against_query(
    payload: Mapping[str, Any],
    query_tokens: set[str],
    raw_query_lower: str,
    field_data: dict[str, tuple[str, set[str]]] | None = None,
) -> tuple[float, list[str]]:
    """Compute weighted token + exact-substring relevance score and matched field names."""
    if field_data is None:
        field_data = _extract_field_data(payload)
    score = 0.0
    matched_fields: list[str] = []

    for field_name, (content_lower, tokens) in field_data.items():
        if not content_lower:
            continue
        weight = _FIELD_WEIGHTS[field_name]
        overlap = query_tokens & tokens
        field_score = len(overlap) * weight
        if raw_query_lower and raw_query_lower in content_lower:
            field_score += weight * 2.0
        if field_score > 0:
            score += field_score
            matched_fields.append(field_name)

    return round(score, 3), matched_fields


async def search_wiki_pages(
    storage: WikiStorage,
    query_store: QueryStore,
    principal: Principal,
    source_ip: str | None,
    query: str,
    limit: int,
) -> dict[str, Any]:
    """Search readable Wiki records by symptoms, errors, or task descriptions.

    # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
    """
    clean_query = query.strip()
    if not clean_query:
        return {"query": "", "count": 0, "results": []}

    rules = await storage.list_access_rules()
    fts_candidates = await query_store.search_active_pages_fts(clean_query, max(limit * 4, 25))
    candidate_pages = fts_candidates if fts_candidates else await query_store.list_active_pages()
    readable = _filter_readable_pages(candidate_pages, rules, principal, source_ip)

    query_tokens = tokenize_text(clean_query)
    raw_lower = clean_query.lower()

    # Tokenize each readable page once; scoring and the similar-pages pass below
    # both reuse these sets instead of re-tokenizing per comparison.
    field_data_by_id = {
        state.page_id: _extract_field_data(state.latest_payload) for state in readable
    }

    scored: list[tuple[float, StoredPageState, list[str]]] = []
    for state in readable:
        score, matched = _score_page_against_query(
            state.latest_payload, query_tokens, raw_lower, field_data_by_id[state.page_id]
        )
        if score > 0:
            scored.append((score, state, matched))

    scored.sort(key=lambda item: (-item[0], item[1].page_id))
    top_scored = scored[: max(1, min(limit, 50))]

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    results: list[dict[str, Any]] = []
    for score, state, matched_fields in top_scored:
        payload = state.latest_payload
        # Indicate similar readable records sharing tags or overlapping title/symptom tokens.
        page_tokens = _similar_tokens(field_data_by_id[state.page_id])
        similar_ids: list[str] = []
        for other in readable:
            if other.page_id == state.page_id:
                continue
            other_p = other.latest_payload
            other_tokens = _similar_tokens(field_data_by_id[other.page_id])
            shared_tags = set(payload["tags"]) & set(other_p["tags"])
            if shared_tags or len(page_tokens & other_tokens) >= 2:
                similar_ids.append(other.page_id)

        results.append(
            {
                "page_id": state.page_id,
                "revision": state.current_revision,
                "title": state.title,
                "page_kind": state.page_kind,
                "summary": payload["summary"],
                "review_by": payload["review_by"],
                "review_by_reached": str(payload["review_by"]) <= today,
                "score": score,
                "matched_fields": matched_fields,
                "similar_page_ids": sorted(similar_ids),
            }
        )

    return {"query": clean_query, "count": len(results), "results": results}


def _summary_context(summary: PageSummary) -> PageAccessContext:
    """Build a read-access context from a payload-free summary.

    Categories live only in the payload, so this context carries an empty
    category set; callers must not use it when any rule has a category
    condition (see `_needs_full_pages`).
    """
    return PageAccessContext(
        page_id=summary.page_id,
        policy_ref=summary.policy_ref,
        categories=frozenset(),
        tags=frozenset(summary.tags),
        read_restricted=summary.read_restricted,
    )


def _needs_full_pages(rules: Sequence[AccessRule]) -> bool:
    """Whether any rule conditions on page categories (which only the payload carries)."""
    return any(rule.categories for rule in rules)


def _score_similar_candidate(
    candidate_title_tokens: set[str],
    candidate_symptom_tokens: set[str],
    candidate_phrase_tokens: set[str],
    candidate_tags: set[str],
    title: str,
    symptoms_text: str,
    phrases_text: str,
    tags: Sequence[str],
) -> tuple[float, list[str]]:
    """Score one existing page against a proposed submission, with reasons."""
    reasons: list[str] = []
    score = 0.0

    shared_tags = sorted(candidate_tags & {str(t).lower() for t in tags})
    if shared_tags:
        score += len(shared_tags) * 2.0
        reasons.append(f"Shared tags: {shared_tags}")

    shared_title = sorted(candidate_title_tokens & tokenize_text(title))
    if shared_title:
        score += len(shared_title) * 2.5
        reasons.append(f"Overlapping title terms: {shared_title[:5]}")

    shared_symptoms = sorted(candidate_symptom_tokens & tokenize_text(symptoms_text))
    if shared_symptoms:
        score += len(shared_symptoms) * 3.0
        reasons.append(f"Matching symptom terms: {shared_symptoms[:5]}")

    shared_phrases = sorted(candidate_phrase_tokens & tokenize_text(phrases_text))
    if shared_phrases:
        score += len(shared_phrases) * 2.5
        reasons.append(f"Matching search phrases: {shared_phrases[:5]}")

    return score, reasons


async def find_similar_wiki_pages(
    storage: WikiStorage,
    query_store: QueryStore,
    principal: Principal,
    source_ip: str | None,
    title: str,
    symptoms: Sequence[str],
    search_phrases: Sequence[str],
    tags: Sequence[str],
    limit: int,
) -> dict[str, Any]:
    """Surface existing readable pages similar to a proposed submission with reasons.

    Helps agents decide whether to amend an existing record or create a new page.
    # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
    """
    rules = await storage.list_access_rules()
    candidate_title_tokens = tokenize_text(title)
    candidate_symptom_tokens = tokenize_text(" ".join(symptoms))
    candidate_phrase_tokens = tokenize_text(" ".join(search_phrases))
    candidate_tags = {t.strip().lower() for t in tags if t.strip()}

    # Score against the payload-free summaries (title/symptoms/phrases/tags from
    # the FTS row): the full payload JSON is never loaded, so this stays cheap
    # no matter how large the wiki grows. The signals are exactly the ones the
    # scorer reads, so recall is unchanged. When a rule conditions on page
    # categories — which only the payload carries — fall back to full pages.
    if _needs_full_pages(rules):
        readable = _filter_readable_pages(
            await query_store.list_active_pages(), rules, principal, source_ip
        )
        scored_inputs = [
            (
                state.page_id,
                state.title,
                state.current_revision,
                state.latest_payload["review_by"],
                " ".join(str(item) for item in state.latest_payload["symptoms"]),
                " ".join(state.latest_payload["search_phrases"]),
                state.latest_payload["tags"],
            )
            for state in readable
        ]
    else:
        summaries = await query_store.list_active_page_summaries()
        readable_summaries = [
            summary
            for summary in summaries
            if evaluate_access(
                rules, principal, Action.READ, _summary_context(summary), source_ip
            ).allowed
        ]
        scored_inputs = [
            (
                summary.page_id,
                summary.title,
                summary.current_revision,
                summary.review_by,
                summary.symptoms_text,
                summary.phrases_text,
                summary.tags,
            )
            for summary in readable_summaries
        ]

    matches: list[dict[str, Any]] = []
    for (
        page_id,
        title_out,
        revision,
        review_by,
        sig_symptoms,
        sig_phrases,
        sig_tags,
    ) in scored_inputs:
        score, reasons = _score_similar_candidate(
            candidate_title_tokens,
            candidate_symptom_tokens,
            candidate_phrase_tokens,
            candidate_tags,
            title_out,
            sig_symptoms,
            sig_phrases,
            sig_tags,
        )
        if score > 0:
            matches.append(
                {
                    "page_id": page_id,
                    "title": title_out,
                    "revision": revision,
                    "review_by": review_by,
                    "score": round(score, 3),
                    "reasons": reasons,
                }
            )

    matches.sort(key=lambda m: (-float(m["score"]), str(m["page_id"])))
    bounded = matches[: max(1, min(limit, 20))]
    return {
        "similar_count": len(bounded),
        "similar_pages": bounded,
        "recommendation": (
            "Review similar_pages and consider amending an existing page instead of creating a duplicate."
            if bounded
            else "No similar existing readable pages detected."
        ),
    }


async def find_pages_by_tags(
    storage: WikiStorage,
    query_store: QueryStore,
    principal: Principal,
    source_ip: str | None,
    tags: Sequence[str],
    match_mode: Literal["all", "any"],
    limit: int,
) -> dict[str, Any]:
    """Retrieve all readable pages sharing canonical tag(s) plus co-occurring related tags.

    # [PLANS]: 2. Complete the universal declarative flat v1 field registry under the Horizontal-Vertical Weaving (连横合纵) design (zero multi-level nested objects, domain-agnostic top-level fields, one-line extensibility, canonical free-style `tags` with cross-page tag correlation) with cross-reference and citation validation. Auto-advertise the latest contract dynamically on `/mcp` alongside versioned `/api/v1/*` routes.
    # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
    """
    clean_tags = list(dict.fromkeys(str(t).strip().lower() for t in tags if str(t).strip()))
    if not clean_tags:
        return {"tags": [], "match": match_mode, "count": 0, "pages": [], "related_tags": []}

    bounded = max(1, min(limit, 100))
    rules = await storage.list_access_rules()
    candidates = await query_store.find_active_pages_by_tags(clean_tags, match_mode, bounded * 4)
    readable = _filter_readable_pages(candidates, rules, principal, source_ip)[:bounded]

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    query_set = set(clean_tags)
    co_occurrence: Counter[str] = Counter()
    pages_out: list[dict[str, Any]] = []
    for state in readable:
        payload = state.latest_payload
        page_tags = [str(t) for t in payload.get("tags", [])]
        for t in page_tags:
            if t not in query_set:
                co_occurrence[t] += 1
        pages_out.append(
            {
                "page_id": state.page_id,
                "revision": state.current_revision,
                "title": state.title,
                "page_kind": state.page_kind,
                "summary": payload["summary"],
                "tags": page_tags,
                "review_by": payload["review_by"],
                "review_by_reached": str(payload["review_by"]) <= today,
            }
        )

    related_tags = [
        {"tag": tag, "count": count}
        for tag, count in sorted(co_occurrence.items(), key=lambda kv: (-kv[1], kv[0]))[:30]
    ]
    return {
        "tags": clean_tags,
        "match": match_mode,
        "count": len(pages_out),
        "pages": pages_out,
        "related_tags": related_tags,
    }


async def list_wiki_tags(
    storage: WikiStorage,
    query_store: QueryStore,
    principal: Principal,
    source_ip: str | None,
    prefix: str | None,
    limit: int,
) -> dict[str, Any]:
    """List canonical tags and usage counts across readable pages to aid tag reuse."""
    rules = await storage.list_access_rules()
    clean_prefix = (prefix or "").strip().lower()
    counts: Counter[str] = Counter()

    # Count from the payload-free summaries: tags come from the page_tags index,
    # so no payload JSON is loaded. When a rule conditions on page categories —
    # which only the payload carries — fall back to the full listing.
    if _needs_full_pages(rules):
        readable = _filter_readable_pages(
            await query_store.list_active_pages(), rules, principal, source_ip
        )
        for state in readable:
            for raw_tag in state.latest_payload.get("tags", []):
                tag = str(raw_tag)
                if not clean_prefix or tag.startswith(clean_prefix):
                    counts[tag] += 1
    else:
        summaries = await query_store.list_active_page_summaries()
        for summary in summaries:
            if not evaluate_access(
                rules, principal, Action.READ, _summary_context(summary), source_ip
            ).allowed:
                continue
            for tag in summary.tags:
                if not clean_prefix or tag.startswith(clean_prefix):
                    counts[tag] += 1

    bounded = max(1, min(limit, 200))
    items = [
        {"tag": tag, "page_count": count}
        for tag, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:bounded]
    ]
    return {"prefix": clean_prefix, "count": len(items), "tags": items}


async def query_wiki_graph(
    storage: WikiStorage,
    query_store: QueryStore,
    principal: Principal,
    source_ip: str | None,
    root_page_id: str | None,
    depth: int,
    include_tag_links: bool = True,
) -> dict[str, Any]:
    """Return a permission-filtered knowledge graph of readable pages, explicit relations, and shared tags.

    # [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
    # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
    """
    rules = await storage.list_access_rules()
    readable = _filter_readable_pages(
        await query_store.list_active_pages(), rules, principal, source_ip
    )
    readable_by_id = {state.page_id: state for state in readable}
    today = datetime.now(UTC).strftime("%Y-%m-%d")

    all_edges: list[dict[str, Any]] = []
    adjacency: dict[str, set[str]] = {pid: set() for pid in readable_by_id}
    for state in readable:
        for rel_type, target in extract_all_relations(state.latest_payload):
            if target not in readable_by_id:
                continue
            all_edges.append(
                {
                    "from_page_id": state.page_id,
                    "type": rel_type,
                    "to_page_id": target,
                }
            )
            adjacency[state.page_id].add(target)
            adjacency[target].add(state.page_id)

    if include_tag_links:
        pages_by_tag: dict[str, list[str]] = {}
        for state in readable:
            for tag in state.latest_payload.get("tags", []):
                pages_by_tag.setdefault(str(tag), []).append(state.page_id)
        shared_pairs: dict[tuple[str, str], set[str]] = {}
        for tag, pids in pages_by_tag.items():
            unique_pids = sorted(set(pids))
            for i, pid_a in enumerate(unique_pids):
                for pid_b in unique_pids[i + 1 :]:
                    shared_pairs.setdefault((pid_a, pid_b), set()).add(tag)
        for (pid_a, pid_b), shared_tags in sorted(shared_pairs.items()):
            all_edges.append(
                {
                    "from_page_id": pid_a,
                    "type": "shared_tag",
                    "to_page_id": pid_b,
                    "shared_tags": sorted(shared_tags),
                }
            )
            adjacency[pid_a].add(pid_b)
            adjacency[pid_b].add(pid_a)

    if root_page_id is not None:
        if root_page_id not in readable_by_id:
            return {"root_page_id": root_page_id, "nodes": [], "edges": []}
        max_depth = max(0, min(depth, 5))
        visited: set[str] = {root_page_id}
        queue: deque[tuple[str, int]] = deque([(root_page_id, 0)])
        while queue:
            curr, dist = queue.popleft()
            if dist >= max_depth:
                continue
            for nxt in sorted(adjacency.get(curr, set())):
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append((nxt, dist + 1))
        included_ids = visited
    else:
        included_ids = set(readable_by_id.keys())

    nodes = [
        {
            "page_id": state.page_id,
            "title": state.title,
            "page_kind": state.page_kind,
            "revision": state.current_revision,
            "tags": list(state.latest_payload["tags"]),
            "categories": list(state.latest_payload["categories"]),
            "review_by": state.latest_payload["review_by"],
            "review_by_reached": str(state.latest_payload["review_by"]) <= today,
        }
        for pid, state in sorted(readable_by_id.items())
        if pid in included_ids
    ]
    edges = [
        edge
        for edge in all_edges
        if edge["from_page_id"] in included_ids and edge["to_page_id"] in included_ids
    ]
    return {"root_page_id": root_page_id, "nodes": nodes, "edges": edges}


async def find_pages_by_source(
    storage: WikiStorage,
    query_store: QueryStore,
    principal: Principal,
    source_ip: str | None,
    source_ref: str,
    locator_prefix: str | None,
    limit: int,
) -> dict[str, Any]:
    """Reverse-lookup all readable pages citing a given source_ref (e.g. PDF asset_id or URL).

    # [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
    # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
    """
    clean_ref = source_ref.strip()
    clean_loc = (locator_prefix or "").strip()
    if not clean_ref:
        return {"source_ref": "", "locator_prefix": clean_loc, "count": 0, "pages": []}

    bounded = max(1, min(limit, 100))
    rules = await storage.list_access_rules()
    candidates = await query_store.find_active_pages_by_source(
        clean_ref, clean_loc or None, bounded * 4
    )
    readable = _filter_readable_pages(candidates, rules, principal, source_ip)[:bounded]
    today = datetime.now(UTC).strftime("%Y-%m-%d")

    pages_out: list[dict[str, Any]] = []
    for state in readable:
        payload = state.latest_payload
        matched_sources = [
            dict(src)
            for src in payload.get("sources", [])
            if str(src.get("ref", "")) == clean_ref
            and (not clean_loc or str(src.get("locator", "")).startswith(clean_loc))
        ]
        pages_out.append(
            {
                "page_id": state.page_id,
                "revision": state.current_revision,
                "title": state.title,
                "page_kind": state.page_kind,
                "tags": [str(t) for t in payload.get("tags", [])],
                "review_by": payload["review_by"],
                "review_by_reached": str(payload["review_by"]) <= today,
                "matched_sources": matched_sources,
            }
        )

    return {
        "source_ref": clean_ref,
        "locator_prefix": clean_loc,
        "count": len(pages_out),
        "pages": pages_out,
    }


async def analyze_page_impact(
    storage: WikiStorage,
    query_store: QueryStore,
    principal: Principal,
    source_ip: str | None,
    page_id: str,
) -> dict[str, Any] | None:
    """Analyze 4-dimensional cross-page impact (inclusions, relations, tags, sources) for a page.

    Returns None when page_id does not exist or caller lacks Action.READ on it.
    # [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
    # [ACCEPTANCE]: 5. Every formal update retains a version with its rationale. Stable fragment references resolve appropriately after source changes. Historical views preserve the referenced historical source version. Missing anchors or applicability conflicts are reported.
    # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
    """
    rules = await storage.list_access_rules()
    readable = _filter_readable_pages(
        await query_store.list_active_pages(), rules, principal, source_ip
    )
    readable_by_id = {state.page_id: state for state in readable}
    target_state = readable_by_id.get(page_id)
    if target_state is None:
        return None

    target_payload = target_state.latest_payload
    target_tags = {str(t) for t in target_payload.get("tags", [])}
    target_source_refs = {str(s["ref"]) for s in target_payload.get("sources", [])}

    citing_inclusion_pages: list[dict[str, Any]] = []
    inbound_relation_pages: list[dict[str, Any]] = []
    shared_tag_pages: list[dict[str, Any]] = []
    shared_source_pages: list[dict[str, Any]] = []
    impacted_ids: set[str] = set()

    for other in readable:
        if other.page_id == page_id:
            continue
        p = other.latest_payload

        inc_matches = [
            blk
            for blk in p.get("inclusion_blocks", [])
            if str(blk.get("target_page_id", "")) == page_id
        ]
        if inc_matches:
            impacted_ids.add(other.page_id)
            citing_inclusion_pages.append(
                {
                    "page_id": other.page_id,
                    "title": other.title,
                    "target_block_ids": sorted({str(b["target_block_id"]) for b in inc_matches}),
                    "pinned_revisions": sorted({int(b["target_revision"]) for b in inc_matches}),
                }
            )

        rel_types = sorted(
            {rel_type for rel_type, target in extract_all_relations(p) if target == page_id}
        )
        if rel_types:
            impacted_ids.add(other.page_id)
            inbound_relation_pages.append(
                {
                    "page_id": other.page_id,
                    "title": other.title,
                    "relation_types": rel_types,
                }
            )

        overlap_tags = sorted(target_tags & {str(t) for t in p.get("tags", [])})
        if overlap_tags:
            impacted_ids.add(other.page_id)
            shared_tag_pages.append(
                {
                    "page_id": other.page_id,
                    "title": other.title,
                    "shared_tags": overlap_tags,
                }
            )

        overlap_refs = sorted(target_source_refs & {str(s["ref"]) for s in p.get("sources", [])})
        if overlap_refs:
            impacted_ids.add(other.page_id)
            shared_source_pages.append(
                {
                    "page_id": other.page_id,
                    "title": other.title,
                    "shared_source_refs": overlap_refs,
                }
            )

    return {
        "page_id": page_id,
        "title": target_state.title,
        "current_revision": target_state.current_revision,
        "total_impacted_page_count": len(impacted_ids),
        "impacted_page_ids": sorted(impacted_ids),
        "citing_inclusion_pages": citing_inclusion_pages,
        "inbound_relation_pages": inbound_relation_pages,
        "shared_tag_pages": shared_tag_pages,
        "shared_source_pages": shared_source_pages,
    }
