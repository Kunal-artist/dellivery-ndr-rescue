# Dellivery NDR Rescue

A five-day pilot to help customers fix failed COD deliveries in English, Hinglish, Hindi and Tamil, with a verifiable instruction for the courier and a human desk for exceptions.

**Current status** — Discovery and implementation planning. The application, hosted evaluation routes and production integrations have yet to be built. The [sandbox](https://d1koyi9gmfyw6w.cloudfront.net/) did not resolve during the initial check on 21 December 2026.

## Project docs

- [Discovery note](docs/discovery.md) covers users, workflow, scope and four-week success measures.
- [Pilot evidence](docs/pilot-research.md) profiles all 2,000 NDRs and 300 labeled conversations and identifies gaps to test.
- [System design](docs/pilot-design.md) defines the evaluator contract, operator experience, failure handling and cost model.
- [Five-day implementation plan](docs/superpowers/plans/2026-12-21-ndr-rescue.md) lists daily deliverables and release tests.

## Reproduce the pilot profile

Download `dellivery_pack_v1.zip` from the [competition release](https://github.com/neeraj0786/aiopen-r2-datasets/releases/tag/dellivery-v1) into the ignored `.local/` directory. With Python 3.11, run from the repository root.

```sh
python scripts/profile_pilot.py
```

The script verifies the archive digest and prints aggregate JSON. It requires no GitHub login, TMS key or Python packages. Keep archives, extracted data, secrets and raw transcripts out of Git.
