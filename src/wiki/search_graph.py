"""Permission-aware symptom/task search, similarity matching, and knowledge graph traversal.

# [PLANS]: 6. Implement stable fragment references, historical views, permission-aware search and graph access.
# [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections import Counter, deque
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, Literal

from wiki.auth import AccessRule, Action, PageAccessContext, Principal, evaluate_access
from wiki.contract import extract_all_relations, iter_all_blocks
from wiki.storage import PageSummary, QueryStore, StoredPageState, WikiStorage
from wiki.vector_index import (
    COSINE_FLOOR,
    SIMILAR_COSINE_FLOOR,
    SIMILAR_VECTOR_WEIGHT,
    VectorIndex,
    VectorMatch,
    classify_query,
    rrf_merge,
)

logger = logging.getLogger(__name__)

# Similarity gate thresholds for server-side duplicate interception on page
# creation. The token score weights shared tags 2.0, title terms 2.5,
# symptom terms 3.0 and search-phrase terms 2.5, so a near-duplicate
# (same title, tags and phrases) scores well above 40, while a distinct
# page that merely shares a couple of tags and title words stays under
# ~12. 35 therefore blocks duplicates without blocking neighbours, and a
# semantic cosine of 0.85 (floor for surfacing is 0.6) means near-identical
# meaning even when wording differs. Matches between the weak floor and
# the strong gate only produce a hint on the saved response.
STRONG_SIMILAR_SCORE = 35.0
STRONG_SIMILAR_COSINE = 0.85
WEAK_SIMILAR_SCORE = 12.0


def is_strong_similar(match: Mapping[str, Any]) -> bool:
    """Return True when a similar-page match is strong enough to block creation."""
    semantic = match.get("semantic_score")
    return float(match["score"]) >= STRONG_SIMILAR_SCORE or (
        isinstance(semantic, (int, float)) and semantic >= STRONG_SIMILAR_COSINE
    )


def split_similar_matches(
    matches: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split similar matches into (blocking strong, hint-only weak) lists."""
    strong = [dict(m) for m in matches if is_strong_similar(m)]
    weak = [
        dict(m)
        for m in matches
        if not is_strong_similar(m) and float(m["score"]) >= WEAK_SIMILAR_SCORE
    ]
    return strong, weak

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


async def _fts_search_branch(
    query_store: QueryStore,
    rules: Sequence[AccessRule],
    principal: Principal,
    source_ip: str | None,
    clean_query: str,
    limit: int,
) -> tuple[
    list[tuple[float, StoredPageState, list[str]]],
    dict[str, dict[str, tuple[str, set[str]]]],
    list[StoredPageState],
]:
    """FTS5 branch: candidates -> readable -> token scoring.

    Returns (token-scored states, per-page field data for every readable
    page, readable states). Field data covers all readable pages because
    the similar-pages pass needs it for every one of them.
    """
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
    return scored, field_data_by_id, readable


async def _safe_query_text(
    vector_index: VectorIndex, text: str
) -> list[VectorMatch]:
    """Vector query that degrades to no matches instead of failing the call.

    A dead vector channel must never kill search or similarity lookup —
    FTS5 alone is the safe fallback.
    """
    try:
        return await vector_index.query_text(text)
    except Exception as exc:  # noqa: BLE001 - see docstring
        logger.warning("Vector query failed, continuing without it: %s", exc)
        return []


