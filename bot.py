"""Kotha AI: answers WhatsApp voice calls with Gemini Live (Pipecat).

Run (on the server):
    python bot.py -t webrtc --whatsapp --host 127.0.0.1 --port 7860

- /whatsapp  : Meta call webhook
- /api/offer : website calls (web/kotha-call.js); Caddy only lets your own site in (WEB_ORIGIN)
- /client    : browser test page (talk to the same bot without WhatsApp; not exposed by Caddy)
"""

import asyncio
import os
import sys

import aiohttp
from dotenv import load_dotenv
from loguru import logger

# Before our own modules: they read settings (KNOWLEDGE_FILE, PUBLIC_IP, ICE_* ...) when imported.
load_dotenv(override=True)

from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.adapters.llm.schemas.tools_schema import ToolsSchema
from pipecat.frames.frames import (
    EndFrame,
    LLMMessagesAppendFrame,
    LLMRunFrame,
    OutputTransportMessageUrgentFrame,
)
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
from prompt import KNOWLEDGE, WEB_PAGES, build_prompt

SB_URL = os.getenv("SUPABASE_URL", "")
# Public (publishable) key, same one the website and text bot use for inserting leads.
SB_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
CALL_LIMIT_SEC = int(os.getenv("CALL_LIMIT_SEC", "180"))  # 3 minutes; caller may call again
GRAPH = "https://graph.facebook.com/v23.0"
BUSINESS = os.getenv("BUSINESS_NAME") or KNOWLEDGE.get("company", {}).get("name") or "Travel Team Ltd."
# Limits browser calls (MAX_WEB_CALLS at once, WEB_CALLS_PER_HOUR) so strangers can't burn your Gemini quota.
WEB_GATE = ig.WebCallGate.from_env()
# A browser call that hasn't connected after this long gives its place back.
WEB_CONNECT_SEC = 45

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


# Website calls only: the bot can open a page of your website on the caller's screen.
# Pages come from "website.pages" in your knowledge file (id, path, title). The browser widget
# (web/kotha-call.js) receives {"type": "kotha-navigate", "page": id, "path": path} over the
# call's data channel and opens it without ending the call.
OPEN_PAGE = (
    FunctionSchema(
        name="open_page",
        description=(
            "Open a page of our website on the caller's screen (website calls only). Call it only after "
            "the caller agreed to your offer to take them to the page, or asked to see it themselves."
        ),
        properties={"page": {"type": "string", "enum": list(WEB_PAGES)}},
        required=["page"],
    )
    if WEB_PAGES
    else None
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


async def terminate_whatsapp_call(call_id: str | None) -> None:
    """Tell WhatsApp to end the call. Stopping our pipeline alone leaves the
    caller connected to silence until they hang up themselves."""
    token = os.getenv("WHATSAPP_TOKEN")
    pid = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
    if not (call_id and token and pid):
        return
    body = {"messaging_product": "whatsapp", "action": "terminate", "call_id": call_id}
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{GRAPH}/{pid}/calls", json=body,
                              headers={"Authorization": f"Bearer {token}"}, timeout=10) as r:
                if r.status >= 300:
                    logger.error(f"terminate call failed {r.status}: {await r.text()}")
                else:
                    logger.info(f"Call terminated by bot (call_id={call_id})")
    except Exception as e:
        logger.error(f"terminate call error: {e}")


def call_id_of(runner_args: RunnerArguments) -> str | None:
    call = getattr(runner_args, "body", None)
    return getattr(call, "id", None) if call is not None and not isinstance(call, dict) else None


def is_whatsapp_call(runner_args: RunnerArguments) -> bool:
    """True only for calls from Meta's signed webhook, which carry Pipecat's call object.
    Everything else came from a browser (/api/offer), whatever its request_data says."""
    return call_id_of(runner_args) is not None


def website_page(runner_args: RunnerArguments) -> str | None:
    """The page a website caller started the call from (web/kotha-call.js sends
    request_data {"source": "website", "page": ...}), or None for WhatsApp calls
    and the browser test page."""
    body = getattr(runner_args, "body", None)
    if isinstance(body, dict) and body.get("source") == "website":
        return ig.clean_page(body.get("page"))
    return None


def caller_phone(runner_args: RunnerArguments) -> str | None:
    """WhatsApp caller number; for website calls, the phone your site passed in
    request_data (e.g. a logged-in visitor's mobile); None for browser tests."""
    call = getattr(runner_args, "body", None)
    if isinstance(call, dict):
        return ig.clean_phone(call.get("phone"))
    return getattr(call, "from_", None) if call is not None else None


