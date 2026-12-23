# Stakeholder regressions · 23 December 2026

The starting build was `387d715`. The first run of 33 workflow checks reproduced 27 failures, including all four high-risk reports. The expanded checks use a fixed IST clock, an encrypted store and a transport simulator. Run `python -m pytest -q tests/test_stakeholder.py tests/test_privacy_probes.py tests/test_brand_policy.py tests/test_inbox_refresh.py`.

| Customer situation | Result checked |
| --- | --- |
| Message withdrawal while a return is awaiting consent | Only opt-out reaches the TMS. Related chats for the same contact are suppressed. Ambiguous wording moves the case to review. |
| Unavailable tomorrow morning, then “ok” | No booking. A later explicit evening request needs a fresh confirmation. |
| Customer changes flat 8 to 9 | The stored street, landmark and PIN survive. A dropped receipt does not cause a second write. |
| Delhi address or PIN on a Mumbai shipment | No confirmation proposal or write. An operator must review. |

## Hosted sandbox

A disposable tenant was used through the two local evaluator routes on port 8062. Shipment read-back verified the four outcomes above. Separate integration runs used `scripts/verify_sandbox.py` to check two feed pages, all five write types, the corrected street, a cross-city hold and a deliberately lost response. An initial run placed the opt-out before subsequent test shipments and a later conversation could not start. Successful runs isolated the two opt-out variants in separate tenants and kept withdrawal last. No real customers were contacted.

## Interpreting replay scores

The official pilot stayed unchanged. All 300 samples matched, with 130 unique sequences. The original local challenge scored 34/40 after introducing city checks. Six fixtures supplied no shipment city and inherited Mumbai in the replay harness while using another city's PIN. Only the missing city metadata was added. All customer turns and expected outcomes are unchanged. The resulting suite scored 40/40. The six original Mumbai combinations are retained as negative checks in `tests/test_stakeholder.py`. A separate privacy fixture now uses a Mumbai PIN so that all eleven sensitive-data examples reach landmark collection.

These checks establish behavior on specific inputs. They do not establish hidden-test accuracy, delivery success, production costs, a competition score or a public deployment. The browser calling demo and the optional phone trial remain separate. No physical phone call was made during this audit.
