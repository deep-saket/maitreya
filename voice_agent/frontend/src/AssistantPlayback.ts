export function decodePcm(data: string): Float32Array {
  const raw = atob(data);
  if (raw.length % 2) throw new Error("Invalid PCM frame");
  const output = new Float32Array(raw.length / 2);
  for (let i = 0; i < output.length; i++) {
    const sample = raw.charCodeAt(2 * i) | (raw.charCodeAt(2 * i + 1) << 8);
    output[i] = ((sample << 16) >> 16) / 32768;
  }
  return output;
}

export type PlaybackProgress = {
  playback_id: string;
  played_ms: number;
  queued_ms: number;
  status: "completed" | "interrupted";
};

export function splitScheduledAudio(start: number, end: number, now: number) {
  const played = Math.max(0, Math.min(end, now) - start);
  return { played, queued: end - start - played };
}

export class AssistantPlayback {
  private readonly context = new AudioContext();
  private readonly output = this.context.createGain();
  private readonly queued = new Map<
    AudioBufferSourceNode,
    { id: string; start: number; end: number }
  >();
  private readonly retired = new Set<string>();
  private next = 0;
  private readonly progress = new Map<
    string,
    { played: number; done: boolean }
  >();
  constructor(private readonly report?: (value: PlaybackProgress) => void) {
    this.output.connect(this.context.destination);
  }
  warm() {
    return this.context.resume();
  }
  setMuted(value: boolean) {
    this.output.gain.setValueAtTime(value ? 0 : 1, this.context.currentTime);
  }
  push(id: string, rate: number, data: string) {
    if (
      typeof id !== "string" ||
      !Number.isInteger(rate) ||
      rate < 8000 ||
      rate > 96000 ||
      typeof data !== "string" ||
      this.retired.has(id)
    )
      return;
    const received = this.context.currentTime;
    const pcm = decodePcm(data);
    if (!pcm.length) return;
    const buffer = this.context.createBuffer(1, pcm.length, rate);
    buffer.getChannelData(0).set(pcm);
    const node = this.context.createBufferSource();
    node.buffer = buffer;
    node.connect(this.output);
    node.onended = () => {
      const scheduled = this.queued.get(node);
      if (!scheduled) return;
      this.queued.delete(node);
      node.disconnect();
      const state = this.progress.get(id);
      if (state) {
        state.played += scheduled.end - scheduled.start;
        this.finishIfDrained(id);
      }
    };
    const time = this.context.currentTime;
    this.next = this.next > time ? this.next : time + 0.045;
    node.start(this.next);
    const delayMs = Math.round((this.next - received) * 1000);
    const start = this.next;
    this.next += buffer.duration;
    this.queued.set(node, { id, start, end: this.next });
    if (!this.progress.has(id))
      this.progress.set(id, { played: 0, done: false });
    return delayMs;
  }
  done(id: string) {
    this.retire(id);
    const state = this.progress.get(id);
    if (state) {
      state.done = true;
      this.finishIfDrained(id);
    }
  }
  private finishIfDrained(id: string) {
    const state = this.progress.get(id);
    if (
      !state?.done ||
      Array.from(this.queued.values()).some((item) => item.id === id)
    )
      return;
    this.publish(id, state.played, 0, "completed");
  }
  private publish(
    id: string,
    played: number,
    queued: number,
    status: PlaybackProgress["status"],
  ) {
    this.progress.delete(id);
    this.report?.({
      playback_id: id,
      played_ms: Math.round(played * 1000),
      queued_ms: Math.round(queued * 1000),
      status,
    });
  }
  private retire(id: string) {
    this.retired.add(id);
    if (this.retired.size > 64) {
      const oldest = this.retired.values().next().value;
      if (oldest !== undefined) this.retired.delete(oldest);
    }
  }
  stop(id?: string) {
    if (id) this.retire(id);
    const now = this.context.currentTime;
    const remaining = new Map<string, number>();
    for (const [node, queued] of this.queued) {
      if (id && queued.id !== id) continue;
      this.retire(queued.id);
      const split = splitScheduledAudio(queued.start, queued.end, now);
      const state = this.progress.get(queued.id);
      if (state) state.played += split.played;
      remaining.set(queued.id, (remaining.get(queued.id) ?? 0) + split.queued);
      this.queued.delete(node);
      node.stop();
      node.disconnect();
    }
    for (const [playbackId, state] of this.progress) {
      if (id && playbackId !== id) continue;
      this.retire(playbackId);
      const queued = remaining.get(playbackId) ?? 0;
      this.publish(
        playbackId,
        state.played,
        queued,
        state.done && queued <= 0 ? "completed" : "interrupted",
      );
    }
    this.next = Math.max(
      0,
      ...Array.from(this.queued.values(), (item) => item.end),
    );
  }
  close() {
    this.stop();
    void this.context.close().catch(() => {});
  }
}
