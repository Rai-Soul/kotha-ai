"""Compatibility patch for Meta's newer WhatsApp call webhooks.

Since the WhatsApp usernames rollout (BSUID), Meta may send call events with
``from_user_id`` instead of ``from`` and without ``contacts``. Pipecat 1.17's
models require ``from``, so the runner rejected every call with 422.
Importing this module (before the runner starts) relaxes those models.
"""

from pydantic import model_validator

import pipecat.transports.whatsapp.api as wa_api
import pipecat.transports.whatsapp.client as wa_client


def _fill_from(data):
    if isinstance(data, dict) and not data.get("from"):
        data = dict(data)
        data["from"] = data.get("from_user_id") or data.get("from_wa_id") or ""
    return data


if not getattr(wa_api, "_tt_patched", False):

    class ConnectCall(wa_api.WhatsAppConnectCall):
        from_user_id: str | None = None
        direction: str | None = None

        @model_validator(mode="before")
        @classmethod
        def _bsuid(cls, data):
            return _fill_from(data)

    class TerminateCall(wa_api.WhatsAppTerminateCall):
        from_user_id: str | None = None
        direction: str | None = None
        duration: int | str | None = None
        errors: list[dict] | None = None

        @model_validator(mode="before")
        @classmethod
        def _bsuid(cls, data):
            return _fill_from(data)

    class Contact(wa_api.WhatsAppContact):
        profile: wa_api.WhatsAppProfile | None = None
        wa_id: str | None = None
        user_id: str | None = None

    class ConnectValue(wa_api.WhatsAppConnectCallValue):
        contacts: list[Contact] = []
        calls: list[ConnectCall]

    class TerminateValue(wa_api.WhatsAppTerminateCallValue):
        calls: list[TerminateCall]
        # Meta's error objects may lack "href"; accept any shape.
        errors: list[dict] | None = None

    class Change(wa_api.WhatsAppChange):
        value: ConnectValue | TerminateValue

    class Entry(wa_api.WhatsAppEntry):
        changes: list[Change]

    class WebhookRequest(wa_api.WhatsAppWebhookRequest):
        entry: list[Entry]

    # Accept/pre_accept don't need "to"; only send it when it is a real phone number.
    _orig_answer = wa_api.WhatsAppApi.answer_call_to_whatsapp

    async def _answer(self, call_id, action, sdp, from_):
        if from_ and str(from_).isdigit():
            return await _orig_answer(self, call_id, action, sdp, from_)
        async with self._session.post(
            self._whatsapp_url,
            headers={
                "Authorization": f"Bearer {self._whatsapp_token}",
                "Content-Type": "application/json",
            },
            json={
                "messaging_product": "whatsapp",
                "action": action,
                "call_id": call_id,
                "session": {"sdp": sdp, "sdp_type": "answer"},
            },
        ) as response:
            return await response.json()

    wa_api.WhatsAppApi.answer_call_to_whatsapp = _answer

    for mod in (wa_api, wa_client):
        for name, new in {
            "WhatsAppConnectCall": ConnectCall,
            "WhatsAppTerminateCall": TerminateCall,
            "WhatsAppContact": Contact,
            "WhatsAppConnectCallValue": ConnectValue,
            "WhatsAppTerminateCallValue": TerminateValue,
            "WhatsAppChange": Change,
            "WhatsAppEntry": Entry,
            "WhatsAppWebhookRequest": WebhookRequest,
        }.items():
            if hasattr(mod, name):
                setattr(mod, name, new)

    wa_api._tt_patched = True


# Meta can deliver the same call event twice (once per subscribed WhatsApp account
# the number appears under). Answering the same call twice makes WhatsApp drop it
# ("media_update_failed"), so handle each (call id, event) only once, and simply
# acknowledge events Pipecat doesn't use instead of returning 400.
if not getattr(wa_client.WhatsAppClient, "_tt_dedupe", False):
    import time as _time

    _seen: dict[tuple[str, str], float] = {}
    _orig_handle = wa_client.WhatsAppClient.handle_webhook_request

    async def _handle(self, request, connection_callback=None, raw_body=None, sha256_signature=None):
        now = _time.monotonic()
        for k, t in list(_seen.items()):
            if now - t > 300:
                _seen.pop(k, None)
        keys = []
        for entry in getattr(request, "entry", []) or []:
            for change in getattr(entry, "changes", []) or []:
                for call in getattr(change.value, "calls", []) or []:
                    keys.append((call.id, call.event))
        if keys and all(k in _seen for k in keys):
            return True  # duplicate delivery: already handled
        for k in keys:
            _seen[k] = now
        if keys and not any(e in ("connect", "terminate") for _, e in keys):
            return True  # e.g. media_update_failed: nothing to do
        return await _orig_handle(self, request, connection_callback, raw_body, sha256_signature)

    wa_client.WhatsAppClient.handle_webhook_request = _handle
    wa_client.WhatsAppClient._tt_dedupe = True
