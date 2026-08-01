"""
SDR FM Radio — Backend FastAPI (WebSocket)
Stream PCM float32 mono 48kHz via WebSocket vers le browser.

Lancement : python server.py
"""

import asyncio
import queue
import threading
import traceback

import numpy as np
import scipy.signal as signal
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from config import SDR_RATE, AUDIO_RATE, CHUNK_DURATION, FM_MIN, FM_MAX

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# ─── DSP ─────────────────────────────────────────────────────────────────────
def _make_filters():
    b_lp, a_lp = signal.butter(5, 12_000 / (AUDIO_RATE / 2), "low")
    b_de, a_de = signal.butter(1,  3_000 / (AUDIO_RATE / 2), "low")
    b_hp, a_hp = signal.butter(2,     50 / (AUDIO_RATE / 2), "high")
    return (b_lp, a_lp), (b_de, a_de), (b_hp, a_hp)

def _demodulate(samples):
    samples = samples - np.mean(samples)
    fm = np.angle(samples[1:] * np.conj(samples[:-1]))
    return fm - np.mean(fm)

# ─── Thread SDR ───────────────────────────────────────────────────────────────
def _sdr_thread(freq_mhz: float, q: queue.Queue, stop_evt: threading.Event):
    try:
        from rtlsdr import RtlSdr
        sdr = RtlSdr()
        sdr.sample_rate = SDR_RATE
        sdr.center_freq = int(freq_mhz * 1e6)
        sdr.gain = "auto"

        n = int(SDR_RATE * CHUNK_DURATION)

        def _cb(samples, _):
            if stop_evt.is_set():
                sdr.cancel_read_async()
                return
            try:
                q.put_nowait(samples)
            except queue.Full:
                pass

        sdr.read_samples_async(_cb, n)

    except Exception:
        traceback.print_exc()
    finally:
        try:
            sdr.close()
        except Exception:
            pass

# ─── WebSocket endpoint ───────────────────────────────────────────────────────
@app.websocket("/ws")
async def websocket_audio(ws: WebSocket, freq: float = Query(default=97.5)):
    await ws.accept()
    print(f"[WS] Client connecté — {freq} MHz")

    stop_evt = threading.Event()
    iq_queue = queue.Queue(maxsize=30)

    t = threading.Thread(target=_sdr_thread, args=(freq, iq_queue, stop_evt), daemon=True)
    t.start()

    (b_lp, a_lp), (b_de, a_de), (b_hp, a_hp) = _make_filters()
    SQUELCH = 0.005

    try:
        while True:
            try:
                samples = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: iq_queue.get(timeout=0.5)
                )
            except queue.Empty:
                continue

            if np.mean(np.abs(samples)) < SQUELCH:
                silence = np.zeros(int(AUDIO_RATE * CHUNK_DURATION), dtype=np.float32)
                await ws.send_bytes(silence.tobytes())
                continue

            fm    = _demodulate(samples)
            audio = signal.resample_poly(fm, AUDIO_RATE, SDR_RATE)
            audio = signal.lfilter(b_lp, a_lp, audio)
            audio = signal.lfilter(b_de, a_de, audio)
            audio = signal.lfilter(b_hp, a_hp, audio)
            audio = np.clip(audio * 3.0, -1.0, 1.0).astype(np.float32)

            await ws.send_bytes(audio.tobytes())

    except (WebSocketDisconnect, Exception) as e:
        print(f"[WS] Déconnecté : {e}")
    finally:
        stop_evt.set()
        print("[WS] SDR arrêté")


# ─── Sert le frontend ─────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def index():
    with open("index.html", encoding="utf-8") as f:
        return f.read()


if __name__ == "__main__":
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=False)