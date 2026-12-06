"""Kotha AI: answers WhatsApp voice calls with Gemini Live (Pipecat).

Run (on the server):
    python bot.py -t webrtc --whatsapp --host 127.0.0.1 --port 7860

- /whatsapp  : Meta call webhook (forwarded by www.travelteam.bd/api/whatsapp)
- /client    : browser test page (talk to the same bot without WhatsApp)
"""

import asyncio
import os

import aiohttp
from dotenv import load_dotenv
from loguru import logger

from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.frames.frames import EndFrame, LLMMessagesAppendFrame, LLMRunFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from google.genai.types import EndSensitivity, StartSensitivity
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService, GeminiVADParams
from pipecat.services.llm_service import FunctionCallParams
from pipecat.transports.base_transport import TransportParams

import integrations as ig
import wa_compat  # noqa: F401  (Meta BSUID call webhooks)
from prompt import KNOWLEDGE, build_prompt

load_dotenv(override=True)

SB_URL = os.getenv("SUPABASE_URL", "")
# Public (publishable) key, same one the website and text bot use for inserting leads.
SB_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
CALL_LIMIT_SEC = int(os.getenv("CALL_LIMIT_SEC", "180"))  # 3 minutes; caller may call again
GRAPH = "https://graph.facebook.com/v23.0"
BUSINESS = os.getenv("BUSINESS_NAME") or KNOWLEDGE.get("company", {}).get("name") or "Travel Team Ltd."

_DEFAULT_ABUSE_WARNING = (
    "আপনার কলে অশালীন ভাষা ব্যবহার করা হয়েছে, তাই কলটি কেটে দেওয়া হয়েছে। "
    "এ ধরনের আচরণ আবার হলে নম্বরটি ব্লক করা হবে এবং প্রয়োজনে সাইবার নিরাপত্তা "
    "কর্তৃপক্ষের কাছে রিপোর্ট করা হতে পারে।\n\n"
    "Abusive language was used on this call, so it was ended. If it happens again, "
    "this number will be blocked and may be reported to the cyber security authorities.\n"
    "- {business}"
)
ABUSE_WARNING = (os.getenv("ABUSE_WARNING_TEXT") or _DEFAULT_ABUSE_WARNING).replace("\\n", "\n").replace("{business}", BUSINESS)

# Lead categories the save_lead tool may use (comma list in LEAD_PRODUCTS to change them).
PRODUCTS = [p.strip() for p in (os.getenv("LEAD_PRODUCTS") or "flight,hotel,package,visa,transfer,insurance,activity,job").split(",") if p.strip()]

SAVE_LEAD = FunctionSchema(
    name="save_lead",
    description="Record what the caller wants so our team calls them back. Call once you know what they want.",
    properties={
        "product": {"type": "string", "enum": PRODUCTS},
        "summary": {"type": "string", "description": "One line: what, where, when, how many people"},
        "customer_name": {"type": "string"},
    },
    required=["product", "summary"],
)


END_CALL = FunctionSchema(
    name="end_call",
    description=(
        "Hang up. Use reason 'abusive' ONLY if the caller uses clearly abusive, vulgar or "
        "threatening language (after one polite warning). Use 'done' when the caller says goodbye."
    ),
    properties={"reason": {"type": "string", "enum": ["abusive", "done"]}},
    required=["reason"],
)


async def send_whatsapp_text(to: str | None, text: str) -> None:
    """Send a WhatsApp text to the caller from the call number (best effort)."""
    token = os.getenv("WHATSAPP_TOKEN")
    pid = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
    if not (to and token and pid):
        return
    body = {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}}
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{GRAPH}/{pid}/messages", json=body,
                              headers={"Authorization": f"Bearer {token}"}, timeout=10) as r:
                if r.status >= 300:
                    logger.error(f"warning message failed {r.status}: {await r.text()}")
    except Exception as e:
        logger.error(f"warning message error: {e}")


def caller_phone(runner_args: RunnerArguments) -> str | None:
    """WhatsApp caller number (None for browser tests)."""
    call = getattr(runner_args, "body", None)
    return getattr(call, "from_", None) if call is not None else None


async def save_lead(phone: str | None, args: dict) -> None:
    product = args.get("product") if args.get("product") in PRODUCTS else PRODUCTS[0]
    body = {
        "product": product,
        "title": f"WhatsApp call: {args.get('summary', '')}"[:200],
        "details": {
            "kind": "whatsapp-call-bot",
            "channel": "wa_call",
            "phone": phone,
            "name": args.get("customer_name"),
            "product": product,
        },
    }
    if not (SB_URL and SB_KEY):
        logger.info(f"lead (no Supabase configured): {body}")
        return
    headers = {
        "apikey": SB_KEY,
        "Authorization": f"Bearer {SB_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{SB_URL}/rest/v1/travel_leads", json=body, headers=headers, timeout=8) as r:
                if r.status >= 300:
                    logger.error(f"save_lead failed {r.status}: {await r.text()}")
    except Exception as e:  # never break the call because of the DB
        logger.error(f"save_lead error: {e}")


