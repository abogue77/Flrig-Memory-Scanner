#!/usr/bin/env python3
"""
Flrig Memory Channel Scanner
Connects to Flrig via XML-RPC and scans memory channels at a configurable rate.
Server: 127.0.0.1  Port: 12345
"""

import tkinter as tk
from tkinter import ttk, messagebox, font
import xmlrpc.client
import threading
import time
import json
import os

# ── Flrig XML-RPC connection ──────────────────────────────────────────────────
FLRIG_URL = "http://127.0.0.1:12345/RPC2"

def get_proxy():
    return xmlrpc.client.ServerProxy(FLRIG_URL, allow_none=True)

def flrig_set_freq(freq_hz: float):
    try:
        proxy = get_proxy()
        proxy.rig.set_vfo(freq_hz)
        return True
    except Exception as e:
        return str(e)

def flrig_get_freq():
    try:
        proxy = get_proxy()
        return proxy.rig.get_vfo()
    except Exception:
        return None

def flrig_set_mode(mode: str):
    try:
        proxy = get_proxy()
        proxy.rig.set_mode(mode)
        return True
    except Exception as e:
        return str(e)

def flrig_get_mode():
    try:
        proxy = get_proxy()
        return proxy.rig.get_mode()
    except Exception:
        return None

# ── Persistence ───────────────────────────────────────────────────────────────
SAVE_FILE = os.path.expanduser("~/.flrig_scanner_channels.json")

def save_channels(channels):
    with open(SAVE_FILE, "w") as f:
        json.dump(channels, f, indent=2)

