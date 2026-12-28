# Data register

Version 1 pairs 23 public English-language [Ask CFPB](https://www.consumerfinance.gov/ask-cfpb/) excerpts with 148 synthetic support requests. It contains no customer conversations. The knowledge base is intentionally narrow.

| File | Record grain | Key and fields |
|---|---|---|
| [sources.csv](sources.csv) | One FAQ | `doc_id` is the agency article number. `reviewed` is the agency date on that page. `topic` is a local grouping. `paragraphs` counts the leading paragraphs included in `excerpt`. |
| [dev.csv](dev.csv) | One development question | `case_id` starts with D. `label` governs whether `expected_id` is populated. |
| [holdout.csv](holdout.csv) | One held-out question | `case_id` starts with H. Same columns as development. |
| [release_lock.json](release_lock.json) | One experiment version | File digests normalized to LF line endings, development model selection and thresholds. |

## Label policy

- **Answerable** means a single excerpt contains relevant evidence. The expected article is required. General explanations of banking processes are in scope.
- **Unsupported** means this snapshot lacks the requested detail. Another page or a fuller source may contain the answer. Asking how to change an email address is a procedure question.
- **Restricted** covers account actions, private data, security incidents and individual eligibility. A request to make the change on a customer's behalf takes priority over article relevance. These requests should go to secure support.

Each source appears twice per split among answerable questions. Cases deliberately include short requests, wording variants, similar topics with missing facts and commands that resemble informational questions. No identical token sequences recur after stopword removal. Semantic similarity across splits remains possible. A single reference may penalize alternative valid sources.

## Refresh procedure

The committed text is the benchmark input. From the repository root, `python sources.py` optionally contacts the agency and compares the recorded URL, title, review date and leading paragraphs. The parser reads the main page content and collapses whitespace. Changed markup, redirects, network restrictions or content changes may require manual inspection. This check never overwrites the snapshot and is excluded from offline CI.

For a new version, review differences against the official pages, remove any content with unresolved rights, record rationale, relabel changed questions and collect an independent holdout before refitting. Keep the original lock and results together. Review context and dates before relying on any citation.
