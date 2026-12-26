"""Stream speech for the current confirmed turn, without changing text or tasks."""

import asyncio
import base64
import json
import re
import time
from contextlib import aclosing, suppress

from voice_agent.response.context import spoken_continuation
from voice_agent.storage import uid
from voice_agent.synthesis import choose_tts, stream_tts

ACK_WAIT_SECONDS = 1.1
ACK_COOLDOWN_SECONDS = 7.0
REPLY_WAIT_SECONDS = 35.0
ACK_START_DEADLINE_SECONDS = 1.6
INTERIM_STREAM_SECONDS = 12.0
POLL_SECONDS = 0.10

PUBLISHED = {"PUBLISHED_UI", "ACKNOWLEDGED_UI", "PARTIALLY_PUBLISHED"}
GENERIC = re.compile(
    r"(?:can|could|would) you (?:tell me something|help me)|"
    r"(?:hello|hi|hey|thanks|thank you|okay|ok|sure)",
    re.IGNORECASE,
)


def useful_turn(turn):
    semantic = turn.get("semantic") or {}
    if semantic.get("speech_act") not in {"question", "request"}:
        return False
    return any(
        len(value.split()) >= 3 and not GENERIC.fullmatch(value.strip(" ?.!,"))
        for value in semantic.get("objectives", [])
        if isinstance(value, str)
    )


def speech_segments(text):
    """Fit the gateway's per-message text limit without inventing words."""
    while text:
        if len(text) <= 1850:
            yield text
            return
        window = text[:1850]
        split = max(window.rfind(". "), window.rfind("? "), window.rfind("! "))
        if split >= 500:
            split += 1
        else:
            split = max(window.rfind(" "), window.rfind("\n"))
            if split < 1:
                split = 1850
        yield text[:split].strip()
        text = text[split:].lstrip()


