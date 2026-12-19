# Реестр источников и прав (производная таблица)

Сгенерировано из `01_source_registry.json` (2026-12-18). Не редактировать вручную.

Права: `analysis train redistribute commercial`; `+` разрешено, `−` запрещено или неизвестно.
«Неизвестно» = все четыре минуса (правило из `03_labeling_rules.md`).

| id | тип | название | лицензия | доступ | объём | права | решение |
|---|---|---|---|---|---|---|---|
| casino | corpus | [CaSiNo: A Corpus of Campsite Negotiation Dialogues](https://github.com/kushalchawla/CaSiNo) | CC-BY-4.0 | public |  1 030 dialogues | `+ + + +` | include |
| craigslist_bargains | corpus | [CraigslistBargains (He et al. 2018)](https://huggingface.co/datasets/stanfordnlp/craigslist_bargains) | UNKNOWN | public |  6 682 dialogues | `− − − −` | link-only |
| dond | corpus | [Deal or No Deal? End-to-End Learning for Negotiation Dialogues](https://github.com/facebookresearch/end-to-end-negotiator) | CC-BY-NC-4.0 | public |  12 234 dialogue perspectives (6117 pairs) in data/negotiate/data.txt | `+ − − −` | exclude |
| negochat | corpus | [Negochat Corpus of Human-agent Negotiation Dialogues (LREC 2016)](https://github.com/vaskonov/negochat_corpus) | Apache-2.0 | public |  105 dialogues | `+ + + +` | include |
| language_of_bargaining | corpus | [ChicagoHAI language-of-bargaining](https://huggingface.co/datasets/ChicagoHAI/language-of-bargaining) | CC-BY-NC-SA-4.0 | public |  not counted | `+ − − −` | exclude |
| gong_call_playbook | corpus | [Gong Call Playbook dataset (B2B sales, 5 classification tasks)](https://huggingface.co/datasets/gong-io-research/call-playbook) | OTHER | gated |  1K-10K annotated samples (card size class), not dialogues | `− − − −` | exclude-until-terms-read |
| salesworlds | corpus | [SalesWorlds (Endgame Labs) - synthetic B2B sales world](https://huggingface.co/datasets/EndgameLabs/SalesWorlds) | CC-BY-4.0 | gated |  one fictional company-year of CRM/calls/email; call transcripts with per-turn timestamps | `+ + + +` | include-after-gate |
| salesbot2 | corpus | [miulab/SalesBot2.0](https://huggingface.co/datasets/miulab/SalesBot2.0) | UNKNOWN | public |  1K-10K rows | `− − − −` | exclude |
| hf_sales_conversations_scrapes | corpus | [Various HF 'sales-conversations' uploads (goendalf666, ibarbelo sample, spar-ai, DeepMostInnovations)](https://huggingface.co/datasets?search=sales-conversations) | UNKNOWN | public |  unknown | `− − − −` | exclude |
| anthropic_persuasion | corpus | [Anthropic/persuasion](https://huggingface.co/datasets/Anthropic/persuasion) | CC-BY-NC-SA-4.0 | public |  not counted | `+ − − −` | exclude |
| fetchai_examples | reference-code | [fetchai/innovation-lab-examples (official uAgents / ASI:One examples)](https://github.com/fetchai/innovation-lab-examples) | MIT | public |  1 662 stars | `n/a` | include |
| competitor_hyperbound | product | [Hyperbound](https://www.hyperbound.ai/pricing) | N/A | — |  — | `n/a` | competitor-watch |
| competitor_second_nature | product | [Second Nature](https://secondnature.ai/) | N/A | — |  — | `n/a` | competitor-watch |
| competitor_quantified | product | [Quantified.ai](https://www.quantified.ai/pricing) | N/A | — |  — | `n/a` | competitor-watch |
| competitor_yoodli | product | [Yoodli](https://yoodli.ai/pricing) | N/A | — |  — | `n/a` | competitor-watch |
| competitor_elsa | product | [ELSA Speak / ELSA Business](https://elsaspeak.com/en/enterprise/pricing) | N/A | — |  — | `n/a` | competitor-watch |
| competitor_speak | product | [Speak for Business](https://www.speak.com/business) | N/A | — |  — | `n/a` | competitor-watch |
| competitor_dojosales | product | [DojoSales](https://dojosales.com/) | N/A | — |  — | `n/a` | direct-competitor |
| competitor_lateral | product | [Lateral](https://www.uselateral.app/sales-roleplay/english) | N/A | — |  — | `n/a` | direct-competitor |
| competitor_witspeak | product | [WitSpeak](https://witspeak.ai/employee-training/sales) | N/A | — |  — | `n/a` | direct-competitor |
| competitor_pavone | product | [Pavone](https://pavone.ai/) | N/A | — |  — | `n/a` | competitor-watch |
| competitor_saleplay | product | [SalePlay](https://saleplay.co/) | N/A | — |  — | `n/a` | competitor-watch |
| adjacent_poised | product | [Poised (shut down 2026-10-08)](https://www.poised.com/) | N/A | — |  — | `n/a` | counter-example |
| adjacent_whisperr | product | [Whisperr (real-time translation) + its 2026 survey](https://whisperr.co/research/language-barriers-business-growth-2026) | N/A | — |  — | `n/a` | market-evidence-weak |

## Ограничения по каждой записи

**casino**
- Attribution to the CaSiNo authors required (CC BY 4.0).
- Every dialogue carries demographics (age, gender, ethnicity, education) and personality scores; these fields must be dropped before any use.
- Domain is consumer campsite allocation, not B2B. Objection taxonomy is absent; a price/quantity proxy must be documented.

**craigslist_bargains**
- Collected from Craigslist postings via AMT; posting text and images are third-party content.
- No licence text found, so nothing may be used until the authors clarify.
- Listing images and item descriptions are the riskiest part.

**dond**
- NonCommercial: cannot be used to train or evaluate a product that is sold, including an internal commercial pilot.
- Highly templated language ('i would like 4 hats and you can have the rest'); low stylistic value even where it is legal.
- The 5808 vs 6117 count discrepancy is unresolved in the repo.

**negochat**
- Tiny (105 dialogues) and Wizard-of-Oz: a human 'wizard' normalised utterances, so the text is cleaner than real speech.
- Candidate/employer salary negotiation maps to the freelancer segment, not to B2B first calls.
- NOTICE-style attribution and change indication are polite practice under Apache 2.0.

**language_of_bargaining**
- NonCommercial + ShareAlike: ShareAlike would force the derived corpus, and anything built on it, to carry the same licence.
- Derived from CraigslistBargains, which itself has no licence - a second reason not to touch it.

**gong_call_playbook**
- Anonymised samples drawn from real enterprise calls: consent chain is not visible to us.
- Gated with custom terms that we have not read; nothing may be assumed.
- Samples are classification rows, not full dialogues, so they could not train a coach even if licensed.

**salesworlds**
- Synthetic: usable as a schema/realism reference and as licensed B2B-shaped text, but never as evidence about real buyers.
- Gate must be accepted before download.

**salesbot2**
- No licence text at all.

**hf_sales_conversations_scrapes**
- Appear to be scraped or model-generated with no provenance; several are instruction-tuning forks of the same unknown source.
- One is explicitly described as synthetic and still unlicensed.

**anthropic_persuasion**
- NonCommercial + ShareAlike.
- Debate/persuasion essays, not sales dialogue.

**fetchai_examples**
- Code licence only; it says nothing about any dataset an example might reference.

**competitor_hyperbound**
- Sells to sales enablement, not to individuals; no English-as-second-language positioning.

**competitor_second_nature**
- The enterprise incumbent pattern: methodology scoring, not language coaching.

**competitor_quantified**
- Quote-only enterprise; confirms the budget holder is the sales org.

**competitor_yoodli**
- The individual-priced floor for 'speech coach'. Its training-data policy is the exact clause our privacy copy must beat.

**competitor_elsa**
- Language-training budget with a published per-seat price; a credible substitution path for a buyer who wants English, not negotiation.

**competitor_speak**
- General-English incumbent for the L&D budget.

**competitor_dojosales**
- Closest existing product to the hypothesis. The 64% EIU attribution is wrong - see 00_market_report.md, 'claim audit'.

**competitor_lateral**
- Already ships the 'read the public page, then simulate' mechanic that the BuyerRehearsal hypothesis treats as novel. Beta and free, so price is not the wedge.

**competitor_witspeak**
- The most complete published UX for the exact job: objection + phrase help + retry + manager report.

**competitor_pavone**
- Multilingual coverage is table stakes, not a differentiator.

**competitor_saleplay**
- Shows the 'grounded in your own material' pattern is already standard.

**adjacent_poised**
- A well-funded real-time coaching product that did not survive. Evidence that 'live coach' is hard to retain, not that the need is absent.

**adjacent_whisperr**
- Vendor-run, unweighted, no significance tests; the 17% sales-call share argues against sales calls being the primary site of language failure.

