import { expect, it } from "vitest";
import { decodePcm, splitScheduledAudio } from "./AssistantPlayback";

it("decodes signed little-endian audio and rejects an incomplete sample", () => {
  expect(
    Array.from(decodePcm(btoa(String.fromCharCode(0, 128, 0, 0, 0, 64)))),
  ).toEqual([-1, 0, 0.5]);
  expect(() => decodePcm(btoa("a"))).toThrow("Invalid PCM frame");
});

it("estimates only scheduled PCM that the WebAudio clock crossed", () => {
  expect(splitScheduledAudio(1, 2, 0.5)).toEqual({ played: 0, queued: 1 });
  expect(splitScheduledAudio(1, 2, 1.25)).toEqual({
    played: 0.25,
    queued: 0.75,
  });
  expect(splitScheduledAudio(1, 2, 3)).toEqual({ played: 1, queued: 0 });
});
