// AudioWorklet: resample the mic from the context rate down to the provider's
// rate (mono PCM16), and emit an RMS level for client-side barge-in. Runs off
// the main thread.
class PCMProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    // El proveedor define la tasa: Foundry 24 kHz, ElevenLabs 16 kHz
    const target = options?.processorOptions?.targetRate;
    this.targetRate = Number.isFinite(target) && target > 0 ? target : 24000;
    this.ratio = sampleRate / this.targetRate;
    this._frac = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0]) return true;
    const ch = input[0];

    const out = [];
    let idx = this._frac;
    while (idx < ch.length) {
      out.push(ch[Math.floor(idx)]);
      idx += this.ratio;
    }
    this._frac = idx - ch.length;

    const int16 = new Int16Array(out.length);
    let sum = 0;
    for (let i = 0; i < out.length; i++) {
      const s = Math.max(-1, Math.min(1, out[i]));
      int16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      sum += s * s;
    }
    const rms = out.length ? Math.sqrt(sum / out.length) : 0;
    
    // Enviamos el buffer PCM16 binario directo
    this.port.postMessage({ pcm: int16.buffer, rms }, [int16.buffer]);
    return true;
  }
}

registerProcessor("pcm-processor", PCMProcessor);
