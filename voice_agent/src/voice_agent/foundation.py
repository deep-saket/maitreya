"""The only inference adapter. Never connects to individual workers."""

import asyncio
import base64
import io
import json
import os
import wave
from datetime import UTC, datetime
from time import monotonic
from urllib.parse import urlparse

import httpx
import websockets
from pydantic import ValidationError
from websockets.exceptions import ConnectionClosedError

from .contracts import (
    Input,
    LiveFinalUnderstanding,
    PauseUnderstanding,
    SemanticUnderstandingState,
    Settings,
    VADResult,
    VoiceProposal,
)
from .voice_preliminary import CHECKING_LINE, neutral_preliminary


class GatewayError(Exception):
    pass


class RealtimeWorkerUnavailable(GatewayError):
    """The selected gateway worker closed with 1011; the request did not finish."""


def validate_audio(url: str) -> tuple[bytes, float]:
    if not url.startswith("data:audio/wav;base64,"):
        raise ValueError("Only inline PCM WAV is supported.")
    data = base64.b64decode(url.split(",", 1)[1], validate=True)
    if not 44 <= len(data) <= 4 * 1024 * 1024:
        raise ValueError("Audio must be a PCM WAV under 4 MiB.")
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            if w.getframerate() != 16000:
                raise ValueError("Use mono PCM16 WAV at 16 kHz, at most 30 seconds.")
            duration = w.getnframes() / w.getframerate()
            if (
                not 0 < duration <= 30
                or w.getcomptype() != "NONE"
                or w.getsampwidth() != 2
                or w.getnchannels() != 1
            ):
                raise ValueError("Use mono PCM16 WAV at 16 kHz, at most 30 seconds.")
            if len(w.readframes(w.getnframes())) != w.getnframes() * 2:
                raise ValueError("Truncated audio.")
    except (wave.Error, EOFError) as e:
        raise ValueError("Invalid PCM WAV.") from e
    return data, duration


