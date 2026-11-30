export type CaptureFailureReason = "permission_denied" | "unsupported" | "too_short" | "too_quiet";

export interface CaptureResult {
  ok: boolean;
  blob?: Blob;
  mimeType?: string;
  durationMs: number;
  peakRms: number;
  reason?: CaptureFailureReason;
}

export class AudioRecorderController {
  private stream: MediaStream | null = null;
  private recorder: MediaRecorder | null = null;
  private chunks: BlobPart[] = [];
  private audioCtx: AudioContext | null = null;
  private rafId: number | null = null;
  private startTime = 0;
  private peakRms = 0;
  private mimeType = "audio/webm";

  async start(onLevel: (level: number) => void): Promise<{ ok: true } | { ok: false; reason: CaptureFailureReason }> {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      return { ok: false, reason: "unsupported" };
    }
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch {
      return { ok: false, reason: "permission_denied" };
    }

    const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];
    this.mimeType = candidates.find((c) => MediaRecorder.isTypeSupported(c)) || "";
    this.chunks = [];
    this.peakRms = 0;
    this.startTime = performance.now();

    this.recorder = this.mimeType
      ? new MediaRecorder(this.stream, { mimeType: this.mimeType })
      : new MediaRecorder(this.stream);
    this.mimeType = this.recorder.mimeType || this.mimeType || "audio/webm";

    this.recorder.ondataavailable = (ev: BlobEvent) => {
      if (ev.data && ev.data.size > 0) {
        this.chunks.push(ev.data);
      }
    };

    try {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      this.audioCtx = new AudioCtx();
      const source = this.audioCtx.createMediaStreamSource(this.stream);
      const analyser = this.audioCtx.createAnalyser();
      analyser.fftSize = 512;
      source.connect(analyser);
      const data = new Uint8Array(analyser.frequencyBinCount);

      const sampleLevel = () => {
        if (!this.audioCtx) return;
        analyser.getByteTimeDomainData(data);
        let sumSq = 0;
        for (let i = 0; i < data.length; i += 1) {
          const norm = (data[i] - 128) / 128;
          sumSq += norm * norm;
        }
        const rms = Math.sqrt(sumSq / data.length);
        if (rms > this.peakRms) this.peakRms = rms;
        onLevel(Math.min(1, rms * 4.5));
        this.rafId = requestAnimationFrame(sampleLevel);
      };
      this.rafId = requestAnimationFrame(sampleLevel);
    } catch {
      onLevel(0.2);
    }

    this.recorder.start(150);
    return { ok: true };
  }

  async stop(): Promise<CaptureResult> {
    const durationMs = performance.now() - this.startTime;
    if (this.rafId !== null) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }

    const blob = await new Promise<Blob>((resolve) => {
      if (!this.recorder || this.recorder.state === "inactive") {
        resolve(new Blob(this.chunks, { type: this.mimeType }));
        return;
      }
      this.recorder.onstop = () => {
        resolve(new Blob(this.chunks, { type: this.mimeType }));
      };
      this.recorder.stop();
    });

    this.cleanup();

    if (durationMs < 350 || blob.size < 800) {
      return { ok: false, durationMs, peakRms: this.peakRms, reason: "too_short" };
    }
    if (this.peakRms > 0 && this.peakRms < 0.006) {
      return { ok: false, durationMs, peakRms: this.peakRms, reason: "too_quiet" };
    }
    return { ok: true, blob, mimeType: this.mimeType, durationMs, peakRms: this.peakRms };
  }

  cleanup(): void {
    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop());
      this.stream = null;
    }
    if (this.audioCtx) {
      void this.audioCtx.close().catch(() => undefined);
      this.audioCtx = null;
    }
    this.recorder = null;
  }
}
