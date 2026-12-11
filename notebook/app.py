"""COTW Notebook · 荒野手账 — Modern Deep-Amber In-Game Console UI (Tkinter + Pillow)."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import ctypes
import math
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from pathlib import Path
from PIL import Image, ImageTk

from . import (
    __version__,
    bino_toggle,
    drink_zones,
    fur_gallery,
    hotkey,
    hunt_journal,
    landmarks,
    launcher,
    live_fov,
    keybinds,
    live_player,
    map_colorizer,
    map_detail,
    map_lakes,
    map_marks,
    official_maps,
    paths,
    reserves,
    settings as settings_mod,
    single_instance,
    species_db,
)

WINDOW_TITLE = f"{paths.APP_TITLE} {__version__}"

# Modern Deep-Amber / Warm Ochre-Gold Console Palette
BG_ROOT = "#1a150c"
BG_HEADER = "#251e10"
BG_PANEL = "#211a0f"
BG_CARD = "#2d2414"
BG_CARD_HOVER = "#3b2f1a"
BG_CARD_ACTIVE = "#4a391c"
BG_INPUT = "#141008"
BORDER = "#4c3c1e"
BORDER_GOLD = "#d4a23e"
TEXT_MAIN = "#fbf3e4"
TEXT_SUB = "#cbb996"
TEXT_DIM = "#8f7d5d"
ACCENT = "#f2c14e"
ACCENT_BG = "#4a3714"
ACCENT_BTN_BG = "#c9922c"
ACCENT_BTN_FG = "#181207"

DEEP_BLUE_DRINK = "#2f74ff"
GREEN_FEED = "#62d982"
AMBER_REST = "#f0b24a"
PURPLE_PRESSURE = "#e06be0"

RARITY_COLORS = {
    "common": ("#3a301e", "#d4c5a8"),
    "uncommon": ("#273d2c", "#7ce6a6"),
    "rare": ("#243854", "#7ac2ff"),
    "very_rare": ("#4d2449", "#f78eeb"),
    "great_one": ("#613f10", "#ffd55c"),
}

ACTIVITY_ZH = {
    "drink": ("饮水期", DEEP_BLUE_DRINK),
    "feed": ("觅食期", GREEN_FEED),
    "rest": ("休息期", AMBER_REST),
}


def format_hour(h: float) -> str:
    total_min = int(round((h % 24.0) * 60))
    hh = (total_min // 60) % 24
    mm = total_min % 60
    return f"{hh:02d}:{mm:02d}"


def _composite_on_white(img: Image.Image) -> Image.Image:
    rgba = img.convert("RGBA")
    white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    return Image.alpha_composite(white, rgba).convert("RGB")


def _make_modern_button(
    parent,
    text: str,
    command,
    *,
    bg: str = BG_CARD,
    fg: str = TEXT_MAIN,
    hover_bg: str = BG_CARD_HOVER,
    hover_fg: str | None = None,
    border_color: str = BORDER,
    padx: int = 12,
    pady: int = 5,
    font=("Microsoft YaHei UI", 9, "bold"),
) -> tk.Button:
    btn = tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=hover_bg,
        activeforeground=hover_fg or fg,
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=border_color,
        highlightcolor=BORDER_GOLD,
        padx=padx,
        pady=pady,
        font=font,
        cursor="hand2",
    )
    btn.bind("<Enter>", lambda _e: btn.configure(bg=hover_bg, fg=hover_fg or fg))
    btn.bind("<Leave>", lambda _e: btn.configure(bg=bg, fg=fg))
    return btn


class FurHoverPreview:
    """Instant pure-white-background floating HD preview when hovering any fur row."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.win: tk.Toplevel | None = None
        self._tk_img = None
        self._hide_job = None
        self._current_key = None

    def show(self, widget, species: species_db.SpeciesInfo, fur: species_db.FurEntry):
        if self._hide_job is not None:
            self.root.after_cancel(self._hide_job)
            self._hide_job = None
        key = (species.code, fur.en_name)
        if self.win is not None and self._current_key == key:
            return
        self._current_key = key
        self._destroy_win()

        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=BORDER_GOLD)
        self.win = win

        frame = tk.Frame(win, bg="#ffffff", padx=10, pady=8)
        frame.pack(padx=1, pady=1)

        hdr = tk.Frame(frame, bg="#ffffff")
        hdr.pack(fill="x", pady=(0, 6))
        tk.Label(
            hdr, text=f"{fur.zh_name} ({fur.en_name})",
            bg="#ffffff", fg="#1f180c", font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(side="left")
        badge_bg, badge_fg = RARITY_COLORS.get(fur.rarity_key, ("#3a301e", "#d4c5a8"))
        prob_txt = "传奇 G1" if fur.rarity_key == "great_one" else f"{fur.rarity_zh} · {fur.probability_pct:.2f}%"
        tk.Label(hdr, text=f" {prob_txt} ", bg=badge_bg, fg=badge_fg, font=("Microsoft YaHei UI", 8, "bold")).pack(side="right")

        if fur.image_path and fur.image_path.is_file():
            try:
                with Image.open(fur.image_path) as raw:
                    im = _composite_on_white(raw)
                    im.thumbnail((340, 240), Image.Resampling.LANCZOS)
                    self._tk_img = ImageTk.PhotoImage(im)
                    tk.Label(frame, image=self._tk_img, bg="#ffffff").pack()
            except Exception:
                tk.Label(frame, text="样图加载失败", bg="#ffffff", fg="#665840", width=36, height=10).pack()
        else:
            tk.Label(frame, text="本地图鉴暂无此毛色样图", bg="#ffffff", fg="#665840", font=("Microsoft YaHei UI", 9), width=34, height=8).pack()

        preview_label = fur_gallery.sample_credit(fur.image_path) or "点击毛色卡片可打开滚轮缩放高清窗口"
        tk.Label(frame, text=preview_label, bg="#ffffff", fg="#8c7a5c",
                 font=("Microsoft YaHei UI", 8)).pack(pady=(4, 0))

        win.update_idletasks()
        pw, ph = win.winfo_reqwidth(), win.winfo_reqheight()
        wx = widget.winfo_rootx() - pw - 14
        wy = widget.winfo_rooty() - 40
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        if wx < 12:
            wx = min(sw - pw - 12, widget.winfo_rootx() + widget.winfo_width() + 14)
        wy = max(12, min(sh - ph - 16, wy))
        win.geometry(f"{pw}x{ph}+{wx}+{wy}")

    def schedule_hide(self):
        if self._hide_job is not None:
            self.root.after_cancel(self._hide_job)
        self._hide_job = self.root.after(70, self.hide_now)

    def hide_now(self):
        self._hide_job = None
        self._current_key = None
        self._destroy_win()

    def _destroy_win(self):
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:
                pass
            self.win = None


class HarvestJournalModal(tk.Toplevel):
    """SQLite harvest log viewer (default Top 20) + interactive read-only SQL query runner."""

    def __init__(self, app: "COTWNotebookApp"):
        super().__init__(app.root)
        self.app = app
        self.title("击杀日志与 SQL 查询 · hunting_journal.db")
        self.configure(bg=BG_ROOT)
        self.geometry("980x620")
        self.transient(app.root)
        self.attributes("-topmost", True)

        top = tk.Frame(self, bg=BG_HEADER, padx=14, pady=10, highlightbackground=BORDER, highlightthickness=1)
        top.pack(fill="x")
        tk.Label(
            top, text="SQLite 物种击杀日志（后台静默记录）",
            bg=BG_HEADER, fg=ACCENT, font=("Microsoft YaHei UI", 12, "bold"),
        ).pack(side="left")
        tk.Label(
            top, text=f"数据库：{app.journal.db_path.name}",
            bg=BG_HEADER, fg=TEXT_SUB, font=("Consolas", 9),
        ).pack(side="right")

        qbar = tk.Frame(self, bg=BG_ROOT, padx=12, pady=8)
        qbar.pack(fill="x")
        sp = app.current_species
        sp_code = sp.code if sp else ""
        sp_name = sp.zh_name if sp else "当前物种"

        presets = [
            (f"{sp_name} Top 20", f"SELECT harvested_at AS 时间, species_zh AS 物种, rating AS 评分, medal AS 奖牌, sex AS 公母, fur_zh AS 毛色, reserve_name AS 保护区 FROM harvests WHERE species_code = '{sp_code}' ORDER BY harvested_ts DESC LIMIT 20"),
            ("全部物种 Top 20", "SELECT harvested_at AS 时间, species_zh AS 物种, rating AS 评分, medal AS 奖牌, sex AS 公母, fur_zh AS 毛色, reserve_name AS 保护区 FROM harvests ORDER BY harvested_ts DESC LIMIT 20"),
            ("钻石与 G1 记录", "SELECT harvested_at AS 时间, species_zh AS 物种, rating AS 评分, medal AS 奖牌, fur_zh AS 毛色, reserve_name AS 保护区 FROM harvests WHERE medal IN ('diamond','great_one') ORDER BY rating DESC LIMIT 20"),
            ("按物种奖牌汇总", "SELECT species_zh AS 物种, COUNT(*) AS 总击杀, SUM(medal='silver') AS 银牌, SUM(medal='gold') AS 金牌, SUM(medal='diamond') AS 钻石, SUM(medal='great_one') AS G1 FROM harvests GROUP BY species_code ORDER BY 总击杀 DESC LIMIT 20"),
        ]
        for label, sql in presets:
            _make_modern_button(
                qbar, label, lambda s=sql: self._run_sql(s),
                bg=BG_CARD, fg=TEXT_MAIN, hover_bg=BG_CARD_HOVER, hover_fg=ACCENT, padx=10, pady=4,
            ).pack(side="left", padx=(0, 6))

        _make_modern_button(
            qbar, "立即同步存档", self._sync_now,
            bg=ACCENT_BTN_BG, fg=ACCENT_BTN_FG, hover_bg=ACCENT, hover_fg=ACCENT_BTN_FG, border_color=BORDER_GOLD, padx=12, pady=4,
        ).pack(side="right")

        sql_box = tk.Frame(self, bg=BG_PANEL, padx=12, pady=8, highlightbackground=BORDER, highlightthickness=1)
        sql_box.pack(fill="x", padx=12, pady=(0, 8))
        tk.Label(sql_box, text="SQL 查询（只读 SELECT）：", bg=BG_PANEL, fg=TEXT_SUB, font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        sql_row = tk.Frame(sql_box, bg=BG_PANEL)
        sql_row.pack(fill="x", pady=(4, 0))
        self.sql_text = tk.Text(sql_row, height=2, bg=BG_INPUT, fg=ACCENT, insertbackground=ACCENT, relief="flat", font=("Consolas", 10))
        self.sql_text.pack(side="left", fill="x", expand=True, padx=(0, 8))
        _make_modern_button(
            sql_row, "执行 SQL", lambda: self._run_sql(self.sql_text.get("1.0", "end")),
            bg=ACCENT_BG, fg=ACCENT, hover_bg=BG_CARD_ACTIVE, border_color=BORDER_GOLD, padx=14, pady=8,
        ).pack(side="right")

        self.info_var = tk.StringVar(value="默认展示最新 Top 20 条记录")
        tk.Label(self, textvariable=self.info_var, bg=BG_ROOT, fg=TEXT_SUB, font=("Microsoft YaHei UI", 9), anchor="w", padx=14).pack(fill="x")

        table_wrap = tk.Frame(self, bg=BG_PANEL)
        table_wrap.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        style = ttk.Style()
        style.configure("Journal.Treeview", background=BG_PANEL, foreground=TEXT_MAIN, fieldbackground=BG_PANEL, rowheight=26, font=("Microsoft YaHei UI", 9))
        style.configure("Journal.Treeview.Heading", background=BG_CARD, foreground=ACCENT, font=("Microsoft YaHei UI", 9, "bold"))
        self.tree = ttk.Treeview(table_wrap, show="headings", style="Journal.Treeview")
        ysb = tk.Scrollbar(table_wrap, orient="vertical", command=self.tree.yview)
        xsb = tk.Scrollbar(table_wrap, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ysb.pack(side="right", fill="y")
        xsb.pack(side="bottom", fill="x")

        default_sql = presets[0][1] if (sp and app.journal.medal_counts(sp.code)["total"] > 0) else presets[1][1]
        self._run_sql(default_sql)

    def _sync_now(self):
        added = self.app.journal.sync_from_save(
            self.app.save_dir,
            live_pos=self.app.player_world_pos,
            current_reserve_id=self.app.current_reserve.reserve_id,
            force=True,
        )
        self.app._refresh_after_journal_change()
        self.info_var.set(f"存档同步完成：新增 {added} 条收获记录")
        self._run_sql(self.sql_text.get("1.0", "end"))

    def _run_sql(self, sql: str):
        sql = sql.strip()
        self.sql_text.delete("1.0", "end")
        self.sql_text.insert("1.0", sql)
        try:
            cols, rows = self.app.journal.run_readonly_sql(sql, max_rows=200)
        except Exception as exc:
            self.info_var.set(f"SQL 错误：{exc}")
            return
        self.tree.delete(*self.tree.get_children())
        self.tree["columns"] = cols
        for col in cols:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=118, anchor="center")
        for row in rows:
            vals = []
            for v in row:
                if v in hunt_journal.MEDAL_ZH:
                    vals.append(hunt_journal.MEDAL_ZH[v])
                elif v in hunt_journal.SEX_ZH:
                    vals.append(hunt_journal.SEX_ZH[v])
                elif isinstance(v, float):
                    vals.append(f"{v:.2f}")
                elif v is None:
                    vals.append("—")
                else:
                    vals.append(str(v))
            self.tree.insert("", "end", values=vals)
        self.info_var.set(f"查询成功：返回 {len(rows)} 条记录（单次上限 200 条）")


class FurZoomModal(tk.Toplevel):
    """Interactive HD fur viewer on pure white background with mouse-wheel zoom and drag pan."""

    def __init__(self, parent, species: species_db.SpeciesInfo, fur: species_db.FurEntry):
        super().__init__(parent)
        self.title(f"{species.zh_name} · {fur.zh_name} ({fur.en_name})")
        self.configure(bg=BG_ROOT)
        self.geometry("760x580")
        self.transient(parent)
        self.attributes("-topmost", True)

        self._orig_img: Image.Image | None = None
        self._tk_img = None
        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._drag_start = None

        top = tk.Frame(self, bg=BG_HEADER, padx=14, pady=10)
        top.pack(fill="x")
        tk.Label(
            top,
            text=f"{species.zh_name} — {fur.zh_name} ({fur.en_name})",
            bg=BG_HEADER,
            fg=TEXT_MAIN,
            font=("Microsoft YaHei UI", 12, "bold"),
        ).pack(side="left")
        badge_bg, badge_fg = RARITY_COLORS.get(fur.rarity_key, ("#3a301e", "#d4c5a8"))
        prob_str = "传奇 G1 稀有" if fur.rarity_key == "great_one" else f"{fur.rarity_zh} · 刷新概率 {fur.probability_pct:.2f}%"
        tk.Label(
            top,
            text=f" {prob_str} ",
            bg=badge_bg,
            fg=badge_fg,
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=8,
            pady=3,
        ).pack(side="right")

        self.canvas = tk.Canvas(self, bg="#ffffff", highlightthickness=0, cursor="fleur")
        self.canvas.pack(fill="both", expand=True, padx=10, pady=(6, 4))

        tk.Label(
            self,
            text=fur_gallery.sample_credit(fur.image_path) or "滚轮缩放 · 左键拖拽查看细节 · 双击重置视角",
            bg=BG_ROOT,
            fg=TEXT_SUB,
            font=("Microsoft YaHei UI", 9),
            pady=6,
        ).pack(fill="x")

        if fur.image_path and fur.image_path.is_file():
            try:
                self._orig_img = _composite_on_white(Image.open(fur.image_path))
            except Exception:
                self._orig_img = None

        self.canvas.bind("<Configure>", lambda _e: self._render())
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<ButtonPress-1>", self._on_drag_start)
        self.canvas.bind("<B1-Motion>", self._on_drag_move)
        self.canvas.bind("<Double-Button-1>", self._reset_view)
        self.after(30, self._render)

    def _reset_view(self, _event=None):
        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._render()

    def _on_wheel(self, event):
        factor = 1.18 if event.delta > 0 else 1 / 1.18
        self._zoom = max(0.5, min(6.0, self._zoom * factor))
        self._render()

    def _on_drag_start(self, event):
        self._drag_start = (event.x, event.y, self._pan_x, self._pan_y)

    def _on_drag_move(self, event):
        if not self._drag_start:
            return
        sx, sy, px, py = self._drag_start
        self._pan_x = px + (event.x - sx)
        self._pan_y = py + (event.y - sy)
        self._render()

    def _render(self):
        self.canvas.delete("all")
        cw = max(1, self.canvas.winfo_width())
        ch = max(1, self.canvas.winfo_height())
        if self._orig_img is None:
            self.canvas.create_text(cw // 2, ch // 2, text="本地图鉴中暂无此毛色高清样图", fill="#665840", font=("Microsoft YaHei UI", 11))
            return
        iw, ih = self._orig_img.size
        base_scale = min((cw - 24) / max(1, iw), (ch - 24) / max(1, ih))
        scale = base_scale * self._zoom
        nw = max(1, int(iw * scale))
        nh = max(1, int(ih * scale))
        resized = self._orig_img.resize((nw, nh), Image.Resampling.LANCZOS)
        self._tk_img = ImageTk.PhotoImage(resized)
        self.canvas.create_image(cw // 2 + int(self._pan_x), ch // 2 + int(self._pan_y), image=self._tk_img)


class SettingsModal(tk.Toplevel):
    """Persistent Settings Modal with explicit Confirm & Save button (never resets values on open)."""

    def __init__(self, app: "COTWNotebookApp"):
        super().__init__(app.root)
        self.app = app
        self.title("设置 · COTW Notebook")
        self.configure(bg=BG_ROOT)
        self.resizable(True, True)
        self.transient(app.root)
        self.attributes("-topmost", True)
        self.grab_set()

        # Always read the current saved settings cleanly without mutating them
        cfg = settings_mod.load_settings()
        self.app.cfg = cfg
        self.status_var = tk.StringVar(value="已加载上次保存的配置；修改后请点击底部「确认保存设置」")

        # Pin bottom Save/Cancel bar FIRST so it can NEVER be clipped at any Windows DPI scaling!
        bottom_bar = tk.Frame(self, bg=BG_HEADER, padx=18, pady=10, highlightbackground=BORDER, highlightthickness=1)
        bottom_bar.pack(side="bottom", fill="x")
        _make_modern_button(
            bottom_bar, "✓ 确认保存设置", self._confirm_save,
            bg=ACCENT_BTN_BG, fg=ACCENT_BTN_FG, hover_bg=ACCENT, hover_fg=ACCENT_BTN_FG,
            border_color=BORDER_GOLD, padx=22, pady=7, font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(side="right", padx=(8, 0))
        _make_modern_button(
            bottom_bar, "取消", self.destroy,
            bg=BG_CARD, fg=TEXT_SUB, hover_bg=BG_CARD_HOVER, padx=16, pady=7, font=("Microsoft YaHei UI", 10),
        ).pack(side="right")

        body = tk.Frame(self, bg=BG_ROOT, padx=16, pady=10)
        body.pack(side="top", fill="both", expand=True)

        # --- Section 1: FOV ---
        self._section_title(body, "1. 第一人称视野（FOV）调节")
        fov_box = tk.Frame(body, bg=BG_CARD, padx=12, pady=10, highlightbackground=BORDER, highlightthickness=1)
        fov_box.pack(fill="x", pady=(4, 12))

        self.fov_vars: dict[str, tk.IntVar] = {}
        fov_rows = [
            ("world_fov", "世界视野 FOV", 50, 170, "原版上限 90"),
            ("weapon_fov", "武器持枪视野", 20, 120, "原版 33"),
            ("scope_fov", "瞄准镜视距", 15, 90, "原版 28"),
            ("iron_fov", "机瞄视距", 15, 90, "原版 20"),
        ]
        for key, label, lo, hi, hint in fov_rows:
            row = tk.Frame(fov_box, bg=BG_CARD)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=label, width=13, anchor="w", bg=BG_CARD, fg=TEXT_MAIN, font=("Microsoft YaHei UI", 9)).pack(side="left")
            init_val = int(cfg["fov"][key])
            var = tk.IntVar(value=init_val)
            self.fov_vars[key] = var
            val_lbl = tk.Label(row, text=str(init_val), width=4, bg=BG_CARD, fg=ACCENT, font=("Consolas", 10, "bold"))
            val_lbl.pack(side="right")
            tk.Label(row, text=hint, bg=BG_CARD, fg=TEXT_DIM, font=("Microsoft YaHei UI", 8)).pack(side="right", padx=(0, 6))
            scale = tk.Scale(
                row, from_=lo, to=hi, orient="horizontal", variable=var, showvalue=False,
                bg=BG_CARD, fg=TEXT_MAIN, troughcolor=BG_INPUT, highlightthickness=0, activebackground=ACCENT,
                command=lambda v, l=val_lbl: l.configure(text=str(int(float(v)))),
            )
            scale.set(init_val)
            scale.pack(side="left", fill="x", expand=True, padx=6)

        fov_btn_row = tk.Frame(fov_box, bg=BG_CARD)
        fov_btn_row.pack(fill="x", pady=(6, 0))
        self.fov_auto_var = tk.BooleanVar(value=bool(cfg["fov"]["auto_apply"]))
        tk.Checkbutton(
            fov_btn_row, text="进图自动应用 FOV", variable=self.fov_auto_var,
            bg=BG_CARD, fg=TEXT_SUB, selectcolor=BG_INPUT, activebackground=BG_CARD,
            activeforeground=TEXT_MAIN, font=("Microsoft YaHei UI", 9),
        ).pack(side="left")
        _make_modern_button(fov_btn_row, "恢复默认", self._reset_fov, bg=BG_PANEL, fg=TEXT_SUB, padx=10, pady=3).pack(side="right", padx=(6, 0))
        _make_modern_button(fov_btn_row, "立即应用到游戏", self._apply_fov, bg=ACCENT_BG, fg=ACCENT, border_color=BORDER_GOLD, padx=10, pady=3).pack(side="right")

        # --- Section 3: Zero-Intrusion Launch & General ---
        self._section_title(body, "3. 启动优化与常规选项")
        qol_box = tk.Frame(body, bg=BG_CARD, padx=12, pady=10, highlightbackground=BORDER, highlightthickness=1)
        qol_box.pack(fill="x", pady=(4, 10))

        self.clear_nv_var = tk.BooleanVar(value=bool(cfg["clear_nv"]))
        self.fast_start_var = tk.BooleanVar(value=bool(cfg["fast_start"]))
        self.auto_tents_var = tk.BooleanVar(value=bool(cfg["auto_read_tents"]))
        self.hotkey_var = tk.BooleanVar(value=bool(cfg["hotkey_backtick"]))
        self.c_bino_var = tk.BooleanVar(value=bool(cfg.get("c_toggle_bino", True)))

        for var, text in (
            (self.clear_nv_var, "去除夜视绿色滤镜（望远镜与瞄准镜）"),
            (self.fast_start_var, "跳过游戏开场动画与 Logo（零侵入挂载）"),
            (self.auto_tents_var, "每次启动自动读取存档中的帐篷位置"),
            (self.hotkey_var, "启用呼出 / 收起手账快捷键"),
            (self.c_bino_var, "启用望远镜长按切换快捷键"),
        ):
            tk.Checkbutton(
                qol_box, text=text, variable=var, anchor="w",
                bg=BG_CARD, fg=TEXT_MAIN, selectcolor=BG_INPUT,
                activebackground=BG_CARD, activeforeground=TEXT_MAIN,
                font=("Microsoft YaHei UI", 9),
            ).pack(fill="x", pady=2)

        self.console_key_var = tk.StringVar(value=keybinds.label(cfg["console_key"]))
        self.bino_key_var = tk.StringVar(value=keybinds.label(cfg["bino_key"]))
        for caption, variable in (("呼出 / 收起手账", self.console_key_var), ("望远镜长按切换", self.bino_key_var)):
            row = tk.Frame(qol_box, bg=BG_CARD)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=caption, fg=TEXT_MAIN, bg=BG_CARD).pack(side="left")
            ttk.Combobox(row, textvariable=variable, values=tuple(keybinds.KEYS), state="readonly", width=17).pack(side="right")

        tk.Label(
            body, textvariable=self.status_var, bg=BG_ROOT, fg=ACCENT,
            font=("Microsoft YaHei UI", 9), anchor="w", wraplength=540, justify="left",
        ).pack(fill="x", pady=(4, 4))

        # Auto-fit window cleanly so nothing is clipped on 100%/125%/150% DPI
        self.update_idletasks()
        req_w = max(580, self.winfo_reqwidth() + 12)
        req_h = min(self.winfo_screenheight() - 80, self.winfo_reqheight() + 10)
        sx = (self.winfo_screenwidth() - req_w) // 2
        sy = max(24, (self.winfo_screenheight() - req_h) // 2)
        self.geometry(f"{req_w}x{req_h}+{sx}+{sy}")

    def _section_title(self, parent, text: str):
        tk.Label(parent, text=text, bg=BG_ROOT, fg=ACCENT, font=("Microsoft YaHei UI", 10, "bold"), anchor="w").pack(fill="x", pady=(2, 2))

    def _collect_fov(self) -> dict:
        d = {k: v.get() for k, v in self.fov_vars.items()}
        d["auto_apply"] = self.fov_auto_var.get()
        return live_fov.clamp_fov_settings(d)

    def _reset_fov(self):
        for k, v in live_fov.STOCK_FOV.items():
            self.fov_vars[k].set(v)
        self.status_var.set("已重置 FOV 为原版数值（点击“确认保存设置”生效）")

    def _persist_all(self):
        if self.hotkey_var.get() and self.c_bino_var.get() and self.console_key_var.get() == self.bino_key_var.get():
            self.status_var.set("请为两个功能选择不同的快捷键")
            return False
        self.app.cfg["fov"] = self._collect_fov()
        self.app.cfg["clear_nv"] = bool(self.clear_nv_var.get())
        self.app.cfg["fast_start"] = bool(self.fast_start_var.get())
        self.app.cfg["auto_read_tents"] = bool(self.auto_tents_var.get())
        self.app.cfg["hotkey_backtick"] = bool(self.hotkey_var.get())
        self.app.cfg["c_toggle_bino"] = bool(self.c_bino_var.get())
        self.app.cfg["console_key"] = keybinds.KEYS[self.console_key_var.get()]
        self.app.cfg["bino_key"] = keybinds.KEYS[self.bino_key_var.get()]
        settings_mod.save_settings(self.app.cfg)
        if self.app.hotkey_mgr:
            self.app.hotkey_mgr.register(backtick=self.app.cfg["hotkey_backtick"], fallback_f10=False, key=self.app.cfg["console_key"])
        if self.app.bino_ctrl:
            self.app.bino_ctrl.set_key(self.app.cfg["bino_key"])
            self.app.bino_ctrl.set_enabled(self.app.cfg["c_toggle_bino"])
        self.app.reload_save_data()
        return True

    def _apply_fov(self):
        if not self._persist_all():
            return
        cfg = self.app.cfg["fov"]
        self.status_var.set("正在将 FOV 写入运行中的游戏...")

        def worker():
            res, err = self.app.fov_ctrl.apply_live(cfg)
            msg = f"FOV 已实时生效（世界 {res['world_fov']} / 武器 {res['weapon_fov']}）" if res else (err or "应用失败")
            self.after(0, lambda: self.status_var.set(msg))

        threading.Thread(target=worker, daemon=True).start()

    def _confirm_save(self):
        if not self._persist_all():
            return
        # Refresh automatic FOV application.
        self.app._auto_applied_fov_key = None
        self.app.set_toast("✓ 设置已保存")
        self.destroy()


class COTWNotebookApp:
    """Main COTW Notebook (荒野手账) Modern Deep-Amber Console Application."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(WINDOW_TITLE)
        self.root.configure(bg=BORDER_GOLD)
        self.root.overrideredirect(True)  # Sleek Console-style frameless overlay window
        self.root.attributes("-alpha", 0.97)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w = max(1140, min(1420, int(sw * 0.80)))
        h = max(700, min(880, int(sh * 0.80)))
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        self.cfg = settings_mod.load_settings()
        self.journal = hunt_journal.HuntJournal()
        self.marks = map_marks.MapMarksStore()
        self._eraser_mode = False
        self._main_lake_mode = False
        self._draft_strokes: dict[tuple[int, str], list[list[tuple[float, float]]]] = {}
        self._active_draft_uv: list[tuple[float, float]] = []
        self._active_draft_canvas_pts: list[float] = []
        self._drawing_draft = False
        self.live_player_reader = live_player.LivePlayer()
        self.fov_ctrl = live_fov.LiveFovController()
        self.save_dir = self._resolve_save_dir()

        self.reserves_list = reserves.ordered_reserves()
        self.current_reserve: reserves.ReserveInfo = (
            reserves.get_reserve(self.cfg["last_reserve_id"]) or self.reserves_list[0]
        )
        self.roster: list[species_db.SpeciesInfo] = []
        self.filtered_roster: list[species_db.SpeciesInfo] = []
        self.current_species: species_db.SpeciesInfo | None = None
        self._species_cards: dict[str, tuple[tk.Frame, tk.Frame, tk.Label, tk.Label, tk.Label | None]] = {}

        self.tents_by_reserve: dict[int, list[dict]] = {}
        self._drink_reader = drink_zones.Reader(paths.data_file("drink_zone_history.db"))
        self._drink_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="drink-zones")
        self._drink_future = None
        self._drink_job = None
        self._drink_key = None
        self._drink_cache = {}
        self._drink_errors = {}
        self._drink_force = False
        self._drink_markers = {}
        self.player_world_pos: tuple[float, float] | None = None
        self._auto_applied_fov_key = None
        self._pulse_phase = 0.0
        self._win_drag_origin = None

        self.current_hour = 9.0
        self.live_game_hour = 9.0
        self._scrubbing_schedule = False
        self._map_base_img: Image.Image | None = None
        self._lake_source: Image.Image | None = None
        self._lake_geometry: map_lakes.WaterBrush | None = None
        self._lake_brush_stroke = None
        self._lake_brush_job = None
        self._pressure_overlay_img: Image.Image | None = None
        self._pressure_cache_key = None
        self._map_tk_img = None
        self._detail_tiles = map_detail.DetailTiles(paths.data_dir() / "detail-terrain-v1")
        self._detail_job = None
        self._map_zoom = 1.0
        self._map_pan_x = 0.0
        self._map_pan_y = 0.0
        self._map_drag_origin = None
        self._map_click_job = None
        self._map_draw_rect = (0, 0, 1, 1)
        self._badge_tk = None
        self._medal_icons: dict[str, ImageTk.PhotoImage] = {}
        self._landmark_icons: dict[str, ImageTk.PhotoImage] = {
            "outpost": ImageTk.PhotoImage(species_db.render_map_landmark_icon("outpost", size=20)),
            "lookout": ImageTk.PhotoImage(species_db.render_map_landmark_icon("lookout", size=22)),
            "tent": ImageTk.PhotoImage(species_db.render_map_landmark_icon("tent", size=22)),
        }
        self._fur_thumbs: list[ImageTk.PhotoImage] = []
        self._fur_hover = FurHoverPreview(self.root)
        self._visible = True
        self._closed = False

        self.layer_pressure = tk.BooleanVar(value=False)
        self.layer_zones = tk.BooleanVar(value=True)
        self.layer_drink_points = tk.BooleanVar(value=True)
        self.layer_outposts = tk.BooleanVar(value=True)
        self.layer_lookouts = tk.BooleanVar(value=True)
        self.layer_tents = tk.BooleanVar(value=True)

        self._build_ui()
        self.reload_save_data()
        self._select_reserve(self.current_reserve)

        # Battle-tested dual-path (WM_HOTKEY + 25ms GetAsyncKeyState) Backtick (`) Console trigger
        # Automatically hides if user switches from game to Desktop/other apps!
        self.hotkey_mgr = hotkey.BacktickHotkeyManager(
            self.root,
            self._toggle_visibility,
            on_lost_game_focus=self._hide_on_desktop_switch,
        )
        self.hotkey_mgr.register(backtick=self.cfg["hotkey_backtick"], fallback_f10=False, key=self.cfg["console_key"])
        self.bino_ctrl = bino_toggle.BinoHoldController(
            self.hotkey_mgr.focus,
            enabled=bool(self.cfg.get("c_toggle_bino", True)),
            key=self.cfg["bino_key"],
        )
        self._bino_poll_job = None
        self._start_bino_poll()
        # Set crisp custom amber-gold app icon and ensure frameless window appears in Windows Taskbar (Dock)
        try:
            self._app_icon_tk = ImageTk.PhotoImage(species_db.render_silhouette_badge("elk", size=48))
            self.root.iconphoto(True, self._app_icon_tk)
        except Exception:
            pass
        if self.hotkey_mgr.focus and self.root.state() != "withdrawn":
            self.hotkey_mgr.focus.enable_taskbar_entry(self.root)
        self.root.bind("<Escape>", lambda _e: self._hide_console())
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._start_player_poll()
        self._tick_pulse()

    # ------------------------------------------------------------------ Console UI Layout
    def _build_ui(self):
        shell = tk.Frame(self.root, bg=BG_ROOT)
        shell.pack(fill="both", expand=True, padx=1, pady=1)

        # 1. Draggable Console Header Bar
        header = tk.Frame(shell, bg=BG_HEADER, padx=14, pady=9, highlightbackground=BORDER, highlightthickness=1)
        header.pack(fill="x")
        header.bind("<ButtonPress-1>", self._start_win_drag)
        header.bind("<B1-Motion>", self._move_win_drag)

        title_box = tk.Frame(header, bg=BG_HEADER)
        title_box.pack(side="left")
        title_box.bind("<ButtonPress-1>", self._start_win_drag)
        title_box.bind("<B1-Motion>", self._move_win_drag)

        t1 = tk.Label(title_box, text=WINDOW_TITLE, bg=BG_HEADER, fg=ACCENT, font=("Microsoft YaHei UI", 13, "bold"))
        t1.pack(anchor="w")
        t1.bind("<ButtonPress-1>", self._start_win_drag)
        t1.bind("<B1-Motion>", self._move_win_drag)

        self.toast_var = tk.StringVar(value="你的荒野狩猎控制台 — 按 C 键在游戏内随时呼出 / 收起")
        t2 = tk.Label(title_box, textvariable=self.toast_var, bg=BG_HEADER, fg=TEXT_SUB, font=("Microsoft YaHei UI", 8))
        t2.pack(anchor="w")
        t2.bind("<ButtonPress-1>", self._start_win_drag)
        t2.bind("<B1-Motion>", self._move_win_drag)

        right_ctrl = tk.Frame(header, bg=BG_HEADER)
        right_ctrl.pack(side="right")

        # Window Close & Hide Console buttons
        _make_modern_button(
            right_ctrl, "✕", self._on_close,
            bg="#3b1f1a", fg="#ffb4a8", hover_bg="#5c2820", border_color="#6b342b", padx=9, pady=4,
        ).pack(side="right", padx=(6, 0))
        _make_modern_button(
            right_ctrl, "收起 (C)", self._hide_console,
            bg=BG_CARD, fg=TEXT_SUB, hover_bg=BG_CARD_HOVER, hover_fg=ACCENT, padx=9, pady=4,
        ).pack(side="right", padx=(6, 0))

        # Settings button
        _make_modern_button(
            right_ctrl, "⚙ 设置", self._open_settings,
            bg=BG_CARD, fg=TEXT_MAIN, hover_bg=BG_CARD_HOVER, hover_fg=ACCENT, padx=11, pady=4,
        ).pack(side="right", padx=(6, 0))

        # SQLite Harvest Log / SQL button
        _make_modern_button(
            right_ctrl, "📒 日志 / SQL", self._open_journal_modal,
            bg=BG_CARD, fg=TEXT_MAIN, hover_bg=BG_CARD_HOVER, hover_fg=ACCENT, padx=11, pady=4,
        ).pack(side="right", padx=(6, 0))

        # Prominent Launch Game button right on top bar!
        _make_modern_button(
            right_ctrl, "▶ 启动游戏", self._launch_game_direct,
            bg=ACCENT_BTN_BG, fg=ACCENT_BTN_FG, hover_bg=ACCENT, hover_fg=ACCENT_BTN_FG,
            border_color=BORDER_GOLD, padx=12, pady=4,
        ).pack(side="right", padx=(6, 0))

        # Game / Save detection button & explicit status indicator for first-time users
        self.read_game_btn = _make_modern_button(
            right_ctrl, "📂 选择存档", self._select_game_save_dir,
            bg=BG_CARD, fg=TEXT_MAIN, hover_bg=BG_CARD_HOVER, hover_fg=ACCENT, padx=10, pady=4,
        )
        self.read_game_btn.pack(side="right", padx=(6, 0))

        # Live status badge
        self.live_badge = tk.Label(
            right_ctrl, text="● 存档未读取", bg=BG_INPUT, fg=TEXT_SUB, padx=9, pady=5,
            font=("Microsoft YaHei UI", 8), highlightbackground=BORDER, highlightthickness=1,
        )
        self.live_badge.pack(side="right", padx=(6, 0))

        # Reserve Selector
        tk.Label(right_ctrl, text="保护区", bg=BG_HEADER, fg=TEXT_SUB, font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(0, 5))
        self.reserve_var = tk.StringVar(value=self.current_reserve.zh_name)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(
            "Amber.TCombobox",
            fieldbackground=BG_CARD, background=BG_CARD, foreground=TEXT_MAIN,
            arrowcolor=ACCENT, bordercolor=BORDER, lightcolor=BG_CARD, darkcolor=BG_CARD,
        )
        style.map("Amber.TCombobox", fieldbackground=[("readonly", BG_CARD)], foreground=[("readonly", TEXT_MAIN)])
        self.reserve_combo = ttk.Combobox(
            right_ctrl,
            textvariable=self.reserve_var,
            values=[r.zh_name for r in self.reserves_list],
            state="readonly",
            width=18,
            style="Amber.TCombobox",
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        self.reserve_combo.pack(side="left")
        self.reserve_combo.bind("<<ComboboxSelected>>", self._on_reserve_change)

        # 2. Main 3-column body (compact padding so center map is maximally wide!)
        body = tk.Frame(shell, bg=BG_ROOT)
        body.pack(fill="both", expand=True, padx=6, pady=6)

        # --- Left Sidebar (compact 154px): Stylish Modern Species Card Buttons ---
        left = tk.Frame(body, bg=BG_PANEL, width=154, highlightbackground=BORDER, highlightthickness=1)
        left.pack(side="left", fill="y", padx=(0, 6))
        left.pack_propagate(False)

        left_hdr = tk.Frame(left, bg=BG_HEADER, padx=8, pady=7)
        left_hdr.pack(fill="x")
        tk.Label(left_hdr, text="物种名录", bg=BG_HEADER, fg=ACCENT, font=("Microsoft YaHei UI", 9, "bold")).pack(side="left")
        self.roster_count_var = tk.StringVar(value="0 种")
        tk.Label(left_hdr, textvariable=self.roster_count_var, bg=BG_HEADER, fg=TEXT_DIM, font=("Consolas", 8)).pack(side="right")

        search_wrap = tk.Frame(left, bg=BG_PANEL, padx=6, pady=5)
        search_wrap.pack(fill="x")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._refresh_species_list())
        tk.Entry(
            search_wrap, textvariable=self.search_var, bg=BG_INPUT, fg=TEXT_MAIN,
            insertbackground=ACCENT, relief="flat", font=("Microsoft YaHei UI", 8),
            highlightbackground=BORDER, highlightthickness=1, highlightcolor=BORDER_GOLD,
        ).pack(fill="x", ipady=3)

        sp_scroll_wrap = tk.Frame(left, bg=BG_PANEL)
        sp_scroll_wrap.pack(fill="both", expand=True, padx=4, pady=(0, 4))
        self.sp_canvas = tk.Canvas(sp_scroll_wrap, bg=BG_PANEL, highlightthickness=0)
        sp_sb = tk.Scrollbar(sp_scroll_wrap, orient="vertical", command=self.sp_canvas.yview, width=10)
        self.sp_inner = tk.Frame(self.sp_canvas, bg=BG_PANEL)
        self.sp_inner.bind("<Configure>", lambda _e: self.sp_canvas.configure(scrollregion=self.sp_canvas.bbox("all")))
        self.sp_win_id = self.sp_canvas.create_window((0, 0), window=self.sp_inner, anchor="nw")
        self.sp_canvas.bind("<Configure>", lambda e: self.sp_canvas.itemconfigure(self.sp_win_id, width=e.width))
        self.sp_canvas.configure(yscrollcommand=sp_sb.set)
        self.sp_canvas.pack(side="left", fill="both", expand=True)
        sp_sb.pack(side="right", fill="y")
        self.sp_canvas.bind("<Enter>", lambda _e: self.sp_canvas.bind_all("<MouseWheel>", self._on_species_scroll))
        self.sp_canvas.bind("<Leave>", lambda _e: self.sp_canvas.unbind_all("<MouseWheel>"))

        # --- Right Sidebar (compact 332px): Species Card + Medal Strip + Drink Schedule + White-BG Fur Gallery ---
        right = tk.Frame(body, bg=BG_PANEL, width=332, highlightbackground=BORDER, highlightthickness=1)
        right.pack(side="right", fill="y", padx=(6, 0))
        right.pack_propagate(False)
        self._build_species_card(right)

        # --- Center: Full-Color Reserve Map ---
        center = tk.Frame(body, bg=BG_PANEL, highlightbackground=BORDER, highlightthickness=1)
        center.pack(side="left", fill="both", expand=True)
        self._build_map_panel(center)

    def _start_win_drag(self, event):
        self._win_drag_origin = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _move_win_drag(self, event):
        if self._win_drag_origin:
            dx, dy = self._win_drag_origin
            self.root.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _on_species_scroll(self, event):
        self.sp_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def set_toast(self, msg: str):
        self.toast_var.set(msg)

    def _resolve_save_dir(self) -> Path | None:
        custom = str(self.cfg.get("custom_save_dir") or "").strip()
        if custom:
            p = Path(custom)
            if p.is_dir():
                return p
        return paths.find_save_slot_dir()

    def _select_game_save_dir(self):
        self._fur_hover.hide_now()
        # First try automatic detection; let user browse custom folder if desired
        detected = paths.find_save_slot_dir()
        initial = str(self.save_dir or detected or (Path.home() / "Documents"))
        chosen = filedialog.askdirectory(
            parent=self.root,
            title="选择 COTW 游戏存档槽位目录（通常在 文档\\Avalanche Studios\\COTW\\Saves\\<SteamID>）",
            initialdir=initial,
        )
        if not chosen:
            # User cancelled browse -> still refresh auto-detection status
            self.reload_save_data()
            return
        self.cfg["custom_save_dir"] = chosen
        settings_mod.save_settings(self.cfg)
        self.reload_save_data()
        self.set_toast(f"✓ 已读取游戏存档目录：{Path(chosen).name}")

    def _launch_game_direct(self):
        try:
            msg = launcher.launch_game(
                clear_nv=bool(self.cfg.get("clear_nv", True)),
                fast_start=bool(self.cfg.get("fast_start", True)),
                custom_steam_exe=self.cfg.get("custom_steam_exe") or None,
            )
            self.set_toast(msg)
        except Exception as exc:
            self.set_toast(f"启动提示：{exc}")
            messagebox.showinfo("启动游戏", str(exc), parent=self.root)

    def _build_map_panel(self, parent):
        top_bar = tk.Frame(parent, bg=BG_HEADER, padx=12, pady=5)
        top_bar.pack(fill="x")

        self.map_title_var = tk.StringVar(value="保护区彩色生态地图")
        tk.Label(top_bar, textvariable=self.map_title_var, bg=BG_HEADER, fg=ACCENT, font=("Microsoft YaHei UI", 10, "bold")).pack(side="left")
        self.drink_count_var = tk.StringVar(value="现存饮水点 —")
        self.drink_count_badge = tk.Label(
            top_bar, textvariable=self.drink_count_var, bg="#19343b", fg="#74eeff",
            font=("Microsoft YaHei UI", 9, "bold"), padx=8, pady=2,
        )
        self.drink_count_badge.pack(side="left", padx=(10, 0))

        map_actions = tk.Frame(parent, bg=BG_HEADER, padx=12, pady=3)
        map_actions.pack(fill="x")
        _make_modern_button(
            map_actions, "↺ 重置草稿", self._clear_draft_strokes,
            bg="#362c14", fg="#ffe066", hover_bg="#4f401b", hover_fg="#fff2a6",
            border_color="#8a6f28", padx=9, pady=2, font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left")
        _make_modern_button(
            map_actions, "☠ 标记死亡点", self._prompt_death_pin_hotkey,
            bg="#4a1620", fg="#ff9eb0", hover_bg="#6b1d2c", hover_fg="#ffd6de",
            border_color="#c43b54", padx=9, pady=2, font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left", padx=(8, 0))

        self.coord_var = tk.StringVar(value="左键平移 · 滚轮缩放 · 双击标记死亡点")
        tk.Label(map_actions, textvariable=self.coord_var, bg=BG_HEADER, fg=TEXT_SUB, font=("Consolas", 9)).pack(side="right")

        self._hover_canvas_pos: tuple[float, float] | None = None
        self.map_canvas = tk.Canvas(parent, bg="#12100b", highlightthickness=0, cursor="crosshair")
        self.map_canvas.pack(fill="both", expand=True)
        self.map_canvas.bind("<Configure>", lambda _e: self._render_map())
        self.map_canvas.bind("<MouseWheel>", self._on_map_wheel)
        self.map_canvas.bind("<ButtonPress-1>", self._on_map_drag_start)
        self.map_canvas.bind("<Control-Button-1>", self._on_map_ctrl_click)
        self.map_canvas.bind("<B1-Motion>", self._on_map_drag_move)
        self.map_canvas.bind("<ButtonRelease-1>", self._on_map_drag_end)
        self.map_canvas.bind("<Double-Button-1>", self._on_map_double_click)
        self.map_canvas.bind("<Motion>", self._on_map_hover)
        self.map_canvas.bind("<Leave>", self._on_map_leave)
        self.map_canvas.bind("<ButtonPress-3>", self._on_map_right_press)
        self.map_canvas.bind("<Control-Button-3>", self._on_map_ctrl_right_click)
        self.map_canvas.bind("<B3-Motion>", self._on_map_right_drag)
        self.map_canvas.bind("<ButtonRelease-3>", self._on_map_right_release)
        self.root.bind_all("<KeyPress>", self._on_root_keypress)
        self._last_m_pin_ts = 0.0
        self._m_key_was_down = False

        bar = tk.Frame(parent, bg=BG_HEADER, padx=10, pady=7)
        bar.pack(fill="x")

        drink_bar = tk.Frame(parent, bg=BG_HEADER, padx=10)
        drink_bar.pack(fill="x")
        tk.Checkbutton(
            drink_bar, text="已发现饮水点", variable=self.layer_drink_points,
            command=self._draw_drink_points, bg=BG_HEADER, fg="#74eeff",
            activebackground=BG_HEADER, activeforeground="#74eeff", selectcolor=BG_INPUT,
            font=("Microsoft YaHei UI", 9, "bold"),
        ).pack(side="left")
        self.drink_status_var = tk.StringVar(value="正在读取存档…")
        tk.Label(drink_bar, textvariable=self.drink_status_var, bg=BG_HEADER, fg=TEXT_SUB,
                 font=("Microsoft YaHei UI", 8)).pack(side="left", padx=6)
        _make_modern_button(
            drink_bar, "刷新饮水点", self._refresh_drink_points, bg=BG_CARD, fg="#74eeff",
            padx=7, pady=2, font=("Microsoft YaHei UI", 8),
        ).pack(side="right")
        self.detail_credit_var = tk.StringVar()
        tk.Label(drink_bar, textvariable=self.detail_credit_var, bg=BG_HEADER, fg=TEXT_SUB,
                 font=("Microsoft YaHei UI", 8)).pack(side="right", padx=6)

        for var, text, color in (
            (self.layer_pressure, "压力云层", PURPLE_PRESSURE),
            (self.layer_zones, "饮水湖泊", "#5c9aff"),
            (self.layer_outposts, "前哨站", "#f2c46d"),
            (self.layer_lookouts, "瞭望塔", "#82d4ff"),
            (self.layer_tents, "帐篷", "#67e883"),
        ):
            tk.Checkbutton(
                bar, text=text, variable=var, command=self._render_map,
                bg=BG_HEADER, fg=color, selectcolor=BG_INPUT,
                activebackground=BG_HEADER, activeforeground=color,
                font=("Microsoft YaHei UI", 9, "bold"),
            ).pack(side="left", padx=(0, 6))

        _make_modern_button(bar, "清空云层", self._clear_species_kills, bg=BG_CARD, fg=TEXT_SUB, padx=6, pady=2, font=("Microsoft YaHei UI", 8)).pack(side="right", padx=(3, 0))
        _make_modern_button(bar, "清死亡点", self._clear_death_pins, bg=BG_CARD, fg="#ff9eb0", padx=6, pady=2, font=("Microsoft YaHei UI", 8)).pack(side="right", padx=(3, 0))
        self.eraser_btn = tk.Button(
            bar, text="🧹 橡皮擦: 关", command=self._toggle_eraser,
            bg=BG_CARD, fg="#ff7870", activebackground="#3a2c18", activeforeground="#ffffff",
            relief="flat", bd=0, padx=8, pady=2, cursor="hand2",
            highlightbackground="#8a3832", highlightthickness=1,
            font=("Microsoft YaHei UI", 8, "bold"),
        )
        self.eraser_btn.pack(side="right", padx=(3, 3))
        self.main_lake_btn = tk.Button(
            bar, text="★ 设置主湖", command=self._toggle_main_lake_mode,
            bg=BG_CARD, fg="#6eb0ff", activebackground="#1d2f52", activeforeground="#ffffff",
            relief="flat", bd=0, padx=8, pady=2, cursor="hand2",
            highlightbackground="#2b5599", highlightthickness=1,
            font=("Microsoft YaHei UI", 8, "bold"),
        )
        self.main_lake_btn.pack(side="right", padx=(3, 0))

    def _build_species_card(self, parent):
        hdr = tk.Frame(parent, bg=BG_CARD, padx=12, pady=10)
        hdr.pack(fill="x")

        self.logo_label = tk.Label(hdr, bg=BG_CARD)
        self.logo_label.pack(side="left", padx=(0, 10))

        name_col = tk.Frame(hdr, bg=BG_CARD)
        name_col.pack(side="left", fill="both", expand=True)
        self.sp_zh_var = tk.StringVar(value="—")
        self.sp_en_var = tk.StringVar(value="")
        self.sp_meta_var = tk.StringVar(value="")
        tk.Label(name_col, textvariable=self.sp_zh_var, bg=BG_CARD, fg=TEXT_MAIN, font=("Microsoft YaHei UI", 13, "bold"), anchor="w").pack(fill="x")
        tk.Label(name_col, textvariable=self.sp_en_var, bg=BG_CARD, fg=TEXT_SUB, font=("Segoe UI", 9, "italic"), anchor="w").pack(fill="x")
        tk.Label(name_col, textvariable=self.sp_meta_var, bg=BG_CARD, fg=ACCENT, font=("Microsoft YaHei UI", 9), anchor="w").pack(fill="x", pady=(2, 0))

        # Per-species Medal Count Strip
        medal_strip = tk.Frame(parent, bg=BG_INPUT, padx=10, pady=7, highlightbackground=BORDER, highlightthickness=1)
        medal_strip.pack(fill="x", padx=10, pady=(6, 2))
        self.medal_count_vars: dict[str, tk.StringVar] = {}
        for mkey, mlabel, mcolor in (
            ("silver", "银牌", "#cfd8e0"),
            ("gold", "金牌", "#f2c64b"),
            ("diamond", "钻石", "#64d8ff"),
            ("great_one", "G1", "#ff708c"),
        ):
            cell = tk.Frame(medal_strip, bg=BG_INPUT)
            cell.pack(side="left", expand=True, fill="x")
            icon = ImageTk.PhotoImage(species_db.render_medal_icon(mkey, size=18))
            self._medal_icons[mkey] = icon
            tk.Label(cell, image=icon, bg=BG_INPUT).pack(side="left", padx=(2, 3))
            tk.Label(cell, text=mlabel, bg=BG_INPUT, fg=TEXT_SUB, font=("Microsoft YaHei UI", 8)).pack(side="left")
            cvar = tk.StringVar(value="0")
            self.medal_count_vars[mkey] = cvar
            tk.Label(cell, textvariable=cvar, bg=BG_INPUT, fg=mcolor, font=("Consolas", 10, "bold")).pack(side="left", padx=(4, 0))

        stats_box = tk.Frame(parent, bg=BG_PANEL, padx=10, pady=4)
        stats_box.pack(fill="x")
        self.medals_var = tk.StringVar(value="")
        self.senses_var = tk.StringVar(value="")
        self.callers_var = tk.StringVar(value="")
        self.habit_var = tk.StringVar(value="")
        tk.Label(stats_box, textvariable=self.medals_var, bg=BG_PANEL, fg=ACCENT, font=("Microsoft YaHei UI", 8, "bold"), anchor="w").pack(fill="x")
        tk.Label(stats_box, textvariable=self.senses_var, bg=BG_PANEL, fg=TEXT_SUB, font=("Microsoft YaHei UI", 8), anchor="w", pady=1).pack(fill="x")
        tk.Label(stats_box, textvariable=self.callers_var, bg=BG_PANEL, fg=TEXT_SUB, font=("Microsoft YaHei UI", 8), anchor="w", wraplength=310, justify="left").pack(fill="x")
        tk.Label(
            stats_box, textvariable=self.habit_var, bg=BG_INPUT, fg="#e8d9b8",
            font=("Microsoft YaHei UI", 8), anchor="w", wraplength=304, justify="left",
            padx=7, pady=5, highlightbackground=BORDER, highlightthickness=1,
        ).pack(fill="x", pady=(4, 1))

        # Merged Sleek 24h Schedule Bar (click or drag directly on the bar; red vertical line indicator)
        sched_box = tk.Frame(parent, bg=BG_CARD, padx=10, pady=7, highlightbackground=BORDER, highlightthickness=1)
        sched_box.pack(fill="x", padx=8, pady=(2, 6))

        sched_top = tk.Frame(sched_box, bg=BG_CARD)
        sched_top.pack(fill="x")
        tk.Label(sched_top, text="作息表（可直接在条上拖拽）", bg=BG_CARD, fg=TEXT_MAIN, font=("Microsoft YaHei UI", 8, "bold")).pack(side="left")
        self.activity_badge = tk.Label(sched_top, text="09:00 · 饮水期", bg=BG_INPUT, fg=DEEP_BLUE_DRINK, padx=7, pady=1, font=("Microsoft YaHei UI", 8, "bold"))
        self.activity_badge.pack(side="right")

        self.sched_canvas = tk.Canvas(sched_box, height=38, bg=BG_CARD, highlightthickness=0, cursor="sb_h_double_arrow")
        self.sched_canvas.pack(fill="x", pady=(5, 2))
        self.sched_canvas.bind("<Configure>", lambda _e: self._draw_schedule_bar())
        self.sched_canvas.bind("<Button-1>", self._on_sched_scrub)
        self.sched_canvas.bind("<B1-Motion>", self._on_sched_scrub)
        self.sched_canvas.bind("<ButtonRelease-1>", self._on_sched_release)

        legend_row = tk.Frame(sched_box, bg=BG_CARD)
        legend_row.pack(fill="x", pady=(0, 0))
        tk.Label(legend_row, text="■ 深蓝 = 饮水点分布", bg=BG_CARD, fg=DEEP_BLUE_DRINK, font=("Microsoft YaHei UI", 8, "bold")).pack(side="left")
        self.drink_window_var = tk.StringVar(value="")
        tk.Label(legend_row, textvariable=self.drink_window_var, bg=BG_CARD, fg=ACCENT, font=("Consolas", 8, "bold")).pack(side="right")

        # Fur Gallery Header
        fur_hdr = tk.Frame(parent, bg=BG_PANEL, padx=12, pady=4)
        fur_hdr.pack(fill="x")
        tk.Label(fur_hdr, text="毛色图鉴与稀有度概率（含 G1）", bg=BG_PANEL, fg=ACCENT, font=("Microsoft YaHei UI", 10, "bold")).pack(side="left")
        tk.Label(fur_hdr, text="悬浮直接看白底大图", bg=BG_PANEL, fg=TEXT_SUB, font=("Microsoft YaHei UI", 8)).pack(side="right")

        fur_wrap = tk.Frame(parent, bg=BG_PANEL)
        fur_wrap.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.fur_canvas = tk.Canvas(fur_wrap, bg=BG_PANEL, highlightthickness=0)
        fur_sb = tk.Scrollbar(fur_wrap, orient="vertical", command=self.fur_canvas.yview)
        self.fur_inner = tk.Frame(self.fur_canvas, bg=BG_PANEL)
        self.fur_inner.bind("<Configure>", lambda _e: self.fur_canvas.configure(scrollregion=self.fur_canvas.bbox("all")))
        self.fur_win_id = self.fur_canvas.create_window((0, 0), window=self.fur_inner, anchor="nw")
        self.fur_canvas.bind("<Configure>", lambda e: self.fur_canvas.itemconfigure(self.fur_win_id, width=e.width))
        self.fur_canvas.configure(yscrollcommand=fur_sb.set)
        self.fur_canvas.pack(side="left", fill="both", expand=True)
        fur_sb.pack(side="right", fill="y")
        self.fur_canvas.bind("<Enter>", lambda _e: self.fur_canvas.bind_all("<MouseWheel>", self._on_fur_scroll))
        self.fur_canvas.bind("<Leave>", lambda _e: self.fur_canvas.unbind_all("<MouseWheel>"))

    def _on_fur_scroll(self, event):
        self.fur_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    # ------------------------------------------------------------------ Data & Modern Species Cards
    def reload_save_data(self):
        previous_dir = self.save_dir
        self.save_dir = self._resolve_save_dir()
        if self.save_dir != previous_dir:
            self._drink_cache.clear()
            self._drink_errors.clear()
        if self.save_dir and self.save_dir.is_dir():
            self.read_game_btn.configure(text="✓ 已定位存档", fg="#7ce6a6")
        else:
            self.read_game_btn.configure(text="📂 选择存档", fg=ACCENT)
        if self.cfg.get("auto_read_tents", True):
            tents, _err = landmarks.read_placed_tents(self.save_dir)
            self.tents_by_reserve = tents
        else:
            self.tents_by_reserve = {}
        self._refresh_drink_points()
        self._sync_live_clock()
        self.journal.sync_from_save(
            self.save_dir,
            live_pos=self.player_world_pos,
            current_reserve_id=self.current_reserve.reserve_id,
        )
        self._render_map()

    def _sync_live_clock(self):
        from datetime import datetime
        tod = landmarks.read_game_time_of_day(self.save_dir)
        if tod is not None:
            self.live_game_hour = tod
        else:
            now = datetime.now()
            self.live_game_hour = now.hour + now.minute / 60.0
        if not self._scrubbing_schedule:
            self.current_hour = self.live_game_hour
            self._draw_schedule_bar()

    def _on_reserve_change(self, _event=None):
        chosen = self.reserve_var.get()
        for r in self.reserves_list:
            if r.zh_name == chosen:
                self._select_reserve(r)
                break

    def _select_reserve(self, reserve: reserves.ReserveInfo):
        self._finish_lake_brush()
        self.current_reserve = reserve
        self.cfg["last_reserve_id"] = reserve.reserve_id
        settings_mod.save_settings(self.cfg)
        # Prefer 1:1 official in-game color topographic map; fallback immediately and fetch in background if not cached
        official = official_maps.get_official_topo_map(reserve, allow_fetch=False)
        if official is not None:
            self._map_base_img = official
        else:
            self._map_base_img = map_colorizer.load_colored_reserve_map(reserve, max_dim=1280)
            self._fetch_official_topo_async(reserve)
        self._map_zoom = 1.0
        self._map_pan_x = 0.0
        self._map_pan_y = 0.0
        self._pressure_cache_key = None
        self.roster = species_db.species_for_reserve(reserve.reserve_id)
        self._refresh_species_list()
        if self.filtered_roster:
            self._select_species(self.filtered_roster[0])
        else:
            self.current_species = None
            self._render_map()
        self._schedule_drink_poll(0)

    def _drink_context(self):
        return self.save_dir, self.current_reserve.reserve_id

    def _refresh_drink_points(self):
        self._drink_force = True
        self._schedule_drink_poll(0)

    def _schedule_drink_poll(self, delay):
        if self._drink_job is not None:
            self.root.after_cancel(self._drink_job)
        self._drink_job = self.root.after(delay, self._poll_drink_points)

    def _poll_drink_points(self):
        self._drink_job = None
        if self._closed:
            return
        context = self._drink_context()
        future = self._drink_future
        if future is not None and not future.done():
            self._schedule_drink_poll(100)
            return
        if future is not None:
            self._drink_future = None
            key = self._drink_key
            previous = self._drink_cache.get(key)
            old_error = self._drink_errors.get(key)
            try:
                snapshot = future.result()
            except FileNotFoundError:
                self._drink_errors[key] = "未找到饮水点存档"
            except Exception:
                self._drink_errors[key] = "读取存档失败，等待重试"
            else:
                self._drink_cache[key] = snapshot
                self._drink_errors.pop(key, None)
            if key[0] != context[0]:
                self._drink_cache.pop(key, None)
                self._drink_errors.pop(key, None)
            if key == context and (previous != self._drink_cache.get(key)
                                   or old_error != self._drink_errors.get(key)):
                self._draw_drink_points()
            if key == context and not self._drink_force:
                self._schedule_drink_poll(5000)
                return
        if context[0] is None:
            self._draw_drink_points()
            self._schedule_drink_poll(5000)
            return
        if context not in self._drink_cache and context not in self._drink_errors:
            self.drink_status_var.set("正在读取存档…")
        self._drink_key = context
        self._drink_future = self._drink_executor.submit(
            self._drink_reader.read, *context, force=self._drink_force,
        )
        self._drink_force = False
        self._schedule_drink_poll(100)

    def _fetch_official_topo_async(self, reserve: reserves.ReserveInfo):
        def worker():
            img = official_maps.get_official_topo_map(reserve, allow_fetch=True)
            if img is not None and not self._closed:
                def apply():
                    if self.current_reserve.reserve_id == reserve.reserve_id:
                        self._map_base_img = img
                        self._render_map()
                self.root.after(0, apply)
        threading.Thread(target=worker, daemon=True).start()

    def _fetch_habitat_band_async(self, reserve: reserves.ReserveInfo, sp: species_db.SpeciesInfo, phase: str):
        def worker():
            band = official_maps.get_species_habitat_band(reserve, sp.code, sp.en_name, phase, allow_fetch=True)
            if band is not None and not self._closed:
                def apply():
                    if self.current_reserve.reserve_id == reserve.reserve_id and self.current_species and self.current_species.code == sp.code:
                        self._render_map()
                self.root.after(0, apply)
        threading.Thread(target=worker, daemon=True).start()

    def _refresh_species_list(self):
        query = self.search_var.get().strip().lower()
        counts = self.journal.species_counts(self.current_reserve.reserve_id)
        self.filtered_roster = [
            s for s in self.roster
            if not query or query in s.zh_name.lower() or query in s.en_name.lower()
        ]
        self.roster_count_var.set(f"{len(self.filtered_roster)} 种")

        for child in self.sp_inner.winfo_children():
            child.destroy()
        self._species_cards.clear()

        for sp in self.filtered_roster:
            is_sel = bool(self.current_species and self.current_species.code == sp.code)
            bg = BG_CARD_ACTIVE if is_sel else BG_CARD
            border = BORDER_GOLD if is_sel else BORDER

            card = tk.Frame(self.sp_inner, bg=bg, highlightbackground=border, highlightthickness=1, cursor="hand2")
            card.pack(fill="x", pady=3, padx=2)

            stripe = tk.Frame(card, bg=ACCENT if is_sel else bg, width=4)
            stripe.pack(side="left", fill="y")

            lv_lbl = tk.Label(
                card, text=f"{sp.animal_class}", width=2,
                bg=ACCENT_BTN_BG if is_sel else BG_INPUT,
                fg=ACCENT_BTN_FG if is_sel else ACCENT,
                font=("Consolas", 9, "bold"), padx=3, pady=2,
            )
            lv_lbl.pack(side="left", padx=(6, 6), pady=5)

            name_lbl = tk.Label(
                card, text=sp.zh_name, bg=bg,
                fg=ACCENT if is_sel else TEXT_MAIN,
                font=("Microsoft YaHei UI", 9, "bold" if is_sel else "normal"),
                anchor="w",
            )
            name_lbl.pack(side="left", fill="x", expand=True, pady=5)

            kills = counts.get(sp.code, 0)
            kill_lbl = None
            if kills > 0:
                kill_lbl = tk.Label(card, text=f"{kills}", bg="#4d2549", fg="#ffb3f6", font=("Consolas", 8, "bold"), padx=5, pady=1)
                kill_lbl.pack(side="right", padx=(2, 6))

            self._species_cards[sp.code] = (card, stripe, lv_lbl, name_lbl, kill_lbl)

            widgets = [card, stripe, lv_lbl, name_lbl] + ([kill_lbl] if kill_lbl else [])
            for w in widgets:
                w.bind("<Button-1>", lambda _e, s=sp: self._select_species(s))
                w.bind("<Enter>", lambda _e, code=sp.code: self._hover_species_card(code, True))
                w.bind("<Leave>", lambda _e, code=sp.code: self._hover_species_card(code, False))

    def _hover_species_card(self, code: str, entering: bool):
        rec = self._species_cards.get(code)
        if not rec:
            return
        is_sel = bool(self.current_species and self.current_species.code == code)
        if is_sel:
            return
        card, stripe, _lv, name_lbl, _kill = rec
        bg = BG_CARD_HOVER if entering else BG_CARD
        card.configure(bg=bg, highlightbackground=BORDER_GOLD if entering else BORDER)
        stripe.configure(bg=bg)
        name_lbl.configure(bg=bg)

    def _select_species(self, sp: species_db.SpeciesInfo):
        self._finish_lake_brush()
        self.current_species = sp
        self._pressure_cache_key = None
        self._fur_hover.hide_now()

        # Refresh active highlight on species buttons
        for code, (card, stripe, lv_lbl, name_lbl, _kill) in self._species_cards.items():
            is_sel = code == sp.code
            bg = BG_CARD_ACTIVE if is_sel else BG_CARD
            card.configure(bg=bg, highlightbackground=BORDER_GOLD if is_sel else BORDER)
            stripe.configure(bg=ACCENT if is_sel else bg)
            lv_lbl.configure(bg=ACCENT_BTN_BG if is_sel else BG_INPUT, fg=ACCENT_BTN_FG if is_sel else ACCENT)
            name_lbl.configure(bg=bg, fg=ACCENT if is_sel else TEXT_MAIN, font=("Microsoft YaHei UI", 9, "bold" if is_sel else "normal"))

        badge_img = species_db.render_silhouette_badge(sp.silhouette_group, size=62, animal_class=sp.animal_class)
        self._badge_tk = ImageTk.PhotoImage(badge_img)
        self.logo_label.configure(image=self._badge_tk)

        self._update_medal_counts(sp)

        self.sp_zh_var.set(sp.zh_name)
        self.sp_en_var.set(f"{sp.en_name}  ·  {sp.latin}" if sp.latin else sp.en_name)
        self.sp_meta_var.set(f"等级 Lv.{sp.animal_class}  |  最高难度 {sp.max_difficulty}  |  体重 {sp.min_weight:.0f}~{sp.max_weight:.0f} kg")
        self.medals_var.set(f"奖牌评分：银 {sp.silver:.1f}   ·   金 {sp.gold:.1f}   ·   钻 {sp.diamond:.1f}")
        self.senses_var.set(f"感官强度：视觉 {sp.sense_sight}/5   ·   听觉 {sp.sense_hearing}/5   ·   嗅觉 {sp.sense_smell}/5")
        self.callers_var.set(f"推荐诱鸣：{' / '.join(sp.callers_zh)}")
        self.habit_var.set(f"栖息笔记：{sp.habit_note}")

        self._draw_schedule_bar()
        self._populate_fur_gallery(sp)
        self._render_map()

    def _update_medal_counts(self, sp: species_db.SpeciesInfo | None = None):
        target = sp or self.current_species
        if not target:
            return
        counts = self.journal.medal_counts(target.code)
        for mkey, var in self.medal_count_vars.items():
            var.set(str(counts.get(mkey, 0)))

    def _refresh_after_journal_change(self):
        self._pressure_cache_key = None
        self._refresh_species_list()
        self._update_medal_counts()
        self._render_map()

    def _on_hour_change(self, val):
        self.current_hour = max(0.0, min(23.99, float(val)))
        self._draw_schedule_bar()
        self._render_map()

    def _on_sched_scrub(self, event):
        self._scrubbing_schedule = True
        w = max(1, self.sched_canvas.winfo_width())
        frac = max(0.0, min(0.999, event.x / w))
        self._on_hour_change(frac * 24.0)

    def _on_sched_release(self, _event=None):
        """Snap immediately back to the live current time when mouse is released."""
        self._scrubbing_schedule = False
        self._sync_live_clock()
        self._render_map()

    def _draw_schedule_bar(self):
        c = self.sched_canvas
        c.delete("all")
        w = max(1, c.winfo_width())
        sp = self.current_species
        if not sp:
            return
        bar_top, bar_bot = 3, 21
        colors = {"drink": "#1a4fd6", "feed": "#366127", "rest": "#4f3a18"}
        drink_ranges = []
        for start, end, kind in sp.schedule:
            x0 = int((start / 24.0) * w)
            x1 = int((end / 24.0) * w)
            c.create_rectangle(x0, bar_top, x1, bar_bot, fill=colors.get(kind, "#4f3a18"), outline="")
            if kind == "drink":
                drink_ranges.append(f"{int(start):02d}:00-{int(end):02d}:00")
        c.create_rectangle(0, bar_top, w - 1, bar_bot, outline=BORDER, width=1)
        for hr in (6, 12, 18):
            tx = int((hr / 24.0) * w)
            c.create_line(tx, bar_bot, tx, bar_bot + 3, fill=TEXT_DIM, width=1)
            c.create_text(tx, bar_bot + 11, text=f"{hr:02d}:00", fill=TEXT_SUB, font=("Consolas", 8))
        nx = int((self.current_hour / 24.0) * w)
        c.create_line(nx, bar_top - 2, nx, bar_bot + 2, fill="#ff4747", width=2)

        act = species_db.activity_at_hour(sp, self.current_hour)
        prefix = "预览" if self._scrubbing_schedule else "当前"
        if act == "drink":
            self.activity_badge.configure(text=f"{prefix} {format_hour(self.current_hour)} · 饮水期", fg=DEEP_BLUE_DRINK)
        else:
            act_zh, act_col = ACTIVITY_ZH.get(act, ("休息期", AMBER_REST))
            self.activity_badge.configure(text=f"{prefix} {format_hour(self.current_hour)} · {act_zh}", fg=act_col)
        self.drink_window_var.set(" / ".join(drink_ranges) if drink_ranges else "无固定饮水")

    def _populate_fur_gallery(self, sp: species_db.SpeciesInfo):
        for child in self.fur_inner.winfo_children():
            child.destroy()
        self._fur_thumbs.clear()
        self.fur_canvas.yview_moveto(0)

        for path, label in fur_gallery.species_references(sp.en_name):
            try:
                with Image.open(path) as raw:
                    image = raw.convert("RGBA")
                    image.thumbnail((248, 136), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(image)
            except OSError:
                continue
            self._fur_thumbs.append(photo)
            reference = tk.Frame(self.fur_inner, bg=BG_CARD, padx=7, pady=5)
            reference.pack(fill="x", pady=(2, 5), padx=2)
            tk.Label(reference, text=label, bg=BG_CARD, fg=TEXT_SUB,
                     font=("Microsoft YaHei UI", 8)).pack(anchor="w")
            tk.Label(reference, image=photo, bg=BG_CARD).pack()

        if not sp.furs:
            tk.Label(self.fur_inner, text="暂无毛色概率数据", bg=BG_PANEL, fg=TEXT_DIM, font=("Microsoft YaHei UI", 9), pady=12).pack()
            return

        missing = []
        for fur in sp.furs:
            if fur.image_path is None:
                missing.append(fur)
                continue
            try:
                with Image.open(fur.image_path) as raw:
                    image = _composite_on_white(raw)
                    image.thumbnail((64, 44), Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(image)
            except OSError:
                missing.append(fur)
                continue
            self._fur_thumbs.append(photo)
            card = tk.Frame(self.fur_inner, bg=BG_CARD, padx=8, pady=6, highlightbackground=BORDER, highlightthickness=1, cursor="hand2")
            card.pack(fill="x", pady=3, padx=2)

            thumb_lbl = tk.Label(card, image=photo, bg="#ffffff", width=66, height=46)
            thumb_lbl.pack(side="left", padx=(0, 8))

            info = tk.Frame(card, bg=BG_CARD)
            info.pack(side="left", fill="both", expand=True)
            row1 = tk.Frame(info, bg=BG_CARD)
            row1.pack(fill="x")
            tk.Label(row1, text=fur.zh_name, bg=BG_CARD, fg=TEXT_MAIN, font=("Microsoft YaHei UI", 9, "bold")).pack(side="left")
            if fur.zh_name != fur.en_name:
                tk.Label(row1, text=f" ({fur.en_name})", bg=BG_CARD, fg=TEXT_DIM, font=("Segoe UI", 8)).pack(side="left")

            badge_bg, badge_fg = RARITY_COLORS.get(fur.rarity_key, ("#3a301e", "#d4c5a8"))
            tk.Label(row1, text=f" {fur.rarity_zh} ", bg=badge_bg, fg=badge_fg, font=("Microsoft YaHei UI", 8, "bold")).pack(side="right")

            row2 = tk.Frame(info, bg=BG_CARD)
            row2.pack(fill="x", pady=(2, 0))
            gender_zh = {"both": "雄/雌", "male": "仅雄性", "female": "仅雌性"}.get(fur.gender, "")
            prob_label = "传奇极稀有（G1）" if fur.rarity_key == "great_one" else f"刷新概率：{fur.probability_pct:.2f}%"
            tk.Label(row2, text=f"{prob_label}   ·   {gender_zh}", bg=BG_CARD, fg=TEXT_SUB, font=("Consolas", 8)).pack(side="left")

            bind_targets = [card, thumb_lbl, info, row1, row2]
            bind_targets.extend(row1.winfo_children())
            bind_targets.extend(row2.winfo_children())
            for widget in bind_targets:
                widget.bind("<Enter>", lambda _e, w=card, s=sp, f=fur: self._fur_hover.show(w, s, f))
                widget.bind("<Leave>", lambda _e: self._fur_hover.schedule_hide())
                widget.bind("<Button-1>", lambda _e, s=sp, f=fur: (self._fur_hover.hide_now(), FurZoomModal(self.root, s, f)))

        if missing:
            group = tk.Frame(self.fur_inner, bg=BG_CARD, padx=8, pady=5)
            group.pack(fill="x", pady=5, padx=2)
            tk.Label(group, text=f"有记录、暂无样图的毛色（{len(missing)}）", bg=BG_CARD, fg=TEXT_SUB,
                     anchor="w", font=("Microsoft YaHei UI", 8)).pack(fill="x", pady=(0, 4))
            for fur in missing:
                self._text_fur_row(group, fur)

    @staticmethod
    def _text_fur_row(parent, fur):
        row = tk.Frame(parent, bg=BG_CARD)
        row.pack(fill="x", pady=2)
        _, rarity_color = RARITY_COLORS.get(fur.rarity_key, (BG_CARD, TEXT_SUB))
        tk.Label(row, text=fur.zh_name, bg=BG_CARD, fg=TEXT_MAIN,
                 anchor="w", font=("Microsoft YaHei UI", 9)).grid(row=0, column=0, sticky="w")
        tk.Label(row, text=fur.rarity_zh, bg=BG_CARD, fg=rarity_color,
                 font=("Microsoft YaHei UI", 8)).grid(row=0, column=1, sticky="e")
        gender = {"both": "雄/雌", "male": "仅雄性", "female": "仅雌性"}.get(fur.gender, "")
        probability = f"  ·  {fur.probability_pct:.2f}%" if fur.rarity_key != "great_one" else ""
        tk.Label(row, text=f"{fur.en_name}  ·  {gender}{probability}", bg=BG_CARD, fg=TEXT_SUB,
                 anchor="w", font=("Segoe UI", 8)).grid(row=1, column=0, columnspan=2, sticky="w")
        row.columnconfigure(0, weight=1)

    # ------------------------------------------------------------------ Map Rendering & Interaction
    def _world_to_canvas(self, x: float, z: float) -> tuple[float, float] | None:
        uv = self.current_reserve.world_to_norm(x, z)
        if uv is None:
            return None
        left, top, dw, dh = self._map_draw_rect
        return left + uv[0] * dw, top + uv[1] * dh

    def _canvas_to_world(self, cx: float, cy: float) -> tuple[float, float] | None:
        left, top, dw, dh = self._map_draw_rect
        if dw <= 0 or dh <= 0:
            return None
        u = (cx - left) / dw
        v = (cy - top) / dh
        if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
            return None
        return self.current_reserve.norm_to_world(u, v)

    def _on_map_wheel(self, event):
        if self._drawing_draft or self._lake_brush_stroke is not None:
            return "break"
        factor = 1.2 if event.delta > 0 else 1 / 1.2
        old_zoom = self._map_zoom
        self._map_zoom = max(0.85, min(6.0, self._map_zoom * factor))
        if abs(self._map_zoom - old_zoom) > 1e-4:
            self._render_map()

    def _on_map_drag_start(self, event):
        self._map_drag_origin = (event.x, event.y, self._map_pan_x, self._map_pan_y)

    def _on_map_ctrl_click(self, event):
        self._try_toggle_main_lake_at(event.x, event.y)
        self._map_drag_origin = None
        return "break"

    def _on_map_drag_move(self, event):
        if not self._map_drag_origin:
            return
        sx, sy, px, py = self._map_drag_origin
        if abs(event.x - sx) <= 3 and abs(event.y - sy) <= 3:
            return
        self._map_pan_x = px + (event.x - sx)
        self._map_pan_y = py + (event.y - sy)
        self._render_map()

    def _on_map_drag_end(self, event):
        origin = self._map_drag_origin
        self._map_drag_origin = None
        if not origin or self._main_lake_mode:
            return
        sx, sy, _px, _py = origin
        if (event.x - sx) ** 2 + (event.y - sy) ** 2 > 25:
            return
        if self._find_death_pin_at(event.x, event.y) < 0 and not self._drink_points_at(event.x, event.y):
            return
        self._cancel_map_click()
        delay = ctypes.windll.user32.GetDoubleClickTime() + 30
        context = (self.current_reserve, self.current_species)
        self._map_click_job = self.root.after(delay, self._show_map_click_details, event, context)

    def _show_map_click_details(self, event, context):
        self._map_click_job = None
        if self._main_lake_mode or context != (self.current_reserve, self.current_species):
            return
        idx = self._find_death_pin_at(event.x, event.y)
        if idx >= 0:
            self._show_death_pin_menu(event, idx)
            return
        points = self._drink_points_at(event.x, event.y)
        if points:
            self._show_drink_details(points)

    def _cancel_map_click(self):
        if self._map_click_job is not None:
            self.root.after_cancel(self._map_click_job)
            self._map_click_job = None

    def _on_map_double_click(self, event):
        self._cancel_map_click()
        self._map_drag_origin = None
        position = self._canvas_to_world(event.x, event.y)
        if position is not None:
            self._record_death_pin_at_world(*position)
        return "break"

    def _canvas_to_norm(self, cx: float, cy: float) -> tuple[float, float] | None:
        left, top, dw, dh = self._map_draw_rect
        if dw <= 0 or dh <= 0:
            return None
        u = (cx - left) / dw
        v = (cy - top) / dh
        if not (0.0 <= u <= 1.0 and 0.0 <= v <= 1.0):
            return None
        return u, v

    def _norm_to_canvas(self, u: float, v: float) -> tuple[float, float]:
        left, top, dw, dh = self._map_draw_rect
        return left + u * dw, top + v * dh

    def _brush_width_px(self) -> float:
        # Strict 1:1 world-proportional width (0.42% of map span — slim, crisp rectangular ribbon)
        _, _, dw, dh = self._map_draw_rect
        return max(1.5, 0.0042 * float(min(dw, dh)))

    def _toggle_main_lake_mode(self):
        self._main_lake_mode = not self._main_lake_mode
        if self._main_lake_mode:
            if self._eraser_mode:
                self._eraser_mode = False
                self.eraser_btn.configure(
                    text="🧹 橡皮擦: 关", bg=BG_CARD, fg="#ff7870", highlightbackground="#8a3832"
                )
                self.map_canvas.delete("eraser_ring")
            self.main_lake_btn.configure(
                text="✓ 完成主湖设置", bg="#16327a", fg="#dcebff", highlightbackground="#5c9aff"
            )
            self.map_canvas.configure(cursor="circle")
            self.set_toast("按住右键刷过水面 · 金色为已刷，青色为未刷")
        else:
            self.main_lake_btn.configure(
                text="★ 设置主湖", bg=BG_CARD, fg="#6eb0ff", highlightbackground="#2b5599"
            )
            self.map_canvas.configure(cursor="crosshair")
            self._finish_lake_brush()
            self.set_toast("已完成主湖设置")
        self._render_map()

    def _map_water_bodies(self) -> map_lakes.WaterBrush | None:
        if self._map_base_img is not self._lake_source:
            self._lake_source = self._map_base_img
            self._lake_geometry = map_lakes.WaterBrush(self._lake_source) if self._lake_source is not None else None
        return self._lake_geometry

    def _try_toggle_main_lake_at(self, cx: float, cy: float) -> bool:
        sp = self.current_species
        if not sp:
            return False
        uv = self._canvas_to_norm(cx, cy)
        if not uv:
            return False
        lake_id = official_maps.hit_test_drink_lake(
            self.current_reserve, sp.code, sp.en_name, *uv
        )
        if not lake_id:
            if self._main_lake_mode:
                self.set_toast("此处未识别到水面，请在青色或金色水面上按右键")
            return False
        now_main = self.marks.toggle_main_lake(self.current_reserve.reserve_id, sp.code, lake_id)
        cnt = len(self.marks.get_main_lakes(self.current_reserve.reserve_id, sp.code))
        state_txt = "已设为主湖" if now_main else "已取消主湖设置"
        self.set_toast(f"★ {sp.zh_name}：{state_txt} · 当前已标记 {cnt} 个主湖区")
        self._render_map()
        return True

    def _toggle_eraser(self):
        self._eraser_mode = not self._eraser_mode
        if self._eraser_mode:
            if self._main_lake_mode:
                self._toggle_main_lake_mode()
            self.eraser_btn.configure(
                text="🧹 橡皮擦: 开", bg="#5c2420", fg="#ffd0c7", highlightbackground="#e06658"
            )
            self.map_canvas.configure(cursor="circle")
            self.set_toast("🧹 橡皮擦已开启 — 在地图上按住鼠标右键拖动即可抹除红色标记")
        else:
            self.eraser_btn.configure(
                text="🧹 橡皮擦: 关", bg=BG_CARD, fg="#ff7870", highlightbackground="#8a3832"
            )
            self.map_canvas.configure(cursor="crosshair")
            self.map_canvas.delete("eraser_ring")
            self.set_toast("右键拖动绘制黄色虚线")

    def _clear_draft_strokes(self):
        if not self.current_species:
            return
        key = (self.current_reserve.reserve_id, self.current_species.code)
        self._draft_strokes.pop(key, None)
        self._active_draft_uv = []
        self._active_draft_canvas_pts = []
        self._drawing_draft = False
        self.map_canvas.delete("live_draft")
        self._draw_draft_strokes()
        self.set_toast(f"✓ 已重置【{self.current_species.zh_name}】本轮巡湖草稿线")

    def _commit_active_draft(self):
        if self.current_species and self._active_draft_uv:
            pts = list(self._active_draft_uv)
            if len(pts) == 1:
                u0, v0 = pts[0]
                pts.append((min(1.0, u0 + 0.0006), v0))
            key = (self.current_reserve.reserve_id, self.current_species.code)
            self._draft_strokes.setdefault(key, []).append(pts)
        self._active_draft_uv = []
        self._active_draft_canvas_pts = []
        self._drawing_draft = False
        self.map_canvas.delete("live_draft")
        self._draw_draft_strokes()

    def _prompt_death_pin_hotkey(self):
        self.set_toast("☠ 双击地图标记死亡点，也可将指针移到目标位置后按 M")

    def _record_death_pin_at_world(self, wx: float, wz: float):
        if not self.current_species:
            return
        ts = time.strftime("%H:%M:%S")
        self.marks.add_death_pin(
            self.current_reserve.reserve_id, self.current_species.code, wx, wz, ts=ts
        )
        pins = self.marks.get_death_pins(self.current_reserve.reserve_id, self.current_species.code)
        self._draw_death_pins()
        self.set_toast(
            f"☠ 已在指针位置 ({wx:.0f}, {wz:.0f}) 标记死亡点 #{len(pins)}（左键点击可清除）"
        )

    def _record_death_pin_at_cursor(self) -> bool:
        if not self.current_species:
            return False
        now = time.monotonic()
        if now - getattr(self, "_last_m_pin_ts", 0.0) < 0.25:
            return False
        c = self.map_canvas
        try:
            cx = float(c.winfo_pointerx() - c.winfo_rootx())
            cy = float(c.winfo_pointery() - c.winfo_rooty())
            cw = float(c.winfo_width())
            ch = float(c.winfo_height())
            in_canvas = (0.0 <= cx <= cw and 0.0 <= cy <= ch)
        except Exception:
            in_canvas = False
            cx, cy = 0.0, 0.0
        if not in_canvas:
            if self._hover_canvas_pos is None:
                return False
            cx, cy = self._hover_canvas_pos
        wpos = self._canvas_to_world(cx, cy)
        if not wpos:
            return False
        self._last_m_pin_ts = now
        self._record_death_pin_at_world(wpos[0], wpos[1])
        return True

    def _on_root_keypress(self, event):
        if self._closed or not self._visible:
            return
        # Skip while typing inside editable text inputs (NOT readonly TCombobox!)
        try:
            w = self.root.focus_get()
            if w is not None and w.winfo_class() in ("Entry", "TEntry", "Text", "Spinbox", "TSpinbox"):
                return
        except Exception:
            pass
        # Skip if Ctrl/Alt held
        state = int(getattr(event, "state", 0) or 0)
        if state & (0x0004 | 0x0008 | 0x20000):
            return
        keysym = str(getattr(event, "keysym", "") or "").lower()
        keycode = int(getattr(event, "keycode", 0) or 0)
        if keysym == "m" or keycode == 77:
            self._record_death_pin_at_cursor()

    def _poll_m_key_edge(self):
        """Hardware-level VK_M edge poll while console is visible & pointer is over the map."""
        if not self._visible or self._closed:
            self._m_key_was_down = False
            return
        try:
            st = ctypes.windll.user32.GetAsyncKeyState(0x4D)  # VK_M
            down = bool(st & 0x8000)
            latched = bool(st & 0x0001)
            ctrl_alt = bool(
                (ctypes.windll.user32.GetAsyncKeyState(0x11) & 0x8000)
                or (ctypes.windll.user32.GetAsyncKeyState(0x12) & 0x8000)
            )
            if (down and not self._m_key_was_down) or (latched and not self._m_key_was_down):
                if not ctrl_alt:
                    # Only fire when pointer is physically inside map_canvas & not typing in an Entry
                    w = self.root.focus_get()
                    in_text = w is not None and w.winfo_class() in ("Entry", "TEntry", "Text", "Spinbox", "TSpinbox")
                    if not in_text:
                        c = self.map_canvas
                        cx = float(c.winfo_pointerx() - c.winfo_rootx())
                        cy = float(c.winfo_pointery() - c.winfo_rooty())
                        if 0.0 <= cx <= float(c.winfo_width()) and 0.0 <= cy <= float(c.winfo_height()):
                            self._record_death_pin_at_cursor()
            self._m_key_was_down = down
        except Exception:
            pass

    def _clear_death_pins(self):
        if not self.current_species:
            return
        pins = self.marks.get_death_pins(self.current_reserve.reserve_id, self.current_species.code)
        if not pins:
            return
        if messagebox.askyesno(
            "清空死亡标记",
            f"确定清空【{self.current_species.zh_name}】在【{self.current_reserve.zh_name}】的全部 {len(pins)} 个猎物死亡标记？",
            parent=self.root,
        ):
            self.marks.clear_death_pins(self.current_reserve.reserve_id, self.current_species.code)
            self._draw_death_pins()
            self.set_toast(f"✓ 已清空【{self.current_species.zh_name}】的所有猎物死亡标记")

    def _find_death_pin_at(self, cx: float, cy: float, radius_px: float = 15.0) -> int:
        if not self.current_species:
            return -1
        pins = self.marks.get_death_pins(self.current_reserve.reserve_id, self.current_species.code)
        if not pins:
            return -1
        best_idx = -1
        best_d2 = radius_px * radius_px
        for idx, pin in enumerate(pins):
            pt = self._world_to_canvas(pin["x"], pin["z"])
            if not pt:
                continue
            d2 = (pt[0] - cx) ** 2 + (pt[1] - cy) ** 2
            if d2 <= best_d2:
                best_d2 = d2
                best_idx = idx
        return best_idx

    def _delete_death_pin(self, idx: int):
        if not self.current_species:
            return
        if self.marks.remove_death_pin_at(self.current_reserve.reserve_id, self.current_species.code, idx):
            self._draw_death_pins()
            self.set_toast(f"✓ 已清除猎物死亡标记 #{idx + 1}")

    def _show_death_pin_menu(self, event, idx: int):
        if not self.current_species:
            return
        pins = self.marks.get_death_pins(self.current_reserve.reserve_id, self.current_species.code)
        if not (0 <= idx < len(pins)):
            return
        pin = pins[idx]
        ts_part = f" · {pin['ts']}" if pin.get("ts") else ""
        menu = tk.Menu(
            self.root, tearoff=0, bg=BG_CARD, fg=TEXT_MAIN,
            activebackground="#6b1d2c", activeforeground="#ffffff",
            font=("Microsoft YaHei UI", 9),
        )
        menu.add_command(
            label=f"☠ 死亡标记 #{idx + 1} ({pin['x']:.0f}, {pin['z']:.0f}){ts_part}",
            state="disabled",
        )
        menu.add_separator()
        menu.add_command(
            label="🗑 清除此标记",
            command=lambda i=idx: self._delete_death_pin(i),
        )
        menu.add_command(label="取消")
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _on_map_ctrl_right_click(self, event):
        idx = self._find_death_pin_at(event.x, event.y, radius_px=16.0)
        if idx >= 0:
            self._delete_death_pin(idx)

    def _draw_death_pins(self):
        c = self.map_canvas
        c.delete("death_pins")
        sp = self.current_species
        if not sp:
            return
        pins = self.marks.get_death_pins(self.current_reserve.reserve_id, sp.code)
        if not pins:
            return
        for idx, pin in enumerate(pins, start=1):
            pt = self._world_to_canvas(pin["x"], pin["z"])
            if not pt:
                continue
            px, py = pt
            # Crisp crimson death badge with bold white X and numbered tag
            c.create_oval(
                px - 8, py - 8, px + 8, py + 8,
                fill="#590c1c", outline="#ff3b5c", width=2, tags="death_pins",
            )
            c.create_line(px - 4, py - 4, px + 4, py + 4, fill="#ffffff", width=2, capstyle="round", tags="death_pins")
            c.create_line(px - 4, py + 4, px + 4, py - 4, fill="#ffffff", width=2, capstyle="round", tags="death_pins")
            c.create_text(
                px + 12, py - 8, text=f"#{idx}", fill="#ffd6de",
                font=("Consolas", 8, "bold"), anchor="w", tags="death_pins",
            )

    def _draw_draft_strokes(self):
        c = self.map_canvas
        c.delete("draft_marks")
        sp = self.current_species
        if not sp:
            return
        strokes = self._draft_strokes.get((self.current_reserve.reserve_id, sp.code)) or []
        if not strokes:
            return
        for stroke in strokes:
            pts: list[float] = []
            for u, v in stroke:
                px, py = self._norm_to_canvas(u, v)
                pts.extend([px, py])
            if len(pts) >= 4:
                c.create_line(
                    *pts, fill="#ffe042", width=3.0, capstyle="round", joinstyle="round",
                    dash=(6, 4), tags="draft_marks",
                )

    def _draw_lake_brush_cursor(self):
        self.map_canvas.delete("lake_brush_cursor")
        if self._main_lake_mode and self._hover_canvas_pos is not None:
            x, y = self._hover_canvas_pos
            self.map_canvas.create_oval(
                x - 18, y - 18, x + 18, y + 18, outline="#fff2bb", width=2,
                tags="lake_brush_cursor",
            )

    def _on_map_leave(self, _event):
        self._hover_canvas_pos = None
        self.map_canvas.delete("lake_brush_cursor")

    def _preview_lake_brush(self):
        self._lake_brush_job = None
        self._render_map()

    def _finish_lake_brush(self):
        stroke, self._lake_brush_stroke = self._lake_brush_stroke, None
        if self._lake_brush_job is not None:
            self.root.after_cancel(self._lake_brush_job)
            self._lake_brush_job = None
        if stroke is None or self.current_species is None:
            return
        brush = self._map_water_bodies()
        if brush is not None and brush.mask([stroke]).any():
            radius, points = stroke
            self.marks.add_lake_brush_stroke(
                self.current_reserve.reserve_id, self.current_species.code, radius, points
            )
        self._render_map()

    def _on_map_right_press(self, event):
        if self._main_lake_mode:
            uv = self._canvas_to_norm(event.x, event.y)
            if uv is not None and self.current_species is not None:
                self._finish_lake_brush()
                _, _, width, height = self._map_draw_rect
                self._lake_brush_stroke = (18 / max(1, min(width, height)), [uv])
                self._preview_lake_brush()
            return "break"
        if not self.current_species:
            return
        uv = self._canvas_to_norm(event.x, event.y)
        if uv is None:
            return
        if self._eraser_mode:
            self._erase_at_canvas(event.x, event.y, uv)
            return
        self._drawing_draft = True
        self._active_draft_uv = [uv]
        self._active_draft_canvas_pts = [event.x, event.y]

    def _on_map_right_drag(self, event):
        if self._main_lake_mode:
            self._hover_canvas_pos = (event.x, event.y)
            self._draw_lake_brush_cursor()
            uv = self._canvas_to_norm(event.x, event.y)
            if self._lake_brush_stroke is not None and uv is not None:
                points = self._lake_brush_stroke[1]
                if uv != points[-1]:
                    points.append(uv)
                    if self._lake_brush_job is None:
                        self._lake_brush_job = self.root.after(32, self._preview_lake_brush)
            return "break"
        if not self.current_species:
            return
        uv = self._canvas_to_norm(event.x, event.y)
        if uv is None:
            return
        if self._drawing_draft:
            self._active_draft_uv.append(uv)
            self._active_draft_canvas_pts.extend([event.x, event.y])
            self.map_canvas.delete("live_draft")
            self.map_canvas.create_line(
                *self._active_draft_canvas_pts, fill="#ffe042", width=3,
                capstyle="round", joinstyle="round", dash=(6, 4), tags="live_draft",
            )
        elif self._eraser_mode:
            self._erase_at_canvas(event.x, event.y, uv)

    def _on_map_right_release(self, _event):
        if self._main_lake_mode:
            self._finish_lake_brush()
            return "break"
        self.map_canvas.delete("eraser_ring")
        if self._drawing_draft:
            self._commit_active_draft()

    def _erase_at_canvas(self, cx: float, cy: float, uv: tuple[float, float]):
        _, _, dw, dh = self._map_draw_rect
        r_px = 16.0
        radius_uv = r_px / max(1.0, float(min(dw, dh)))
        self.map_canvas.delete("eraser_ring")
        self.map_canvas.create_oval(
            cx - r_px, cy - r_px, cx + r_px, cy + r_px,
            outline="#ffffff", width=2, dash=(4, 3), tags="eraser_ring",
        )
        if self.marks.erase_at(self.current_reserve.reserve_id, self.current_species.code, uv[0], uv[1], radius_uv):
            self._draw_custom_marks()

    def _draw_custom_marks(self):
        c = self.map_canvas
        c.delete("custom_marks")
        sp = self.current_species
        if not sp:
            return
        strokes = self.marks.get_strokes(self.current_reserve.reserve_id, sp.code)
        if not strokes:
            return
        width = self._brush_width_px()
        for stroke in strokes:
            pts: list[float] = []
            for u, v in stroke:
                px, py = self._norm_to_canvas(u, v)
                pts.extend([px, py])
            if len(pts) >= 4:
                c.create_line(
                    *pts, fill="#ff3838", width=width, capstyle="butt", joinstyle="miter",
                    tags="custom_marks",
                )

    def _on_map_hover(self, event):
        self._hover_canvas_pos = (float(event.x), float(event.y))
        self._draw_lake_brush_cursor()
        points = self._drink_points_at(event.x, event.y)
        if points and not self._main_lake_mode and not self._drawing_draft:
            point = points[0]
            label = "历史饮水点" if point.retired_at else "饮水点"
            hint = (f"{label} · {point.hours()} · X {point.x:.1f}  Z {point.z:.1f}"
                    if len(points) == 1 else f"{len(points)} 条饮水记录 · 点击查看")
            self.coord_var.set(hint)
            return
        wpos = self._canvas_to_world(event.x, event.y)
        if wpos:
            if self._drawing_draft:
                mode_tip = "正在画虚线 · 松开右键完成"
            elif self._main_lake_mode:
                mode_tip = "按住右键刷过水面 · 金色已刷"
            elif self._eraser_mode:
                mode_tip = "右键擦除红标 · 双击标记死亡点"
            else:
                mode_tip = "右键拖动绘制虚线 · 双击标记死亡点"
            self.coord_var.set(f"X: {wpos[0]:.0f}   Z: {wpos[1]:.0f}   |   {mode_tip}")

    def _on_map_right_click(self, event):
        if not self.current_species:
            return
        wpos = self._canvas_to_world(event.x, event.y)
        if not wpos:
            return
        self.journal.add_kill(
            self.current_reserve.reserve_id,
            self.current_species.code,
            wpos[0],
            wpos[1],
            species_zh=self.current_species.zh_name,
            species_en=self.current_species.en_name,
            note="地图标记",
        )
        self._refresh_after_journal_change()

    def _log_kill_at_player(self):
        if not self.current_species:
            return
        if self.player_world_pos is None:
            messagebox.showinfo(
                "未读取到实时位置",
                "当前未连接到运行中的游戏。\n提示：你也可以直接在地图上【鼠标右键】点击击杀位置来记录！",
                parent=self.root,
            )
            return
        x, z = self.player_world_pos
        self.journal.add_kill(
            self.current_reserve.reserve_id,
            self.current_species.code,
            x,
            z,
            species_zh=self.current_species.zh_name,
            species_en=self.current_species.en_name,
            note="实时坐标记录",
        )
        self._refresh_after_journal_change()

    def _undo_kill(self):
        if not self.current_species:
            return
        if self.journal.undo_last(self.current_reserve.reserve_id, self.current_species.code):
            self._refresh_after_journal_change()

    def _clear_species_kills(self):
        if not self.current_species:
            return
        kills = self.journal.get_kills(self.current_reserve.reserve_id, self.current_species.code)
        if not kills:
            return
        if messagebox.askyesno("清空压力云层", f"确定清空【{self.current_species.zh_name}】在【{self.current_reserve.zh_name}】的坐标压力云层？", parent=self.root):
            self.journal.clear_species(self.current_reserve.reserve_id, self.current_species.code, include_auto=True)
            self._refresh_after_journal_change()

    def _render_map(self):
        c = self.map_canvas
        c.delete("all")
        cw = max(1, c.winfo_width())
        ch = max(1, c.winfo_height())

        sp = self.current_species
        kills = self.journal.get_kills(self.current_reserve.reserve_id, sp.code) if sp else []
        title_sp = f" · {sp.zh_name}（已记录 {len(kills)} 杀）" if sp else ""
        self.map_title_var.set(f"{self.current_reserve.zh_name}{title_sp}")
        self.detail_credit_var.set("")

        if self._map_base_img is None:
            self._draw_drink_points()
            c.create_text(cw // 2, ch // 2, text="暂无此保护区地图底图", fill=TEXT_SUB, font=("Microsoft YaHei UI", 12))
            return

        iw, ih = self._map_base_img.size
        base_scale = min((cw - 12) / iw, (ch - 12) / ih)
        scale = base_scale * self._map_zoom
        dw = max(1, int(iw * scale))
        dh = max(1, int(ih * scale))
        left = (cw - dw) // 2 + int(self._map_pan_x)
        top = (ch - dh) // 2 + int(self._map_pan_y)
        self._map_draw_rect = (left, top, dw, dh)

        visible = map_detail.viewport(self._map_draw_rect, (cw, ch))
        if visible is None:
            self._draw_drink_points()
            return
        frame = map_detail.render_piece(self._map_base_img, self._map_draw_rect, visible).convert("RGBA")
        if self._map_zoom >= 1.35:
            if self._detail_tiles.paint(frame, self.current_reserve, self._map_draw_rect, visible):
                self.detail_credit_var.set("高清底图 · GamesOMG")
            if self._detail_tiles.pending and self._detail_job is None:
                self._detail_job = self.root.after(80, self._poll_detail_tiles)

        # 1) 3-tier blue lake highlight: pale original (no spawn) -> medium azure (outer) -> deep navy (Main Lake)
        if self._main_lake_mode:
            tint = Image.new("RGBA", frame.size, (9, 22, 38, 125))
            frame = Image.alpha_composite(frame, tint)
        if (self.layer_zones.get() or self._main_lake_mode) and sp:
            is_drink = species_db.activity_at_hour(sp, self.current_hour) == "drink"
            main_lakes = frozenset(self.marks.get_main_lakes(self.current_reserve.reserve_id, sp.code))
            band = official_maps.get_drink_zone_overlay(
                self.current_reserve,
                sp.code,
                sp.en_name,
                is_drink_hour=is_drink,
                allow_fetch=False,
                main_lake_ids=main_lakes,
                editing=self._main_lake_mode,
            )
            if band is not None and not self._main_lake_mode:
                band_scaled = map_detail.render_piece(band, self._map_draw_rect, visible, smooth=False)
                frame = Image.alpha_composite(frame, band_scaled)
            elif not self._main_lake_mode:
                self._fetch_habitat_band_async(self.current_reserve, sp, "drink")

            strokes = self.marks.lake_brush_strokes(self.current_reserve.reserve_id, sp.code)
            if self._lake_brush_stroke is not None:
                strokes.append(self._lake_brush_stroke)
            if self._main_lake_mode or strokes:
                bodies = self._map_water_bodies()
                if bodies is not None:
                    water = bodies.overlay(strokes, editing=self._main_lake_mode)
                    frame = Image.alpha_composite(
                        frame, map_detail.render_piece(water, self._map_draw_rect, visible, smooth=False)
                    )

            if band is not None and self._main_lake_mode:
                # Preserve old main-lake labels without repainting the new manual selections.
                legacy_gold = band.copy()
                legacy_gold.putalpha(
                    band.getchannel("A").point(lambda alpha: 255 if alpha == 255 else 0)
                )
                frame = Image.alpha_composite(
                    frame, map_detail.render_piece(legacy_gold, self._map_draw_rect, visible, smooth=False)
                )

        # 2) Per-species dynamic relative hunting-pressure clouds
        if not self._main_lake_mode and self.layer_pressure.get() and sp and kills:
            cache_key = (self.current_reserve.reserve_id, sp.code, len(kills))
            if self._pressure_cache_key != cache_key:
                self._pressure_overlay_img = hunt_journal.render_pressure_overlay(
                    kills, self.current_reserve, 150, 150, grid_size=150
                )
                self._pressure_cache_key = cache_key
            if self._pressure_overlay_img is not None:
                pressure = map_detail.render_piece(self._pressure_overlay_img, self._map_draw_rect, visible, smooth=False)
                frame = Image.alpha_composite(frame, pressure)

        self._map_tk_img = ImageTk.PhotoImage(frame)
        c.create_image(visible[0], visible[1], anchor="nw", image=self._map_tk_img)

        if self.layer_outposts.get():
            ico_op = self._landmark_icons["outpost"]
            for op in landmarks.get_outposts(self.current_reserve.reserve_id):
                pt = self._world_to_canvas(op["x"], op["z"])
                if pt:
                    c.create_image(int(pt[0]), int(pt[1]), image=ico_op)

        if self.layer_lookouts.get():
            ico_lt = self._landmark_icons["lookout"]
            for lt in landmarks.get_lookout_towers(self.current_reserve.reserve_id):
                pt = self._world_to_canvas(lt["x"], lt["z"])
                if pt:
                    c.create_image(int(pt[0]), int(pt[1]), image=ico_lt)

        if self.layer_tents.get():
            ico_tent = self._landmark_icons["tent"]
            for tent in self.tents_by_reserve.get(self.current_reserve.reserve_id, []):
                pt = self._world_to_canvas(tent["x"], tent["z"])
                if pt:
                    c.create_image(int(pt[0]), int(pt[1]), image=ico_tent)

        if not self._main_lake_mode and self.layer_pressure.get() and sp and kills:
            for k in kills:
                pt = self._world_to_canvas(k["x"], k["z"])
                if pt:
                    px, py = pt
                    c.create_oval(px - 2.5, py - 2.5, px + 2.5, py + 2.5, fill="#ffd6fb", outline="#5c0b42", width=1)

        self._draw_custom_marks()
        self._draw_draft_strokes()
        self._draw_death_pins()
        self._draw_drink_points()
        self._draw_player_pulse()
        if self._main_lake_mode:
            c.create_text(
                cw // 2, 16, anchor="n", fill="#ffe39b",
                text="主湖编辑中 · 按住右键刷过水面 · 金色已刷 / 青色未刷",
                font=("Microsoft YaHei UI", 11, "bold"),
            )
            self._draw_lake_brush_cursor()

    def _poll_detail_tiles(self):
        self._detail_job = None
        changed, pending = self._detail_tiles.collect()
        if changed and self._map_zoom >= 1.35:
            self._render_map()
        if pending and self._detail_job is None:
            self._detail_job = self.root.after(80, self._poll_detail_tiles)

    def _draw_drink_points(self):
        canvas = self.map_canvas
        canvas.delete("drink_point")
        self._drink_markers.clear()
        key = self._drink_context()
        snapshot = self._drink_cache.get(key)
        error = self._drink_errors.get(key)
        species = self.current_species
        points = snapshot.points.get(species.code, ()) if snapshot and species else ()
        count = "—"
        if key[0] is None:
            status = "未找到游戏存档"
        elif snapshot is None:
            status = error or "正在读取存档…"
        elif not snapshot.reserve_recorded and not points:
            status = "存档没有此地图的发现记录"
        else:
            if species:
                count = str(len({point.location for point in points if point.retired_at is None}))
            retired = len({point.location for point in points if point.retired_at})
            status = f"存档 {snapshot.saved_at:%m-%d %H:%M}"
            if retired:
                status += f" · {retired} 处历史"
            if snapshot.unresolved:
                status += f" · 本地图 {snapshot.unresolved} 条未能匹配"
        if snapshot and error:
            status += " · 显示上次读取"
        self.drink_count_var.set(f"现存饮水点 {count}")
        count_fg = "#74eeff" if count != "—" and count != "0" and self.layer_drink_points.get() else TEXT_SUB
        self.drink_count_badge.configure(fg=count_fg)
        self.drink_status_var.set(status)
        if self._map_base_img is None or not self.layer_drink_points.get():
            return

        # Merge nearby display markers at the current scale. Original positions
        # remain in the detail view and separate as the map is zoomed in.
        cells = {}
        for point in points:
            center = self._world_to_canvas(point.x, point.z)
            if center is None:
                continue
            px, py = center
            if -12 <= px <= canvas.winfo_width() + 12 and -12 <= py <= canvas.winfo_height() + 12:
                cells.setdefault((not bool(point.retired_at), int(px // 21), int(py // 21)), []).append((px, py, point))
        active_fill = self._drink_pulse_fill()
        for cell in sorted(cells):
            items = cells[cell]
            active = cell[0]
            fill, outline = (active_fill, "#07353e") if active else ("#a3a3a3", "#38383c")
            size = len(items)
            px = sum(item[0] for item in items) / size
            py = sum(item[1] for item in items) / size
            tag = f"drink_marker_{len(self._drink_markers)}"
            tags = ("drink_point", tag)
            shape_tags = (*tags, "live_drink_shape") if active else tags
            self._drink_markers[tag] = tuple(item[2] for item in items)
            if size == 1:
                canvas.create_polygon(px, py - 8, px + 6, py, px + 5, py + 5,
                                      px, py + 7, px - 5, py + 5, px - 6, py,
                                      fill=fill, outline=outline, width=2, tags=shape_tags)
            else:
                canvas.create_oval(px - 10, py - 10, px + 10, py + 10,
                                   fill=fill, outline=outline, width=2, tags=shape_tags)
                canvas.create_text(px, py, text=str(size), fill=outline,
                                   font=("Segoe UI", 8, "bold"), tags=tags)

    def _drink_points_at(self, x, y):
        for item in reversed(self.map_canvas.find_overlapping(x - 2, y - 2, x + 2, y + 2)):
            for tag in self.map_canvas.gettags(item):
                if tag in self._drink_markers:
                    return self._drink_markers[tag]
        return ()

    def _show_drink_details(self, points):
        species = self.current_species
        snapshot = self._drink_cache[self._drink_context()]
        lines = []
        for point in points[:15]:
            line = f"X {point.x:.2f}   Z {point.z:.2f}   {point.hours()}"
            if point.retired_at:
                line += f"\n历史点 · {point.retired_at:%m-%d %H:%M} 的存档已无此点"
            lines.append(line)
        if len(points) > 15:
            lines.append(f"另有 {len(points) - 15} 条记录，放大地图可分开查看。")
        details = "\n".join(lines)
        messagebox.showinfo(
            f"{species.zh_name} · 已发现饮水点",
            f"{self.current_reserve.zh_name}\n\n{details}\n\n"
            f"来源：游戏存档 · {snapshot.saved_at:%Y-%m-%d %H:%M:%S}",
            parent=self.root,
        )
    def _draw_player_pulse(self):
        c = self.map_canvas
        c.delete("player_pulse")
        if self.player_world_pos is None:
            return
        pt = self._world_to_canvas(self.player_world_pos[0], self.player_world_pos[1])
        if not pt:
            return
        px, py = pt
        t = self._pulse_phase % 1.0
        r = 6 + t * 18
        c.create_oval(px - r, py - r, px + r, py + r, outline="#2eff6a", width=2, tags="player_pulse")
        c.create_oval(px - 5, py - 5, px + 5, py + 5, fill="#2eff6a", outline="#ffffff", width=2, tags="player_pulse")

    def _drink_pulse_fill(self) -> str:
        glow = (1 + math.cos(math.tau * self._pulse_phase)) / 2
        return f"#{round(78 + 46 * glow):02x}{round(183 + 57 * glow):02x}{round(212 + 43 * glow):02x}"

    def _tick_pulse(self):
        if self._closed:
            return
        self._poll_m_key_edge()
        self._pulse_phase = (self._pulse_phase + 0.08) % 1.0
        if self._visible and self._drink_markers and self.layer_drink_points.get():
            self.map_canvas.itemconfigure("live_drink_shape", fill=self._drink_pulse_fill())
        if self._visible and self.player_world_pos is not None:
            self._draw_custom_marks()
        self._draw_draft_strokes()
        self._draw_death_pins()
        self._draw_player_pulse()
        self.root.after(100, self._tick_pulse)

    # ------------------------------------------------------------------ Live Player, Self-Healing Auto-Apply QoL & Silent Harvest Sync
    def _start_player_poll(self):
        def loop():
            tick = 0
            while not self._closed:
                try:
                    pos, err = self.live_player_reader.read()
                    if not self._closed:
                        self.root.after(0, lambda p=pos, e=err: self._update_player_state(p, e))

                    if tick % 3 == 0:
                        fov_cfg = self.cfg.get("fov") or {}
                        if pos is not None and fov_cfg.get("auto_apply", True) and live_fov.is_custom_fov(fov_cfg):
                            live_f, _ = self.fov_ctrl.read_live(rescan=False)
                            need_fov = (
                                live_f is None
                                or live_f.get("world_fov") != fov_cfg["world_fov"]
                                or live_f.get("weapon_fov") != fov_cfg["weapon_fov"]
                                or live_f.get("scope_fov") != fov_cfg["scope_fov"]
                                or live_f.get("iron_fov") != fov_cfg["iron_fov"]
                            )
                            if need_fov:
                                res, _ferr = self.fov_ctrl.apply_live(fov_cfg, force_rescan=(live_f is None))
                                if res is not None and not self._closed:
                                    self.root.after(0, lambda r=res: self.set_toast(f"✓ 已自动应用 FOV（世界 {r['world_fov']} / 武器 {r['weapon_fov']}）"))

                    if tick % 2 == 0 and self.save_dir:
                        added = self.journal.sync_from_save(
                            self.save_dir,
                            live_pos=pos,
                            current_reserve_id=self.current_reserve.reserve_id,
                        )
                        if not self._closed:
                            self.root.after(0, self._sync_live_clock)
                        if added > 0 and not self._closed:
                            self.root.after(0, self._refresh_after_journal_change)
                except Exception:
                    pass
                tick += 1
                time.sleep(1.0)

        threading.Thread(target=loop, daemon=True).start()

    def _update_player_state(self, pos: tuple[float, float] | None, err: str | None):
        if self._closed:
            return
        self.player_world_pos = pos
        if pos is not None:
            self.live_badge.configure(text=f"● 已连接 · X:{pos[0]:.0f} Z:{pos[1]:.0f}", fg="#62e88a")
        else:
            self.live_badge.configure(text=f"● {err or '未连接游戏'}", fg=TEXT_SUB)

    # ------------------------------------------------------------------ Console Show/Hide & Modals
    def _hide_console(self):
        if self._closed or not self._visible:
            return
        self._fur_hover.hide_now()
        self._visible = False
        self.root.attributes("-topmost", False)
        self.root.withdraw()
        if self.hotkey_mgr:
            self.hotkey_mgr.return_focus_to_game()

    def _hide_on_desktop_switch(self):
        """Called automatically when user Alt-Tabs from game/console to Desktop or another app."""
        if self._closed or not self._visible:
            return
        self._fur_hover.hide_now()
        self._visible = False
        self.root.attributes("-topmost", False)
        self.root.withdraw()

    def _start_bino_poll(self):
        if self._closed:
            return
        try:
            if self.bino_ctrl:
                self.bino_ctrl.poll()
        except Exception:
            pass
        self._bino_poll_job = self.root.after(25, self._start_bino_poll)

    def _show_console(self):
        if self._closed:
            return
        if self.bino_ctrl:
            self.bino_ctrl.release()
        self._visible = True
        if self.hotkey_mgr:
            self.hotkey_mgr.bring_console_front(self.root)
        else:
            self.root.deiconify()
            self.root.lift()
        self._render_map()

    def _toggle_visibility(self):
        if self._closed:
            return
        if self._visible:
            self._hide_console()
        else:
            self._show_console()

    def _open_settings(self):
        self._fur_hover.hide_now()
        SettingsModal(self)

    def _open_journal_modal(self):
        self._fur_hover.hide_now()
        HarvestJournalModal(self)

    def _on_close(self):
        self._finish_lake_brush()
        self._cancel_map_click()
        self._closed = True
        if self._detail_job is not None:
            self.root.after_cancel(self._detail_job)
        self._detail_tiles.close()
        if self._drink_job is not None:
            self.root.after_cancel(self._drink_job)
        self._drink_executor.shutdown(wait=False, cancel_futures=True)
        self._fur_hover.hide_now()
        if self._bino_poll_job is not None:
            try:
                self.root.after_cancel(self._bino_poll_job)
            except Exception:
                pass
            self._bino_poll_job = None
        if self.bino_ctrl:
            self.bino_ctrl.release()
        if self.hotkey_mgr:
            self.hotkey_mgr.close()
        self.root.destroy()


def _run_window(instance: single_instance.SingleInstance | None):
    root = tk.Tk()
    app = COTWNotebookApp(root)
    if instance is not None:
        def check_activation():
            root.after(150, check_activation)
            if instance.take_activation_request():
                app._show_console()

        root.after(0, check_activation)
    root.mainloop()


def main():
    if sys.platform != "win32":
        _run_window(None)
        return
    instance = single_instance.SingleInstance.acquire()
    if instance is None:
        return
    try:
        _run_window(instance)
    finally:
        instance.close()
