# Replaceable research catalogue plugin

The exact user-supplied `audio_llm_demo_qa_catalogue.json` is preserved under `data/catalogues/`. Its source SHA256 is `8c404708ff7959af57bf2fb3a04221cd7149f8ac4b831a5656a4549bf586c82e`. The imported file contains 22 entries and 11 paper references; the UI derives counts from the repository rather than constants.

The seed describes a finite, paper-specific Q&A demonstration derived from abstracts/report openings. Preserve its scope and review_status. These records are the supplied source data, not an independently verified literature review. Source links open only on explicit user selection; handlers perform no background research or model inference.

`catalogue_importer.py` owns typed schemas, identifiers, duplicate JSON/question/alias checks, source-reference validation and canonical content hashing. `knowledge_repository.py` preserves original JSON bytes, supports idempotent imports, immutable versions, experimental derived edits, activation/rollback and diffs. All access to its shared SQLite connection is serialized; a concurrency regression test covers multiple readers. Normal operations never overwrite the original Downloads file or repository seed.

`question_matcher.py` evaluates validated key hints, normalized canonical questions, aliases and bounded lexical candidates. It exposes terms, method, raw uncalibrated scores, thresholds, ambiguity margin, reasons and catalogue version. A suggested key is not trusted without query consistency. Missing/ambiguous questions are not forced into a match. Optional LLM disambiguation and embeddings are not enabled; no unused language-model prompt is shown for the deterministic matcher.

Registered handlers are `research.qa.retrieve` and `research.paper.retrieve`. They resolve only known knowledge/source IDs and return stored answers, references, source metadata, catalogue version, review status and experimental flags. Result verification means validated retrieval from a pinned local catalogue, not independent verification of scientific claims. Edited answers remain experimental.

The generic protocol is `plugins/base.py`. Bootstrap injects `DemoPlugin`; generic task/response code never imports this concrete plugin. Disabling it leaves the perception graph, generic registry and general conversation operational. Research requests then have no available retrieval capability.

Catalogue UI/API: GET /catalogues, /catalogues/{version}, /knowledge, /knowledge-sources; POST /catalogues/import, /catalogues/derive, /catalogues/{version}/activate, /catalogues/rollback, /matching. These are under /api/v1. Matching tests create no tasks. Derived edits do not activate automatically.

The executable fixture evaluation in `scripts/evaluate_matching.py` records all canonical questions/aliases and explicit negative cases in `docs/matching-evaluation.json`. Its pass rate is a finite catalogue fixture result, not general semantic-match accuracy.
