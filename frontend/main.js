const $ = (id) => document.getElementById(id);
const orb = $("orb"), statusEl = $("status"), txEl = $("transcript"), talkBtn = $("talk");

const BARGE_RMS = 0.02;
const providerSelect = $("providerSelect");
// Agent ids
const AGENT_CONFIGS = {
  foundry: { agentId: "voice-agent", pcmRate: 24000 },               // ID Agent Azure Foundry (24 kHz)
  elevenlabs: { agentId: "agent_0201m8q5vh4ze2m8d4vaesw3fdpz", pcmRate: 16000 }, // ID Agent ElevenLabs (16 kHz)
  "azure-voicelive": { agentId: "voice-agent", pcmRate: 24000 } // Azure Voice Live (24 kHz)
};

let ws, audioCtx, workletNode, micStream;
let pcmRate = 24000;
let nextStart = 0;
let activeSources = [];
let speaking = false;

function setOrb(state) { orb.className = "orb " + state; } // idle | listening | thinking | speaking
function setStatus(t) { statusEl.textContent = t; }

function addLine(role, text) {
  const p = document.createElement("div");
  // role: 'mira' para el agente, 'you' para el usuario
  p.className = "line " + role;
  p.textContent = (role === "mira" ? "mira: " : "tú: ") + text;
  txEl.appendChild(p);
  txEl.scrollTop = txEl.scrollHeight;
}

// Reproducción PCM16 a la tasa del proveedor activo (Foundry 24 kHz, ElevenLabs 16 kHz)
function playVoice(buf) {
  const int16 = new Int16Array(buf);
  const f32 = new Float32Array(int16.length);
  for (let i = 0; i < int16.length; i++) f32[i] = int16[i] / 0x8000;

  const ab = audioCtx.createBuffer(1, f32.length, pcmRate);
  ab.getChannelData(0).set(f32);

  const src = audioCtx.createBufferSource();
  src.buffer = ab;
  src.connect(audioCtx.destination);

  const now = audioCtx.currentTime;
  if (nextStart < now) nextStart = now;
  src.start(nextStart);
  nextStart += ab.duration;

  activeSources.push(src);
  src.onended = () => {
    activeSources = activeSources.filter((s) => s !== src);
    if (!activeSources.length) {
      speaking = false;
      setOrb("listening");
    }
  };

  speaking = true;
  setOrb("speaking");
}

function stopVoice() {
  activeSources.forEach((s) => { try { s.stop(); } catch {} });
  activeSources = [];
  nextStart = 0;
  speaking = false;
  setOrb("listening");
}

function connect() {
  const selectedProvider = providerSelect.value;
  const config = AGENT_CONFIGS[selectedProvider];
  const agentId = config.agentId;
  
  const proto = location.protocol === "https:" ? "wss" : "ws";
  // Enviamos el proveedor en el query parameter
  const wsUrl = `${proto}://${location.host}/ws/voice/${agentId}?provider=${selectedProvider}`;
  
  ws = new WebSocket(wsUrl);
  ws.binaryType = "arraybuffer";

  ws.onopen = () => {
    setStatus(`Conectando con ${selectedProvider.toUpperCase()}...`);
    setOrb("thinking");
    providerSelect.disabled = true; // Bloquear selector durante llamada activa
  };

  ws.onclose = () => {
    setStatus("Sesión finalizada");
    setOrb("idle");
    talkBtn.disabled = false;
    talkBtn.textContent = "🎙 conectar";
    providerSelect.disabled = false;
  };

  ws.onmessage = (evt) => {
    if (typeof evt.data !== "string") {
      playVoice(evt.data); // Audio binario delta
      return;
    }

    const m = JSON.parse(evt.data);
    if (m.type === "ready") {
      setStatus("te escucho...");
      setOrb("listening");
    } else if (m.type === "transcript") {
      const role = m.role === "assistant" ? "mira" : "you";
      addLine(role, m.text);
    } else if (m.type === "interrupted") {
      stopVoice();
    } else if (m.type === "error") {
      setStatus("error: " + m.message);
      console.error(m.message);
    }
  };
}

async function startMic() {
  // La tasa depende del proveedor elegido; debe fijarse antes de crear el worklet
  pcmRate = AGENT_CONFIGS[providerSelect.value].pcmRate;
  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  await audioCtx.audioWorklet.addModule("/static/pcm-processor.js");

  micStream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });

  const source = audioCtx.createMediaStreamSource(micStream);
  workletNode = new AudioWorkletNode(audioCtx, "pcm-processor", {
    processorOptions: { targetRate: pcmRate },
  });

  workletNode.port.onmessage = (e) => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(e.data.pcm); // Enviar PCM16 a la tasa del proveedor
    }
    // Barge-in local si el usuario empieza a hablar sobre el agente
    if (e.data.rms >= BARGE_RMS && speaking) {
      stopVoice();
    }
  };

  source.connect(workletNode);
  workletNode.connect(audioCtx.destination);
}

talkBtn.addEventListener("click", async () => {
  talkBtn.disabled = true;
  setStatus("solicitando micrófono...");
  try {
    await startMic();
    connect();
    talkBtn.textContent = "● en vivo";
  } catch (err) {
    setStatus("error de micrófono: " + err.message);
    talkBtn.disabled = false;
  }
});
