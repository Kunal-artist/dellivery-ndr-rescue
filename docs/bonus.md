# Bonus walkthrough

## Two-minute demo

1. Open **Activity**. The green and amber curves count case openings and resolutions using their own event timestamps. Hover, tap or focus a point for counts in IST. Select 6 hours, 24 hours, 7 days or 30 days. The first and last intervals can be partial. The chart starts on the shortest period containing recent activity, up to 30 days.
2. The status ring counts all matching attempts, including history. Select **Needs ops** beside the ring, search by name, brand or AWB and open a row. The time selector applies to the trend. The status and search controls narrow the ledger. Analytics uses current attempts for shipment outcomes.
3. Open **Check pincode** in the shipment timeline. In the simulator try `999999` and then `560001`. These are fixtures. The live desk uses the same TMS coverage lookup as address correction. Only an ops session can use this standalone check. It never edits the shipment. During address collection a customer still has to confirm the proposal after a valid check.
4. Choose **New case** and any issue. Before typing, press **Demo voice call**, then **View customer call** within a minute. This simulator shortcut sends the single reminder if needed and rings the linked browser immediately. Select Hindi or Tamil, answer and listen. If autoplay is blocked, press play. Use **1** to continue scheduling in chat, **2** to request an operator or **0** for STOP. Check the timeline. A keypad choice cannot authorize a booking.
5. In another chat choose हिंदी or தமிழ், or type a native-script request. The agent renders reviewed replies locally. The sandbox verification script checks Devanagari on the return flow and Tamil on the opt-out flow.

## How silent cases progress

- At 30 minutes the worker sends one reminder. With voice enabled, another 30 minutes of silence triggers one call. The worker checks every 15 seconds. Once the handoff deadline has passed it skips the call. At 90 minutes from opening or 60 minutes after a delayed reminder, whichever is later, silent cases go to the desk.
- In-app voice defaults on for synthetic cases. The customer's chat must be open or opened while ringing. There is no background push, microphone capture or recording. Ringing lasts 60 seconds. Answering allows three minutes for a selection. A missed or declined call does not count as a refusal or a rescue.
- A message, STOP, takeover or newer attempt interrupts the browser call. STOP goes through normal durable TMS suppression. A phone request already sent to a carrier cannot be recalled here. A delayed or lost phone acknowledgement cannot trigger a second phone request.
- With a live desk key, voice defaults off. Enable only for a sandbox or after approval of the contact policy, consent and timing. The live switch enables in-app calls for eligible silent cases across that desk tenant. Separate evaluation tenants never ring. Set `ENABLE_VOICE=false` to disable new calls.

## Optional trial call to one phone

The browser demo needs no external account. The separate phone integration supports a one-way English reminder on a consenting test device. It has been tested against a simulated provider. A real phone connection still needs verification.

1. Use an isolated sandbox desk with persistent storage, `TMS_API_KEY` and a strong `OPS_TOKEN`. Reserve one synthetic AWB and use your own verified trial phone. Check [trial eligibility, free units, duration and country restrictions](https://www.twilio.com/docs/usage/tutorials/how-to-use-your-free-trial-account). Check [India voice guidelines](https://www.twilio.com/en-us/guidelines/in/voice) for consent and the international caller requirement.
2. In the ignored server environment set `ENABLE_VOICE=true`, `VOICE_TRIAL_AWB` to that exact shipment, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM` and `VOICE_TRIAL_TO`. Use international numbers starting with +. Only set `VOICE_TRIAL_CONSENT=true` after confirming permission and free trial capacity. Restart with the environment loaded. The simulator shortcut cannot place a phone call.
3. Keep the server awake. Leave the test shipment unanswered. The worker saves a reservation before contacting the provider, checks the [account](https://www.twilio.com/docs/iam/api/account) is active and Trial, then sends a single [Calls API](https://www.twilio.com/docs/voice/api/call-resource) request. Its fixed prompt directs the listener back to chat. Only the configured test device can be called. No TMS number, customer name, AWB or chat text is sent to the provider.
4. Inspect the shipment timeline. **Submitted** means the provider accepted the request. Confirm pickup separately using the test device and provider console. A blocked preflight or definite rejection falls back to the browser. An uncertain result or interrupted reservation requires manual review. Never repeat a call to resolve uncertainty. Disable consent and voice after testing.

## Repeatable checks

Run the [standard verification commands](../README.md#verification). The clock and provider tests in `tests/test_voice.py` cover duplicate timer execution, restarts, loss of provider acknowledgement, paid-account blocking, interruption and tenant isolation. The Chrome tests in `web/tests` cover all four audio tracks, opt-out, status drill-down, interval boundaries and the read-only pincode tool.

The MP3s are committed and served locally. To regenerate them in an optional tools environment, install `espeakng-loader==0.2.4` and `lameenc==1.8.1` and run `python scripts/voice_prompts.py`. No runtime speech service or Gemini request is involved. Test audio clarity with native speakers before production use.