# Turn detection. TURN_MODE=smart: local Silero VAD + Pipecat Smart Turn v3
# (understands when a Bangla/English sentence is really finished) drives Gemini.
# TURN_MODE=gemini (default): Gemini's own server-side VAD.
SMART_TURN = os.getenv("TURN_MODE", "gemini").lower() == "smart"
if SMART_TURN:
    GEMINI_VAD = GeminiVADParams(disabled=True)
else:
    GEMINI_VAD = GeminiVADParams(
        start_sensitivity=StartSensitivity.START_SENSITIVITY_HIGH,
        end_sensitivity=EndSensitivity.END_SENSITIVITY_HIGH,
        prefix_padding_ms=100,
        silence_duration_ms=int(os.getenv("GEMINI_SILENCE_MS", "400")),
    )


def _user_params():
    if not SMART_TURN:
        return None
    from pipecat.audio.vad.silero import SileroVADAnalyzer

    # Default user turn strategies = VAD start + Smart Turn v3 stop.
    return LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer())


async def run_bot(transport, phone: str | None):
    llm = GeminiLiveLLMService(
        api_key=os.environ["GEMINI_API_KEY"],
        system_instruction=build_prompt() + ig.time_context(),
        tools=ToolsSchema(standard_tools=[SAVE_LEAD, END_CALL]),
        settings=GeminiLiveLLMService.Settings(
            model=os.getenv("GEMINI_LIVE_MODEL", "models/gemini-3.8-live"),
            voice=os.getenv("GEMINI_VOICE", "Aoede"),
            # Default speech language Bangla; the prompt switches to English for English callers.
            language=os.getenv("GEMINI_LANGUAGE", "bn-IN"),
            # Faster turn-taking: answer ~0.4 s after the caller stops talking
            # (default waits much longer, which felt like a slow bot).
            vad=GEMINI_VAD,
        ),
    )

    record = ig.CallRecord(phone)

    async def on_save_lead(params: FunctionCallParams):
        lead = dict(params.arguments)
        record.leads.append(lead)
        await save_lead(phone, lead)
        await params.result_callback({"saved": True})
        asyncio.create_task(ig.send_webhook("lead", {"caller": phone, **lead}))
        asyncio.create_task(ig.notify_telegram(
            f"📞 New call lead ({BUSINESS})\n{lead.get('product', '')}: {lead.get('summary', '')}\n"
            f"Name: {lead.get('customer_name') or '-'}\nWhatsApp: {phone or 'browser test'}"))

    llm.register_function("save_lead", on_save_lead)

    ending = {"done": False}

    async def hang_up(delay: float):
        if ending["done"]:
            return
        ending["done"] = True
        await asyncio.sleep(delay)  # let the goodbye play
        await task.queue_frame(EndFrame())

    async def on_end_call(params: FunctionCallParams):
        reason = params.arguments.get("reason", "done")
        record.end_reason = reason
        await params.result_callback({"ok": True})
        if reason == "abusive":
            logger.warning(f"Abusive caller, ending call (caller={phone})")
            asyncio.create_task(send_whatsapp_text(phone, ABUSE_WARNING))
        asyncio.create_task(hang_up(4))

    llm.register_function("end_call", on_end_call)

    async def finish_call():
        """Runs once per call: log line, webhook, optional WhatsApp follow-up."""
        if record.closed:
            return
        record.closed = True
        data = record.as_dict()
        logger.info(f"Call summary: {data}")
        ig.write_call_log(data)
        await ig.send_webhook("call_ended", data)
        if record.leads and record.end_reason != "abusive":
            text = ig.followup_text(BUSINESS, record.leads[-1].get("summary", ""))
            if text:
                await send_whatsapp_text(phone, text)

    async def call_timer():
        await asyncio.sleep(max(CALL_LIMIT_SEC - 25, 5))
        if ending["done"]:
            return
        await task.queue_frame(LLMMessagesAppendFrame(
            messages=[{"role": "user", "content": (
                f"[SYSTEM: the {max(CALL_LIMIT_SEC // 60, 1)}-minute call limit is almost reached. In the caller's language, "
                "briefly wrap up, say our team will follow up on WhatsApp, that they can call again "
                "any time, and say goodbye. Do not call any tool.]")}],
            run_llm=True,
        ))
        await asyncio.sleep(25)
        record.end_reason = "time_limit"
        await hang_up(0)

    context = LLMContext()
    aggregators = LLMContextAggregatorPair(context, user_params=_user_params())

    pipeline = Pipeline(
        [
            transport.input(),
            aggregators.user(),
            llm,
            transport.output(),
            aggregators.assistant(),
        ]
    )
    task = PipelineTask(pipeline, params=PipelineParams(enable_metrics=False))

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info(f"Call connected (caller={phone})")
        # Ask the model to greet first.
        await task.queue_frames([LLMRunFrame()])
        asyncio.create_task(call_timer())

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info(f"Call ended (caller={phone})")
        asyncio.create_task(finish_call())
        await task.cancel()

    await PipelineRunner(handle_sigint=False).run(task)
    await finish_call()


async def bot(runner_args: RunnerArguments):
    """Entry point used by the Pipecat runner for every call / browser session."""
    params = {"webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True)}
    transport = await create_transport(runner_args, params)
    await run_bot(transport, caller_phone(runner_args))


if __name__ == "__main__":
    from pipecat.runner.run import main

    main()
