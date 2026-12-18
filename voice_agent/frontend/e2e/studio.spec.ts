import { test, expect } from "@playwright/test";

test("overview, registry navigation, real graph and documentation", async ({
  page,
}) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "System overview" }),
  ).toBeVisible();
  await expect(
    page.getByText("Deterministic test fixture", { exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "../../docs/screenshots/overview.jpg",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Architecture Explorer", exact: true })
    .click();
  await expect(
    page.getByText("conceptual architecture", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Module 1", exact: true }).click();
  await page.getByText("Pydantic schema validation", { exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Pydantic schema validation" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Open documentation", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Module 1 architecture", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Architecture Explorer", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Actual LangGraph", exact: true })
    .click();
  await expect(
    page.getByText("actual LangGraph", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText("commit", { exact: true })).toBeVisible();
  await page.screenshot({
    path: "../../docs/screenshots/architecture.jpg",
    fullPage: true,
  });
});

test("typed understanding, state mutations, trace playback and rerun", async ({
  page,
}) => {
  await page.goto("/");
  await page
    .getByRole("button", { name: "Agent Playground", exact: true })
    .click();
  await page
    .getByText(
      "Developer tools: configuration, typed input and manual recording",
      { exact: true },
    )
    .click();
  await page
    .getByLabel("Foundation deployment")
    .selectOption("fixture-understanding");
  await page
    .getByRole("textbox", { name: "Input text" })
    .fill("Find a train to Delhi.");
  await page
    .getByRole("button", { name: "Understand input", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "travel", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Assistant speech unavailable" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "View trace", exact: true }).click();
  await page.getByRole("button").filter({ hasText: "TURN_COMMITTED" }).click();
  await expect(page.getByText("State changes", { exact: true })).toBeVisible();
  await expect(page.getByText("State before", { exact: true })).toBeVisible();
  await page.screenshot({
    path: "../../docs/screenshots/debugger.jpg",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Recorded playback", exact: true })
    .click();
  await page
    .getByRole("button", { name: "State Explorer", exact: true })
    .click();
  await expect(
    page.getByText("committed turns", { exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Sessions and Replay", exact: true })
    .click();
  await page.getByRole("button", { name: "Re-run input", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Execution debugger" }),
  ).toBeVisible();
});

test("microphone permission failure is visible and cancellable", async ({
  page,
}) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: () =>
        Promise.reject(
          new DOMException("Permission denied", "NotAllowedError"),
        ),
    });
  });
  await page.goto("/");
  await page
    .getByRole("button", { name: "Agent Playground", exact: true })
    .click();
  await page
    .getByText(
      "Developer tools: configuration, typed input and manual recording",
      { exact: true },
    )
    .click();
  await page
    .getByLabel("Foundation deployment")
    .selectOption("fixture-understanding");
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Permission denied");
  await expect(page.getByText("failed", { exact: true })).toBeVisible();
});

test("settings context and empty evaluation are honest", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page
    .getByRole("combobox", { name: "Context", exact: true })
    .selectOption("fixture");
  await page
    .getByRole("button", { name: "Save configuration", exact: true })
    .click();
  await expect(page.getByRole("status")).toContainText("New requests only");
  await page.getByRole("button", { name: "Evaluation", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "No evaluations have been executed" }),
  ).toBeVisible();
});

test("continuous microphone mode commits successive turns and exposes simulation", async ({
  browser,
  request,
}) => {
  const cfg = await (await request.get("/api/v1/settings")).json();
  await request.patch("/api/v1/settings", {
    data: { version: cfg.version, event_transport: "inprocess" },
  });
  const context = await browser.newContext({ permissions: ["microphone"] });
  const page = await context.newPage();
  try {
    await page.goto("/");
    await page
      .getByRole("button", { name: "Agent Playground", exact: true })
      .click();
    await expect(
      page.getByRole("heading", { name: "Input workbench", exact: true }),
    ).not.toBeVisible();
    await expect(page.getByLabel("Foundation deployment")).not.toBeVisible();
    await page
      .getByRole("button", { name: "Start talking", exact: true })
      .click();
    await expect(
      page.getByRole("button", { name: "End call", exact: true }),
    ).toBeEnabled();
    await page
      .getByText("Call diagnostics and interruption test", { exact: true })
      .click();
    await page
      .getByRole("button", { name: "Enable simulated playback", exact: true })
      .click();
    await expect(
      page.getByRole("log", { name: "Conversation activity events" }),
    ).toContainText("Understanding accepted", { timeout: 20000 });
    await expect(
      page.getByRole("heading", { name: "travel", exact: true }),
    ).toHaveCount(2, { timeout: 20000 });
    await page.getByRole("button", { name: "End call", exact: true }).click();
    await expect(
      page.getByRole("button", { name: "Start talking", exact: true }),
    ).toBeEnabled();
  } finally {
    await context.close();
  }
});

test("isolated model context does not modify runtime settings", async ({
  page,
  request,
}) => {
  const before = await (await request.get("/api/v1/settings")).json();
  await page.goto("/");
  await page
    .getByRole("button", { name: "Model Playground", exact: true })
    .click();
  await page
    .getByLabel("Foundation deployment")
    .selectOption("fixture-understanding");
  await page
    .getByRole("combobox", { name: "Context provider", exact: true })
    .selectOption("empty");
  await page
    .getByRole("textbox", { name: "Input text" })
    .fill("Isolated fixture input.");
  await page
    .getByRole("button", { name: "Understand input", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Isolated model result" }),
  ).toBeVisible();
  expect(await (await request.get("/api/v1/settings")).json()).toEqual(before);
});

test("approved fixture playback, new execution and checkpoint inspection", async ({
  page,
}) => {
  const bytes = Buffer.alloc(44 + 32000);
  bytes.write("RIFF", 0);
  bytes.writeUInt32LE(36 + 32000, 4);
  bytes.write("WAVEfmt ", 8);
  bytes.writeUInt32LE(16, 16);
  bytes.writeUInt16LE(1, 20);
  bytes.writeUInt16LE(1, 22);
  bytes.writeUInt32LE(16000, 24);
  bytes.writeUInt32LE(32000, 28);
  bytes.writeUInt16LE(2, 32);
  bytes.writeUInt16LE(16, 34);
  bytes.write("data", 36);
  bytes.writeUInt32LE(32000, 40);
  await page.goto("/");
  await page
    .getByRole("button", { name: "Sessions and Replay", exact: true })
    .click();
  await page.getByLabel("Approved PCM WAV").setInputFiles({
    name: "synthetic-silence.wav",
    mimeType: "audio/wav",
    buffer: bytes,
  });
  await expect(
    page.getByRole("button", { name: "Store approved fixture" }),
  ).toBeDisabled();
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Store approved fixture" }).click();
  await expect(page.locator("audio")).toHaveAttribute("src", /audio-fixtures/);
  await page
    .getByLabel("Foundation deployment")
    .selectOption("fixture-understanding");
  await page
    .getByRole("button", { name: "Re-run retained audio as new execution" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Execution debugger" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Inspect checkpoint history" })
    .click();
  await expect(
    page.getByText("Actual LangGraph checkpoint history", { exact: true }),
  ).toBeVisible();
});

test("evaluation runner displays actual fixture checks and trace links", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Evaluation", exact: true }).click();
  await page
    .getByLabel("Foundation deployment")
    .selectOption("fixture-understanding");
  await page
    .getByRole("button", { name: "Run evaluation", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Inspect execution", exact: true }),
  ).toHaveCount(3);
  await expect(
    page.getByText("Fixture check rates are not benchmark accuracy.", {
      exact: false,
    }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Inspect execution", exact: true })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Execution debugger" }),
  ).toBeVisible();
});

test("capture cancellation while permission is pending releases late stream", async ({
  page,
}) => {
  await page.addInitScript(() => {
    (window as any).lateTrackStopped = false;
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: () =>
        new Promise((resolve) =>
          setTimeout(
            () =>
              resolve({
                getTracks: () => [
                  {
                    stop: () => {
                      (window as any).lateTrackStopped = true;
                    },
                  },
                ],
              }),
            400,
          ),
        ),
    });
  });
  await page.goto("/");
  await page
    .getByRole("button", { name: "Agent Playground", exact: true })
    .click();
  await page
    .getByText(
      "Developer tools: configuration, typed input and manual recording",
      { exact: true },
    )
    .click();
  await page
    .getByLabel("Foundation deployment")
    .selectOption("fixture-understanding");
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await page.getByRole("button", { name: "Cancel / end", exact: true }).click();
  await expect
    .poll(() => page.evaluate(() => (window as any).lateTrackStopped))
    .toBe(true);
  await expect(
    page.getByRole("button", { name: "Stop & process", exact: true }),
  ).toBeDisabled();
});

test("catalogue, matching and immutable prompt version editing work", async ({
  page,
}) => {
  await page.goto("/");
  await page
    .getByRole("button", { name: "Research Knowledge Catalogue", exact: true })
    .click();
  await page
    .getByRole("textbox", { name: "Matching question", exact: true })
    .fill("How can Moshi listen and speak at the same time?");
  await page
    .getByRole("button", {
      name: "Test matching without task creation",
      exact: true,
    })
    .click();
  await expect(
    page.getByText(
      "Normalized query / candidates / scores / decision / measured latency",
      { exact: true },
    ),
  ).toBeVisible();
  await expect(
    page.locator("pre").filter({ hasText: '"accepted_key": "moshi.duplex"' }),
  ).toBeVisible();
  await page.screenshot({
    path: "../../docs/screenshots/catalogue.jpg",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Prompt Studio", exact: true })
    .click();
  await page.getByRole("button", { name: /General conversation/ }).click();
  await page
    .getByRole("textbox", { name: "Application template" })
    .fill("Answer politely and briefly.");
  await page.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(
    page.getByRole("combobox", { name: "Prompt version", exact: true }),
  ).toHaveValue("2");
  await page
    .getByRole("button", { name: "Activate version", exact: true })
    .click();
  await expect(
    page.getByText("Active v2", { exact: true }).first(),
  ).toBeVisible();
  await page.screenshot({
    path: "../../docs/screenshots/prompts.jpg",
    fullPage: true,
  });
});

test("committed research produces a task and published response in explicit standalone mode", async ({
  page,
  request,
}) => {
  const cfg = await (await request.get("/api/v1/settings")).json();
  await request.patch("/api/v1/settings", {
    data: {
      version: cfg.version,
      event_transport: "inprocess",
      text_deployment_id: "fixture-understanding",
    },
  });
  await page.goto("/");
  await page
    .getByRole("button", { name: "Agent Playground", exact: true })
    .click();
  await page
    .getByText(
      "Developer tools: configuration, typed input and manual recording",
      { exact: true },
    )
    .click();
  await page
    .getByLabel("Foundation deployment")
    .selectOption("fixture-understanding");
  await page
    .getByRole("textbox", { name: "Input text" })
    .fill("How does Moshi achieve full duplex?");
  await page
    .getByRole("button", { name: "Understand input", exact: true })
    .click();
  await expect(
    page
      .locator(".assistant-response")
      .filter({ hasText: "parallel audio-token streams" }),
  ).toBeVisible({ timeout: 15000 });
  await page.screenshot({
    path: "../../docs/screenshots/conversation.jpg",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Task Manager", exact: true }).click();
  await expect(
    page.getByRole("cell").filter({ hasText: "research.qa.retrieve" }).first(),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "SQLite Inspector", exact: true })
    .click();
  await expect(
    page.getByRole("combobox", { name: "Approved table", exact: true }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Redis Explorer", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Redis explorer", exact: false }),
  ).toBeVisible();
});

test("voice entry reports disconnected models instead of unexplained selectors", async ({
  page,
  request,
}) => {
  const current = await (
    await request.get("/api/v1/playground/readiness")
  ).json();
  await page.route("**/api/v1/playground/readiness*", async (route) => {
    await route.fulfill({
      json: {
        ...current,
        gateway: {
          status: "unavailable",
          reason: "Foundation gateway unavailable.",
          registry_count: 0,
        },
        can_start_voice: false,
        can_start_text: false,
        blocking_reasons: ["Foundation gateway unavailable."],
      },
    });
  });
  await page.addInitScript(() => {
    (window as any).voicePermissionRequested = false;
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", {
      value: () => {
        (window as any).voicePermissionRequested = true;
        return Promise.reject(
          new Error("Should not request microphone while disconnected"),
        );
      },
    });
  });
  await page.goto("/");
  await page
    .getByRole("button", { name: "Agent Playground", exact: true })
    .click();
  await expect(
    page.getByText("DGX model connection unavailable", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Start talking", exact: true }),
  ).toBeDisabled();
  await expect(page.getByLabel("Foundation deployment")).not.toBeVisible();
  await expect(page.getByLabel("Context provider")).not.toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Input workbench", exact: true }),
  ).not.toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Live activity", exact: true }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => (window as any).voicePermissionRequested),
  ).toBe(false);
  await page.screenshot({
    path: "../../docs/screenshots/voice-disconnected.jpg",
    fullPage: true,
  });
});

test("existing developer context is disclosed and can be explicitly removed", async ({
  page,
  request,
}) => {
  const cfg = await (await request.get("/api/v1/settings")).json();
  await request.patch("/api/v1/settings", {
    data: { version: cfg.version, context_provider: "fixture" },
  });
  await page.goto("/");
  await page
    .getByRole("button", { name: "Agent Playground", exact: true })
    .click();
  await expect(
    page.getByText("Developer test context is active: Travel fixture.", {
      exact: true,
    }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Remove test context", exact: true })
    .click();
  await expect(
    page.getByText("Developer test context is active: Travel fixture.", {
      exact: true,
    }),
  ).not.toBeVisible();
  expect(
    (await (await request.get("/api/v1/settings")).json()).context_provider,
  ).toBe("empty");
});

test("manual capture owns the microphone until finish or cancellation", async ({
  page,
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
  await page.goto("/");
  await page
    .getByRole("button", { name: "Agent Playground", exact: true })
    .click();
  const start = page.getByRole("button", {
    name: "Start talking",
    exact: true,
  });
  await expect(start).toBeEnabled();
  await page
    .getByText(
      "Developer tools: configuration, typed input and manual recording",
      { exact: true },
    )
    .click();
  await page
    .getByLabel("Foundation deployment")
    .selectOption("fixture-understanding");
  await page
    .getByRole("textbox", { name: "Input text" })
    .fill("Manual capture must finish first.");
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await expect(start).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "New session", exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Understand input", exact: true }),
  ).toBeDisabled();
  await expect(page.getByLabel("Foundation deployment")).toBeDisabled();
  await expect(
    page.getByText(
      "Finish or cancel the manual input before starting a voice conversation.",
      { exact: true },
    ),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Stop & process", exact: true }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Cancel / end", exact: true }).click();
  await expect(start).toBeEnabled();
  await expect(
    page.getByRole("button", { name: "New session", exact: true }),
  ).toBeEnabled();
});
