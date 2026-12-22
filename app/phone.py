"""Optional one-way trial call to one explicitly approved demo device."""

import base64
import json
import os
import re
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode


@dataclass(frozen=True, repr=False)
class TrialPhone:
    awb: str
    sid: str
    token: str
    origin: str
    destination: str

    @classmethod
    def configured(cls):
        if os.getenv("VOICE_TRIAL_CONSENT", "").lower() != "true":
            return None
        phone = cls(
            *(
                os.getenv(name, "").strip()
                for name in (
                    "VOICE_TRIAL_AWB",
                    "TWILIO_ACCOUNT_SID",
                    "TWILIO_AUTH_TOKEN",
                    "TWILIO_FROM",
                    "VOICE_TRIAL_TO",
                )
            )
        )
        if not (
            phone.awb
            and re.fullmatch(r"AC[0-9a-fA-F]{32}", phone.sid)
            and phone.token.isascii()
            and phone.token
            and phone.origin != phone.destination
            and all(
                re.fullmatch(r"\+[1-9][0-9]{7,14}", n) for n in (phone.origin, phone.destination)
            )
            and not (phone.destination.startswith("+91") and phone.origin.startswith("+91"))
        ):
            raise RuntimeError(
                "Check the trial voice configuration or disable VOICE_TRIAL_CONSENT."
            )
        return phone

    def _request(self, suffix, form=None):
        # Fixed host, no redirects, automatic retries, URL logging or request dumps.
        conn = HTTPSConnection("api.twilio.com", timeout=4)
        auth = base64.b64encode(f"{self.sid}:{self.token}".encode()).decode()
        headers = {
            "Authorization": "Basic " + auth,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        try:
            conn.request(
                "POST" if form else "GET",
                f"/2010-04-01/Accounts/{self.sid}{suffix}",
                urlencode(form) if form else None,
                headers,
            )
            response = conn.getresponse()
            if response.status not in (200, 201):
                return response.status, {}
            data = json.loads(response.read(64 * 1024))
            return response.status, data if isinstance(data, dict) else {}
        finally:
            conn.close()

    def submit(self):
        # The fixed message has no shipment data. Delivery changes still require chat confirmation.
        result = "blocked"
        try:
            status, account = self._request(".json")
            if (
                status != 200
                or account.get("sid") != self.sid
                or account.get("type") != "Trial"
                or account.get("status") != "active"
            ):
                return result
            result = "unverified"
            status, call = self._request(
                "/Calls.json",
                {
                    "To": self.destination,
                    "From": self.origin,
                    "Timeout": "20",
                    "TimeLimit": "30",
                    "Twiml": (
                        "<Response><Say>Hello from Dellivery. Please open your delivery chat "
                        "to choose another time or ask for help. To stop messages, type STOP "
                        "in the chat. Thank you.</Say></Response>"
                    ),
                },
            )
            if 400 <= status < 500:
                return "rejected"
            if (
                status in (200, 201)
                and call.get("account_sid") == self.sid
                and re.fullmatch(r"CA[0-9a-fA-F]{32}", str(call.get("sid", "")))
                and call.get("status")
                in ("queued", "initiated", "ringing", "in-progress", "completed")
            ):
                return "submitted"
        except (OSError, HTTPException, ValueError, RecursionError):
            pass
        return result