def website_caller_name(runner_args: RunnerArguments) -> str | None:
    body = getattr(runner_args, "body", None)
    return ig.clean_name(body.get("name")) if isinstance(body, dict) else None


async def save_lead(phone: str | None, args: dict, channel: str = "whatsapp") -> None:
    product = args.get("product") if args.get("product") in PRODUCTS else PRODUCTS[0]
    body = {
        "product": product,
        "title": f"{'Website' if channel == 'website' else 'WhatsApp'} call: {args.get('summary', '')}"[:200],
        "details": {
            "kind": "whatsapp-call-bot",
            "channel": "web_call" if channel == "website" else "wa_call",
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
# TURN_MODE=gemini (the code's default if unset; .env.example sets smart): Gemini's own server-side VAD.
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
    return LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer(params=_vad_params()))


def _vad_params():
    """Stricter than Pipecat's defaults (0.7 / 0.2 s / 0.6) so background noise
    (horns, doors, coughs, TV) doesn't count as the caller talking and cut the bot off."""
    from pipecat.audio.vad.vad_analyzer import VADParams

    return VADParams(
        confidence=float(os.getenv("VAD_CONFIDENCE", "0.8")),
        start_secs=float(os.getenv("VAD_START_SECS", "0.4")),
        stop_secs=float(os.getenv("VAD_STOP_SECS", "0.2")),
        min_volume=float(os.getenv("VAD_MIN_VOLUME", "0.7")),
    )


def _noise_filter():
    """RNNoise (free, light) removes steady background noise from the caller's
    audio before VAD and Gemini hear it. NOISE_FILTER=off disables it."""
    if os.getenv("NOISE_FILTER", "rnnoise").lower() in ("off", "0", "false", "none"):
        return None
    try:
        from pipecat.audio.filters.rnnoise_filter import RNNoiseFilter

        return RNNoiseFilter()
    except Exception as e:  # never break calls over the filter
        logger.error(f"noise filter unavailable, continuing without it: {e}")
        return None


async def run_bot(transport, phone: str | None, call_id: str | None = None, web_page: str | None = None,
                  caller_name: str | None = None):
    channel = "whatsapp" if call_id else "website"  # "website" = any browser call
    tools = [SAVE_LEAD, END_CALL] + ([OPEN_PAGE] if web_page and OPEN_PAGE else [])
    llm = GeminiLiveLLMService(
        api_key=os.environ["GEMINI_API_KEY"],
        system_instruction=build_prompt(web_page=web_page, caller_name=caller_name) + ig.time_context(),
        tools=ToolsSchema(standard_tools=tools),
        settings=GeminiLiveLLMService.Settings(
            model=os.getenv("GEMINI_LIVE_MODEL", "models/gemini-live-1"),
            voice=os.getenv("GEMINI_VOICE", "Aoede"),
            # Default speech language Bangla; the prompt switches to English for English callers.
            language=os.getenv("GEMINI_LANGUAGE", "bn-IN"),
            # Faster turn-taking: answer ~0.4 s after the caller stops talking
            # (default waits much longer, which felt like a slow bot).
            vad=GEMINI_VAD,
        ),
    )

    record = ig.CallRecord(phone, channel, web_page)

    async def on_save_lead(params: FunctionCallParams):
        lead = dict(params.arguments)
        record.leads.append(lead)
        await save_lead(phone, lead, channel)
        await params.result_callback({"saved": True})
        asyncio.create_task(ig.send_webhook("lead", {"caller": phone, **lead}))
        asyncio.create_task(ig.notify_telegram(
            f"📞 New call lead ({BUSINESS})\n{lead.get('product', '')}: {lead.get('summary', '')}\n"
            f"Name: {lead.get('customer_name') or '-'}\n"
            + (f"WhatsApp: {phone or '-'}" if channel == "whatsapp"
               else f"Website call from {web_page or 'the test page'}, phone: {phone or '-'}")))

    llm.register_function("save_lead", on_save_lead)

    ending = {"done": False}
    timers: list[asyncio.Task] = []

    def stop_timers():
        for t in timers:
            if t is not asyncio.current_task():
                t.cancel()

    async def hang_up(delay: float):
        if ending["done"]:
            return
        ending["done"] = True
        stop_timers()
        await asyncio.sleep(delay)  # let the goodbye play
        await terminate_whatsapp_call(call_id)  # hang up on the caller's phone too
        await task.queue_frame(EndFrame())

    async def on_end_call(params: FunctionCallParams):
        reason = params.arguments.get("reason", "done")
        record.end_reason = reason
        await params.result_callback({"ok": True})
        if reason == "abusive":
            logger.warning(f"Abusive caller, ending call (caller={phone})")
            if channel == "whatsapp":  # website callers haven't messaged you, so WhatsApp would refuse it
                asyncio.create_task(send_whatsapp_text(phone, ABUSE_WARNING))
        asyncio.create_task(hang_up(4))

    llm.register_function("end_call", on_end_call)

    async def on_open_page(params: FunctionCallParams):
        page_id = params.arguments.get("page")
        page = WEB_PAGES.get(page_id)
        if not page:
            await params.result_callback({"opened": False, "error": "unknown page"})
            return
        record.pages_opened.append(page["path"])
        msg = {"type": "kotha-navigate", "page": page_id, "path": page["path"], "title": page.get("title", "")}
        logger.info(f"open_page {msg}")
        await task.queue_frame(OutputTransportMessageUrgentFrame(message=msg))
        await params.result_callback({"opened": True})

    if web_page and OPEN_PAGE:
        llm.register_function("open_page", on_open_page)

    async def finish_call():
        """Runs once per call: log line, webhook, optional WhatsApp follow-up."""
        if record.closed:
            return
        record.closed = True
        data = record.as_dict()
        logger.info(f"Call summary: {data}")
        ig.write_call_log(data)
        await ig.send_webhook("call_ended", data)
        if record.leads and record.end_reason != "abusive" and channel == "whatsapp":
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

    async def no_show_timer():
        await asyncio.sleep(WEB_CONNECT_SEC)
        logger.warning("Browser call never connected, closing it")
        record.closed = True  # nobody was on the line: no call log, no webhook
        await task.cancel()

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
        stop_timers()  # the no-show timer
        # Ask the model to greet first.
        await task.queue_frames([LLMRunFrame()])
        timers.append(asyncio.create_task(call_timer()))

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info(f"Call ended (caller={phone})")
        ending["done"] = True  # the caller already hung up: no wrap-up, no terminate request
        stop_timers()
        asyncio.create_task(finish_call())
        await task.cancel()

    if channel == "website":
        timers.append(asyncio.create_task(no_show_timer()))
    try:
        await PipelineRunner(handle_sigint=False).run(task)
    finally:
        stop_timers()
    await finish_call()


async def refuse_call(transport):
    """Website call over the limit: connect and hang up at once, without opening a Gemini session."""
    task = PipelineTask(Pipeline([transport.input(), transport.output()]))

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        await task.queue_frame(EndFrame())

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        await task.cancel()

    await PipelineRunner(handle_sigint=False).run(task)


async def bot(runner_args: RunnerArguments):
    """Entry point used by the Pipecat runner for every call / browser session."""
    params = {"webrtc": lambda: TransportParams(
        audio_in_enabled=True, audio_out_enabled=True, audio_in_filter=_noise_filter())}
    transport = await create_transport(runner_args, params)
    browser_call = not is_whatsapp_call(runner_args)
    if browser_call and not WEB_GATE.try_start():
        logger.warning(f"Browser call refused: limit reached ({WEB_GATE.live} live, MAX_WEB_CALLS / WEB_CALLS_PER_HOUR)")
        await refuse_call(transport)
        return
    try:
        await run_bot(transport, caller_phone(runner_args), call_id_of(runner_args),
                      website_page(runner_args), website_caller_name(runner_args))
    finally:
        if browser_call:
            WEB_GATE.finish()


def check_setup() -> None:
    """Stop with a clear message if there is no Gemini key. Everyone uses their own; none is included."""
    if not (os.getenv("GEMINI_API_KEY") or "").strip():
        sys.exit("GEMINI_API_KEY is empty. Get your own free key at https://aistudio.google.com/apikey "
                 "and put it in .env as GEMINI_API_KEY=..., then start the bot again.")
    if not (os.getenv("KNOWLEDGE_FILE") or "").strip():
        logger.warning(f"KNOWLEDGE_FILE is not set: answering with the sample data of {BUSINESS}. "
                       "See 'Use it for your business' in the README.")


if __name__ == "__main__":
    check_setup()

    from pipecat.runner.run import main

    main()