async def _vector_search_branch(
    query_store: QueryStore,
    rules: Sequence[AccessRule],
    principal: Principal,
    source_ip: str | None,
    clean_query: str,
    vector_index: VectorIndex,
) -> tuple[
    dict[str, VectorMatch],
    dict[str, tuple[str, int, str, str, str]],
    dict[str, tuple[set[str], set[str]]],
]:
    """Vector branch: embed + query, filtered by read access from D1.

    Returns (matches by page id, display fields by page id, similarity
    signals by page id). Display is (title, revision, page_kind, summary,
    review_by); signals are (lowercased tags, title/symptom/phrase tokens)
    for the similar-pages pass. Readability is always computed from D1 —
    never from Vectorize metadata — and from the FULL readable set, not
    the FTS candidate subset, so a vector-only hit is never dropped.
    """
    raw = await _safe_query_text(vector_index, clean_query)
    kept = [match for match in raw if match.score >= COSINE_FLOOR]
    if not kept:
        return {}, {}, {}

    display: dict[str, tuple[str, int, str, str, str]] = {}
    signals: dict[str, tuple[set[str], set[str]]] = {}
    if _needs_full_pages(rules):
        readable = _filter_readable_pages(
            await query_store.list_active_pages(), rules, principal, source_ip
        )
        readable_ids = {state.page_id for state in readable}
        for state in readable:
            payload = state.latest_payload
            display[state.page_id] = (
                state.title,
                state.current_revision,
                state.page_kind,
                payload["summary"],
                payload["review_by"],
            )
            signals[state.page_id] = (
                {str(t).lower() for t in payload["tags"]},
                _similar_tokens(_extract_field_data(payload)),
            )
    else:
        summaries = await query_store.list_active_page_summaries()
        readable_ids = set()
        for summary in summaries:
            if evaluate_access(
                rules, principal, Action.READ, _summary_context(summary), source_ip
            ).allowed:
                readable_ids.add(summary.page_id)
                display[summary.page_id] = (
                    summary.title,
                    summary.current_revision,
                    summary.page_kind,
                    summary.summary,
                    summary.review_by,
                )
                signals[summary.page_id] = (
                    {str(t).lower() for t in summary.tags},
                    tokenize_text(summary.title)
                    | tokenize_text(summary.symptoms_text)
                    | tokenize_text(summary.phrases_text),
                )

    matches = {match.page_id: match for match in kept if match.page_id in readable_ids}
    return (
        matches,
        {page_id: display[page_id] for page_id in matches},
        {page_id: signals[page_id] for page_id in matches},
    )


