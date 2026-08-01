import queue
import threading
from sdr_fm_radio import SDR_FM_Radio
from audio_worker import AudioEngine
from radio_engine import RadioEngine
from config import AUDIO_RATE

if __name__ == "__main__":
    power_flag  = [False]
    audio_queue = queue.Queue(maxsize=20)

    # Moteur audio (carte son locale, pas de démodulation ici)
    audio_engine = AudioEngine(
        audio_queue     = audio_queue,
        power_flag      = power_flag,
        lcd_error_cb    = lambda t, c: None,   # remplacé plus bas par l'UI
        asterisk_bridge = None,                # pas utilisé dans cette version
    )

    # Moteur de capture + démodulation FM
    radio_engine = RadioEngine(
        freq_mhz     = 100.0,
        audio_queue  = audio_queue,
        power_flag   = power_flag,
        lcd_error_cb = lambda t, c: None,      # remplacé plus bas par l'UI
    )

    app = SDR_FM_Radio(
        iq_distributor    = radio_engine,   # set_freq() retune directement le SDR
        power_flag        = power_flag,
        audio_engine      = audio_engine,
        channel_processor = None,           # démodulation faite dans radio_engine
    )

    # callbacks d'erreur LCD branchés sur l'UI réelle
    audio_engine.lcd_error_cb = app._lcd_error
    radio_engine.lcd_error_cb = app._lcd_error

    threading.Thread(target=radio_engine.run, daemon=True).start()
    threading.Thread(target=audio_engine.run, daemon=True).start()
    app.mainloop()
    radio_engine.stop()