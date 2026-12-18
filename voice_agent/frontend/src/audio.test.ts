import { expect, it } from "vitest";
import { wav } from "./audio";
it("encodes browser PCM as mono 16 kHz little-endian WAV", () => {
  const url = wav(new Int16Array([-32768, 0, 32767]));
  const bytes = Uint8Array.from(atob(url.split(",")[1]), (c) =>
    c.charCodeAt(0),
  );
  const v = new DataView(bytes.buffer);
  expect(v.getUint32(24, true)).toBe(16000);
  expect(v.getUint16(22, true)).toBe(1);
  expect(v.getInt16(44, true)).toBe(-32768);
  expect(v.getInt16(48, true)).toBe(32767);
  expect(v.getUint32(40, true)).toBe(6);
});
