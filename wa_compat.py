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


# --- ICE diagnostics -------------------------------------------------------
# Pipecat logs with loguru, so aioice's own messages (each connectivity check,
# success/failure, nominations) were invisible. Show them so a call that sticks
# in "ICE checking" tells us why. ICE_LOG_LEVEL=WARNING to quiet it.
import logging as _logging
import os as _os
import sys as _sys

_ice_logger = _logging.getLogger("aioice")
if not getattr(_ice_logger, "_kotha_handler", False):
    _h = _logging.StreamHandler(_sys.stderr)
    _h.setFormatter(_logging.Formatter("aioice %(levelname)s %(message)s"))
    _ice_logger.addHandler(_h)
    _ice_logger.setLevel(_os.getenv("ICE_LOG_LEVEL", "INFO").upper())
    _ice_logger.propagate = False
    _ice_logger._kotha_handler = True


# --- ICE: fresh connectivity checks ---------------------------------------
# Seen on cold calls (first after a pause or a restart): WhatsApp's ICE-lite
# media server ignores our first STUN check AND all its retransmissions (same
# transaction id), so aioice waits ~31 s and the call fails with no audio while
# a redial works. Fix: if a check gets no answer within ~1.5 s, send a brand-new
# check (new transaction id), repeating for up to ICE_FRESH_CHECK_FOR seconds.
import time as _time

import aioice.ice as _aice
import aioice.stun as _astun

if not getattr(_aice.Connection, "_tt_fresh_checks", False):
    _FRESH_FOR = float(_os.getenv("ICE_FRESH_CHECK_FOR", "20"))
    _FRESH_RETRANSMISSIONS = int(_os.getenv("ICE_FRESH_RETRANSMISSIONS", "1"))  # 1 -> new check every 1.5 s
    _orig_pair_request = _aice.Connection._pair_request

    async def _pair_request_fresh(self, pair, request, consent=False):
        if consent or _FRESH_FOR <= 0:
            return await _orig_pair_request(self, pair, request, consent=consent)
        deadline = _time.monotonic() + _FRESH_FOR
        attempt = 0
        msg = request
        while True:
            attempt += 1
            if attempt > 1:
                msg = _astun.Message(
                    message_method=request.message_method,
                    message_class=request.message_class,
                    attributes={k: v for k, v in request.attributes.items()
                                if k not in ("MESSAGE-INTEGRITY", "FINGERPRINT")},
                )
                _ice_logger.info("fresh ICE check #%d to %s", attempt, pair.remote_addr)
            pair.stats.requests_sent += 1
            start = _time.monotonic()
            try:
                response, addr = await pair.protocol.request(
                    msg, pair.remote_addr,
                    integrity_key=self.remote_password.encode("utf8"),
                    retransmissions=_FRESH_RETRANSMISSIONS,
                )
            except _astun.TransactionTimeout:
                if _time.monotonic() >= deadline:
                    raise
                continue
            rtt = _time.monotonic() - start
            pair.stats.responses_received += 1
            pair.stats.current_round_trip_time = rtt
            pair.stats.total_round_trip_time += rtt
            if attempt > 1:
                _ice_logger.info("ICE check answered on attempt %d", attempt)
            return response, addr

    _aice.Connection._pair_request = _pair_request_fresh
    _aice.Connection._tt_fresh_checks = True


# --- Always give WhatsApp our public address -------------------------------
# aioice silently drops the STUN (srflx) candidate if the lookup fails (e.g. on
# a cold start), so the SDP answer can carry only the private 10.x address.
# WhatsApp's ICE-lite media server then never answers our checks (tcpdump:
# only outgoing packets) and the call fails with no audio. Oracle's NAT keeps
# the port, so PUBLIC_IP + the host port is always a valid srflx candidate.
_PUBLIC_IP = _os.getenv("PUBLIC_IP", "").strip()
_SRFLX_PRIORITY = (100 << 24) + (65535 << 8) + 255

if not getattr(wa_client.WhatsAppClient, "_tt_public_ip", False):
    _orig_filter_sdp = wa_client.WhatsAppClient._filter_sdp_for_whatsapp

    def _filter_sdp_public_ip(self, sdp: str) -> str:
        out = _orig_filter_sdp(self, sdp)
        lines = out.split("\r\n")
        has_srflx = any(l.startswith("a=candidate:") and " typ srflx" in l for l in lines)
        added = []
        if _PUBLIC_IP and not has_srflx:
            new_lines = []
            for line in lines:
                new_lines.append(line)
                p = line.split()
                if (line.startswith("a=candidate:") and len(p) >= 8 and p[2].lower() == "udp"
                        and p[7] == "host" and ":" not in p[4] and not p[4].startswith("127.")):
                    srflx = (f"a=candidate:{p[0][len('a=candidate:'):]}9 {p[1]} udp {_SRFLX_PRIORITY} "
                             f"{_PUBLIC_IP} {p[5]} typ srflx raddr {p[4]} rport {p[5]}")
                    new_lines.append(srflx)
                    added.append(f"{_PUBLIC_IP}:{p[5]}")
            lines = new_lines
        cands = [" ".join(l.split()[4:8]) for l in lines if l.startswith("a=candidate:")]
        _ice_logger.info("SDP answer candidates: %s%s", cands,
                         f" (added public {added})" if added else "")
        return "\r\n".join(lines)

    wa_client.WhatsAppClient._filter_sdp_for_whatsapp = _filter_sdp_public_ip
    wa_client.WhatsAppClient._tt_public_ip = True
