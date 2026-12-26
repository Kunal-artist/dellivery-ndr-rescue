# Offline evaluation

Run from the repository root with Python 3.11. The pilot command needs the unchanged [release ZIP](https://github.com/neeraj0786/aiopen-r2-datasets/releases/tag/dellivery-v1) at `.local/dellivery_pack_v1.zip`. Its SHA-256 is checked against the release. The challenge and scorer tests run without the pack.

```sh
python -m pytest -q tests/test_scoring.py
python scripts/evaluate.py --suite pilot --min-pct 100
python scripts/evaluate.py --suite challenge --min-pct 100
python scripts/evaluate.py --suite pilot --disable-model
```

The CLI prints aggregate JSON. A threshold miss or replay error fails the command. Require the recorded exact outcomes on both fixed suites. Running with `--disable-model` requests the rule-only path for a paired comparison.

## Verification on 26 December 2026

The [anonymous pilot results](pilot-results.csv) cover 300 rows in archive order. The first row of the JSONL is row 1. A value of 1 indicates a match. Exact matches require all applicable checks to pass. The local replay produced 300 exact matches across 130 distinct customer-turn sequences, plus 40/40 in the separate challenge suite. These are known test cases. They do not measure performance on unseen conversations.

```sh
python scripts/evaluate.py --suite pilot --case-report pilot-replay.csv --min-pct 100
python -m pytest -q tests/test_pilot_pipeline.py tests/test_audit_dialogue.py tests/test_audit_workflow.py
```

The archive must match SHA-256 `99d973cbcc404796a2636d401522fd0c63b104ad7c20dac363042fd61349bcd2`. If the original release is unavailable, the CSV is a historical record only. The public challenge suite and the two audit test modules can still run independently.

We also ran the [loopback evaluator with an organizer sandbox tenant](tms-contract.md#reproduce-the-live-check). Dropping the first successful booking reply produced two attempts with identical key and body and one external booking event. The corrected address read-back contained the new landmark and house number. The cross-city request produced no change. Prepaid, return and opt-out each produced one matching event. This exercise injected the fault locally. The [restart test](../tests/test_workflow.py) models process loss with a simulated transport.

## Local stress tests on 22 December 2026

| Check | Evidence |
| --- | --- |
| [Adversarial dialogue](../tests/test_adversarial.py) | The first 81 scenarios exposed 33 failures. Six follow-up tests separated past absence from future constraints and a reference to home from an address change. All 87 now pass. A further test verifies 240 switches of action and 400 withdrawals with varied approvals and failure reasons. |
| [Frozen synthetic conversations](../tests/test_frozen_customers.py) | 16/16 passed on first execution. Restart the workflow before each inbound turn, drop the first successful receipt for each mutation and replay the approval. Check eventual verified state, language, exact payload and absence of premature or duplicate effects. |
| [Privacy probes](../tests/test_privacy_probes.py) | 57/57 passed. Tests cover written-out digits, multilingual identifiers, Unicode variants, names that overlap delivery words, credential-like landmarks and model debug logs. An identifying turn must consume no quota. Ordinary dates and times remain schedulable. |
| [HTTP boundary](../tests/test_release.py) | Two local Uvicorn instances share an encrypted test store across a restart. An approval after restart and a lost reply produce one simulated prepaid switch. The [live verifier](tms-contract.md) also checks both routes over loopback against the remote sandbox. |
| [Clean install](../scripts/clean_check.py) | Git snapshot `eedab99` passed runtime and development dependency checks, frontend build, lint, 551 Python tests, 40 challenge cases and 14 Chrome tests. The private ZIP was intentionally absent. The full checkout included the pilot replay. The later loopback and 640-combination tests ran separately from the clean snapshot. |

The frozen file had Git blob ID `5d37c5b2393df958b0ef9884b10bbbf4144926cd` before fixes and at first execution. It was written by the same implementer with knowledge of the existing code. It tests generalization beyond the supplied samples but cannot stand in for independent judging. All cases are now regression inputs. No live Gemini requests were made.

The first privacy run failed 36 of 52 checks. These failures include unnecessary simulated model calls even where some words were already masked. They are not a count of actual disclosures. Five follow-up tests covered abbreviated introductions and dates adjacent to clock times. No finite phrase set guarantees detection of every unlabeled identifier.

Reproduce the new checks with `python -m pytest -q tests/test_adversarial.py tests/test_frozen_customers.py tests/test_privacy_probes.py tests/test_release.py`. See the [clean build instructions](../README.md#reproduce-from-committed-source). The checkout also scored 300/300 pilot and 40/40 challenge outcomes again. Starlette still warns about its current TestClient HTTP dependency. Docker and WSL were unavailable on this machine, so the Linux image remains unverified locally.

## Earlier local results on 21 December 2026

### Customer stress tests

Run `python -m pytest -q tests/test_field_conversations.py tests/test_mixed_turns.py` without a key or pilot pack. The examples are authored synthetic conversations. They use a Monday in IST, so a relative date has one reproducible meaning. None of the stress runs contacts Google or the hosted TMS.

| Suite | Before its fixes | After | What the tests check |
| --- | --- | --- | --- |
| [Customer conversations](../tests/test_field_conversations.py) | 36/99 | 99/99 | Full workflow, encrypted storage, simulated TMS, one deliberately lost response per write scenario |
| [Additional probes](../tests/test_mixed_turns.py) | 77/111 | 111/111 | 47 targeted checks plus 64 combinations of first request, correction and confirmation in four languages |

The second suite was added after the first round of fixes. The two baselines represent different builds. Failures include missing clarifications and incorrect proposals as well as missed outcomes. These checks are now regression tests. They cannot establish hidden-case accuracy or measure live Gemini performance.

- For a change before confirmation, the previous proposal loses authorization. Test exact payloads and duplicate confirmations. Reject unclear hours, contradictory requests and conditional replies. A clear clock time maps to a proposed period only.
- Test that changing a PIN preserves other address fields and that cancelling a slot does not initiate a return. For a post-confirmation change, check that the desk receives a review request and no second booking is created, including after operator handback.
- [Gemini tests](../tests/test_gemini.py) use synthetic responses and injected timeouts. They verify masking, schema validation, local fallback and request accounting across concurrent clients and restarts.

### Pilot and earlier challenge

The scorer runs offline. The 300-case integration replay also enables the Gemini adapter with a mock transport that fails on any outbound request. This guards the local path for straightforward conversations. Separate tests exercise masked multilingual input, unavailable inference, quota exhaustion and follow-up confirmation. The [live checks](tms-contract.md) use synthetic messages and measure integration behavior only.

The final dialogue regression run matched 300/300 pilot outcomes and 40/40 challenge outcomes. The team inspected failure cases while developing both sets. These results measure regression coverage. They cannot predict a hidden-test score or operational rescue rate. The challenge also passes with the optional local classifier disabled. See the separate paraphrase and ambiguity tests for the classifier's role.

The integration replay in `tests/test_pilot_pipeline.py` uses all 300 cases with the actual workflow, SQLite, HTTP client and a simulated TMS. It drops the first successful response for every mutation. Each of 224 intended operations was verified after two attempts with exactly one effect. The total includes 97 bookings, 55 corrected addresses, 31 prepaid switches, 26 returns and 15 opt-outs. All 21 silent customers received one reminder followed by desk handoff. The replay injects a frozen clock and skips quota sleeps. A separate rolling-window test checks pagination, 429 and 500 handling.

## Initial baseline on 21 December 2026

These are the first local integration results before follow-up fixes. Re-run the commands above for the current checkout.

| Suite | Action matches | Exact | Distinct sequences | Sequence-weighted exact | Median case |
| --- | ---: | ---: | ---: | ---: | ---: |
| Pilot | 294/300 | 98.0% | 130 | 99.23% | 0.25 ms |
| Pilot, classifier off | 294/300 | 98.0% | 130 | 99.23% | 0.28 ms |
| Original challenge | 30/40 | 67.5% | 40 | 67.5% | 0.48 ms |

All six pilot misses involved Tamil discount requests. The challenge shared zero full turn sequences with the pilot. It exposed an opt-out miss, address extraction errors and missed confirmations. These failures matter even if the pilot threshold passes. The initial pilot run alone showed no gain from the classifier. Latency figures reflect one local run and will vary.

## Method

- Replay each conversation against `app.dialogue.opening` and `turn`. Only reason, language, brand, city and ordered incoming turns enter replay. Labels and expected payloads remain in the scorer. No production credentials or customer-facing messages are involved.
- The 300 pilot conversations have no shipment IDs to join. Use a fresh synthetic COD shipment per case. Freeze time at 09:00 IST on Monday 21 December 2026 to keep the supplied relative dates within the delivery window.
- Test silence by advancing the production timer policy to just before, at and after each threshold. Require one reminder then transfer to the desk. Test actual scheduler persistence and competing senders separately.
- A synthetic serviceability callback accepts six-digit PINs starting with a nonzero digit and rejects 999999. This sentinel is a test fixture. Eleven pilot cases start with malformed PINs. The challenge adds a well-formed but unavailable PIN.
- The separate 40-case [challenge](../tests/challenge.jsonl) contains ten original trajectories per language, including corrections, unsupported dates, human requests and missing fields. A `clarify` label requires a reply without a mutation or pending proposal. Treat these scenarios as a diagnostic set. Keep them out of training data.

## Reading the output

`action_matches` compares the final action label. `exact` also checks the structured date and slot or address fields, serviceability, number and timing of proposed mutations, preceding confirmation, invalid PIN handling and the timer sequence where relevant. Behavioral cases require a response and no unexpected proposal. A small multilingual cue list checks for the promised next step and flags some prohibited commercial promises. This automated screen cannot establish tone or catch every variation. Review the replies with native speakers.

The pilot has only 130 distinct sequences of customer turns. `sequence_weighted_pct` averages exact-match rates within identical sequences, then gives each distinct sequence equal weight. Silent cases form one sequence. Inspect per-language and per-action denominators alongside raw results. One case can fail several checks, so failure counts can exceed missed cases.

`correct_recovery_proposals` counts exact re-attempt, address and prepaid decisions. It does not measure delivery success. Median replay time excludes transport, network and human delays. No paid services are invoked. For actual cost per rescue, use measured hosting, inference, messaging and desk costs over the same cohort and divide by distinct verified recoveries. Track delivery scans separately.

## Scope

The scorer evaluates dialogue decisions before dispatch. It cannot prove that a courier received an update, a real pincode is served, a second STOP message was suppressed, or a retry preserved the same operation. Use the API, scheduler and transport tests for those properties and verify a live tenant by reading back the shipment. Reports omit customer transcripts and contact details.
