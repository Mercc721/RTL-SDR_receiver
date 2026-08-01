import queue
import numpy as np
import sounddevice as sd
from config import AUDIO_RATE, CHUNK_DURATION, VOLUME


class AudioEngine:
    """
    Moteur 2 : lecture audio (thread dédié).
    Ne fait AUCUNE démodulation ici — l'audio arrivant dans audio_queue
    est déjà démodulé par ChannelProcessor. Ce moteur se contente de
    l'écouter, de gérer le squelch, et de le jouer / le relayer vers Asterisk.
    """

    SQUELCH_THRESHOLD = 0.01

    def __init__(self, audio_queue: queue.Queue, power_flag: list,
                 lcd_error_cb, asterisk_bridge=None):
        self.audio_queue     = audio_queue
        self.power_flag      = power_flag
        self.lcd_error_cb    = lcd_error_cb
        self.asterisk_bridge = asterisk_bridge
        self.stream          = None

    def run(self):
        try:
            self.stream = sd.OutputStream(
                samplerate=AUDIO_RATE, channels=1, dtype='float32')
            self.stream.start()

            while self.power_flag[0]:
                try:
                    audio = self.audio_queue.get(timeout=0.5)
                except queue.Empty:
                    continue

                if audio is None:
                    continue

                audio = np.asarray(audio, dtype=np.float32)

                if np.mean(np.abs(audio)) < self.SQUELCH_THRESHOLD:
                    silence = np.zeros(
                        int(AUDIO_RATE * CHUNK_DURATION), dtype=np.float32)
                    self.stream.write(silence)
                    continue

                audio = np.clip(audio * VOLUME, -1.0, 1.0)
                self.stream.write(audio)

                # ── Envoi vers Asterisk (option A + D) ──
                if self.asterisk_bridge:
                    self.asterisk_bridge.push_audio(audio)

        except Exception as e:
            print("AUDIO ERROR:", e)
            self.lcd_error_cb("AUDIO ERROR", "red")
            self.power_flag[0] = False
        finally:
            try:
                if self.stream:
                    self.stream.stop()
                    self.stream.close()
            except Exception:
                pass