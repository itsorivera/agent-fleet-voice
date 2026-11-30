const $ = (id) => document.getElementById(id);
const orb = $("orb"), statusEl = $("status"), txEl = $("transcript"), talkBtn = $("talk");

const BARGE_RMS = 0.02;
const AGENT_ID = "voice-agent"; 

let ws, audioCtx, workletNode, micStream;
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

// Reproducción PCM16 a 24 kHz (nativo de Foundry Voice)
function playVoice(buf) {
  const int16 = new Int16Array(buf);
  const f32 = new Float32Array(int16.length);
  for (let i = 0; i < int16.length; i++) f32[i] = int16[i] / 0x8000;

  const ab = audioCtx.createBuffer(1, f32.length, 24000);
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
  const proto = location.protocol === "https:" ? "wss" : "ws";
  // Conecta con router FastAPI: /ws/voice/{agent_id}
  ws = new WebSocket(`${proto}://${location.host}/ws/voice/${AGENT_ID}`);
  ws.binaryType = "arraybuffer";

  ws.onopen = () => {
    setStatus("conectando con el agente...");
    setOrb("thinking");
  };

  ws.onclose = () => {
    setStatus("sesión finalizada — presiona para reconectar");
    setOrb("idle");
    talkBtn.disabled = false;
    talkBtn.textContent = "🎙 conectar";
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
  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  await audioCtx.audioWorklet.addModule("/static/pcm-processor.js");

  micStream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });

  const source = audioCtx.createMediaStreamSource(micStream);
  workletNode = new AudioWorkletNode(audioCtx, "pcm-processor");

  workletNode.port.onmessage = (e) => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(e.data.pcm); // Enviar PCM16 a 24 kHz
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
