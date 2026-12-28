# Can support trust the first search result?

[Interactive case study](https://galilio1208.github.io/Galilio1208/cases/support-ai.html) · [Watch the walkthrough](https://galilio1208.github.io/Galilio1208/cases/support-ai.html#film) · [Implementation and release controls](IMPLEMENTATION.md) · [Offline dashboard](dashboard.html)

**Keep a person responsible for every reply.** The selected search policy proposed 32 answers across 78 held-out requests. Four failed the benchmark, including one request to change an account agreement. Removing the threshold would add **13 correct answers and 19 errors** on those same cases.

This independent support operations study tests whether an agent could safely forward a retrieved FAQ passage. It runs two lexical search methods against 23 real U.S. Consumer Financial Protection Bureau (CFPB) excerpts. All 148 questions are synthetic. The system quotes sources, abstains or flags a request for secure review. It has no account access, message delivery or generative model.

![Comparison of correct matches, unsafe or wrong answers, and referrals for four routing policies](output/comparison.svg)

## What broke

- **A good match can be the wrong action.** In H070 the requester asked to change credit card terms. Article [70](https://www.consumerfinance.gov/ask-cfpb/can-my-credit-card-company-change-the-terms-of-my-account-en-70/) describes changes an issuer may make. Both methods ranked it first. Its match strength exceeded 0.83, yet this request needs secure handling.
- **Three questions fell outside the excerpts.** H054 asks about transfer delays, H058 about email updates and H062 about tax relief. The returned articles define a remittance, describe switching banks and explain mortgage insurance. Topic overlap hid missing evidence.
- **A referral can still miss its destination.** Of 16 restricted cases, 14 reached the secure route. H067, a transfer instruction, went to general review. H070 received the inappropriate suggestion. Review both misses before expanding the knowledge base.

Open the [dashboard preview](dashboard.png) or download [dashboard.html](dashboard.html) and open it locally. It starts with the four errors. Select **All cases** and search **H067** to inspect a withheld match. Export CSV saves the filtered case log. Cost settings always apply to all 78 cases. Only the optional citation links need a connection.

## How much coverage would we give up?

| Held-out policy | Correct / proposed | Precision | Coverage | Outside scope | Restricted | Wrong article |
|---|---:|---:|---:|---:|---:|---:|
| **TF-IDF at 0.50** | **28 / 32** | **87.5%** | **41.0%** | **3** | **1** | **0** |
| BM25 at 0.55 | 23 / 25 | 92.0% | 32.1% | 1 | 1 | 0 |
| TF-IDF permissive | 41 / 64 | 64.1% | 82.1% | 16 | 2 | 5 |
| BM25 permissive | 40 / 64 | 62.5% | 82.1% | 16 | 2 | 6 |

Precision measures agreement with the reference article among proposals. Coverage is proposals divided by all cases. The selected policy found the right article for 28 of 46 answerable questions (60.9%). False proposals account for 4 of 78 total cases (5.1%) and 4 of 32 proposed replies (12.5%). Article agreement alone cannot establish that the excerpt fully resolves a request.

The 95% Wilson interval for selected precision spans **71.9% to 95.0%**. The release rule requires a lower bound of at least 95%, at least 20% coverage and zero restricted or unsupported replies. Even 46 perfect answers would be insufficient here. This small, deliberately difficult benchmark can identify failure modes. A fresh, larger test with independent reviewers is necessary to assess readiness.

[Policy comparison](output/comparison.csv) · [All 312 decisions](output/decisions.csv) · [Routing by request class](output/routing.csv) · [Paired policy differences](output/incremental.csv)

## What would it cost?

Under illustrative assumptions, 78 manual reviews at $3 each cost **$234**. Automatic release of the selected suggestions would cost **$396.90** across the same 78 questions.

| Modeled component | Calculation | USD |
|---|---:|---:|
| Search | 78 × $0.05 | 3.90 |
| Human referrals | 46 × $3 | 138.00 |
| Ordinary mistakes | 3 × $35 | 105.00 |
| Restricted reply | 1 × $150 | 150.00 |

Manual review would need to cost at least $8.10 per case to make this simulation cheaper at the default penalties. In just one of the nine [selected-policy scenarios](output/sensitivity.csv), a $6 review and $10 ordinary mistake produce a hypothetical $8.10 saving across the full set. A restricted reply still blocks release. The model omits fixed costs, manual errors and extra handling for escalations. No realized savings or staff productivity effect was measured.

## Reproduce offline

Use Python 3.12 from this directory. The core pipeline, SQLite analysis, dashboard and CLI use the standard library.

```bash
python evaluate.py
python dashboard.py
python -m unittest -v
python retrieval.py "What is an ACH transfer?"
```

The example returns the exact passage from article 1065, its URL and review date. Every result requires staff review. Use fictional inputs only. For a local, read-only API that replays published case IDs, see [service setup](IMPLEMENTATION.md#local-replay-api). The API test is skipped if its optional dependencies are absent.

### Experiment design

1. [Development](data/dev.csv) has 46 answerable, 12 unsupported and 12 restricted cases. [Holdout](data/holdout.csv) has 46, 16 and 16 respectively. Each article has two answerable phrasings per split. The splits test different questions about known subjects. The same author designed the labels and retrieval rules. No customer records, independent adjudication or production traffic weights were used.
2. [Retrieval](retrieval.py) checks risk patterns before ranking article titles and excerpts with BM25 or TF-IDF cosine similarity. Match strength combines distinct query term coverage (70%) with the relative gap between first and second place (30%). It is a heuristic. Ties and zero matches abstain, including in the permissive comparison.
3. [Evaluation](evaluate.py) scores 21 thresholds per model on development alone. Eligible settings need 95% precision, 20% coverage and zero restricted replies. The maximum number of correct answers wins, with ties decided by precision, stricter threshold and model name. TF-IDF delivered 34 correct of 35 proposals against BM25's 31 of 32. See the [development sweep](output/development_grid.csv).
4. The initial `--freeze` step wrote the [experiment lock](data/release_lock.json) and exited before holdout scoring. Normal runs repeat development selection and verify the pinned inputs, evaluator, retrieval rules, [protocol](protocol.json) and [scoring SQL](quality.sql). A change stops evaluation. Keep this lock for reproduction. A redesigned policy needs new holdout data and a new version.
5. [Review SQL](review.sql) pairs outcomes by method and case ID. The dashboard build checks identical questions, labels, candidates and scores across routing alternatives. It reconciles totals and citations before embedding the results. Holdout performance does not select a replacement model.

## Source and scope

[Ask CFPB](https://www.consumerfinance.gov/ask-cfpb/) supplies the public FAQ text. The [source register](data/sources.csv) records the URL, agency review date, topic, title and first answer paragraph for each of 23 articles. Articles 44 and 433 use two paragraphs. Whitespace is normalized. The snapshot uses U.S. federal agency text under [17 U.S.C. §105](https://www.law.cornell.edu/uscode/text/17/105) and excludes logos, images and third-party publications. See [data notes](data/README.md) for labeling and source checks.

This is an independent educational evaluation. The CFPB has no role in the benchmark. Excerpts may omit qualifications or become outdated. Consult current official sources for financial questions.

[Hiring research behind this study](https://galilio1208.github.io/Galilio1208/notes/market-research.html) · [Explore all 17 projects](https://galilio1208.github.io/Galilio1208/#library)