class VoiceSpeaker:
    def __init__(self, engine, gateway, send, enabled=True):
        self.engine = engine
        self.gateway = gateway
        self.send = send
        self.enabled = enabled
        self.closed = False
        self.generation = 0
        self.task = None
        self.reply_waiter = None
        self.reply_waiting_for = None
        self.background = set()
        self.playback_id = None
        self.last_ack = -ACK_COOLDOWN_SECONDS
        self.deployment = None
        self.warm_task = None
        self.first_reply_frame = None
        self.first_audio_frames = {}
        self.synthesis_slot = asyncio.Lock()
        self.browser_deliveries = {}
        self.confirmed_prefixes = {}
        self.output_state = {}

    def prewarm(self):
        """Overlap route discovery with the user's speech; never synthesize yet."""
        if self.enabled and not self.closed and self.warm_task is None:
            self.warm_task = self.track(self._prewarm())

    async def _prewarm(self):
        try:
            self.deployment = await choose_tts(self.gateway)
        except Exception:  # noqa: BLE001 — speech can still resolve on demand
            return

    def browser_scheduled(self, playback_id, delay_ms):
        if self.closed or playback_id != self.playback_id:
            return
        first = self.first_audio_frames.pop(playback_id, None) or self.first_reply_frame
        if first is None:
            return
        expected_id, state, first_at = first
        if playback_id != expected_id:
            return
        self.first_reply_frame = None
        self.event(
            state,
            "VOICE_BROWSER_AUDIO_SCHEDULED",
            playback_id,
            schedule_delay_ms=round(delay_ms, 1),
            report_roundtrip_ms=round((time.monotonic() - first_at) * 1000, 1),
        )

    def browser_progress(self, playback_id, played_ms, queued_ms, status):
        delivery = self.browser_deliveries.get(playback_id)
        if delivery is None:
            return
        sent_ms = delivery["sent_ms"]
        # The browser confirms only the PCM this connection was sent. A completed
        # stream also requires the server to have sent its end marker.
        if played_ms + queued_ms > sent_ms + 2 or (
            status == "completed"
            and (not delivery["done"] or abs(played_ms - sent_ms) > 2)
        ):
            return
        del self.browser_deliveries[playback_id]
        rendered = [
            text for end, text in delivery["segments"] if end <= played_ms + 0.5
        ]
        if delivery.get("progress_kind") == "answer_prefix" and rendered:
            state = delivery["state"]
            identity = (
                state.get("session_id"),
                state.get("call_draft_id") or state.get("draft_turn_id"),
                state.get("turn_revision"),
            )
            self.confirmed_prefixes[identity] = " ".join(rendered)
            if len(self.confirmed_prefixes) > 16:
                del self.confirmed_prefixes[next(iter(self.confirmed_prefixes))]
        self.event(
            delivery["state"],
            "VOICE_BROWSER_PLAYBACK_PROGRESS",
            playback_id,
            audio_kind=delivery["kind"],
            progress_kind=delivery.get("progress_kind"),
            response_id=delivery["response_id"],
            playback_status=status,
            played_ms=played_ms,
            queued_ms=queued_ms,
            fully_rendered_text=" ".join(
                [delivery["state"].get("omitted_prefix", ""), *rendered]
            ).strip(),
            # A partially rendered phrase has no verified word-level boundary.
            partial_phrase=bool(played_ms and len(rendered) < delivery["started"]),
        )

    def track(self, coro):
        task = asyncio.create_task(coro)
        self.background.add(task)
        task.add_done_callback(self.background.discard)
        return task

    def current(self, generation, valid):
        return (
            self.enabled
            and not self.closed
            and generation == self.generation
            and valid()
        )

    def reset(self):
        self.generation += 1
        if self.task and not self.task.done():
            self.task.cancel()
        self.task = None
        if self.reply_waiter and not self.reply_waiter.done():
            self.reply_waiter.cancel()
        self.reply_waiter = None
        self.reply_waiting_for = None
        playback_id, self.playback_id = self.playback_id, None
        return playback_id

    async def interrupt(self):
        playback_id = self.reset()
        if playback_id:
            await self.send(
                {"type": "assistant_audio_stop", "playback_id": playback_id}
            )

    def supersede_chunk(self, chunk_id):
        """Stop only speech belonging to the replaced response proposal."""
        if self.output_state.get("chunk_id") != chunk_id:
            return
        playback_id = self.reset()
        if playback_id:
            self.track(
                self.send({"type": "assistant_audio_stop", "playback_id": playback_id})
            )

    async def close(self):
        self.closed = True
        self.reset()
        active = list(self.background)
        for task in active:
            task.cancel()
        if active:
            await asyncio.gather(*active, return_exceptions=True)

    def offer(
        self,
        turn,
        voice_state,
        valid,
        *,
        ack_allowed=True,
        text=None,
        kind="reply",
        progress=None,
        progress_kind=None,
    ):
        if not self.enabled or self.closed:
            return
        if text is None and kind == "reply" and self.pending_interim(turn, voice_state):
            identity = (
                turn.get("session_id"),
                turn.get("request_id"),
                turn.get("response_epoch"),
            )
            if (
                self.reply_waiter
                and not self.reply_waiter.done()
                and self.reply_waiting_for == identity
            ):
                return
            if self.reply_waiter and not self.reply_waiter.done():
                self.reply_waiter.cancel()
            self.reply_waiting_for = identity
            self.reply_waiter = self.track(
                self.wait_for_reply(
                    self.generation,
                    turn,
                    dict(voice_state),
                    valid,
                    ack_allowed,
                    progress,
                    time.monotonic(),
                )
            )
            return
        self.start_offer(
            turn,
            voice_state,
            valid,
            ack_allowed=ack_allowed,
            text=text,
            kind=kind,
            progress=progress,
            progress_kind=progress_kind,
        )

    def pending_interim(self, turn, state):
        if not turn or not self.output_state.get("chunk_id"):
            return False
        old = self.output_state
        if (
            not old.get("session_id")
            or old.get("session_id") != turn.get("session_id")
            or not (old.get("call_draft_id") or old.get("draft_turn_id"))
            or (old.get("call_draft_id") or old.get("draft_turn_id"))
            != (
                turn.get("call_draft_id")
                or state.get("call_draft_id")
                or state.get("draft_turn_id")
            )
            or old.get("turn_revision") is None
            or old.get("turn_revision") != turn.get("turn_revision")
        ):
            return False
        return bool(
            (self.task and not self.task.done())
            or self.playback_id in self.browser_deliveries
        )

    async def wait_for_reply(
        self, generation, turn, state, valid, ack_allowed, progress, started
    ):
        try:
            while self.current(generation, valid):
                # Publication preempts a prefix immediately. Waiting for its
                # physical completion would delay the actual answer.
                if self.published(turn) or not self.pending_interim(turn, state):
                    self.reply_waiter = None
                    self.reply_waiting_for = None
                    self.start_offer(
                        turn,
                        state,
                        valid,
                        ack_allowed=ack_allowed,
                        progress=progress,
                        wait_started=started,
                    )
                    return
                if time.monotonic() - started >= REPLY_WAIT_SECONDS:
                    return
                await asyncio.sleep(POLL_SECONDS)
        finally:
            if self.reply_waiter is asyncio.current_task():
                self.reply_waiter = None
                self.reply_waiting_for = None

    def start_offer(
        self,
        turn,
        voice_state,
        valid,
        *,
        ack_allowed=True,
        text=None,
        kind="reply",
        progress=None,
        progress_kind=None,
        wait_started=None,
    ):
        previous = self.reset()
        self.output_state = dict(voice_state)
        self.task = self.track(
            self.run(
                self.generation,
                dict(voice_state),
                turn,
                valid,
                previous,
                ack_allowed and useful_turn(turn),
                text,
                kind,
                progress,
                progress_kind,
                wait_started,
            )
        )

    def published(self, turn):
        rows = self.engine.store.rows(
            "SELECT payload FROM response_records WHERE session_id=? AND request_id=? ORDER BY rowid DESC",
            (turn["session_id"], turn["request_id"]),
        )
        for row in rows:
            response = json.loads(row["payload"])
            if (
                response.get("turn_id") == turn["turn_id"]
                and response.get("response_epoch") == turn.get("response_epoch")
                and response.get("delivery_status") in PUBLISHED
                and response.get("response_type") != "PROVISIONAL_ENGAGEMENT"
                and response.get("text_content")
            ):
                return response
        return None

    def event(self, state, kind, playback_id=None, started=None, **values):
        self.engine.emit(
            state,
            "assistant-playback",
            "completed",
            {},
            {
                **{
                    key: state[key]
                    for key in (
                        "turn_revision",
                        "chunk_id",
                        "basis",
                        "audio_kind",
                        "progress_kind",
                        "omitted_prefix",
                    )
                    if key in state
                },
                "playback_id": playback_id,
                **values,
            },
            time.monotonic() if started is None else started,
            event_type=kind,
            module_id="module-3",
        )

    async def speak(
        self, generation, state, valid, text, kind, progress_kind=None, response_id=None
    ):
        wait_started = time.monotonic()
        interim = kind in {"progress", "acknowledgment"}
        async with asyncio.timeout(
            ACK_START_DEADLINE_SECONDS if interim else None
        ) as deadline:
            async with self.synthesis_slot:
                slot_wait_ms = round((time.monotonic() - wait_started) * 1000, 1)
                await self._speak(
                    generation,
                    state,
                    valid,
                    text,
                    kind,
                    progress_kind,
                    slot_wait_ms,
                    response_id,
                    deadline if interim else None,
                )

    async def _speak(
        self,
        generation,
        state,
        valid,
        text,
        kind,
        progress_kind,
        slot_wait_ms,
        response_id,
        first_frame_deadline=None,
    ):
        if not self.current(generation, valid):
            return
        requested_at = time.monotonic()
        if not self.deployment:
            if self.warm_task and not self.warm_task.done():
                await asyncio.shield(self.warm_task)
            if not self.deployment:
                self.deployment = await choose_tts(self.gateway)
        if not self.current(generation, valid):
            return
        playback_id = uid()
        synthesis_start = time.monotonic()
        delivery = {
            "state": state,
            "kind": kind,
            "progress_kind": progress_kind,
            "response_id": response_id,
            "sent_ms": 0.0,
            "started": 0,
            "segments": [],
            "done": False,
        }
        self.event(
            state,
            "VOICE_TTS_REQUESTED",
            playback_id,
            audio_kind=kind,
            route_wait_ms=round((synthesis_start - requested_at) * 1000, 1),
            tts_slot_wait_ms=slot_wait_ms,
            synthesis_model=self.deployment.get("name"),
        )
        first = True
        segments = speech_segments(text.strip())
        for segment in segments:
            if not segment:
                continue
            delivery["started"] += 1
            async with aclosing(
                stream_tts(self.gateway, self.deployment["deployment_id"], segment)
            ) as rendered:
                async for rate, pcm in rendered:
                    if not self.current(generation, valid):
                        return
                    if first:
                        if first_frame_deadline:
                            first_frame_deadline.reschedule(
                                asyncio.get_running_loop().time()
                                + INTERIM_STREAM_SECONDS
                            )
                        self.playback_id = playback_id
                        self.browser_deliveries[playback_id] = delivery
                        if len(self.browser_deliveries) > 48:
                            del self.browser_deliveries[
                                next(iter(self.browser_deliveries))
                            ]
                        if kind == "reply":
                            self.first_reply_frame = (
                                playback_id,
                                state,
                                time.monotonic(),
                            )
                        self.first_audio_frames[playback_id] = (
                            playback_id,
                            {
                                **state,
                                "audio_kind": kind,
                                "progress_kind": progress_kind,
                            },
                            time.monotonic(),
                        )
                        if len(self.first_audio_frames) > 32:
                            del self.first_audio_frames[
                                next(iter(self.first_audio_frames))
                            ]
                        if kind in {"acknowledgment", "progress"}:
                            self.last_ack = time.monotonic()
                        self.event(
                            state,
                            {
                                "acknowledgment": "VOICE_ACK_AUDIO_STARTED",
                                "progress": "VOICE_PROGRESS_AUDIO_STARTED",
                            }.get(kind, "VOICE_REPLY_AUDIO_STARTED"),
                            playback_id,
                            started=synthesis_start,
                            synthesis_model=self.deployment.get("name"),
                            audio_kind=kind,
                            **(
                                {"progress_kind": progress_kind, "text": text}
                                if kind == "progress" or progress_kind is not None
                                else {}
                            ),
                        )
                        first = False
                    delivery["sent_ms"] += len(pcm) * 500 / rate
                    await self.send(
                        {
                            "type": "assistant_audio",
                            "playback_id": playback_id,
                            "kind": kind,
                            "sample_rate": rate,
                            "data": base64.b64encode(pcm).decode(),
                        }
                    )
            delivery["segments"].append((delivery["sent_ms"], segment))
        if not first and self.current(generation, valid):
            delivery["done"] = True
            await self.send(
                {"type": "assistant_audio_done", "playback_id": playback_id}
            )
            self.event(
                state,
                "VOICE_AUDIO_STREAM_DONE",
                playback_id,
                started=synthesis_start,
                audio_kind=kind,
            )

    async def short_ack(self, generation, state, valid, hint=None):
        try:
            kind = "progress" if hint and hint.kind != "filler" else "acknowledgment"
            await self.speak(
                generation,
                {**state, **(hint.context or {})} if hint else state,
                valid,
                hint.text if hint else "Sure.",
                kind,
                hint.kind if hint else None,
            )
        except Exception as error:  # noqa: BLE001 — optional update failure never affects reply
            if self.current(generation, valid):
                self.event(
                    state,
                    "VOICE_EARLY_SPEECH_DISCARDED",
                    decision="discarded",
                    reason="interim speech failed or exceeded its bounds",
                    failure_kind=type(error).__name__,
                )
            if self.current(generation, valid) and self.playback_id:
                playback_id, self.playback_id = self.playback_id, None
                with suppress(Exception):
                    await self.send(
                        {"type": "assistant_audio_stop", "playback_id": playback_id}
                    )
            return

    async def run(
        self,
        generation,
        state,
        turn,
        valid,
        previous,
        ack_allowed,
        text,
        kind="reply",
        progress=None,
        progress_kind=None,
        wait_started=None,
    ):
        ack = None
        response_id = None
        try:
            if previous:
                await self.send(
                    {"type": "assistant_audio_stop", "playback_id": previous}
                )
            if text is None:
                started = time.monotonic() if wait_started is None else wait_started
                while self.current(generation, valid):
                    response = self.published(turn)
                    if response:
                        text = response["text_content"]
                        response_id = response.get("response_id")
                        metadata = response.get("generation_metadata") or {}
                        self.event(
                            state,
                            "VOICE_REPLY_TEXT_AVAILABLE",
                            started=started,
                            reply_model_ms=metadata.get("latency_ms"),
                        )
                        break
                    elapsed = time.monotonic() - started
                    if elapsed >= REPLY_WAIT_SECONDS:
                        return
                    if ack is None and elapsed >= ACK_WAIT_SECONDS:
                        allow_filler = ack_allowed and (
                            time.monotonic() - self.last_ack >= ACK_COOLDOWN_SECONDS
                        )
                        if progress is not None and (hint := progress(allow_filler)):
                            ack = self.track(
                                self.short_ack(generation, state, valid, hint)
                            )
                        if ack is None and allow_filler:
                            ack = self.track(self.short_ack(generation, state, valid))
                    await asyncio.sleep(POLL_SECONDS)
            if not self.current(generation, valid) or not text:
                return
            if kind == "reply" and turn:
                identity = (
                    turn["session_id"],
                    turn.get("call_draft_id"),
                    turn.get("turn_revision"),
                )
                prefix = self.confirmed_prefixes.get(identity, "")
                continuation = spoken_continuation(text, prefix)
                if continuation != text:
                    state = {**state, "omitted_prefix": prefix}
                    self.event(
                        state,
                        "VOICE_REPLY_CONTINUATION",
                        text=continuation,
                        confirmed_prefix=prefix,
                        response_id=response_id,
                    )
                    text = continuation
                if not text:
                    return
            if ack:
                if not ack.done():
                    ack.cancel()
                    # Do not wait for upstream socket shutdown before starting the reply.
                if self.playback_id:
                    playback_id, self.playback_id = self.playback_id, None
                    await self.send(
                        {"type": "assistant_audio_stop", "playback_id": playback_id}
                    )
            await self.speak(
                generation,
                state,
                valid,
                text,
                kind,
                progress_kind,
                response_id=response_id,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 — keep published text if speech fails
            if self.current(generation, valid):
                with suppress(Exception):
                    if self.playback_id:
                        previous, self.playback_id = self.playback_id, None
                        await self.send(
                            {"type": "assistant_audio_stop", "playback_id": previous}
                        )
                    if kind in {"progress", "acknowledgment"}:
                        self.event(
                            state,
                            "VOICE_EARLY_SPEECH_DISCARDED",
                            decision="discarded",
                            reason="interim speech failed or exceeded its bounds",
                            failure_kind=type(error).__name__,
                        )
                        return
                    self.event(
                        state,
                        "VOICE_REPLY_AUDIO_UNAVAILABLE",
                        failure_kind=type(error).__name__,
                    )
                    await self.send(
                        {
                            "type": "assistant_audio_unavailable",
                            "message": "Speech playback is unavailable. The reply is still in chat.",
                        }
                    )
        finally:
            if ack and not ack.done():
                ack.cancel()