class FoundationGateway:
    def __init__(self, prompts=None):
        if prompts is None:
            from .prompts.registry import PromptRegistry
            from .storage import Store

            prompts = PromptRegistry(Store(":memory:"))
        self.prompts = prompts
        self.origin = os.getenv(
            "FOUNDATION_GATEWAY_URL", "http://127.0.0.1:18000"
        ).rstrip("/")
        p = urlparse(self.origin)
        if (
            p.scheme not in ("http", "https")
            or not p.hostname
            or p.path not in ("", "/")
            or p.username
            or p.query
            or p.fragment
        ):
            raise ValueError(
                "FOUNDATION_GATEWAY_URL must be an origin without /v1 or credentials."
            )
        if p.scheme != "https" and p.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Off-loopback gateways require HTTPS.")
        self.key = os.getenv("LLM_PLATFORM_API_KEY", "")
        self.verified = {}
        self._vad_selection: tuple[float, dict] | None = None

    async def request(self, method, path, payload=None, timeout=20):
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                r = await client.request(
                    method,
                    self.origin + path,
                    json=payload,
                    headers={"Authorization": "Bearer " + self.key} if self.key else {},
                )
                if r.status_code in (401, 403):
                    raise GatewayError(
                        "Gateway authentication failed. Configure LLM_PLATFORM_API_KEY in .env and restart."
                    )
                if r.is_error:
                    raise GatewayError(
                        f"Gateway returned HTTP {r.status_code}; no fallback was attempted."
                    )
                result = r.json()
                if not isinstance(result, dict):
                    raise GatewayError(
                        "Foundation gateway returned an invalid response object."
                    )
                return result
        except (httpx.HTTPError, ValueError) as e:
            raise GatewayError(
                "Foundation gateway unavailable or returned invalid JSON."
            ) from e

    async def discover(self):
        await self.request("GET", "/health")
        overview = await self.request("GET", "/v1/console/overview?limit=1")
        if not isinstance(overview.get("models"), list) or not isinstance(
            overview.get("deployments"), list
        ):
            raise GatewayError(
                "Foundation gateway returned an invalid model inventory."
            )
        models = {m["id"]: m for m in overview.get("models", [])}
        result = []
        for d in overview.get("deployments", []):
            m = models.get(d["model_id"])
            if not m:
                continue
            lifecycle = d.get("lifecycle")
            if isinstance(lifecycle, dict):
                lifecycle = lifecycle.get("state")
            usable = (
                d.get("status", "").lower() == "ready"
                and str(lifecycle).upper() != "FAILED"
                and str(m.get("status", "")).lower() in ("registered", "deployed")
            )
            result.append(
                {
                    "deployment_id": d["deployment_id"],
                    "model_id": m["id"],
                    "name": m["name"],
                    "version": m.get("version"),
                    "runtime": d.get("engine"),
                    "capabilities": m.get("capabilities", []),
                    "modalities": d.get("modalities", {}),
                    "registry_ready": usable,
                    "status": "available"
                    if d["deployment_id"] in self.verified and usable
                    else "unknown"
                    if usable
                    else "unavailable",
                    "verification": self.verified.get(d["deployment_id"]),
                    "status_reason": "Inference verified in this backend process"
                    if d["deployment_id"] in self.verified and usable
                    else "Registry ready; inference reachability unverified"
                    if usable
                    else "Not a usable ready deployment",
                    "incremental_prefill": "unsupported",
                    "cache_reuse": "unsupported",
                }
            )
        return result

    async def select(self, deployment_id, inputs, capability="chat"):
        models = await self.discover()
        candidates = [
            m for m in models if m["registry_ready"] and capability in m["capabilities"]
        ]
        output = {
            "chat": "text",
            "voice_activity_detection": "speech_intervals",
            "turn_completion": "turn_signal",
            "turn_projection": "turn_signal",
        }.get(capability)
        candidates = [
            m
            for m in candidates
            if (output is None or output in m["modalities"].get("outputs", []))
            and any(
                set(inputs) <= set(combo) for combo in m["modalities"].get("inputs", [])
            )
        ]
        if deployment_id:
            candidates = [m for m in candidates if m["deployment_id"] == deployment_id]
        if len(candidates) != 1:
            raise GatewayError(
                "Select one ready Foundation deployment with the required capability and input modalities. No automatic model substitution is allowed."
            )
        return candidates[0]

    async def understand(
        self, item: Input, settings: Settings, context: dict, profile_override=None
    ):
        if not item.audio and (not item.text or not item.text.strip()):
            raise ValueError("Nonempty text or PCM WAV audio is required.")
        if item.audio and validate_audio(item.audio)[1] > settings.max_audio_seconds:
            raise ValueError("Audio exceeds configured turn duration.")
        model = await self.select(
            item.deployment_id or settings.deployment_id,
            ["text", "audio"] if item.audio else ["text"],
        )
        profile = profile_override or (
            "module1_live_final"
            if item.audio and item.boundary == "automatic_turn"
            else "module1_audio"
            if item.audio
            else "typed_understanding"
        )
        live_final = profile == "module1_live_final"
        prompt_versions = context.get("prompt_versions", {})
        proposal_mode = profile == "module1_voice_proposal"
        pause_mode = profile == "module1_pause_confirmation"
        if live_final or pause_mode:
            # Keep the same small conversation window on both endpointing paths.
            # Ground the referent without turning earlier replies into objectives.
            messages = context.get("conversation_context", {}).get("messages", [])[-4:]
            recent = []
            for msg in messages:
                playback = msg.get("voice_playback") or {}
                content = msg.get("content", "")
                if playback.get("playback_status") == "interrupted":
                    content = (
                        playback.get("fully_rendered_text") or "[Playback interrupted]"
                    )
                recent.append({"role": msg.get("role"), "content": str(content)[:320]})
            context = {"recent_exchange": recent}
        variables = {"context": context}
        if not proposal_mode and not pause_mode and not live_final:
            variables["schema"] = SemanticUnderstandingState.model_json_schema()
        composed = self.prompts.compose(
            profile, variables, version=prompt_versions.get(profile)
        )
        prompt = composed["rendered"]
        content = item.text
        if item.audio:
            validate_audio(item.audio)
            # The system prompt owns interpretation. A media label is not
            # a user instruction, and must never become an objective.
            content = [{"type": "audio_url", "audio_url": {"url": item.audio}}]
            if item.text:
                content.insert(0, {"type": "text", "text": item.text})
            elif live_final or pause_mode:
                content.insert(0, {"type": "text", "text": "Microphone recording:"})
        if not proposal_mode:
            self.verified.pop(model["deployment_id"], None)
        response = await self.request(
            "POST",
            "/v1/console/runs",
            {
                "primary_id": model["deployment_id"],
                "mode": "single",
                "request": {
                    "capability": "chat",
                    "messages": [
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": content},
                    ],
                    "stream": False,
                    "temperature": settings.temperature,
                    "max_tokens": min(settings.max_tokens, 256)
                    if proposal_mode
                    else min(settings.max_tokens, 256)
                    if pause_mode
                    else settings.max_tokens,
                },
            },
            settings.timeout_seconds,
        )
        attempts = response.get("attempts") if isinstance(response, dict) else None
        if not isinstance(attempts, list) or len(attempts) != 1:
            raise GatewayError("Gateway returned an invalid exact-deployment response.")
        attempt = attempts[0]
        if (
            not isinstance(attempt, dict)
            or attempt.get("deployment_id") != model["deployment_id"]
        ):
            raise GatewayError("Gateway used an unexpected understanding deployment.")
        if attempt.get("error"):
            raise GatewayError(
                "Selected Foundation deployment inference failed; no fallback was attempted."
            )
        message = attempt.get("message")
        raw = message.get("content") if isinstance(message, dict) else message
        if not isinstance(raw, str):
            raise GatewayError("Deployment did not return text content.")
        raw = raw.strip()
        if raw.startswith("```"):
            parts = raw.split("\n", 1)
            if len(parts) != 2 or not parts[1].rstrip().endswith("```"):
                raise GatewayError("Model output was not a semantic JSON object.")
            raw = parts[1].rsplit("```", 1)[0].strip()
        try:
            schema = (
                VoiceProposal
                if proposal_mode
                else PauseUnderstanding
                if pause_mode
                else LiveFinalUnderstanding
                if live_final
                else SemanticUnderstandingState
            )
            if live_final:
                try:
                    shaped = json.loads(raw)
                except json.JSONDecodeError:
                    shaped = None
                if (
                    isinstance(shaped, dict)
                    and shaped.get("turn_shape") in ("question", "request", "statement")
                    and shaped.get("turn_shape") == shaped.get("speech_act")
                    and isinstance(shaped.get("objectives"), list)
                    and len(shaped["objectives"]) == 1
                ):
                    # A known field mix-up is unambiguous for exactly one
                    # objective. Never infer an addition or correction here.
                    shaped["turn_shape"] = "single"
                    parsed = schema.model_validate(shaped)
                else:
                    parsed = schema.model_validate_json(raw)
            else:
                parsed = schema.model_validate_json(raw)
        except ValidationError as error:
            # Pydantic's default error text includes the rejected model content.
            # Never expose possible private reasoning or credentials in that content.
            fields = sorted(
                {".".join(map(str, item["loc"])) or "JSON" for item in error.errors()}
            )
            raise GatewayError(
                "Model output failed semantic schema validation: " + ", ".join(fields)
            ) from None
        if isinstance(parsed, VoiceProposal):
            parsed.heard_fragment = (parsed.heard_fragment or "").strip() or None
            # Preserve restricted legacy fields for saved/custom prompts. New
            # hearing prompts extract meaning; the response layer composes speech.
            filler = (parsed.acknowledgment or "").strip()
            parsed.acknowledgment = (
                filler
                if (
                    (
                        context.get("acknowledgment_eligible") is True
                        or context.get("preliminary_line_allowed") is True
                    )
                    and neutral_preliminary(filler)
                )
                or (
                    context.get("preliminary_line_allowed") is True
                    and filler.casefold() == CHECKING_LINE.casefold()
                )
                else None
            )
        if isinstance(parsed, LiveFinalUnderstanding):
            act = parsed.speech_act
            objectives = [x.strip() for x in parsed.objectives if x.strip()]
            # If the model left withdrawn requests in a correction, the shared
            # details could refer to any of them. Do not keep ambiguous metadata.
            truncated_correction = (
                parsed.turn_shape == "correction" and len(objectives) > 1
            )
            if parsed.turn_shape == "correction":
                objectives = objectives[-1:]
            if act == "incomplete":
                objectives = []
            final = act not in {"incomplete", "clarification_needed"} and bool(
                objectives
            )
            parsed = SemanticUnderstandingState(
                speech_act=act,
                intent="; ".join(objectives),
                objectives=objectives,
                **parsed.grounded_fields(final and not truncated_correction),
                corrections=[],
                ambiguities=["Missing referent"]
                if act == "clarification_needed"
                else [],
                understanding_status="FINAL" if final else "PROVISIONAL",
            )
        if isinstance(parsed, PauseUnderstanding):
            supplied = (
                parsed.objectives
                if parsed.objectives is not None
                else [parsed.objective or ""]
            )
            objectives = (
                [x.strip() for x in supplied if x.strip()] if parsed.completed else []
            )
            completed = bool(objectives)
            parsed = SemanticUnderstandingState(
                speech_act="request" if completed else "incomplete",
                intent="; ".join(objectives),
                objectives=objectives,
                **parsed.grounded_fields(completed),
                corrections=[],
                ambiguities=[],
                understanding_status="FINAL" if completed else "PROVISIONAL",
            )
        verification = {
            "kind": (
                "voice proposal"
                if proposal_mode
                else "audio understanding"
                if item.audio
                else "text understanding"
            ),
            "checked_at": datetime.now(UTC).isoformat(),
        }
        if not proposal_mode:
            self.verified[model["deployment_id"]] = verification
        model = {
            **model,
            "status": "available",
            "status_reason": "Inference verified in this backend process",
            "verification": verification,
        }
        return {
            "proposal" if proposal_mode else "semantic": parsed.model_dump(),
            "prompt": composed,
            "context_snapshot": context,
            "model": model,
            "raw_output": raw,
            "gateway_request_id": attempt.get("request_id"),
            "latency_ms": attempt.get("latency_ms"),
        }

    async def text(self, messages, deployment_id=None, settings=None):
        settings = (
            Settings.model_validate(settings)
            if isinstance(settings, dict)
            else settings or Settings()
        )
        if (
            not messages
            or len(messages) > 30
            or any(
                not isinstance(message.get("content"), str)
                or message.get("role") not in ("system", "user", "assistant")
                for message in messages
            )
        ):
            raise ValueError(
                "The text adapter accepts bounded text messages only; audio is forbidden."
            )
        if sum(len(m["content"]) for m in messages) > 100000:
            raise ValueError("Text context exceeds the local request bound.")
        model = await self.select(
            deployment_id or settings.text_deployment_id, ["text"]
        )
        self.verified.pop(model["deployment_id"], None)
        result = await self.request(
            "POST",
            "/v1/console/runs",
            {
                "primary_id": model["deployment_id"],
                "mode": "single",
                "request": {
                    "capability": "chat",
                    "messages": messages,
                    "stream": False,
                    "temperature": settings.temperature,
                    "max_tokens": settings.max_tokens,
                },
            },
            settings.timeout_seconds,
        )
        attempts = result.get("attempts", [])
        if (
            len(attempts) != 1
            or attempts[0].get("deployment_id") != model["deployment_id"]
            or attempts[0].get("error")
        ):
            raise GatewayError(
                "Exact text deployment failed or returned an unexpected identity; no fallback attempted."
            )
        message = attempts[0].get("message")
        content = message.get("content") if isinstance(message, dict) else message
        if (
            not isinstance(content, str)
            or not content.strip()
            or "<think" in content.lower()
            or "</think" in content.lower()
        ):
            raise GatewayError(
                "Text deployment did not return a permitted final text response."
            )
        from .storage import redact

        self.verified[model["deployment_id"]] = {
            "kind": "text generation",
            "checked_at": datetime.now(UTC).isoformat(),
        }
        return {
            "content": redact(content),
            "model_identifier": model["name"],
            "model": model,
            "latency_ms": attempts[0].get("latency_ms"),
            "request_id": attempts[0].get("request_id"),
            "streaming": "unsupported; complete response only",
            "messages": redact(messages),
        }

    async def speech(self, item: Input, capability: str):
        if not item.audio:
            raise ValueError(
                "Audio is required; text-only turn detection is unsupported."
            )
        data, audio_duration = validate_audio(item.audio)
        cached = self._vad_selection
        if (
            capability == "vad"
            and item.deployment_id
            and cached
            and cached[0] > monotonic()
            and cached[1]["deployment_id"] == item.deployment_id
        ):
            model = cached[1]
        else:
            model = await self.select(
                item.deployment_id,
                ["audio"],
                "voice_activity_detection" if capability == "vad" else capability,
            )
            if capability == "vad" and item.deployment_id:
                # Continuous capture already pins the exact worker. Reuse only
                # this capability check, not a health claim or detection result.
                self._vad_selection = (monotonic() + 10.0, model)
        self.verified.pop(model["deployment_id"], None)
        if capability == "vad":
            try:
                response = await self.request(
                    "POST",
                    "/v1/audio/vad",
                    {
                        "audio": {"url": item.audio},
                        "deployment_id": model["deployment_id"],
                    },
                )
                route = response.get("route")
                if (
                    not isinstance(route, dict)
                    or route.get("deployment_id") != model["deployment_id"]
                ):
                    raise GatewayError("Gateway used an unexpected VAD deployment.")
                try:
                    result = VADResult.model_validate(
                        response.get("result"),
                        context={"audio_duration": audio_duration},
                    )
                except ValidationError:
                    raise GatewayError(
                        "Gateway returned invalid VAD speech intervals."
                    ) from None
            except GatewayError:
                self._vad_selection = None
                raise
            self.verified[model["deployment_id"]] = {"kind": "clip VAD"}
            return {
                "request_id": response.get("request_id"),
                "model": model,
                "result": result.model_dump(),
                "deployment_id": response.get("route", {}).get("deployment_id"),
            }
        try:
            result = await self.realtime(model, capability, data)
        except ConnectionClosedError as error:
            if error.rcvd is not None and error.rcvd.code == 1011:
                raise RealtimeWorkerUnavailable(
                    "The selected realtime worker closed unexpectedly (1011)."
                ) from None
            raise
        self.verified[model["deployment_id"]] = {"kind": capability}
        return result

    async def realtime(self, model, capability, data):
        uri = (
            self.origin.replace("https://", "wss://").replace("http://", "ws://")
            + "/v1/audio/realtime"
        )
        events = []
        async with asyncio.timeout(120):
            async with websockets.connect(
                uri, subprotocols=["foundation.speech.v1"], max_size=2**20, proxy=None
            ) as ws:
                await ws.send(
                    json.dumps(
                        {
                            "type": "start",
                            "api_key": self.key,
                            "capability": capability,
                            "deployment_id": model["deployment_id"],
                        }
                    )
                )
                ready = json.loads(await ws.recv())
                if (
                    ready.get("type") != "ready"
                    or ready.get("deployment_id") != model["deployment_id"]
                ):
                    raise GatewayError("Realtime deployment was not confirmed ready.")

                async def send():
                    with wave.open(io.BytesIO(data), "rb") as w:
                        pcm = w.readframes(w.getnframes())
                    for offset in range(0, len(pcm), 1280):
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "audio",
                                    "data": base64.b64encode(
                                        pcm[offset : offset + 1280]
                                    ).decode(),
                                }
                            )
                        )
                    await ws.send(json.dumps({"type": "end_input"}))

                sender = asyncio.create_task(send())
                try:
                    async for message in ws:
                        event = json.loads(message)
                        if event.get("type") == "error":
                            raise GatewayError(
                                "Realtime speech worker rejected the request."
                            )
                        if event.get("type") not in ("turn", "done"):
                            raise GatewayError(
                                "Unexpected event in the acoustic turn-detection stream."
                            )
                        if len(events) >= 10000:
                            raise GatewayError("Realtime speech event limit exceeded.")
                        events.append(
                            {
                                key: event[key]
                                for key in (
                                    "type",
                                    "state",
                                    "confidence",
                                    "offset_seconds",
                                )
                                if key in event
                            }
                        )
                        if event.get("type") == "done":
                            break
                    else:
                        raise GatewayError("Realtime stream closed without done.")
                    await sender
                finally:
                    sender.cancel()
                    await asyncio.gather(sender, return_exceptions=True)
        return {
            "model": model,
            "events": events,
            "note": "Raw turn predictions; not a voice-controller decision.",
        }
