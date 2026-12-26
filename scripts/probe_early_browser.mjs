import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "voice_agent/frontend/package.json"));
const { chromium } = require("@playwright/test");
const { buildSync } = require("esbuild");

if (process.argv.length !== 4) {
  throw new Error("Usage: node scripts/probe_early_browser.mjs INPUT.json OUTPUT.json");
}
const input = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
if (!Number.isInteger(input.port) || input.port < 1 || input.port > 65535 || !Array.isArray(input.cases)) {
  throw new Error("Input requires a local port and cases array.");
}
const uiOrigin = new URL(input.ui_origin);
if (!["127.0.0.1", "localhost"].includes(uiOrigin.hostname) || uiOrigin.origin !== input.ui_origin) {
  throw new Error("ui_origin must be an explicit loopback UI origin.");
}
const bundle = buildSync({
  entryPoints: [path.join(root, "voice_agent/frontend/src/AssistantPlayback.ts")],
  bundle: true,
  write: false,
  format: "iife",
  globalName: "MaitreyaPlayback",
  platform: "browser",
  target: "es2022",
}).outputFiles[0].text;

const browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required"] });
const results = [];
try {
  for (const entry of input.cases) {
    const context = await browser.newContext();
    await context.route(`${input.ui_origin}/**`, (route) => {
      if (!["GET", "HEAD", "OPTIONS"].includes(route.request().method())) {
        return route.abort("blockedbyclient");
      }
      return route.continue();
    });
    const page = await context.newPage();
    const pageErrors = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));
    let timer;
    try {
      const run = async () => {
        await page.goto(input.ui_origin, { waitUntil: "domcontentloaded", timeout: 10000 });
        await page.addScriptTag({ content: bundle });
        return await page.evaluate(async ({ port, roles, caseEntry }) => {
          const api = `http://127.0.0.1:${port}/api/v1`;
          const started = performance.now();
          const elapsed = () => Math.round((performance.now() - started) * 10) / 10;
          const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
          const decode = (value) => Uint8Array.from(atob(value), (letter) => letter.charCodeAt(0));
          const primary = decode(caseEntry.pcm);
          const interrupt = caseEntry.interrupt_pcm ? decode(caseEntry.interrupt_pcm) : null;
          if (!primary.length || primary.length % 2 || (interrupt && interrupt.length % 2)) {
            throw new Error("Expected existing mono PCM16 input bytes.");
          }
          const output = {
            name: caseEntry.name,
            ready: null,
            input_duration_ms: primary.length / 32,
            interrupt_duration_ms: interrupt ? interrupt.length / 32 : null,
            wire: [],
            browser_receipts: [],
            committed_turns: [],
            errors: [],
            clientTiming: { interrupt_injected_at_ms: null, first_audio_at_ms: null },
            termination: "not_started",
          };
          let socket;
          let player;
          let sessionId;
          let closed = false;
          let interruptPending = false;
          let injected = false;
          let clarification = false;
          let speechUnavailable = false;
          let currentAudio = primary;
          let cursor = 0;
          let sequence = 0;
          let initialFrames = 0;
          let interruptFrames = 0;
          let inputEndedAt = null;
          const kinds = new Map();
          const measured = new Set();
          const keepWire = (row) => {
            if (output.wire.length < 2000) output.wire.push(row);
            else output.wire_dropped = (output.wire_dropped || 0) + 1;
          };
          const send = (message) => {
            if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
          };
          const getJson = async (route, options = {}) => {
            const response = await fetch(api + route, { ...options, signal: AbortSignal.timeout(5000) });
            if (!response.ok) throw new Error(`Isolated API ${route.split("?")[0]} returned ${response.status}`);
            return response.json();
          };
          try {
            sessionId = (await getJson("/sessions", {
              method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
            })).id;
            output.session_id = sessionId;
            player = new window.MaitreyaPlayback.AssistantPlayback((receipt) => {
              const observed = { ...receipt, kind: kinds.get(receipt.playback_id), at_ms: elapsed() };
              if (output.browser_receipts.length < 64) output.browser_receipts.push(observed);
              send({ type: "assistant_playback_progress", ...receipt });
            });
            await player.warm();
            socket = new WebSocket(`ws://127.0.0.1:${port}/api/v1/ws/voice/${sessionId}`);
            let readyResolve;
            let readyReject;
            const ready = new Promise((resolve, reject) => { readyResolve = resolve; readyReject = reject; });
            socket.onopen = () => send({
              type: "start", ...roles, archive_call: true, progressive_replies: true,
              speak_replies: true, retain_call: false, snapshot_input_mode: "delta",
            });
            socket.onclose = () => { closed = true; readyReject(new Error("Voice socket closed before ready")); };
            socket.onerror = () => readyReject(new Error("Voice WebSocket connection failed"));
            socket.onmessage = ({ data }) => {
              try {
                const message = JSON.parse(data);
                const row = { at_ms: elapsed(), type: message.type };
                for (const name of ["event_type", "kind", "playback_id", "revision", "text", "message"]) {
                  if (message[name] !== undefined) row[name] = message[name];
                }
                if (message.type !== "voice_status" || message.event_type !== "VAD_WINDOW") keepWire(row);
                if (message.type === "ready") { output.ready = message; readyResolve(message); }
                else if (message.type === "assistant_audio") {
                  kinds.set(message.playback_id, message.kind);
                  if (output.clientTiming.first_audio_at_ms === null) output.clientTiming.first_audio_at_ms = elapsed();
                  if (interrupt && !injected) interruptPending = true;
                  const delay = player.push(message.playback_id, message.sample_rate, message.data);
                  if (typeof delay === "number" && !measured.has(message.playback_id)) {
                    measured.add(message.playback_id);
                    send({ type: "assistant_playback_timing", playback_id: message.playback_id, schedule_delay_ms: delay });
                  }
                } else if (message.type === "assistant_audio_done") player.done(message.playback_id);
                else if (message.type === "assistant_audio_stop") player.stop(message.playback_id);
                else if (message.type === "assistant_audio_unavailable") {
                  speechUnavailable = true;
                  output.errors.push(message.message || "Speech unavailable");
                  player.stop();
                } else if (message.type === "result" && message.turn) {
                  const turnId = message.turn.turn_id;
                  if (!output.committed_turns.some((turn) => turn.turn_id === turnId)) {
                    output.committed_turns.push({ turn_id: turnId, at_ms: elapsed() });
                  }
                  row.turn_id = turnId;
                } else if (message.type === "voice_status" && message.event_type === "VOICE_CLARIFICATION_NEEDED") clarification = true;
                else if (message.type === "error") {
                  output.errors.push(message.message || "Voice protocol error");
                  readyReject(new Error(message.message || "Voice start rejected"));
                }
              } catch (error) {
                output.errors.push(String(error.message || error));
                readyReject(error);
              }
            };
            await Promise.race([ready, pause(8000).then(() => { throw new Error("Voice ready deadline exceeded"); })]);
            const frameClock = performance.now();
            while (!closed && elapsed() < 44000) {
              await pause(Math.max(0, frameClock + sequence * 40 - performance.now()));
              if (interruptPending && !injected) {
                injected = true;
                interruptPending = false;
                currentAudio = interrupt;
                cursor = 0;
                inputEndedAt = null;
                output.clientTiming.interrupt_injected_at_ms = elapsed();
                output.original_input_truncated = initialFrames * 1280 < primary.length;
              }
              const frame = new Uint8Array(1280);
              if (cursor < currentAudio.length) {
                const part = currentAudio.subarray(cursor, cursor + 1280);
                frame.set(part);
                cursor += part.length;
                if (injected) interruptFrames++;
                else initialFrames++;
                if (cursor >= currentAudio.length) {
                  inputEndedAt = elapsed() + part.length / 32;
                  if (injected) output.clientTiming.interrupt_input_end_ms = inputEndedAt;
                  else output.clientTiming.primary_input_end_ms = inputEndedAt;
                }
              }
              let raw = "";
              for (const byte of frame) raw += String.fromCharCode(byte);
              send({ type: "frame", sequence, timestamp_ms: sequence * 40, data: btoa(raw) });
              sequence++;
              if (cursor < currentAudio.length || inputEndedAt === null) continue;
              const eligibleCommit = output.committed_turns.find((turn) => !interrupt || (injected && turn.at_ms >= output.clientTiming.interrupt_injected_at_ms));
              const complete = eligibleCommit && output.browser_receipts.find((receipt) => receipt.kind === "reply" && receipt.status === "completed" && receipt.at_ms >= eligibleCommit.at_ms);
              if (complete) { output.termination = "committed_reply_browser_completed"; break; }
              if (speechUnavailable) { output.termination = "speech_unavailable"; break; }
              const quiet = elapsed() - inputEndedAt;
              const clarificationCompleted = clarification && output.browser_receipts.some((receipt) => receipt.kind === "reply" && receipt.status === "completed");
              if (!eligibleCommit && clarificationCompleted) {
                output.termination = "uncommitted_clarification";
                break;
              }
              if (!output.committed_turns.length && quiet >= 24000) {
                output.termination = "no_committed_result_after_quiet";
                break;
              }
              if (quiet >= 35000) { output.termination = "reply_completion_deadline"; break; }
            }
            if (output.termination === "not_started") output.termination = closed ? "socket_closed" : "case_deadline";
          } catch (error) {
            output.errors.push(String(error.message || error));
            output.termination = "probe_failed";
          } finally {
            player?.close();
            if (socket?.readyState === WebSocket.OPEN) send({ type: "end" });
            for (let index = 0; socket && !closed && index < 30; index++) await pause(50);
            socket?.close();
          }
          output.clientTiming.total_ms = elapsed();
          output.input_frames_sent = initialFrames;
          output.interrupt_frames_sent = interruptFrames;
          output.interrupt_injected = injected;
          if (sessionId) {
            try {
              output.call = await getJson(`/calls/${sessionId}`);
              output.responses = await getJson(`/responses?session_id=${encodeURIComponent(sessionId)}`);
            } catch (error) { output.errors.push(String(error.message || error)); }
          }
          return output;
        }, { port: input.port, roles: input.roles, caseEntry: entry });
      };
      const result = await Promise.race([
        run(),
        new Promise((_, reject) => { timer = setTimeout(() => reject(new Error("Browser case exceeded 50 seconds")), 50000); }),
      ]);
      result.page_errors = pageErrors;
      results.push(result);
      process.stdout.write(JSON.stringify({ name: entry.name, termination: result.termination, committed_turns: result.committed_turns.length, browser_receipts: result.browser_receipts.length, errors: result.errors.length }) + "\n");
    } catch (error) {
      results.push({ name: entry.name, errors: [String(error.message || error)], page_errors: pageErrors, termination: "browser_probe_failed" });
      process.stdout.write(JSON.stringify({ name: entry.name, termination: "browser_probe_failed" }) + "\n");
    } finally {
      clearTimeout(timer);
      await page.close();
      await context.close();
    }
  }
} finally {
  await browser.close();
  fs.writeFileSync(process.argv[3], JSON.stringify({ cases: results, limits: "Real browser Web Audio scheduling/rendered-phrase receipts; no physical microphone, speaker or echo measurement. PCM input is not included." }, null, 2) + "\n");
}
