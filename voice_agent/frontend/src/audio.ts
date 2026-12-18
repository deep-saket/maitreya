/** Capture Float32 audio at the device rate, integrate into 16 kHz PCM16 frames. */
export class Capture {
  context?: AudioContext;
  stream?: MediaStream;
  source?: MediaStreamAudioSourceNode;
  node?: AudioWorkletNode;
  onFrame?: (frame: Int16Array) => void;
  onLimit?: () => void;
  lastLevel = 0;
  samples: number[] = [];
  input: number[] = [];
  position = 0;
  muted = false;
  private closed = false;
  private started = false;
  private closing?: Promise<void>;
  async start(level: (n: number) => void) {
    if (this.started || this.closed)
      throw new Error("Capture is already started or closed.");
    this.started = true;
    if (!navigator.mediaDevices?.getUserMedia)
      throw new Error(
        "Microphone requires localhost or HTTPS and browser support.",
      );
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true },
      video: false,
    });
    if (this.closed) {
      this.stream.getTracks().forEach((track) => track.stop());
      this.stream = undefined;
      throw new Error("Microphone capture was cancelled.");
    }
    try {
      this.context = new AudioContext();
      await this.context.audioWorklet.addModule("/capture-worklet.js");
      if (this.closed) throw new Error("Microphone capture was cancelled.");
      this.source = this.context.createMediaStreamSource(this.stream);
      this.node = new AudioWorkletNode(this.context, "pcm-capture");
      this.node.port.onmessage = ({ data }: { data: Float32Array }) => {
        if (this.closed) return;
        let peak = 0;
        for (const sample of data) {
          const value = this.muted ? 0 : sample;
          this.input.push(value);
          peak = Math.max(peak, Math.abs(value));
        }
        if (performance.now() - this.lastLevel > 100) {
          level(peak);
          this.lastLevel = performance.now();
        }
        const ratio = this.context!.sampleRate / 16000;
        while (this.position + ratio < this.input.length) {
          const a = Math.floor(this.position),
            b = Math.floor(this.position + ratio);
          let total = 0;
          for (let i = a; i < b; i++) total += this.input[i];
          if (a === b)
            total =
              this.input[a] +
              (this.input[a + 1] - this.input[a]) * (this.position - a);
          this.samples.push(
            Math.max(
              -32768,
              Math.min(32767, Math.round((total / Math.max(1, b - a)) * 32767)),
            ),
          );
          this.position += ratio;
        }
        const consumed = Math.floor(this.position);
        this.input.splice(0, consumed);
        this.position -= consumed;
        if (this.onFrame)
          while (this.samples.length >= 640)
            this.onFrame(new Int16Array(this.samples.splice(0, 640)));
        if (this.samples.length >= 16000 * 30) {
          this.samples.splice(16000 * 30);
          void this.close();
          this.onLimit?.();
        }
      };
      this.source.connect(this.node);
      this.node.connect(this.context.destination);
      await this.context.resume();
      if (this.closed) throw new Error("Microphone capture was cancelled.");
    } catch (error) {
      await this.close();
      throw error;
    }
  }
  close(): Promise<void> {
    this.closed = true;
    if (this.closing) return this.closing;
    const context = this.context;
    if (this.node) this.node.port.onmessage = null;
    this.node?.disconnect();
    this.source?.disconnect();
    this.stream?.getTracks().forEach((track) => track.stop());
    this.node = undefined;
    this.source = undefined;
    this.stream = undefined;
    this.input = [];
    this.position = 0;
    this.closing =
      context && context.state !== "closed"
        ? context.close()
        : Promise.resolve();
    return this.closing;
  }
  discard() {
    this.samples = [];
    this.input = [];
    this.position = 0;
  }
  get active() {
    return this.started && !this.closed;
  }
  take() {
    const result = new Int16Array(this.samples);
    this.samples = [];
    return result;
  }
}
export function wav(samples: Int16Array): string {
  const b = new ArrayBuffer(44 + samples.length * 2),
    v = new DataView(b);
  const str = (offset: number, s: string) =>
    [...s].forEach((c, i) => v.setUint8(offset + i, c.charCodeAt(0)));
  str(0, "RIFF");
  v.setUint32(4, 36 + samples.length * 2, true);
  str(8, "WAVE");
  str(12, "fmt ");
  v.setUint32(16, 16, true);
  v.setUint16(20, 1, true);
  v.setUint16(22, 1, true);
  v.setUint32(24, 16000, true);
  v.setUint32(28, 32000, true);
  v.setUint16(32, 2, true);
  v.setUint16(34, 16, true);
  str(36, "data");
  v.setUint32(40, samples.length * 2, true);
  samples.forEach((s, i) => v.setInt16(44 + i * 2, s, true));
  let binary = "";
  for (const value of new Uint8Array(b)) binary += String.fromCharCode(value);
  return "data:audio/wav;base64," + btoa(binary);
}
export async function readWav(file: File) {
  if (file.size > 4 * 1024 * 1024)
    throw new Error("WAV uploads must be under 4 MiB.");
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = "";
  for (const v of bytes) binary += String.fromCharCode(v);
  return "data:audio/wav;base64," + btoa(binary);
}