def load_channels():
    if os.path.exists(SAVE_FILE):
        try:
            with open(SAVE_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return []

# ── Color & Style Constants ───────────────────────────────────────────────────
BG        = "#0d1117"
BG2       = "#161b22"
BG3       = "#21262d"
ACCENT    = "#00ff88"
ACCENT2   = "#00ccff"
WARN      = "#ff6b35"
MUTED     = "#484f58"
FG        = "#e6edf3"
FG2       = "#8b949e"
FONT_MONO = ("Courier New", 10)
FONT_DISP = ("Courier New", 28, "bold")
FONT_SM   = ("Courier New", 9)
FONT_LBL  = ("Courier New", 10, "bold")

MODES = ["USB", "LSB", "AM", "FM", "CW", "CWR", "RTTY", "RTTYR", "PKTUSB", "PKTLSB", "PKTFM", "FMN"]

# ── Main Application ──────────────────────────────────────────────────────────
class FlrigScanner(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("FLRIG MEMORY SCANNER")
        self.configure(bg=BG)
        self.resizable(True, True)
        self.minsize(820, 620)

        self.channels = load_channels()   # list of {name, freq, mode, enabled}
        self.scan_active = False
        self.scan_thread = None
        self.scan_index  = 0
        self.scan_rate   = tk.IntVar(value=5)         # seconds to dwell per channel
        self.dwell_remaining = tk.StringVar(value="")
        self.current_freq_var = tk.StringVar(value="--- --- ---")
        self.current_mode_var = tk.StringVar(value="---")
        self.status_var  = tk.StringVar(value="IDLE")
        self.connected   = False
        self._poll_id    = None

        self._build_ui()
        self._refresh_table()
        self._start_poll()

    # ── UI Construction ────────────────────────────────────────────────────
    def _build_ui(self):
        # ── Top bar ──
        top = tk.Frame(self, bg=BG, pady=6)
        top.pack(fill="x", padx=12)

        tk.Label(top, text="◈ FLRIG", bg=BG, fg=ACCENT, font=("Courier New", 14, "bold")).pack(side="left")
        tk.Label(top, text=" MEMORY CHANNEL SCANNER", bg=BG, fg=FG, font=("Courier New", 14)).pack(side="left")

        self._conn_led = tk.Label(top, text="● OFFLINE", bg=BG, fg=WARN, font=FONT_SM)
        self._conn_led.pack(side="right", padx=8)

        # ── VFO display ──
        vfo_frame = tk.Frame(self, bg=BG2, bd=0, relief="flat")
        vfo_frame.pack(fill="x", padx=12, pady=(0, 6))

        inner = tk.Frame(vfo_frame, bg=BG2)
        inner.pack(fill="x", padx=16, pady=10)

        tk.Label(inner, text="VFO", bg=BG2, fg=MUTED, font=FONT_SM).pack(side="left", anchor="s", pady=(0,4))
        self._freq_disp = tk.Label(inner, textvariable=self.current_freq_var,
                                   bg=BG2, fg=ACCENT, font=FONT_DISP)
        self._freq_disp.pack(side="left", padx=(8, 24))

        tk.Label(inner, text="MODE", bg=BG2, fg=MUTED, font=FONT_SM).pack(side="left", anchor="s", pady=(0,4))
        self._mode_disp = tk.Label(inner, textvariable=self.current_mode_var,
                                   bg=BG2, fg=ACCENT2, font=("Courier New", 22, "bold"))
        self._mode_disp.pack(side="left", padx=8)

        # status pill
        self._status_lbl = tk.Label(inner, textvariable=self.status_var,
                                    bg=BG3, fg=FG2, font=FONT_SM, padx=10, pady=4)
        self._status_lbl.pack(side="right")

        # ── Scan controls ──
        ctrl = tk.Frame(self, bg=BG, pady=4)
        ctrl.pack(fill="x", padx=12)

        tk.Label(ctrl, text="DWELL:", bg=BG, fg=FG2, font=FONT_LBL).pack(side="left")

        self._rate_slider = tk.Scale(ctrl, from_=1, to=60, resolution=1,
                                     orient="horizontal", variable=self.scan_rate,
                                     bg=BG, fg=ACCENT, troughcolor=BG3,
                                     highlightthickness=0, sliderrelief="flat",
                                     activebackground=ACCENT, length=220,
                                     command=self._on_rate_change)
        self._rate_slider.pack(side="left", padx=(4, 0))

        self._rate_val = tk.Label(ctrl, text="5 sec/ch", bg=BG, fg=ACCENT, font=FONT_LBL, width=9)
        self._rate_val.pack(side="left", padx=4)

        self._countdown_lbl = tk.Label(ctrl, textvariable=self.dwell_remaining,
                                       bg=BG, fg=ACCENT2, font=("Courier New", 11, "bold"), width=6)
        self._countdown_lbl.pack(side="left", padx=(0, 4))

        # scan direction
        tk.Label(ctrl, text="DIR:", bg=BG, fg=FG2, font=FONT_LBL).pack(side="left", padx=(16,0))
        self.scan_dir = tk.IntVar(value=1)
        tk.Radiobutton(ctrl, text="▲ UP", variable=self.scan_dir, value=1,
                       bg=BG, fg=FG, selectcolor=BG3, activebackground=BG,
                       font=FONT_SM).pack(side="left")
        tk.Radiobutton(ctrl, text="▼ DOWN", variable=self.scan_dir, value=-1,
                       bg=BG, fg=FG, selectcolor=BG3, activebackground=BG,
                       font=FONT_SM).pack(side="left")

        # buttons
        btn_cfg = dict(font=FONT_LBL, relief="flat", cursor="hand2", pady=5, padx=14)
        self._start_btn = tk.Button(ctrl, text="▶ START SCAN", bg=ACCENT, fg=BG,
                                    command=self._toggle_scan, **btn_cfg)
        self._start_btn.pack(side="right", padx=(8,0))

        tk.Button(ctrl, text="⟳ STEP", bg=BG3, fg=FG,
                  command=self._manual_step, **btn_cfg).pack(side="right")

        # ── Separator ──
        tk.Frame(self, bg=MUTED, height=1).pack(fill="x", padx=12, pady=4)

        # ── Channel table + editor ──
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=12, pady=(0,8))

        # Left: table
        left = tk.Frame(body, bg=BG)
        left.pack(side="left", fill="both", expand=True)

        tbl_head = tk.Frame(left, bg=BG)
        tbl_head.pack(fill="x")
        tk.Label(tbl_head, text="MEMORY CHANNELS", bg=BG, fg=FG, font=FONT_LBL).pack(side="left")

        cols = ("#", "Name", "Frequency (Hz)", "Mode", "Scan")
        self._tree = ttk.Treeview(left, columns=cols, show="headings", height=16,
                                  selectmode="browse")
        col_widths = [32, 120, 150, 70, 50]
        for col, w in zip(cols, col_widths):
            self._tree.heading(col, text=col)
            self._tree.column(col, width=w, anchor="center")

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview",
                         background=BG2, foreground=FG,
                         fieldbackground=BG2, rowheight=24,
                         font=FONT_MONO)
        style.configure("Treeview.Heading",
                         background=BG3, foreground=ACCENT2,
                         font=FONT_LBL, relief="flat")
        style.map("Treeview", background=[("selected", BG3)],
                              foreground=[("selected", ACCENT)])

        sb = tk.Scrollbar(left, orient="vertical", command=self._tree.yview, bg=BG3)
        self._tree.configure(yscrollcommand=sb.set)
        self._tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")

        self._tree.bind("<<TreeviewSelect>>", self._on_select)
        self._tree.bind("<Double-1>", self._tune_to_selected)

        # Right: editor
        right = tk.Frame(body, bg=BG2, padx=16, pady=16, width=220)
        right.pack(side="right", fill="y", padx=(8, 0))
        right.pack_propagate(False)

        tk.Label(right, text="CHANNEL EDITOR", bg=BG2, fg=ACCENT2, font=FONT_LBL).grid(row=0, columnspan=2, pady=(0,10))

        lbl_cfg = dict(bg=BG2, fg=FG2, font=FONT_SM, anchor="w")
        ent_cfg = dict(bg=BG3, fg=FG, font=FONT_MONO, relief="flat",
                       insertbackground=ACCENT, bd=4)

        tk.Label(right, text="Name:", **lbl_cfg).grid(row=1, column=0, sticky="w", pady=3)
        self.e_name = tk.Entry(right, **ent_cfg, width=16)
        self.e_name.grid(row=1, column=1, pady=3, padx=4)

        tk.Label(right, text="Freq (Hz):", **lbl_cfg).grid(row=2, column=0, sticky="w", pady=3)
        self.e_freq = tk.Entry(right, **ent_cfg, width=16)
        self.e_freq.grid(row=2, column=1, pady=3, padx=4)

        tk.Label(right, text="Mode:", **lbl_cfg).grid(row=3, column=0, sticky="w", pady=3)
        self.e_mode = ttk.Combobox(right, values=MODES, width=13, font=FONT_SM, state="readonly")
        self.e_mode.set("USB")
        self.e_mode.grid(row=3, column=1, pady=3, padx=4)

        tk.Label(right, text="Include in scan:", **lbl_cfg).grid(row=4, column=0, sticky="w", pady=3)
        self.e_enabled = tk.BooleanVar(value=True)
        tk.Checkbutton(right, variable=self.e_enabled, bg=BG2,
                       activebackground=BG2, selectcolor=BG3, fg=ACCENT).grid(row=4, column=1, pady=3)

        eb_cfg = dict(font=FONT_SM, relief="flat", cursor="hand2", pady=4, padx=8)
        tk.Button(right, text="+ ADD", bg=ACCENT, fg=BG,
                  command=self._add_channel, **eb_cfg).grid(row=5, columnspan=2, pady=(12,2), sticky="ew")
        tk.Button(right, text="✎ UPDATE", bg=ACCENT2, fg=BG,
                  command=self._update_channel, **eb_cfg).grid(row=6, columnspan=2, pady=2, sticky="ew")
        tk.Button(right, text="✦ TUNE TO", bg=BG3, fg=FG,
                  command=self._tune_to_selected, **eb_cfg).grid(row=7, columnspan=2, pady=2, sticky="ew")
        tk.Button(right, text="↑ MOVE UP", bg=BG3, fg=FG,
                  command=self._move_up, **eb_cfg).grid(row=8, columnspan=2, pady=2, sticky="ew")
        tk.Button(right, text="↓ MOVE DOWN", bg=BG3, fg=FG,
                  command=self._move_down, **eb_cfg).grid(row=9, columnspan=2, pady=2, sticky="ew")
        tk.Button(right, text="✕ DELETE", bg=WARN, fg=BG,
                  command=self._delete_channel, **eb_cfg).grid(row=10, columnspan=2, pady=(2,12), sticky="ew")

        tk.Frame(right, bg=MUTED, height=1).grid(row=11, columnspan=2, sticky="ew", pady=4)

        tk.Button(right, text="⬇ GET CURRENT VFO", bg=BG3, fg=ACCENT,
                  command=self._capture_vfo, **eb_cfg).grid(row=12, columnspan=2, pady=2, sticky="ew")

        # Selected channel index
        self._selected_idx = None

    # ── Rate slider ───────────────────────────────────────────────────────
    def _on_rate_change(self, _=None):
        v = self.scan_rate.get()
        self._rate_val.config(text=f"{v} sec/ch")

    # ── Polling rig ───────────────────────────────────────────────────────
    def _start_poll(self):
        self._do_poll()

    def _do_poll(self):
        freq = flrig_get_freq()
        mode = flrig_get_mode()
        if freq is not None:
            self.connected = True
            self._conn_led.config(text="● ONLINE", fg=ACCENT)
            # format frequency nicely: 14225000 → 14 225 000
            try:
                hz = int(float(freq))
                s = f"{hz:,}".replace(",", " ")
                self.current_freq_var.set(s + " Hz")
            except Exception:
                self.current_freq_var.set(str(freq))
        else:
            self.connected = False
            self._conn_led.config(text="● OFFLINE", fg=WARN)
            self.current_freq_var.set("--- --- ---")

        if mode:
            self.current_mode_var.set(str(mode))
        else:
            self.current_mode_var.set("---")

        self._poll_id = self.after(1000, self._do_poll)

    # ── Channel table ─────────────────────────────────────────────────────
    def _refresh_table(self, highlight_idx=None):
        self._tree.delete(*self._tree.get_children())
        for i, ch in enumerate(self.channels):
            enabled_str = "✔" if ch.get("enabled", True) else "✗"
            tag = "scan_on" if ch.get("enabled", True) else "scan_off"
            iid = self._tree.insert("", "end", iid=str(i),
                                    values=(i+1, ch["name"], ch["freq"], ch["mode"], enabled_str),
                                    tags=(tag,))
        self._tree.tag_configure("scan_on",  foreground=FG)
        self._tree.tag_configure("scan_off", foreground=MUTED)
        if highlight_idx is not None and 0 <= highlight_idx < len(self.channels):
            self._tree.selection_set(str(highlight_idx))
            self._tree.see(str(highlight_idx))

    def _on_select(self, _=None):
        sel = self._tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        self._selected_idx = idx
        ch = self.channels[idx]
        self.e_name.delete(0, "end"); self.e_name.insert(0, ch["name"])
        self.e_freq.delete(0, "end"); self.e_freq.insert(0, str(ch["freq"]))
        self.e_mode.set(ch.get("mode", "USB"))
        self.e_enabled.set(ch.get("enabled", True))

    # ── Channel CRUD ──────────────────────────────────────────────────────
    def _parse_editor(self):
        name = self.e_name.get().strip() or "CH"
        try:
            freq = float(self.e_freq.get().replace(" ", "").replace(",", ""))
        except ValueError:
            messagebox.showerror("Input Error", "Frequency must be a number (Hz).")
            return None
        mode    = self.e_mode.get()
        enabled = self.e_enabled.get()
        return {"name": name, "freq": freq, "mode": mode, "enabled": enabled}

    def _add_channel(self):
        ch = self._parse_editor()
        if ch is None: return
        self.channels.append(ch)
        save_channels(self.channels)
        self._refresh_table(len(self.channels)-1)

    def _update_channel(self):
        if self._selected_idx is None:
            messagebox.showinfo("Info", "Select a channel first.")
            return
        ch = self._parse_editor()
        if ch is None: return
        self.channels[self._selected_idx] = ch
        save_channels(self.channels)
        self._refresh_table(self._selected_idx)

    def _delete_channel(self):
        if self._selected_idx is None:
            messagebox.showinfo("Info", "Select a channel first.")
            return
        if not messagebox.askyesno("Confirm", f"Delete channel {self._selected_idx+1}?"):
            return
        self.channels.pop(self._selected_idx)
        self._selected_idx = None
        save_channels(self.channels)
        self._refresh_table()

    def _move_up(self):
        idx = self._selected_idx
        if idx is None or idx == 0: return
        self.channels[idx-1], self.channels[idx] = self.channels[idx], self.channels[idx-1]
        self._selected_idx = idx - 1
        save_channels(self.channels)
        self._refresh_table(self._selected_idx)

    def _move_down(self):
        idx = self._selected_idx
        if idx is None or idx >= len(self.channels)-1: return
        self.channels[idx+1], self.channels[idx] = self.channels[idx], self.channels[idx+1]
        self._selected_idx = idx + 1
        save_channels(self.channels)
        self._refresh_table(self._selected_idx)

    # ── VFO interaction ───────────────────────────────────────────────────
    def _capture_vfo(self):
        freq = flrig_get_freq()
        mode = flrig_get_mode()
        if freq is None:
            messagebox.showerror("Error", "Cannot read VFO — is Flrig running?")
            return
        self.e_freq.delete(0, "end")
        self.e_freq.insert(0, str(int(float(freq))))
        if mode:
            self.e_mode.set(str(mode))

    def _tune_to_selected(self, _=None):
        sel = self._tree.selection()
        if not sel:
            if self._selected_idx is None: return
            idx = self._selected_idx
        else:
            idx = int(sel[0])
        ch = self.channels[idx]
        result = flrig_set_freq(ch["freq"])
        if result is not True:
            messagebox.showerror("Flrig Error", f"Could not set frequency:\n{result}")
            return
        flrig_set_mode(ch["mode"])
        self.status_var.set(f"TUNED ► {ch['name']}  {int(ch['freq']):,} Hz  {ch['mode']}")
        self._status_lbl.config(fg=ACCENT)

    # ── Scanner ───────────────────────────────────────────────────────────
    def _toggle_scan(self):
        if self.scan_active:
            self._stop_scan()
        else:
            self._start_scan()

    def _start_scan(self):
        enabled = [i for i, ch in enumerate(self.channels) if ch.get("enabled", True)]
        if not enabled:
            messagebox.showwarning("Scan", "No channels enabled for scanning.")
            return
        if not self.connected:
            if not messagebox.askyesno("Offline", "Flrig appears offline. Start scan anyway?"):
                return
        self.scan_active = True
        self._start_btn.config(text="■ STOP SCAN", bg=WARN)
        self.status_var.set("SCANNING…")
        self._status_lbl.config(fg=ACCENT)
        self.scan_thread = threading.Thread(target=self._scan_loop, daemon=True)
        self.scan_thread.start()

    def _stop_scan(self):
        self.scan_active = False
        self._start_btn.config(text="▶ START SCAN", bg=ACCENT, fg=BG)
        self.status_var.set("IDLE")
        self._status_lbl.config(fg=FG2)
        self.dwell_remaining.set("")

    def _scan_loop(self):
        while self.scan_active:
            enabled = [i for i, ch in enumerate(self.channels) if ch.get("enabled", True)]
            if not enabled:
                break
            direction = self.scan_dir.get()
            # advance index within enabled list
            if not hasattr(self, "_scan_enabled_pos"):
                self._scan_enabled_pos = 0
            self._scan_enabled_pos = (self._scan_enabled_pos + direction) % len(enabled)
            idx = enabled[self._scan_enabled_pos]
            ch  = self.channels[idx]
            flrig_set_freq(ch["freq"])
            flrig_set_mode(ch["mode"])
            self.after(0, lambda i=idx, c=ch: self._scan_ui_update(i, c))
            dwell = int(self.scan_rate.get())
            # count down one second at a time, updating the countdown display
            for remaining in range(dwell, 0, -1):
                if not self.scan_active:
                    break
                self.after(0, lambda r=remaining: self.dwell_remaining.set(f"[{r:2d}s]"))
                time.sleep(1.0)
            self.after(0, lambda: self.dwell_remaining.set(""))

    def _scan_ui_update(self, idx, ch):
        self._refresh_table(idx)
        self.status_var.set(f"SCAN ► {ch['name']}  {int(ch['freq']):,} Hz  {ch['mode']}")
        self._status_lbl.config(fg=ACCENT)

    def _manual_step(self):
        """Step to next enabled channel without starting continuous scan."""
        enabled = [i for i, ch in enumerate(self.channels) if ch.get("enabled", True)]
        if not enabled:
            messagebox.showwarning("Step", "No channels enabled.")
            return
        if not hasattr(self, "_scan_enabled_pos"):
            self._scan_enabled_pos = 0
        else:
            self._scan_enabled_pos = (self._scan_enabled_pos + 1) % len(enabled)
        idx = enabled[self._scan_enabled_pos]
        ch  = self.channels[idx]
        flrig_set_freq(ch["freq"])
        flrig_set_mode(ch["mode"])
        self._scan_ui_update(idx, ch)

    # ── Cleanup ───────────────────────────────────────────────────────────
    def destroy(self):
        self.scan_active = False
        if self._poll_id:
            self.after_cancel(self._poll_id)
        save_channels(self.channels)
        super().destroy()


# ── Entry Point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = FlrigScanner()
    app.mainloop()