async def search_wiki_pages(
    storage: WikiStorage,
    query_store: QueryStore,
    principal: Principal,
    source_ip: str | None,
    query: str,
    limit: int,
    vector_index: VectorIndex | None = None,
) -> dict[str, Any]:
    """Search readable Wiki records by symptoms, errors, or task descriptions.

    Hybrid retrieval: the query is routed by shape — exact lookups
    (CVE numbers, versions, paths, single tokens) run FTS5 only; natural
    language questions run the vector channel only; ambiguous queries run
    both and merge with reciprocal rank fusion. A semantic query whose
    vector channel returns nothing falls back to FTS5, so an empty or
    not-yet-backfilled index degrades to plain FTS5 search. With no
    vector_index (local dev, bindings missing) this is exactly the old
    FTS5-only path: same queries, same scores, zero extra cost.

    # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
    """
    clean_query = query.strip()
    if not clean_query:
        return {"query": "", "count": 0, "results": []}

    rules = await storage.list_access_rules()
    route = classify_query(clean_query) if vector_index is not None else "exact"

    fts_scored: list[tuple[float, StoredPageState, list[str]]] = []
    field_data_by_id: dict[str, dict[str, tuple[str, set[str]]]] = {}
    readable: list[StoredPageState] = []
    vector_by_id: dict[str, VectorMatch] = {}
    vector_display: dict[str, tuple[str, int, str, str, str]] = {}
    vector_signals: dict[str, tuple[set[str], set[str]]] = {}

    if route == "both" and vector_index is not None:
        # FTS and vector are independent: run them concurrently.
        (fts_scored, field_data_by_id, readable), (
            vector_by_id,
            vector_display,
            vector_signals,
        ) = await asyncio.gather(
            _fts_search_branch(query_store, rules, principal, source_ip, clean_query, limit),
            _vector_search_branch(
                query_store, rules, principal, source_ip, clean_query, vector_index
            ),
        )
    elif route == "semantic" and vector_index is not None:
        vector_by_id, vector_display, vector_signals = await _vector_search_branch(
            query_store, rules, principal, source_ip, clean_query, vector_index
        )
        if not vector_by_id:
            # Empty index or no semantic hit: fall back to FTS5.
            fts_scored, field_data_by_id, readable = await _fts_search_branch(
                query_store, rules, principal, source_ip, clean_query, limit
            )
            route = "exact"
    else:
        fts_scored, field_data_by_id, readable = await _fts_search_branch(
            query_store, rules, principal, source_ip, clean_query, limit
        )

    fts_by_id = {state.page_id: state for _, state, _ in fts_scored}
    fts_matched = {state.page_id: matched for _, state, matched in fts_scored}
    fts_ids = [state.page_id for _, state, _ in fts_scored]
    vec_ids = sorted(vector_by_id, key=lambda pid: (-vector_by_id[pid].score, pid))
    if fts_scored and vector_by_id:
        merged = rrf_merge([fts_ids, vec_ids])
        ordered_ids = [page_id for page_id, _ in merged]
        scores = {page_id: round(score, 4) for page_id, score in merged}
    elif vector_by_id:
        ordered_ids = vec_ids
        scores = {page_id: round(vector_by_id[page_id].score, 4) for page_id in vec_ids}
    else:
        ordered_ids = fts_ids
        scores = {state.page_id: score for score, state, _ in fts_scored}

    # Similarity universe: every readable page from either channel, with
    # (lowercased tags, similarity tokens) per page. The exact-only path
    # keeps the original universe (FTS candidates) and therefore the
    # original similar_page_ids.
    universe: dict[str, tuple[set[str], set[str]]] = {}
    for state in readable:
        universe[state.page_id] = (
            {str(t).lower() for t in state.latest_payload["tags"]},
            _similar_tokens(field_data_by_id[state.page_id]),
        )
    for page_id, (tags, tokens) in vector_signals.items():
        universe.setdefault(page_id, (tags, tokens))

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    results: list[dict[str, Any]] = []
    for page_id in ordered_ids[: max(1, min(limit, 50))]:
        if page_id in fts_by_id:
            state = fts_by_id[page_id]
            payload = state.latest_payload
            title = state.title
            revision = state.current_revision
            page_kind = state.page_kind
            summary = payload["summary"]
            review_by = payload["review_by"]
            matched_fields = list(fts_matched[page_id])
        else:
            title, revision, page_kind, summary, review_by = vector_display[page_id]
            matched_fields = []
        if page_id in vector_by_id:
            matched_fields = [*matched_fields, "semantic"]

        # Indicate similar readable records sharing tags or overlapping title/symptom tokens.
        page_tags, page_tokens = universe[page_id]
        similar_ids = sorted(
            other
            for other, (other_tags, other_tokens) in universe.items()
            if other != page_id
            and (page_tags & other_tags or len(page_tokens & other_tokens) >= 2)
        )

        results.append(
            {
                "page_id": page_id,
                "revision": revision,
                "title": title,
                "page_kind": page_kind,
                "summary": summary,
                "review_by": review_by,
                "review_by_reached": str(review_by) <= today,
                "score": scores[page_id],
                "matched_fields": matched_fields,
                "similar_page_ids": similar_ids,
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
    vector_index: VectorIndex | None = None,
) -> dict[str, Any]:
    """Surface existing readable pages similar to a proposed submission with reasons.

    Helps agents decide whether to amend an existing record or create a new page.
    With a vector index, the semantic channel runs alongside token scoring:
    a page whose wording differs but whose meaning matches (cosine at or
    above the floor) is added with a "Semantic similarity" reason, and a
    page matching on both channels is boosted. Vector scores only ever
    apply to pages the caller can already read.
    # [ACCEPTANCE]: 6. Search can retrieve previous records using symptoms or task descriptions and indicate similar records. Results and referenced material enforce read permissions.
    """
    rules = await storage.list_access_rules()
    candidate_title_tokens = tokenize_text(title)
    candidate_symptom_tokens = tokenize_text(" ".join(symptoms))
    candidate_phrase_tokens = tokenize_text(" ".join(search_phrases))
    candidate_tags = {t.strip().lower() for t in tags if t.strip()}

    # The vector query needs nothing from D1, so it runs concurrently with
    # the candidate fetch in either branch below.
    similar_query_text = "\n".join(
        part for part in (title, " ".join(symptoms), " ".join(search_phrases)) if part.strip()
    )

    # Score against the payload-free summaries (title/symptoms/phrases/tags from
    # the FTS row): the full payload JSON is never loaded, so this stays cheap
    # no matter how large the wiki grows. The signals are exactly the ones the
    # scorer reads, so recall is unchanged. When a rule conditions on page
    # categories — which only the payload carries — fall back to full pages.
    raw_vector: list[VectorMatch] = []
    if _needs_full_pages(rules):
        if vector_index is not None:
            candidate_pages, raw_vector = await asyncio.gather(
                query_store.list_active_pages(),
                _safe_query_text(vector_index, similar_query_text),
            )
        else:
            candidate_pages = await query_store.list_active_pages()
        readable = _filter_readable_pages(candidate_pages, rules, principal, source_ip)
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
        if vector_index is not None:
            summaries, raw_vector = await asyncio.gather(
                query_store.list_active_page_summaries(),
                _safe_query_text(vector_index, similar_query_text),
            )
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

    # Semantic channel: only pages the caller can already read, and only
    # matches at or above the cosine floor. A vector-only match surfaces
    # with a "Semantic similarity" reason; a both-channels match is boosted.
    readable_ids = {row[0] for row in scored_inputs}
    vector_scores = {
        match.page_id: match.score
        for match in raw_vector
        if match.page_id in readable_ids and match.score >= SIMILAR_COSINE_FLOOR
    }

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
        vector_score = vector_scores.get(page_id)
        if vector_score is not None:
            score += SIMILAR_VECTOR_WEIGHT * (vector_score - SIMILAR_COSINE_FLOOR)
            reasons.append(f"Semantic similarity: {vector_score:.2f}")
        if score > 0:
            matches.append(
                {
                    "page_id": page_id,
                    "title": title_out,
                    "revision": revision,
                    "review_by": review_by,
                    "score": round(score, 3),
                    "semantic_score": (
                        round(vector_score, 3) if vector_score is not None else None
                    ),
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
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    node_meta: dict[str, dict[str, Any]] = {}
    relation_triples: list[tuple[str, str, str]] = []

    if _needs_full_pages(rules):
        readable = _filter_readable_pages(
            await query_store.list_active_pages(), rules, principal, source_ip
        )
        for state in readable:
            node_meta[state.page_id] = {
                "page_id": state.page_id,
                "title": state.title,
                "page_kind": state.page_kind,
                "revision": state.current_revision,
                "tags": list(state.latest_payload["tags"]),
                "categories": list(state.latest_payload["categories"]),
                "review_by": state.latest_payload["review_by"],
                "review_by_reached": str(state.latest_payload["review_by"]) <= today,
            }
            for rel_type, target in extract_all_relations(state.latest_payload):
                relation_triples.append((state.page_id, rel_type, target))
    else:
        summaries, all_relations = await asyncio.gather(
            query_store.list_active_page_summaries(),
            query_store.list_active_page_relations(),
        )
        for summary in summaries:
            if evaluate_access(
                rules, principal, Action.READ, _summary_context(summary), source_ip
            ).allowed:
                node_meta[summary.page_id] = {
                    "page_id": summary.page_id,
                    "title": summary.title,
                    "page_kind": summary.page_kind,
                    "revision": summary.current_revision,
                    "tags": list(summary.tags),
                    "categories": [],
                    "review_by": summary.review_by,
                    "review_by_reached": str(summary.review_by) <= today,
                }
        relation_triples = all_relations

    all_edges: list[dict[str, Any]] = []
    adjacency: dict[str, set[str]] = {pid: set() for pid in node_meta}
    for from_pid, rel_type, target in relation_triples:
        if from_pid not in node_meta or target not in node_meta:
            continue
        all_edges.append(
            {
                "from_page_id": from_pid,
                "type": rel_type,
                "to_page_id": target,
            }
        )
        adjacency[from_pid].add(target)
        adjacency[target].add(from_pid)

    if include_tag_links:
        pages_by_tag: dict[str, list[str]] = {}
        for pid, meta in node_meta.items():
            for tag in meta["tags"]:
                pages_by_tag.setdefault(str(tag), []).append(pid)
        shared_pairs: dict[tuple[str, str], set[str]] = {}
        # Cap per-tag fanout and total shared_tag pairs to avoid O(N^2) edge explosion.
        max_pages_per_tag = 50
        max_shared_pairs = 500
        for tag, pids in sorted(pages_by_tag.items()):
            unique_pids = sorted(set(pids))
            if len(unique_pids) > max_pages_per_tag:
                continue
            for i, pid_a in enumerate(unique_pids):
                for pid_b in unique_pids[i + 1 :]:
                    pair = (pid_a, pid_b)
                    if pair not in shared_pairs and len(shared_pairs) >= max_shared_pairs:
                        continue
                    shared_pairs.setdefault(pair, set()).add(tag)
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
        if root_page_id not in node_meta:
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
        included_ids = set(node_meta.keys())

    nodes = [
        meta
        for pid, meta in sorted(node_meta.items())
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
