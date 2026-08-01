import queue
import tkinter as tk
import threading

from config import MARINE_CHANNELS, FAVORITE_CHANNELS, C
from radio_engine import RadioEngine
from audio_worker import AudioWorker


class MarineVHF(tk.Tk):
    """
    Interface radio VHF marine.
    Layout :
      - Écran LCD  (canal, fréquence, description)
      - Barres de signal
      - Bouton CH16 urgence (toujours visible)
      - Boutons favoris (canaux 16, 9, 12, 67, 70, 80)
      - Molette +/- canal
      - Clavier numérique direct (entrer le numéro du canal)
      - Bouton PWR
    """

    def __init__(self):
        super().__init__()
        self.title("VHF Marine — RTL-SDR")
        self.geometry("960x580")
        self.configure(bg=C["bg"])
        self.resizable(False, False)

        self._power_flag  = [False]
        self._radio_engine = None
        self._signal_level = 0.0

        # Canal courant
        self._channel   = 16
        self._freq_mhz  = MARINE_CHANNELS[16][0]
        self._key_input = ""

        self.cv = tk.Canvas(self, width=960, height=580,
                            bg=C["bg"], highlightthickness=0)
        self.cv.pack()
        self._build_ui()
        self._animate_signal()

    # ═══════════════════════════════════ PROPRIÉTÉS ═══════════════════════════
    @property
    def power(self):
        return self._power_flag[0]

    @power.setter
    def power(self, v):
        self._power_flag[0] = v

    # ═══════════════════════════════════ UI BUILD ════════════════════════════
    def _build_ui(self):
        cv = self.cv

        # ── Corps principal ───────────────────────────────────────────────────
        self._rr(10, 10, 950, 570, 30, fill=C["body"], outline=C["border"], width=2)

        # ── Écran LCD ─────────────────────────────────────────────────────────
        self._rr(30, 25, 600, 200, 20, fill=C["screen_bg"], outline=C["border"], width=1)

        self.lcd_ch = cv.create_text(
            110, 100, text="---",
            font=("Courier", 64, "bold"), fill=C["lcd_off"], anchor="center"
        )
        cv.create_text(110, 160, text="CANAL",
                       font=("Courier", 13), fill=C["border"], anchor="center")

        self.lcd_freq = cv.create_text(
            360, 85, text="--- --- MHz",
            font=("Courier", 28, "bold"), fill=C["lcd_off"], anchor="center"
        )
        self.lcd_desc = cv.create_text(
            360, 135, text="",
            font=("Courier", 14), fill=C["lcd_off"], anchor="center"
        )
        self.lcd_status = cv.create_text(
            360, 170, text="ÉTEINT",
            font=("Courier", 12), fill=C["lcd_off"], anchor="center"
        )

        # ── Barres de signal ──────────────────────────────────────────────────
        cv.create_text(630, 40, text="SIGNAL", font=("Arial", 10, "bold"),
                       fill=C["text"], anchor="w")
        self._sig_bars = []
        for i in range(10):
            x1 = 630 + i * 28
            bar = cv.create_rectangle(x1, 55, x1+22, 100,
                                      fill=C["signal_off"], outline="")
            self._sig_bars.append(bar)

        # ── Bouton CH16 URGENCE ───────────────────────────────────────────────
        self._rr(620, 110, 940, 200, 15, fill="#1A0000", outline=C["btn_ch16"], width=2)
        cv.create_text(780, 135, text="⚠  CANAL 16",
                       font=("Arial", 16, "bold"), fill=C["btn_ch16"])
        cv.create_text(780, 162, text="DÉTRESSE / APPEL",
                       font=("Arial", 10), fill="#FF9966")
        tag = "ch16btn"
        hot = cv.create_rectangle(620, 110, 940, 200,
                                   fill="", outline="", tags=tag)
        cv.tag_bind(tag, "<ButtonPress-1>",
                    lambda e: cv.itemconfig(hot, fill="#330000"))
        cv.tag_bind(tag, "<ButtonRelease-1>",
                    lambda e: (cv.itemconfig(hot, fill=""),
                               self._select_channel(16)))

        # ── Favoris ───────────────────────────────────────────────────────────
        cv.create_text(35, 225, text="FAVORIS", font=("Arial", 9, "bold"),
                       fill=C["text"], anchor="w")
        for i, ch in enumerate(FAVORITE_CHANNELS):
            x = 35 + i * 155
            freq, desc = MARINE_CHANNELS[ch]
            lbl = f"CH {ch:02d}\n{freq:.3f}"
            self._fav_btn(x, 240, 145, 50, lbl, ch)

        # ── Séparateur ────────────────────────────────────────────────────────
        cv.create_line(30, 308, 930, 308, fill=C["border"], width=1)

        # ── Molette canal +/- ────────────────────────────────────────────────
        cv.create_text(110, 335, text="CANAL", font=("Arial", 10, "bold"),
                       fill=C["text"], anchor="center")
        self._circle_btn(60,  370, 35, "▲", lambda: self._step_channel(+1))
        self._circle_btn(160, 370, 35, "▼", lambda: self._step_channel(-1))

        # ── Clavier numérique ─────────────────────────────────────────────────
        cv.create_text(390, 335, text="ENTRER CANAL", font=("Arial", 10, "bold"),
                       fill=C["text"], anchor="center")
        self._rr(245, 348, 535, 560, 12, fill="#091422", outline=C["border"], width=1)
        self.lcd_input = cv.create_text(
            390, 375, text="",
            font=("Courier", 20, "bold"), fill=C["lcd_on"], anchor="center"
        )
        keys = [
            ('1',275,410),('2',390,410),('3',505,410),
            ('4',275,460),('5',390,460),('6',505,460),
            ('7',275,510),('8',390,510),('9',505,510),
            ('C',275,550),('0',390,550),('↵',505,550),
        ]
        for t, x, y in keys:
            self._key_btn(x, y, t)

        # ── Boutons PWR + SCAN ───────────────────────────────────────────────
        self._circle_btn(660, 420, 50, "PWR", self._toggle_power,
                         bg=C["btn_red"], fg="white", font_size=14)
        self._circle_btn(800, 420, 40, "SCAN", self._start_scan,
                         bg=C["btn"], fg=C["text"], font_size=11)
        self._circle_btn(900, 420, 30, "16",  lambda: self._select_channel(16),
                         bg=C["btn_ch16"], fg="white", font_size=12)

    # ═══════════════════════════════════ WIDGETS HELPERS ══════════════════════
    def _rr(self, x1, y1, x2, y2, r, **kw):
        p = [x1+r,y1, x2-r,y1, x2,y1, x2,y1+r, x2,y2-r, x2,y2,
             x2-r,y2, x1+r,y2, x1,y2, x1,y2-r, x1,y1+r, x1,y1]
        return self.cv.create_polygon(p, smooth=True, **kw)

    def _circle_btn(self, x, y, r, label, cmd,
                    bg=None, fg=None, font_size=13):
        bg = bg or C["btn"]
        fg = fg or C["text"]
        tag = f"cbtn_{x}_{y}"
        o = self.cv.create_oval(x-r, y-r, x+r, y+r,
                                 fill=bg, outline=C["border"], width=1, tags=tag)
        self.cv.create_text(x, y, text=label, fill=fg,
                             font=("Arial", font_size, "bold"), tags=tag)
        self.cv.tag_bind(tag, "<ButtonPress-1>",
                         lambda e: self.cv.itemconfig(o, fill=C["btn_active"]))
        self.cv.tag_bind(tag, "<ButtonRelease-1>",
                         lambda e: (self.cv.itemconfig(o, fill=bg), cmd()))

    def _fav_btn(self, x, y, w, h, label, channel):
        tag = f"fav_{channel}"
        bg = C["btn_ch16"] if channel == 16 else C["btn"]
        r = self._rr(x, y, x+w, y+h, 8, fill=bg, outline=C["border"],
                     width=1, tags=tag)
        self.cv.create_text(x+w//2, y+h//2, text=label, fill=C["text"],
                             font=("Courier", 11, "bold"), tags=tag,
                             justify=tk.CENTER)
        self.cv.tag_bind(tag, "<ButtonPress-1>",
                         lambda e: self.cv.itemconfig(r, fill=C["btn_active"]))
        self.cv.tag_bind(tag, "<ButtonRelease-1>",
                         lambda e, ch=channel: (
                             self.cv.itemconfig(r, fill=C["btn_ch16"] if ch == 16 else C["btn"]),
                             self._select_channel(ch)
                         ))

    def _key_btn(self, x, y, label):
        tag = f"key_{x}_{y}"
        txt = self.cv.create_text(x, y, text=label, fill=C["lcd_on"],
                                  font=("Courier", 20, "bold"), tags=tag)
        self.cv.tag_bind(tag, "<ButtonPress-1>",
                         lambda e: self.cv.itemconfig(txt, fill=C["btn_active"]))
        self.cv.tag_bind(tag, "<ButtonRelease-1>",
                         lambda e, k=label: (
                             self.cv.itemconfig(txt, fill=C["lcd_on"]),
                             self._keypad(k)
                         ))

    # ═══════════════════════════════════ LOGIQUE ══════════════════════════════
    def _select_channel(self, ch):
        if ch not in MARINE_CHANNELS:
            return
        self._channel  = ch
        freq, desc     = MARINE_CHANNELS[ch]
        self._freq_mhz = freq
        self._update_screen()
        if self._radio_engine:
            self._radio_engine.set_freq(freq)

    def _step_channel(self, delta):
        channels = sorted(MARINE_CHANNELS.keys())
        idx = channels.index(self._channel) if self._channel in channels else 0
        idx = (idx + delta) % len(channels)
        self._select_channel(channels[idx])

    def _keypad(self, k):
        if k == 'C':
            self._key_input = ""
            self.cv.itemconfig(self.lcd_input, text="")
        elif k == '↵':
            try:
                ch = int(self._key_input)
                if ch in MARINE_CHANNELS:
                    self._select_channel(ch)
                else:
                    self.cv.itemconfig(self.lcd_input, text="CH INCONNU")
                    self.after(1000, lambda: self.cv.itemconfig(self.lcd_input, text=""))
            except ValueError:
                pass
            self._key_input = ""
            self.cv.itemconfig(self.lcd_input, text="")
        else:
            if len(self._key_input) < 3:
                self._key_input += k
                self.cv.itemconfig(self.lcd_input, text=f"CH {self._key_input}_")

    def _start_scan(self):
        """Scan séquentiel des canaux toutes les 2 s — s'arrête quand signal détecté."""
        if not self.power:
            return
        channels = sorted(MARINE_CHANNELS.keys())
        idx = [channels.index(self._channel) if self._channel in channels else 0]
        scan_id = [None]

        def _next():
            if not self.power:
                return
            idx[0] = (idx[0] + 1) % len(channels)
            self._select_channel(channels[idx[0]])
            # Pause sur signal détecté (niveau > seuil × 3)
            if self._signal_level > 0.025:
                self.cv.itemconfig(self.lcd_status, text="SIGNAL DÉTECTÉ — PAUSE")
                scan_id[0] = self.after(3000, _next)
            else:
                scan_id[0] = self.after(1500, _next)

        _next()

    def _update_screen(self):
        ch   = self._channel
        freq, desc = MARINE_CHANNELS.get(ch, (self._freq_mhz, ""))
        color = C["lcd_warn"] if ch == 16 else C["lcd_on"]

        self.cv.itemconfig(self.lcd_ch,     text=f"{ch:02d}",          fill=color)
        self.cv.itemconfig(self.lcd_freq,   text=f"{freq:.3f} MHz",    fill=color)
        self.cv.itemconfig(self.lcd_desc,   text=desc,                 fill=color)
        self.cv.itemconfig(self.lcd_status, text="RX ●" if self.power else "ÉTEINT",
                           fill=color)

    def _lcd_error(self, text, color="red"):
        self.cv.itemconfig(self.lcd_status, text=text, fill=color)

    # ═══════════════════════════════════ SIGNAL BARS ══════════════════════════
    def _on_signal(self, rms: float):
        self._signal_level = rms

    def _animate_signal(self):
        """Rafraîchit les barres de signal toutes les 80 ms depuis le thread UI."""
        rms    = self._signal_level
        n_bars = min(10, int(rms / 0.005))   # 1 barre ≈ 0.005 RMS
        for i, bar in enumerate(self._sig_bars):
            if i < n_bars:
                color = "#FF4444" if i >= 8 else ("#FFAA00" if i >= 5 else C["signal_on"])
            else:
                color = C["signal_off"]
            self.cv.itemconfig(bar, fill=color)
        self.after(80, self._animate_signal)

    # ═══════════════════════════════════ POWER ════════════════════════════════
    def _toggle_power(self):
        if not self.power:
            self.power = True
            audio_queue = queue.Queue(maxsize=10)

            self.cv.itemconfig(self.lcd_status, text="CONNEXION SDR...", fill=C["lcd_on"])

            self._radio_engine = RadioEngine(
                freq_mhz     = self._freq_mhz,
                audio_queue  = audio_queue,
                power_flag   = self._power_flag,
                lcd_error_cb = self._lcd_error
            )
            audio_engine = AudioWorker(
                audio_queue  = audio_queue,
                power_flag   = self._power_flag,
                lcd_error_cb = self._lcd_error,
                signal_cb    = self._on_signal
            )

            threading.Thread(target=self._radio_engine.run, daemon=True).start()
            threading.Thread(target=audio_engine.run,       daemon=True).start()
            self._update_screen()
        else:
            self.power = False
            if self._radio_engine:
                self._radio_engine.stop()
            self.cv.itemconfig(self.lcd_ch,     text="---",    fill=C["lcd_off"])
            self.cv.itemconfig(self.lcd_freq,   text="--- MHz",fill=C["lcd_off"])
            self.cv.itemconfig(self.lcd_desc,   text="",       fill=C["lcd_off"])
            self.cv.itemconfig(self.lcd_status, text="ÉTEINT", fill=C["lcd_off"])
            self._signal_level = 0.0