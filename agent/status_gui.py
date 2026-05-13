"""
status_gui.py — TaskMaster Agent Status Window
A Carbonite-style popup that shows agent health, hardware metrics,
connection status, and pause/resume controls.
Built with tkinter (ships with Python — no extra dependencies).
"""

import tkinter as tk
from tkinter import ttk
import threading
import sys
import os

# Allow importing agent state
AGENT_DIR = os.path.dirname(os.path.abspath(__file__))
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)


# ═══════════════════════════════════════════════════════════════
# Color Palette — matches TaskMaster dashboard dark theme
# ═══════════════════════════════════════════════════════════════

COLORS = {
    "bg":           "#0f172a",   # deep navy background
    "panel":        "#1e293b",   # card/panel background
    "panel_border": "#334155",   # subtle border
    "text":         "#e2e8f0",   # primary text
    "text_muted":   "#94a3b8",   # secondary text
    "accent":       "#38bdf8",   # sky blue accent
    "green":        "#10b981",   # online/healthy
    "yellow":       "#f59e0b",   # warning/paused
    "red":          "#ef4444",   # error/disconnected
    "bar_bg":       "#334155",   # progress bar background
    "bar_cpu":      "#6366f1",   # CPU bar color
    "bar_ram":      "#8b5cf6",   # RAM bar color
    "bar_disk":     "#10b981",   # Disk bar color
    "bar_gpu":      "#f59e0b",   # GPU bar color
    "btn_primary":  "#2563eb",   # primary button
    "btn_hover":    "#3b82f6",   # button hover
    "btn_danger":   "#dc2626",   # danger/stop button
}


