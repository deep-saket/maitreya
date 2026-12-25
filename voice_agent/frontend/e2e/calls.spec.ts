import { test, expect } from "@playwright/test";

test("two microphone calls keep separate history, audio and turn steps; scoped deletion removes recordings", async ({
  browser,
  request,
}) => {
  const cfg = await (await request.get("/api/v1/settings")).json();
  await request.patch("/api/v1/settings", {
    data: {
      version: cfg.version,
      event_transport: "inprocess",
      context_provider: "empty",
    },
  });
  const calls = async () =>
    (await (await request.get("/api/v1/calls")).json()).calls as {
      id: string;
      ended_at?: string;
      has_audio: boolean;
    }[];
  const clients = await browser.newContext({ permissions: ["microphone"] });
  const page = await clients.newPage();
  try {
    await page.goto("/");
    await expect(
      page.getByRole("heading", { name: "Call history" }),
    ).toBeVisible();
    const recordingChoice = page.getByLabel(
      "Save microphone audio for playback",
    );
    await expect(recordingChoice).not.toBeChecked();
    await recordingChoice.check();
    await expect(
      page.getByText(/microphone input is saved on this Mac/i),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Live activity", exact: true }),
    ).not.toBeVisible();
    const baseline = new Set((await calls()).map((call) => call.id));
    const started = [];
    for (let iteration = 0; iteration < 2; iteration++) {
      await page
        .getByRole("button", { name: "Start talking", exact: true })
        .click();
      const local = page.getByRole("article", { name: "Selected call" });
      await expect(local).toContainText("Call in progress", { timeout: 10000 });
      await expect(local.locator(".call-turn").first()).toContainText(
        "Turn 1",
        { timeout: 12000 },
      );
      await local.getByRole("button", { name: "Turn 1", exact: true }).click();
      await expect(
        local.getByRole("complementary", { name: "Turn inspector" }),
      ).toContainText("Processing steps");
      await expect(local.locator(".call-step").first()).toBeVisible();
      await page.getByRole("button", { name: "End call", exact: true }).click();
      await expect(
        local.getByLabel("Microphone recording", { exact: true }),
      ).toBeVisible({ timeout: 12000 });
      const recorded = (await calls()).filter((call) => !baseline.has(call.id));
      expect(recorded).toHaveLength(iteration + 1);
      expect(recorded[0].has_audio).toBe(true);
      expect(recorded[0].ended_at).toBeTruthy();
      const pcm = await request.get(`/api/v1/calls/${recorded[0].id}/audio`, {
        headers: { Range: "bytes=0-43" },
      });
      expect(pcm.status()).toBe(206);
      expect((await pcm.body()).subarray(0, 4).toString()).toBe("RIFF");
      started.push(recorded[0].id);
    }
    const activeDetail = page.getByRole("article", { name: "Selected call" });
    await activeDetail
      .getByRole("button", { name: "Delete call", exact: true })
      .click();
    await expect(
      page.getByRole("region", { name: "Confirm call deletion" }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: "Confirm deletion", exact: true })
      .click();
    await expect(
      page.getByText("Deleted 1 call.", { exact: true }),
    ).toBeVisible();
    expect((await calls()).some((x) => x.id === started[0])).toBe(true);
    expect(
      (await request.get(`/api/v1/calls/${started[1]}/audio`)).status(),
    ).toBe(404);

    await page.getByRole("button", { name: "Manage history" }).click();
    const today = new Date();
    const date = [
      today.getFullYear(),
      String(today.getMonth() + 1).padStart(2, "0"),
      String(today.getDate()).padStart(2, "0"),
    ].join("-");
    await page.getByLabel("From", { exact: true }).fill(date);
    await page.getByLabel("Through", { exact: true }).fill(date);
    await page
      .getByRole("button", { name: "Delete date range", exact: true })
      .click();
    await expect(
      page.getByRole("heading", { name: "Delete calls in this date range?" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Cancel", exact: true }).click();
    expect((await calls()).some((x) => x.id === started[0])).toBe(true);
    await page
      .getByRole("button", { name: "Delete date range", exact: true })
      .click();
    await page
      .getByRole("button", { name: "Confirm deletion", exact: true })
      .click();
    await expect
      .poll(async () => (await calls()).some((x) => x.id === started[0]))
      .toBe(false);
    expect(
      (await request.get(`/api/v1/calls/${started[0]}/audio`)).status(),
    ).toBe(404);

    await page
      .getByRole("button", { name: "Start talking", exact: true })
      .click();
    const replacement = page.getByRole("article", { name: "Selected call" });
    await expect(replacement.locator(".call-turn").first()).toContainText(
      "Turn 1",
      { timeout: 10000 },
    );
    await page.getByRole("button", { name: "End call", exact: true }).click();
    await expect(
      replacement.getByLabel("Microphone recording", { exact: true }),
    ).toBeVisible({ timeout: 12000 });
    await page
      .getByRole("button", { name: "Delete all calls", exact: true })
      .click();
    await expect(
      page.getByRole("heading", { name: "Delete all calls?" }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: "Confirm deletion", exact: true })
      .click();
    await expect.poll(calls).toHaveLength(0);
    await page.reload();
    await expect(
      page.getByText("No saved calls yet. Start a call above."),
    ).toBeVisible();
  } finally {
    await clients.close();
  }
});

test("turn selection preserves an independently scrolling list and separates suggestions, answers and tools", async ({
  page,
}) => {
  const summary = {
    id: "fixture-recording",
    started_at: "2026-12-19T10:00:00Z",
    ended_at: "2026-12-19T10:01:00Z",
    status: "completed",
    duration_ms: 60000,
    has_audio: false,
  };
  const clip = "/api/v1/calls/fixture-recording/audio?start_ms=400&end_ms=2400";
  const suggestion = {
    kind: "VOICE_DRAFT_PROPOSAL",
    label: "Gemma proposed a draft",
    at_ms: 2600,
    clip_url: clip,
    proposal: {
      operation: "add",
      objective: "What latency did Moshi report?",
      acknowledgment: "I’m listening.",
    },
    state: { audio_boundary_ms: 2000, audio_start_ms: 400, audio_end_ms: 2400 },
  };
  const final = {
    kind: "INFER_COMPLETED",
    label: "Final understanding returned",
    at_ms: 4800,
    state: { model_output: '{"speech_act":"question"}' },
  };
  const handoff = {
    kind: "VOICE_HANDOFF_STARTED",
    label: "Preliminary lookup started",
    at_ms: 3000,
    state: { capability_id: "research.qa.retrieve" },
  };
  const turns = Array.from({ length: 22 }, (_, index) => ({
    number: index + 1,
    status: "committed",
    objectives: [
      index === 14 ? "What latency did Moshi report?" : `Question ${index + 1}`,
    ],
    reply:
      index === 14
        ? "The paper reports 160 milliseconds."
        : `Answer ${index + 1}`,
    final_state: { speech_act: "question" },
    reply_source: {
      type: "GROUNDED_ANSWER",
      model: "Gemma",
      prompt: "research_answer · v1",
      task_count: 1,
    },
    steps: [
      suggestion,
      handoff,
      final,
      ...Array.from({ length: 24 }, (_, i) => ({
        kind: "SPEECH_RESUMED",
        label: "Speech resumed",
        at_ms: 5100 + i * 500,
      })),
    ],
  }));
  await page.route("**/api/v1/calls", (route) =>
    route.fulfill({ json: { calls: [summary] } }),
  );
  await page.route("**/api/v1/calls/fixture-recording", (route) =>
    route.fulfill({ json: { ...summary, turns } }),
  );
  await page.goto("/");
  await expect(
    page.getByText(/This call has no saved microphone recording/),
  ).toBeVisible();
  const list = page.getByRole("region", { name: "Call turns", exact: true });
  const inspector = page.getByRole("complementary", { name: "Turn inspector" });
  const row = list.getByRole("button", { name: "Turn 15", exact: true });
  await row.scrollIntoViewIfNeeded();
  const before = await list.evaluate((element) => ({
    top: element.scrollTop,
    height: element.clientHeight,
  }));
  expect(before.top).toBeGreaterThan(0);
  await row.click();
  await expect(
    inspector.getByRole("heading", { name: "Turn 15 details" }),
  ).toBeVisible();
  const left = (await list.boundingBox())!;
  const right = (await inspector.boundingBox())!;
  expect(right.x).toBeGreaterThanOrEqual(left.x + left.width);
  expect(right.y).toBeCloseTo(left.y, 0);
  expect(right.height).toBeCloseTo(left.height, 0);
  const proposal = inspector
    .locator(".call-step")
    .filter({ hasText: "Partial suggestion" });
  await expect(proposal).toContainText("Filler suggested");
  await expect(
    proposal.getByText("Tool activity", { exact: true }),
  ).toHaveCount(0);
  await expect(proposal.getByLabel("Audio for this step")).toHaveAttribute(
    "src",
    clip,
  );
  await expect(
    inspector.getByText("Tool activity", { exact: true }),
  ).toBeVisible();
  await expect(
    inspector.getByText("Final understanding returned"),
  ).toBeVisible();
  await expect(inspector.getByLabel("Reply provenance")).toContainText("Gemma");
  await expect(inspector.getByLabel("Reply provenance")).toContainText(
    "research_answer · v1",
  );
  await inspector.evaluate((element) => {
    element.scrollTop = 400;
  });
  expect(
    await inspector.evaluate((element) => element.scrollTop),
  ).toBeGreaterThan(0);
  expect(
    await list.evaluate((element) => ({
      top: element.scrollTop,
      height: element.clientHeight,
    })),
  ).toEqual(before);
  await list.getByRole("button", { name: "Turn 16", exact: true }).click();
  await expect(
    inspector.getByRole("heading", { name: "Turn 16 details" }),
  ).toBeVisible();
  expect(await inspector.evaluate((element) => element.scrollTop)).toBe(0);
  expect(await list.evaluate((element) => element.scrollTop)).toBe(before.top);

  await page.setViewportSize({ width: 390, height: 844 });
  const mobileList = (await list.boundingBox())!;
  const mobileInspector = (await inspector.boundingBox())!;
  expect(mobileInspector.y).toBeGreaterThanOrEqual(
    mobileList.y + mobileList.height,
  );
  expect(mobileInspector.width).toBeCloseTo(mobileList.width, 0);
});

test("a default call keeps chat history without retaining microphone audio", async ({
  browser,
  request,
}) => {
  const cfg = await (await request.get("/api/v1/settings")).json();
  await request.patch("/api/v1/settings", {
    data: {
      version: cfg.version,
      event_transport: "inprocess",
      context_provider: "empty",
    },
  });
  const context = await browser.newContext({ permissions: ["microphone"] });
  const page = await context.newPage();
  let voiceStart: Record<string, unknown> | undefined;
  page.on("websocket", (socket) => {
    if (!socket.url().includes("/api/v1/ws/voice/")) return;
    socket.on("framesent", ({ payload }) => {
      const message = JSON.parse(String(payload));
      if (message.type === "start") voiceStart = message;
    });
  });
  try {
    await page.goto("/");
    const choice = page.getByLabel("Save microphone audio for playback");
    const progressive = page.getByRole("checkbox", {
      name: "Progressive replies",
    });
    await expect(choice).not.toBeChecked();
    await expect(progressive).toBeChecked();
    await page
      .getByRole("button", { name: "Start talking", exact: true })
      .click();
    await expect(choice).toBeDisabled();
    await expect(progressive).toBeDisabled();
    await expect.poll(() => voiceStart?.progressive_replies).toBe(true);
    expect(voiceStart?.retain_call).not.toBe(true);
    const call = page.getByRole("article", { name: "Selected call" });
    await expect(call.locator(".call-turn").first()).toContainText("Turn 1", {
      timeout: 15000,
    });
    await page.getByRole("button", { name: "End call", exact: true }).click();
    await expect(progressive).toBeEnabled();
    await expect(
      call.getByText(/This call has no saved microphone recording/),
    ).toBeVisible({ timeout: 12000 });
    await expect(
      call.getByLabel("Microphone recording", { exact: true }),
    ).toHaveCount(0);
    const rows = (await (await request.get("/api/v1/calls")).json()).calls;
    const latest = rows[0];
    expect(latest.has_audio).toBe(false);
    expect(latest.duration_ms).toBeGreaterThan(0);
    expect(
      (await request.get(`/api/v1/calls/${latest.id}/audio`)).status(),
    ).toBe(404);
    const detail = await (
      await request.get(`/api/v1/calls/${latest.id}`)
    ).json();
    expect(detail.turns.length).toBeGreaterThan(0);
    expect(
      detail.turns.every((turn: { steps: { clip_url?: string }[] }) =>
        turn.steps.every((step) => !step.clip_url),
      ),
    ).toBe(true);
  } finally {
    await context.close();
  }
});

test("chunk response decisions expose context and distinguish proposals from playback", async ({
  page,
}) => {
  const summary = {
    id: "early-response-fixture",
    started_at: "2026-12-24T10:00:00Z",
    ended_at: "2026-12-24T10:01:00Z",
    status: "completed",
    duration_ms: 60000,
    has_audio: false,
  };
  const shared = {
    chunk_id: "draft:2:2250",
    draft_id: "draft",
    audio_boundary_ms: 2250,
  };
  const steps = [
    {
      kind: "VOICE_RESPONSE_CONTEXT",
      label: "Response context prepared for this chunk",
      state: {
        ...shared,
        context_snapshot: {
          objective: "Explain LoRA",
          current_tasks: [],
          conversation_context: { messages: [] },
        },
      },
    },
    {
      kind: "VOICE_EARLY_SPEECH_PROPOSED",
      label: "Response model proposed early speech",
      state: {
        ...shared,
        speech_candidate: {
          kind: "answer_prefix",
          text: "LoRA stands for Low-Rank Adaptation.",
          basis: "model_knowledge",
          source_task_ids: [],
        },
      },
    },
    {
      kind: "VOICE_EARLY_SPEECH_DECISION",
      label: "Early speech validation decision",
      state: {
        ...shared,
        decision: "accepted",
        reason: "Current general-conversation request",
      },
    },
    {
      kind: "VOICE_EARLY_SPEECH_SELECTED",
      label: "Early speech selected for playback",
      state: { ...shared, text: "LoRA stands for Low-Rank Adaptation." },
    },
    {
      kind: "VOICE_EARLY_SPEECH_DISCARDED",
      label: "Early speech discarded",
      state: {
        ...shared,
        decision: "cancelled",
        reason: "New speech invalidated the queued line",
      },
    },
  ];
  await page.route("**/api/v1/calls", (route) =>
    route.fulfill({ json: { calls: [summary] } }),
  );
  await page.route("**/api/v1/calls/early-response-fixture", (route) =>
    route.fulfill({
      json: {
        ...summary,
        turns: [
          {
            number: 1,
            status: "not_committed",
            objectives: [],
            steps,
          },
        ],
      },
    }),
  );
  await page.goto("/");
  const inspector = page.getByRole("complementary", { name: "Turn inspector" });
  await page.getByRole("button", { name: "Turn 1", exact: true }).click();
  const proposal = inspector.getByLabel("Early speech proposal");
  await expect(proposal).toContainText("answer prefix");
  await expect(proposal).toContainText("LoRA stands for Low-Rank Adaptation.");
  await expect(proposal).toContainText("model knowledge");
  await expect(inspector.getByText("Module 3 · Response")).toHaveCount(5);
  await expect(
    inspector.getByLabel("Early speech decision").first(),
  ).toContainText("accepted · Current general-conversation request");
  await expect(
    inspector.getByLabel("Early speech decision").last(),
  ).toContainText("cancelled · New speech invalidated the queued line");
  await expect(
    inspector.getByText("Tool activity", { exact: true }),
  ).toHaveCount(0);
  await inspector
    .getByLabel("Chunk response context")
    .locator("summary")
    .first()
    .click();
  await expect(inspector.getByLabel("Chunk response context")).toContainText(
    '"current_tasks": []',
  );
  await expect(inspector.getByLabel("Chunk response context")).toContainText(
    '"objective": "Explain LoRA"',
  );
});
