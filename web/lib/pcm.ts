/** Plays streamed 16-bit PCM chunks gaplessly through the Web Audio API. */
export class PcmPlayer {
  private ctx: AudioContext | null = null;
  private next = 0;
  private chunks: Int16Array[] = [];
  private rate = 24000;

  push(sr: number, b64: string) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const pcm = new Int16Array(bytes.buffer, 0, Math.floor(bytes.length / 2));
    this.rate = sr; this.chunks.push(pcm);
    this.ctx ??= new AudioContext({ sampleRate: sr });
    if (this.ctx.state === "suspended") void this.ctx.resume();
    const buf = this.ctx.createBuffer(1, pcm.length, sr);
    const ch = buf.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
    const src = this.ctx.createBufferSource(); src.buffer = buf; src.connect(this.ctx.destination);
    const t = Math.max(this.ctx.currentTime + 0.05, this.next);
    src.start(t); this.next = t + buf.duration;
  }

  reset() { this.chunks = []; this.next = 0; }
  get hasAudio() { return this.chunks.length > 0; }

  /** Everything received so far as a WAV blob URL (for download). */
  wavUrl(): string | null {
    if (!this.chunks.length) return null;
    const n = this.chunks.reduce((a, c) => a + c.length, 0);
    const out = new DataView(new ArrayBuffer(44 + n * 2));
    const w = (o: number, s: string) => [...s].forEach((c, i) => out.setUint8(o + i, c.charCodeAt(0)));
    w(0, "RIFF"); out.setUint32(4, 36 + n * 2, true); w(8, "WAVEfmt "); out.setUint32(16, 16, true); out.setUint16(20, 1, true);
    out.setUint16(22, 1, true); out.setUint32(24, this.rate, true); out.setUint32(28, this.rate * 2, true); out.setUint16(32, 2, true);
    out.setUint16(34, 16, true); w(36, "data"); out.setUint32(40, n * 2, true);
    let o = 44;
    for (const c of this.chunks) for (let i = 0; i < c.length; i++, o += 2) out.setInt16(o, c[i], true);
    return URL.createObjectURL(new Blob([out], { type: "audio/wav" }));
  }
}