def open_status_window():
    """Create and show the status popup window."""

    root = tk.Tk()
    root.title("TaskMaster Agent")
    root.geometry("420x580")
    root.configure(bg=COLORS["bg"])
    root.resizable(False, False)

    # Try to set icon
    try:
        root.iconbitmap(os.path.join(AGENT_DIR, "taskmaster.ico"))
    except Exception:
        pass

    # ── Styling ─────────────────────────────────────────────────

    style = ttk.Style()
    style.theme_use("clam")
    style.configure("Dark.TFrame", background=COLORS["bg"])
    style.configure("Panel.TFrame", background=COLORS["panel"])
    style.configure("Dark.TLabel", background=COLORS["bg"],
                    foreground=COLORS["text"], font=("Segoe UI", 10))
    style.configure("Panel.TLabel", background=COLORS["panel"],
                    foreground=COLORS["text"], font=("Segoe UI", 10))
    style.configure("Muted.TLabel", background=COLORS["panel"],
                    foreground=COLORS["text_muted"], font=("Segoe UI", 9))
    style.configure("Header.TLabel", background=COLORS["bg"],
                    foreground=COLORS["accent"], font=("Segoe UI Semibold", 14))
    style.configure("SectionHeader.TLabel", background=COLORS["panel"],
                    foreground=COLORS["accent"], font=("Segoe UI Semibold", 10))

    main_frame = ttk.Frame(root, style="Dark.TFrame")
    main_frame.pack(fill="both", expand=True, padx=12, pady=12)

    # ── Header ──────────────────────────────────────────────────

    header_frame = ttk.Frame(main_frame, style="Dark.TFrame")
    header_frame.pack(fill="x", pady=(0, 8))

    ttk.Label(header_frame, text="TaskMaster Agent",
              style="Header.TLabel").pack(side="left")

    version_label = ttk.Label(header_frame, text="",
                              style="Dark.TLabel")
    version_label.pack(side="right")

    # Status indicator
    status_frame = ttk.Frame(main_frame, style="Dark.TFrame")
    status_frame.pack(fill="x", pady=(0, 10))

    status_dot = tk.Canvas(status_frame, width=14, height=14,
                           bg=COLORS["bg"], highlightthickness=0)
    status_dot.pack(side="left", padx=(0, 6))

    status_label = ttk.Label(status_frame, text="Connecting...",
                             style="Dark.TLabel")
    status_label.pack(side="left")

    # ── Connection Panel ────────────────────────────────────────

    def make_panel(parent, title):
        """Create a dark card panel with a title."""
        frame = tk.Frame(parent, bg=COLORS["panel"],
                         highlightbackground=COLORS["panel_border"],
                         highlightthickness=1)
        frame.pack(fill="x", pady=(0, 8))
        inner = tk.Frame(frame, bg=COLORS["panel"])
        inner.pack(fill="x", padx=12, pady=8)
        tk.Label(inner, text=title, bg=COLORS["panel"],
                 fg=COLORS["accent"], font=("Segoe UI Semibold", 10),
                 anchor="w").pack(fill="x", pady=(0, 4))
        return inner

    conn_panel = make_panel(main_frame, "Connection")

    conn_labels = {}
    for key, label in [("agent_id", "Agent ID"),
                       ("server", "Server"),
                       ("heartbeat", "Last Heartbeat"),
                       ("uptime", "Uptime")]:
        row = tk.Frame(conn_panel, bg=COLORS["panel"])
        row.pack(fill="x", pady=1)
        tk.Label(row, text=f"{label}:", bg=COLORS["panel"],
                 fg=COLORS["text_muted"], font=("Segoe UI", 9),
                 width=14, anchor="w").pack(side="left")
        val = tk.Label(row, text="—", bg=COLORS["panel"],
                       fg=COLORS["text"], font=("Consolas", 9),
                       anchor="w")
        val.pack(side="left", fill="x", expand=True)
        conn_labels[key] = val

    # ── Hardware Panel ──────────────────────────────────────────

    hw_panel = make_panel(main_frame, "Hardware")

    def make_bar(parent, label, color):
        """Create a labeled progress bar."""
        row = tk.Frame(parent, bg=COLORS["panel"])
        row.pack(fill="x", pady=2)
        tk.Label(row, text=label, bg=COLORS["panel"],
                 fg=COLORS["text_muted"], font=("Segoe UI", 9),
                 width=6, anchor="w").pack(side="left")
        bar_bg = tk.Frame(row, bg=COLORS["bar_bg"], height=12)
        bar_bg.pack(side="left", fill="x", expand=True, padx=(0, 8))
        bar_bg.pack_propagate(False)
        bar_fill = tk.Frame(bar_bg, bg=color, height=12)
        bar_fill.place(relx=0, rely=0, relwidth=0, relheight=1)
        val = tk.Label(row, text="—", bg=COLORS["panel"],
                       fg=COLORS["text"], font=("Consolas", 9),
                       width=8, anchor="e")
        val.pack(side="right")
        return bar_fill, val

    cpu_bar, cpu_val = make_bar(hw_panel, "CPU", COLORS["bar_cpu"])
    ram_bar, ram_val = make_bar(hw_panel, "RAM", COLORS["bar_ram"])
    disk_bar, disk_val = make_bar(hw_panel, "Disk", COLORS["bar_disk"])

    # GPU row
    gpu_row = tk.Frame(hw_panel, bg=COLORS["panel"])
    gpu_row.pack(fill="x", pady=2)
    tk.Label(gpu_row, text="GPU", bg=COLORS["panel"],
             fg=COLORS["text_muted"], font=("Segoe UI", 9),
             width=6, anchor="w").pack(side="left")
    gpu_label = tk.Label(gpu_row, text="—", bg=COLORS["panel"],
                         fg=COLORS["text"], font=("Consolas", 9),
                         anchor="w")
    gpu_label.pack(side="left", fill="x", expand=True)

    # ── Agent Panel ─────────────────────────────────────────────

    agent_panel = make_panel(main_frame, "Agent")

    agent_labels = {}
    for key, label in [("models", "Models"),
                       ("skills", "Skills"),
                       ("task", "Current Task")]:
        row = tk.Frame(agent_panel, bg=COLORS["panel"])
        row.pack(fill="x", pady=1)
        tk.Label(row, text=f"{label}:", bg=COLORS["panel"],
                 fg=COLORS["text_muted"], font=("Segoe UI", 9),
                 width=14, anchor="w").pack(side="left")
        val = tk.Label(row, text="—", bg=COLORS["panel"],
                       fg=COLORS["text"], font=("Consolas", 9),
                       anchor="w")
        val.pack(side="left", fill="x", expand=True)
        agent_labels[key] = val

    # ── Controls ────────────────────────────────────────────────

    controls_frame = tk.Frame(main_frame, bg=COLORS["bg"])
    controls_frame.pack(fill="x", pady=(4, 0))

    pause_var = tk.StringVar(value="1")
    pause_frame = tk.Frame(controls_frame, bg=COLORS["bg"])
    pause_frame.pack(fill="x", pady=(0, 6))

    pause_btn = tk.Button(pause_frame, text="⏸  Pause Agent",
                          bg=COLORS["btn_primary"], fg="white",
                          font=("Segoe UI Semibold", 10),
                          activebackground=COLORS["btn_hover"],
                          activeforeground="white",
                          relief="flat", padx=12, pady=4,
                          cursor="hand2")
    pause_btn.pack(side="left")

    resume_btn = tk.Button(pause_frame, text="▶  Resume",
                           bg=COLORS["green"], fg="white",
                           font=("Segoe UI Semibold", 10),
                           activebackground="#34d399",
                           activeforeground="white",
                           relief="flat", padx=12, pady=4,
                           cursor="hand2")
    resume_btn.pack(side="left", padx=(6, 0))

    # Duration dropdown
    duration_menu = ttk.Combobox(pause_frame, textvariable=pause_var,
                                 values=["0.5", "1", "2", "4"],
                                 width=4, state="readonly")
    duration_menu.pack(side="left", padx=(6, 0))
    tk.Label(pause_frame, text="hours", bg=COLORS["bg"],
             fg=COLORS["text_muted"], font=("Segoe UI", 9)).pack(side="left", padx=(2, 0))

    # Bottom buttons
    bottom_frame = tk.Frame(controls_frame, bg=COLORS["bg"])
    bottom_frame.pack(fill="x")

    def make_btn(parent, text, command):
        btn = tk.Button(parent, text=text, command=command,
                        bg=COLORS["panel"], fg=COLORS["text"],
                        font=("Segoe UI", 9),
                        activebackground=COLORS["panel_border"],
                        activeforeground=COLORS["text"],
                        relief="flat", padx=10, pady=3,
                        cursor="hand2")
        btn.pack(side="left", padx=(0, 4))
        return btn

    def do_push_logs():
        threading.Thread(target=_safe_push_logs, daemon=True).start()

    def do_diagnostics():
        threading.Thread(target=_safe_diagnostics, daemon=True).start()

    make_btn(bottom_frame, "📤 Push Logs", do_push_logs)
    make_btn(bottom_frame, "🔍 Diagnostics", do_diagnostics)

    # ── Button handlers ─────────────────────────────────────────

    def on_pause():
        try:
            import agent
            hours = float(pause_var.get())
            agent.pause_agent(hours)
        except Exception:
            pass

    def on_resume():
        try:
            import agent
            agent.resume_agent()
        except Exception:
            pass

    pause_btn.configure(command=on_pause)
    resume_btn.configure(command=on_resume)

    # ── Periodic update loop ────────────────────────────────────

    def update_display():
        """Poll agent state and refresh all labels."""
        try:
            import agent
            from hardware_monitor import get_hardware_metrics
            from ollama_manager import check_ollama_status, get_installed_models

            # Version
            version_label.configure(text=f"v{agent.VERSION}")

            # Connection status
            if agent.paused:
                remaining = agent.get_pause_remaining()
                status_label.configure(text=f"Paused — {remaining} remaining")
                _draw_dot(status_dot, COLORS["yellow"])
            elif agent.connection_status == "online":
                status_label.configure(text="Connected")
                _draw_dot(status_dot, COLORS["green"])
            elif agent.connection_status == "idle":
                status_label.configure(text="Idle — server unreachable")
                _draw_dot(status_dot, COLORS["yellow"])
            elif agent.connection_status == "disconnected":
                status_label.configure(text="Disconnected")
                _draw_dot(status_dot, COLORS["red"])
            else:
                status_label.configure(text="Starting...")
                _draw_dot(status_dot, COLORS["text_muted"])

            # Connection details
            conn_labels["agent_id"].configure(text=agent.AGENT_ID)
            server_text = agent.TASKMASTER_URL
            if len(server_text) > 32:
                server_text = server_text[:30] + "..."
            conn_labels["server"].configure(text=server_text)

            if agent.last_heartbeat_time:
                hb_text = agent.last_heartbeat_time.strftime("%H:%M:%S")
                ago = (agent.datetime.now() - agent.last_heartbeat_time).seconds
                conn_labels["heartbeat"].configure(text=f"{hb_text} ({ago}s ago)")
            else:
                conn_labels["heartbeat"].configure(text="never")

            uptime = agent.datetime.now() - agent.start_time
            hours = int(uptime.total_seconds() // 3600)
            mins = int((uptime.total_seconds() % 3600) // 60)
            conn_labels["uptime"].configure(text=f"{hours}h {mins}m")

            # Hardware
            hw = get_hardware_metrics()
            cpu_pct = hw["cpu_percent"]
            cpu_bar.place(relwidth=max(cpu_pct / 100, 0.01))
            cpu_val.configure(text=f"{cpu_pct:.0f}%")

            ram_pct = (hw["ram_used_mb"] / hw["ram_total_mb"] * 100) if hw["ram_total_mb"] > 0 else 0
            ram_bar.place(relwidth=max(ram_pct / 100, 0.01))
            ram_val.configure(text=f"{hw['ram_used_mb']/1024:.1f}/{hw['ram_total_mb']/1024:.1f}G")

            disk_pct = ((hw["disk_total_mb"] - hw["disk_free_mb"]) / hw["disk_total_mb"] * 100) if hw["disk_total_mb"] > 0 else 0
            disk_bar.place(relwidth=max(disk_pct / 100, 0.01))
            disk_val.configure(text=f"{hw['disk_free_mb']/1024:.0f}G free")

            if hw["gpu_available"] and hw["gpu_details"]:
                gpu = hw["gpu_details"][0]
                gpu_label.configure(
                    text=f"✓ {gpu['name']}  |  {gpu['memoryUsed']}MB / {gpu['memoryTotal']}MB  |  {gpu['load']:.0f}%",
                    fg=COLORS["green"])
            else:
                gpu_label.configure(text="✗ None detected", fg=COLORS["text_muted"])

            # Agent info
            models = get_installed_models() if check_ollama_status() else []
            agent_labels["models"].configure(
                text=", ".join(models[:3]) if models else "(none loaded)")
            agent_labels["skills"].configure(text=", ".join(agent.SKILLS))
            agent_labels["task"].configure(text="idle")

            # Button visibility
            if agent.paused:
                pause_btn.configure(state="disabled", bg=COLORS["panel_border"])
                resume_btn.configure(state="normal", bg=COLORS["green"])
            else:
                pause_btn.configure(state="normal", bg=COLORS["btn_primary"])
                resume_btn.configure(state="disabled", bg=COLORS["panel_border"])

        except Exception as e:
            status_label.configure(text=f"Error: {e}")

        # Schedule next update
        if root.winfo_exists():
            root.after(3000, update_display)

    def _draw_dot(canvas, color):
        canvas.delete("all")
        canvas.create_oval(2, 2, 12, 12, fill=color, outline="")

    # ── Initial draw + start update loop ────────────────────────

    update_display()

    # Close minimizes to tray instead of killing the agent
    def on_close():
        root.withdraw()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


def _safe_push_logs():
    try:
        import agent
        agent.push_logs_to_server()
    except Exception:
        pass

def _safe_diagnostics():
    try:
        import agent
        from network_diagnostics import run_full_diagnostic
        report = run_full_diagnostic(agent.TASKMASTER_URL, agent.API_KEY, include_traceroute=False)
        agent._show_message("Network Diagnostics", report)
    except Exception:
        pass
