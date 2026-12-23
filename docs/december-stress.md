# Customer conversation stress test, 23 December 2026

The benchmark covers 119 synthetic conversations in English (72), Hinglish (16), Hindi (16) and Tamil (15). I wrote the scenarios separately from the pilot and challenge sets and committed both batches before their first runs. These are targeted regression checks. They do not estimate real customer accuracy or the competition score.

| Batch | First run without Gemini | After fixes without Gemini |
| --- | ---: | ---: |
| First 89, frozen at `1bc28bf` | 30/89 | 89/89 |
| Follow-up 30, frozen at `9af14fb` | 15/30 | 30/30 |

The second batch exercised the first round of fixes. The initial fixture for `fresh28` mistakenly expected English for a Hindi message. Commit `f5d2ee3` corrects the language. The original missed handoff still failed independently of the language label.

## What the workflow checks

The clock is fixed at 10 am IST on Monday 21 December 2026. The runner starts each case through the application workflow and uses a disposable SQLite database and simulated TMS. It checks draft replacement, response language, amount and tracking replies, handoffs, exact write payloads and terminal status. It drops the first successful write response in each mutating case, then repeats the final message. An opt-out must take effect immediately. Other changes require confirmation.

The first run of the 89 cases produced 18 unsafe proposals, 17 of which led to an unwanted simulator write. The final 119 cases produced 37 intended effects exactly once and 82 cases with no write. A hold allows clarification or review. It forbids retaining an actionable proposal and writing after a generic yes.

Guards now separate rejected payments and reported refusal from an instruction to return a shipment. Slot corrections replace the rejected period and unsupported time constraints require clarification. Address corrections preserve the other components and check any repeated unit number. The additional parameterized tests vary 18 absence phrases across three periods and five replacement phrasings across six ordered period pairs.

## Gemini and quota

The existing app ledger counted 20 requests to Gemini 3.1 Flash-Lite on the original routing code, one per eligible synthetic conversation. Only masked, projected text went to Gemini. Eleven responses passed schema validation, including one unclear intent. Four requests returned HTTP 503 and five were unavailable. After timeouts the test client allowed longer reads on later cases. The app retains its normal short request timeout. Failed attempts count toward the local rolling budget.

The original app matched 4/20 without assistance and 13/20 with the observed provider results. The revised app matched 20/20 with those results available and used zero model lookups. This is an offline replay of the same messages. There was no second live batch. The recorded fixture stores only synthetic case IDs, statuses and structured classifications. The runtime pauses new requests on that client for 60 seconds after a transport or server failure.

## Reproduce locally

From the project root with the virtual environment active, run the following offline commands.

```powershell
python -m scripts.blind_replay
python -m scripts.blind_replay --recorded
python -m pytest -q tests/test_december_stress.py tests/test_gemini.py
```

No API keys, live TMS writes, outbound messages or phone calls are needed. The separate pilot and challenge checks still match 300/300 and 40/40 respectively. Production language coverage and provider reliability remain unmeasured.
