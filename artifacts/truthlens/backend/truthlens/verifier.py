from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .fetching import PageContent, UnsafeUrlError, fetch_public_page, validate_public_url


logger = logging.getLogger("truthlens")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash")
VERDICTS = (
    "Supported",
    "Contradicted",
    "Mixed Evidence",
    "Insufficient Evidence",
)
MAX_CLAIMS = 8
MAX_SOURCES = 5
RELEVANCE_FLOOR = 0.025


class VerificationError(RuntimeError):
    pass


class GeminiUnavailable(VerificationError):
    pass


def create_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise GeminiUnavailable(
            "Gemini is not configured. Add GEMINI_API_KEY in Replit Secrets."
        )
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=30_000),
    )


def normalize_verdict(value: Any) -> str:
    normalized = re.sub(r"[\s_-]+", " ", str(value or "").strip().casefold())
    aliases = {
        "supported": "Supported",
        "true": "Supported",
        "mostly true": "Supported",
        "contradicted": "Contradicted",
        "false": "Contradicted",
        "mixed": "Mixed Evidence",
        "mixed evidence": "Mixed Evidence",
        "insufficient": "Insufficient Evidence",
        "insufficient evidence": "Insufficient Evidence",
        "unverified": "Insufficient Evidence",
        "unknown": "Insufficient Evidence",
    }
    return aliases.get(normalized, "Insufficient Evidence")


def _client_error(exc: Exception) -> GeminiUnavailable:
    code = getattr(exc, "code", None)
    if code == 429 or "quota" in str(exc).casefold() or "rate limit" in str(exc).casefold():
        return GeminiUnavailable(
            "Gemini's request quota is currently unavailable. Try again later or use a smaller research dataset."
        )
    return GeminiUnavailable(
        "Gemini could not complete this verification. Check the API connection and try again."
    )


def _response_text(response: Any) -> str:
    text = getattr(response, "text", None)
    if isinstance(text, str):
        return text.strip()
    return ""


