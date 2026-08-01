import traceback
import numpy as np
import scipy.signal as signal
from rtlsdr import RtlSdr
from config import SDR_RATE, AUDIO_RATE, CHUNK_DURATION


class RadioEngine:
    """
    Moteur 1 : Capture USB + démodulation FM (thread dédié).
    Lit les échantillons IQ depuis la clé RTL-SDR, démodule directement
    (pas de ChannelProcessor séparé) et pousse l'audio dans audio_queue,
    consommée par AudioEngine (audio_worker.py).
    """

    def __init__(self, freq_mhz: float, audio_queue,
                 power_flag: list, lcd_error_cb):
        self.freq_mhz     = freq_mhz
        self.audio_queue  = audio_queue
        self.power_flag   = power_flag   # [True] / [False]
        self.lcd_error_cb = lcd_error_cb
        self.sdr          = None

        b_lp, a_lp = signal.butter(5, 12_000 / (AUDIO_RATE / 2), 'low')
        b_de, a_de = signal.butter(1,  3_000 / (AUDIO_RATE / 2), 'low')
        b_hp, a_hp = signal.butter(2,     50 / (AUDIO_RATE / 2), 'high')
        self._filters = (b_lp, a_lp), (b_de, a_de), (b_hp, a_hp)

    # ── Retune à chaud ──────────────────────────────────────────────
    def set_freq(self, freq_mhz: float):
        self.freq_mhz = freq_mhz
        if self.sdr:
            self.sdr.center_freq = int(freq_mhz * 1e6)

    def stop(self):
        if self.sdr:
            try:
                self.sdr.cancel_read_async()
            except Exception:
                pass

    # ── Démodulation FM ──────────────────────────────────────────────
    def _demodulate(self, samples):
        (b_lp, a_lp), (b_de, a_de), (b_hp, a_hp) = self._filters

        samples = samples - np.mean(samples)
        fm = np.angle(samples[1:] * np.conj(samples[:-1]))
        fm = fm - np.mean(fm)

        audio = signal.resample_poly(fm, AUDIO_RATE, SDR_RATE)
        audio = signal.lfilter(b_lp, a_lp, audio)
        audio = signal.lfilter(b_de, a_de, audio)
        audio = signal.lfilter(b_hp, a_hp, audio)
        return np.clip(audio * 2.0, -1.0, 1.0).astype(np.float32)

    # ── Point d'entrée du thread ──
    def run(self):
        try:
            self.sdr = RtlSdr()
            print("SDR INIT OK")
        except Exception as e:
            print("SDR INIT FAILED:", repr(e))
            traceback.print_exc()
            self.lcd_error_cb(f"SDR INIT ERROR\n{str(e)[:40]}", "red")
            self.power_flag[0] = False
            return

        try:
            self.sdr.sample_rate = SDR_RATE
            self.sdr.center_freq = int(self.freq_mhz * 1e6)
            self.sdr.gain        = 'auto'

            n = int(SDR_RATE * CHUNK_DURATION)

            def _cb(samples, _):
                if not self.power_flag[0]:
                    return
                try:
                    audio = self._demodulate(samples)
                    self.audio_queue.put_nowait(audio)
                except Exception:
                    traceback.print_exc()

            self.sdr.read_samples_async(_cb, n)   # bloque jusqu'à cancel_read_async

        except Exception as e:
            print("SDR ERROR:", e)
            self.lcd_error_cb("SDR ERROR", "red")
            self.power_flag[0] = False
        finally:
            try:
                self.sdr.close()
            except Exception:
                pass