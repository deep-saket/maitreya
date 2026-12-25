import { test, expect } from "@playwright/test";

test("spoken reply frames schedule browser output and interruption stops it", async ({
  browser,
  request,
}) => {
  const current = await (await request.get("/api/v1/settings")).json();
  await request.patch("/api/v1/settings", {
    data: { version: current.version, event_transport: "inprocess" },
  });
  const context = await browser.newContext({ permissions: ["microphone"] });
  const page = await context.newPage();
  await page.addInitScript(() => {
    const w = window as typeof window & { pcmStarts: number; pcmStops: number };
    w.pcmStarts = 0;
    w.pcmStops = 0;
    const orig = AudioBufferSourceNode.prototype.start;
    const stop = AudioBufferSourceNode.prototype.stop;
    AudioBufferSourceNode.prototype.start = function (...args) {
      if (this.buffer?.sampleRate === 16000 && this.buffer.length === 16000)
        w.pcmStarts++;
      return orig.apply(this, args);
    };
    AudioBufferSourceNode.prototype.stop = function (...args) {
      if (this.buffer?.sampleRate === 16000 && this.buffer.length === 16000)
        w.pcmStops++;
      return stop.apply(this, args);
    };
  });
  let socket: import("@playwright/test").WebSocketRoute | undefined;
  let optedIn = false;
  const timingReports: { playback_id: string; schedule_delay_ms: number }[] =
    [];
  const progressReports: {
    playback_id: string;
    played_ms: number;
    queued_ms: number;
    status: string;
  }[] = [];
  await page.routeWebSocket(/\/api\/v1\/ws\/voice\//, (ws) => {
    socket = ws;
    ws.onMessage((raw) => {
      const msg = JSON.parse(String(raw));
      if (msg.type === "start") {
        optedIn = msg.speak_replies === true;
        ws.send(JSON.stringify({ type: "ready" }));
      } else if (msg.type === "assistant_playback_timing")
        timingReports.push(msg);
      else if (msg.type === "assistant_playback_progress")
        progressReports.push(msg);
    });
  });
  try {
    await page.goto("/");
    await expect(page.getByLabel("Speak replies")).toBeChecked();
    await page
      .getByRole("button", { name: "Start talking", exact: true })
      .click();
    await expect.poll(() => optedIn).toBe(true);
    const pcm = Buffer.alloc(32000, 0).toString("base64");
    socket!.send(
      JSON.stringify({
        type: "assistant_audio",
        playback_id: "one",
        kind: "reply",
        sample_rate: 16000,
        data: pcm,
      }),
    );
    await expect
      .poll(() => page.evaluate(() => (window as any).pcmStarts))
      .toBe(1);
    await expect.poll(() => timingReports.length).toBe(1);
    expect(timingReports[0].playback_id).toBe("one");
    expect(timingReports[0].schedule_delay_ms).toBeGreaterThanOrEqual(0);
    socket!.send(
      JSON.stringify({ type: "assistant_audio_stop", playback_id: "one" }),
    );
    await expect
      .poll(() => page.evaluate(() => (window as any).pcmStops))
      .toBe(1);
    await expect.poll(() => progressReports.length).toBe(1);
    expect(progressReports[0]).toMatchObject({
      playback_id: "one",
      status: "interrupted",
    });
    expect(progressReports[0].played_ms + progressReports[0].queued_ms).toBe(
      1000,
    );
    expect(progressReports[0].queued_ms).toBeGreaterThan(0);
    socket!.send(
      JSON.stringify({
        type: "assistant_audio",
        playback_id: "one",
        kind: "reply",
        sample_rate: 16000,
        data: pcm,
      }),
    );
    await page.waitForTimeout(100);
    expect(await page.evaluate(() => (window as any).pcmStarts)).toBe(1);
    await page.getByRole("button", { name: "End call", exact: true }).click();
  } finally {
    await context.close();
  }
});