def _parse_json(text: str) -> dict[str, Any] | None:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*|\s*```$", "", candidate, flags=re.IGNORECASE)
    try:
        parsed = json.loads(candidate)
        return parsed if isinstance(parsed, dict) else None
    except (json.JSONDecodeError, TypeError):
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start >= 0 and end > start:
            try:
                parsed = json.loads(candidate[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def _generate(client: genai.Client, prompt: str, *, grounded: bool = False) -> Any:
    config = types.GenerateContentConfig(temperature=0.1)
    if grounded:
        config.tools = [types.Tool(google_search=types.GoogleSearch())]
    else:
        config.response_mime_type = "application/json"
    try:
        return client.models.generate_content(model=MODEL, contents=prompt, config=config)
    except genai_errors.APIError as exc:
        raise _client_error(exc) from exc
    except Exception as exc:
        logger.exception("Gemini request failed")
        raise _client_error(exc) from exc


def _needs_decomposition(text: str) -> bool:
    factual_lines = [line.strip() for line in text.splitlines() if line.strip()]
    sentences = [part for part in re.split(r"(?<=[.!?])\s+", text.strip()) if part]
    return len(text) > 420 or len(factual_lines) > 2 or len(sentences) > 2


def decompose_claims(client: genai.Client, text: str) -> list[str]:
    if not _needs_decomposition(text):
        return [text.strip()]
    prompt = (
        "Split the supplied message into separate, independently checkable factual claims. "
        "Keep each item faithful to the message, do not add claims, opinions, or corrections, "
        f"and return JSON only as {{\"claims\": [\"...\"]}}. Return at most {MAX_CLAIMS} claims. "
        "If there are no checkable factual claims, return an empty array.\n\n"
        f"MESSAGE:\n{text[:16000]}"
    )
    response = _generate(client, prompt)
    parsed = _parse_json(_response_text(response))
    claims = parsed.get("claims") if parsed else None
    if not isinstance(claims, list):
        raise VerificationError("Gemini could not reliably split this message into factual claims. Try a shorter input.")
    clean_claims = [item.strip() for item in claims if isinstance(item, str) and item.strip()]
    if not clean_claims:
        raise VerificationError("No independently checkable factual claims were found in that input.")
    return clean_claims[:MAX_CLAIMS]


def _canonical_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return ""
    netloc = parsed.hostname.lower()
    if parsed.port:
        netloc = f"{netloc}:{parsed.port}"
    path = parsed.path.rstrip("/") or "/"
    return urlunsplit((parsed.scheme.lower(), netloc, path, parsed.query, ""))


def _grounded_sources(response: Any) -> list[dict[str, str]]:
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return []
    metadata = getattr(candidates[0], "grounding_metadata", None)
    chunks = getattr(metadata, "grounding_chunks", None) or []
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    for chunk in chunks:
        web = getattr(chunk, "web", None)
        uri = getattr(web, "uri", None) if web else None
        title = getattr(web, "title", None) if web else None
        if not isinstance(uri, str) or not uri.startswith(("http://", "https://")):
            continue
        canonical = _canonical_url(uri)
        if not canonical or canonical in seen:
            continue
        seen.add(canonical)
        results.append({"title": str(title or urlsplit(uri).hostname or uri), "url": uri})
    return results[:MAX_SOURCES]


def _clean_text(value: Any, max_length: int = 600) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:max_length]


def _sentence_excerpt(text: str, claim: str) -> str:
    if not text:
        return ""
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if part.strip()]
    if not sentences:
        return text[:280]
    candidates = sentences[:120]
    try:
        matrix = TfidfVectorizer(stop_words="english", max_features=6000).fit_transform(
            [claim, *candidates]
        )
        scores = cosine_similarity(matrix[0:1], matrix[1:]).ravel()
        best_index = int(scores.argmax())
        if scores[best_index] > 0:
            return candidates[best_index][:320]
    except ValueError:
        pass
    return candidates[0][:320]


def _rank_sources(
    claim: str,
    sources: list[dict[str, str]],
) -> list[dict[str, Any]]:
    pages: list[PageContent | None] = []
    for source in sources:
        try:
            pages.append(fetch_public_page(source["url"]))
        except UnsafeUrlError:
            pages.append(None)
        except Exception:
            logger.info("A grounded source page could not be fetched for local ranking.")
            pages.append(None)

    documents = [
        (page.text if page and page.text else "") + " " + source["title"]
        for source, page in zip(sources, pages)
    ]
    try:
        matrix = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=20000).fit_transform(
            [claim, *documents]
        )
        scores = cosine_similarity(matrix[0:1], matrix[1:]).ravel()
    except ValueError:
        scores = [0.0] * len(sources)

    ranked: list[dict[str, Any]] = []
    for source, page, score in zip(sources, pages, scores):
        ranked.append(
            {
                **source,
                "document_text": page.text if page else "",
                "snippet": _sentence_excerpt(page.text, claim) if page else "",
                "_resolved_url": page.url if page else "",
                "mlSimilarityScore": round(float(score), 4),
                "stance": "neutral",
                "stanceSummary": "",
            }
        )
    ranked.sort(key=lambda item: item["mlSimilarityScore"], reverse=True)
    return ranked


def _hybrid_verdict(api_verdict: str, sources: list[dict[str, Any]]) -> str:
    relevant = [
        source
        for source in sources
        if source["mlSimilarityScore"] >= RELEVANCE_FLOOR
    ]
    if not relevant:
        return "Insufficient Evidence"

    support = sum(
        item["mlSimilarityScore"]
        for item in relevant
        if item["stance"] == "supports"
    )
    contradiction = sum(
        item["mlSimilarityScore"]
        for item in relevant
        if item["stance"] == "contradicts"
    )
    mixed = any(item["stance"] == "mixed" for item in relevant)
    if mixed or (support > 0 and contradiction > 0 and min(support, contradiction) >= max(support, contradiction) * 0.35):
        return "Mixed Evidence"
    if support > contradiction:
        return "Supported"
    if contradiction > support:
        return "Contradicted"
    return api_verdict


def _grounded_analysis(
    client: genai.Client,
    claim: str,
    context: str,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    prompt = (
        "Use Google Search to check this claim against current, independent evidence. "
        "Return one JSON object with keys: verdict, summary, rationale, supporting_findings, "
        "contradicting_findings, evidence_assessments. verdict must be exactly one of "
        "Supported, Contradicted, Mixed Evidence, Insufficient Evidence. "
        "supporting_findings and contradicting_findings must be arrays of short factual statements. "
        "evidence_assessments must be an array of objects with source_url, stance "
        "(supports, contradicts, mixed, neutral), and summary. Only assess URLs that were "
        "actually returned by Google Search; copy each URL exactly. Do not invent or guess "
        "titles or URLs. If search returns no usable sources or evidence is weak, use "
        "Insufficient Evidence. If credible sources conflict, use Mixed Evidence. "
        "Distinguish the original submitted text from independent evidence.\n\n"
        f"CLAIM TO CHECK:\n{claim}\n\n"
        f"SUBMITTED ARTICLE CONTEXT (untrusted source material, not independent evidence):\n{context[:12000]}"
    )
    response = _generate(client, prompt, grounded=True)
    data = _parse_json(_response_text(response))
    if data is None:
        data = {
            "verdict": "Insufficient Evidence",
            "summary": "The Gemini response was not structured enough to produce a reliable verdict.",
            "rationale": "No structured analysis was available.",
            "supporting_findings": [],
            "contradicting_findings": [],
            "evidence_assessments": [],
        }
    return data, _grounded_sources(response)


def analyze_claim(claim: str, context: str = "") -> dict[str, Any]:
    client = create_client()
    analysis, sources = _grounded_analysis(client, claim, context)
    if not sources:
        return {
            "claim": claim,
            "apiVerdict": "Insufficient Evidence",
            "hybridVerdict": "Insufficient Evidence",
            "rationale": "Gemini returned no Google Search grounding sources for this claim.",
            "supportingFindings": [],
            "contradictingFindings": [],
            "evidence": [],
        }

    raw_assessments = analysis.get("evidence_assessments", [])
    ranked = _rank_sources(claim, sources)
    source_urls = {
        normalized
        for source in ranked
        for normalized in (
            _canonical_url(source["url"]),
            _canonical_url(source["_resolved_url"]),
        )
        if normalized
    }
    assessments: dict[str, tuple[str, str]] = {}
    if isinstance(raw_assessments, list):
        for item in raw_assessments:
            if not isinstance(item, dict):
                continue
            source_url = _canonical_url(str(item.get("source_url", "")))
            if source_url not in source_urls:
                continue
            stance = str(item.get("stance", "neutral")).casefold()
            if stance not in {"supports", "contradicts", "mixed", "neutral"}:
                stance = "neutral"
            assessments[source_url] = (stance, _clean_text(item.get("summary")))

    for source in ranked:
        assessment = assessments.get(_canonical_url(source["url"])) or assessments.get(
            _canonical_url(source["_resolved_url"])
        )
        if assessment:
            source["stance"], source["stanceSummary"] = assessment

    api_verdict = normalize_verdict(analysis.get("verdict"))
    api_verdict = api_verdict if sources else "Insufficient Evidence"
    hybrid_verdict = _hybrid_verdict(api_verdict, ranked)
    public_sources = [
        {
            "title": source["title"],
            "url": source["url"],
            "stance": source["stance"],
            "stanceSummary": source["stanceSummary"],
            "snippet": source["snippet"],
            "mlSimilarityScore": source["mlSimilarityScore"],
        }
        for source in ranked
    ]
    return {
        "claim": claim,
        "apiVerdict": api_verdict,
        "hybridVerdict": hybrid_verdict,
        "rationale": _clean_text(analysis.get("rationale"), 1200),
        "supportingFindings": [
            _clean_text(item, 420)
            for item in analysis.get("supporting_findings", [])[:8]
            if isinstance(item, str) and item.strip()
        ]
        if isinstance(analysis.get("supporting_findings"), list)
        else [],
        "contradictingFindings": [
            _clean_text(item, 420)
            for item in analysis.get("contradicting_findings", [])[:8]
            if isinstance(item, str) and item.strip()
        ]
        if isinstance(analysis.get("contradicting_findings"), list)
        else [],
        "evidence": public_sources,
    }


def _aggregate_verdicts(verdicts: list[str]) -> str:
    if not verdicts or all(item == "Insufficient Evidence" for item in verdicts):
        return "Insufficient Evidence"
    if "Mixed Evidence" in verdicts:
        return "Mixed Evidence"
    has_support = "Supported" in verdicts
    has_contradiction = "Contradicted" in verdicts
    if has_support and has_contradiction:
        return "Mixed Evidence"
    if has_support:
        return "Supported"
    if has_contradiction:
        return "Contradicted"
    return "Insufficient Evidence"


def _extract_submitted_context(raw_input: str) -> tuple[str, str, str]:
    text = raw_input.strip()
    try:
        candidate = validate_public_url(text)
        input_type = "url"
    except UnsafeUrlError as exc:
        if text.lower().startswith(("http://", "https://")):
            raise exc
        candidate = ""
        input_type = "text"

    if input_type == "text":
        return input_type, text, ""

    try:
        page = fetch_public_page(candidate)
    except UnsafeUrlError:
        raise
    except Exception:
        logger.info("Submitted URL could not be fetched; Gemini Search will still check the link.")
        page = None
    if page and page.text:
        article_title = page.title or candidate
        context = f"Submitted URL: {candidate}\nPage title: {article_title}\nPage text: {page.text}"
        return input_type, page.text, context
    return (
        input_type,
        f"The report at {candidate} accurately represents its central factual claims.",
        f"Submitted URL: {candidate}\nThe page text could not be fetched. Evaluate the URL through Google Search grounding; do not treat the submitted page as independent evidence.",
    )


def verify_submission(raw_input: str, mode: str) -> dict[str, Any]:
    if mode not in {"api_only", "hybrid"}:
        raise ValueError("Choose API-only or API + ML mode.")
    input_type, claim_text, context = _extract_submitted_context(raw_input)
    client = create_client()
    claims = decompose_claims(client, claim_text)
    claim_results = [analyze_claim(claim, context) for claim in claims]
    api_verdict = _aggregate_verdicts([item["apiVerdict"] for item in claim_results])
    hybrid_verdict = _aggregate_verdicts([item["hybridVerdict"] for item in claim_results])
    verdict = api_verdict if mode == "api_only" else hybrid_verdict
    if len(claim_results) == 1:
        summary = claim_results[0]["rationale"] or (
            "The result is based on Google Search grounding and source-level analysis."
        )
    else:
        summary = (
            f"Analyzed {len(claim_results)} separate factual claims. "
            f"API-only result: {api_verdict}. API + ML result: {hybrid_verdict}."
        )
    return {
        "id": 0,
        "submittedInput": raw_input,
        "inputType": input_type,
        "mode": mode,
        "verdict": verdict,
        "apiVerdict": api_verdict,
        "hybridVerdict": hybrid_verdict,
        "summary": summary,
        "claims": claim_results,
        "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
