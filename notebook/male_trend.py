"""Sex-specific population snapshots and stock diamond score probabilities."""
from __future__ import annotations

from contextlib import closing
import json
import math
import sqlite3
import tkinter as tk
from datetime import datetime, timedelta
from statistics import fmean

from . import drink_zones, paths, species_db

# Extracted from global_animal_types.blo (ordinary scoring only) and reserve_N.bin.
DATA = json.loads((paths.package_data_dir() / "scoring_profiles.json").read_text(encoding="utf-8"))
PROFILES = DATA["profiles"]
SEX = {1: "male", 2: "female"}
TABLES = {1: "samples", 2: "female_samples"}  # Preserve earlier versions' male history.
POPULATIONS = {int(i): {int(k): code for k, (code, _) in reserve.items()}
               for i, reserve in DATA["reserves"].items()}
TYPES = {(int(i), code): name for i, reserve in DATA["reserves"].items()
         for code, name in reserve.values()}


def profile(reserve, code):
    return PROFILES.get(TYPES.get((reserve, code), DATA["species"].get(code)))


def diamond_line(pair):
    low, high = pair["male"]["score"]
    f_low, f_high = pair["female"]["score"]
    # RVA 0x8771AB: a zero minimum falls back to the male minimum.
    minimum = min(low, f_low) or low
    return minimum + .9 * (max(high, f_high) - minimum)


def diamond_range(mu, pair, gender):
    """Bounds for a normal respawn meeting the score threshold before G1 selection."""
    settings = pair[SEX[gender]]
    low, high = settings["score"]
    line = diamond_line(pair)
    if high <= 0 or high < line:
        return 0., 0.
    if low >= line:
        return 1., 1.
    target = (line - low) / (high - low)
    jitter = settings["variation"]

    def tail(x):
        # Weight is clamped before jitter. The atoms at 0 and 1 matter here.
        if x > 1:
            return 0.
        if x <= 0:
            return 1.
        return .5 * math.erfc((x - mu) / (.15 * math.sqrt(2)))

    return tail(target + jitter), tail(target - jitter)


def diamond_probability(mu, pair, gender):
    """Average the clamped Gaussian tail assuming uniform score variation."""
    worst, best = diamond_range(mu, pair, gender)
    if worst == best:
        return worst
    settings = pair[SEX[gender]]
    a, b = settings["score"]
    target = (diamond_line(pair) - a) / (b - a)
    jitter = settings["variation"]

    def primitive(x):
        z = (x - mu) / .15
        return (x - mu) * .5 * math.erfc(z / math.sqrt(2)) - .15 * math.exp(-.5*z*z) / math.sqrt(2*math.pi)

    start, end = target - jitter, target + jitter
    area = max(0., -start) + primitive(min(1., end)) - primitive(max(0., start))
    return min(best, max(worst, area / (2 * jitter)))


def percent(p):
    if p == 0 or p == 1:
        return f"{p:.0%}"
    if p < .000005:
        return "<0.001%"
    if p >= .999995:
        return ">99.999%"
    return f"{p:.3%}"


def interval(mu, pair, gender):
    a, b = map(percent, diamond_range(mu, pair, gender))
    return a if a == b else f"{a} – {b}"


# Stock animal_settings.bin, RTPC property 0x477C93BD. In the feedback
# branch (RVA 0x882E18..0x882E3F) the correction precedes the normal draw.
FEEDBACK = 1.0


def sampling_mu(mean, bounds, feedback=FEEDBACK):
    low, high, bias = bounds
    center = low + (high - low) * 0.5 + bias
    return center + (center - mean) * feedback


def normalized(mean, bounds):
    low, high, _ = bounds
    return (sampling_mu(mean, bounds) - low) / (high - low)


def estimated_levels(weights, pair, maximum):
    """Approximate ordinary levels by nearest position in the species weight range."""
    low = min(pair[k]["weight"][0] for k in SEX.values())
    high = max(pair[k]["weight"][1] for k in SEX.values())
    counts = [0] * maximum
    for kg in weights:
        fraction = min(1., max(0., (kg - low) / (high - low)))
        counts[int(.5 + fraction * (maximum - 1))] += 1
    return counts


def summarize(document, reserve, levels=None):
    codes = POPULATIONS.get(reserve, {})
    weights = {}
    for pop in document["Populations"]:
        code = codes.get(pop["NameHashId"])
        if code is None:
            continue
        for group in pop["Groups"]:
            for animal in group["Animals"]:
                w = animal.get("Weight")
                gender = animal.get("Gender")
                if gender in SEX and type(w) in (float, int) and math.isfinite(w) and w > 0:
                    weights.setdefault((gender, code), []).append(w)
    if levels is not None:
        maxima = {sp.code: sp.max_difficulty for sp in species_db.all_species()}
        for (gender, code), ws in weights.items():
            pair = profile(reserve, code)
            if code in maxima and pair:
                levels[gender, code] = estimated_levels(ws, pair, maxima[code])
    return {code: (len(ws), fmean(ws)) for code, ws in weights.items()}


def capture(db, context, previous):
    folder, reserve = context
    file = folder / f"animal_population_{reserve}"
    stamp = drink_zones._stamp(file)
    if previous == (context, stamp):
        return previous
    levels = {}
    rows = summarize(drink_zones._document(file), reserve, levels)
    if drink_zones._stamp(file) != stamp:
        raise OSError("population changed during read")
    if not rows:
        raise ValueError("no matching population")
    with closing(sqlite3.connect(db)) as con, con:
        con.execute("""CREATE TABLE IF NOT EXISTS level_counts (
            account TEXT, reserve INTEGER, species TEXT, gender INTEGER, modified INTEGER,
            bins TEXT, PRIMARY KEY(account,reserve,species,gender,modified))""")
        con.executemany("INSERT OR REPLACE INTO level_counts VALUES(?,?,?,?,?,?)",
                        [(str(folder), reserve, code, gender, stamp[-1], json.dumps(bins))
                         for (gender, code), bins in levels.items()])
        for gender, table in TABLES.items():
            con.execute(f"""CREATE TABLE IF NOT EXISTS {table} (
                account TEXT, reserve INTEGER, species TEXT, modified INTEGER,
                count INTEGER, kg REAL, PRIMARY KEY(account,reserve,species,modified))""")
            con.executemany(f"INSERT OR REPLACE INTO {table} VALUES(?,?,?,?,?,?)",
                            [(str(folder), reserve, code, stamp[-1], count, kg)
                             for (sex, code), (count, kg) in rows.items() if sex == gender])
    return context, stamp


def period(date, mode, shift=0):
    start = datetime(date.year, date.month, date.day)
    if mode == "日":
        start += timedelta(days=shift)
        return start, start + timedelta(days=1)
    if mode == "月":
        year, month = divmod(date.year * 12 + date.month - 1 + shift, 12)
        return datetime(year, month + 1, 1), datetime(year + (month == 11), (month+1)%12 + 1, 1)
    year = date.year + shift
    return datetime(year, 1, 1), datetime(year + 1, 1, 1)


def series(db, context, code, start, end, mode, gender=1, counts=None):
    if not db.exists() or not context[0]:
        return []
    with closing(sqlite3.connect(db, timeout=0.15)) as con:
        table = TABLES[gender]
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            return []
        bounds = profile(context[1], code)[SEX[gender]]["weight"]
        rows = con.execute(f"""SELECT modified,count,kg FROM {table}
           WHERE account=? AND reserve=? AND species=? AND modified>=? AND modified<?
           ORDER BY modified""", (str(context[0]), context[1], code,
                                  int(start.timestamp())*10**9, int(end.timestamp())*10**9))
        # Last snapshot per minute / day / month avoids overweighting frequent autosaves.
        points = {}
        for ns, count, kg in rows:
            date = datetime.fromtimestamp(ns / 1e9)
            key = date.strftime({"日":"%Y%m%d%H%M", "月":"%Y%m%d", "年":"%Y%m"}[mode])
            points[key] = date, count, kg, normalized(kg, bounds)
        if points and counts is not None and con.execute(
                "SELECT 1 FROM sqlite_master WHERE name='level_counts'").fetchone():
            result = con.execute("""SELECT bins FROM level_counts WHERE account=? AND reserve=?
                AND species=? AND gender=? AND modified=?""",
                (str(context[0]), context[1], code, gender, ns)).fetchone()
            if result:
                counts.extend(json.loads(result[0]))
    return list(points.values())


BG, PANEL, GOLD, WHITE, MUTED, BLUE = "#211a0f", "#372b19", "#f2c14e", "#fff4df", "#efdfbf", "#7fe7ff"


def hm_stage(prob, initial):
    if initial <= 0:
        return None, "初始概率为零", MUTED
    ratio = prob / initial
    for limit, name, color in (
        (.8, "逆向养猎", "#ff8c83"), (1.2, "自然种群", WHITE),
        (2., "轻度养猎", "#87e5a5"), (3., "中度养猎", "#66c1ff"),
        (5., "深度养猎", "#d399ff"), (math.inf, "极限养猎", "#ffda64"),
    ):
        if ratio < limit:
            return ratio, name, color


class Tracker:
    def __init__(self, db):
        self.db = db
        self.c = self.pending = self.previous = self.sp = self.tip = None
        self.flame_job = self.flame = None
        self.points = []
        self.period_start = None
        self.follow_latest = True
        self.message = "正在读取种群…"
        self.gender = 1
        self.mode = "日"
        self.date = None
        self.context = None

    def poll(self, executor, context):
        if self.pending:
            if not self.pending.done():
                return 100
            old = self.previous, self.message
            try:
                self.previous = self.pending.result()
                self.message = ""
            except FileNotFoundError:
                self.previous = None
                self.message = "未找到种群存档"
            except Exception:
                self.previous = None
                self.message = "读取或记录失败，稍后重试"
            self.pending = None
            if self.c and (old != (self.previous, self.message) or self.context != context
                           or (not self.date and self.period_start != period(datetime.now(), self.mode)[0])):
                self.context = context
                if self.follow_latest:
                    self.date = None
                self.draw()
            if self.request == context:
                return 900
        if not context[0]:
            self.message = "请先选择存档"
            if self.c:
                self.context = context
                self.draw()
            return 5000
        self.request = context
        self.pending = executor.submit(capture, self.db, context, self.previous)
        return 100

    def mount(self, parent):
        self.c = tk.Canvas(parent, bg="#131415", height=310, highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Configure>", lambda _: self.draw())
        self.c.bind("<Motion>", self.hover)
        self.c.bind("<Leave>", self.clear_hover)
        self.c.bind("<Unmap>", self._hide)
        self.c.bind("<Map>", lambda _: self._animate())

    def _hide(self, event=None):
        self.clear_hover()
        self._stop_flame()

    def _stop_flame(self):
        if self.flame_job is not None:
            self.c.after_cancel(self.flame_job)
            self.flame_job = None

    def _animate(self):
        if self.flame_job is not None or not self.flame or not self.c.winfo_ismapped():
            return
        import time
        t = time.monotonic() * 4
        layers, left, right = self.flame
        for i, item in enumerate(layers):
            pts = [left, 66]
            for j in range(41):
                u = j/40
                phase = t + i*.6 + u*37
                wave = .5 + .24*math.sin(phase) + .16*math.cos(2.4*phase+t) + .1*math.sin(66*u-t)
                height = (7 + 29*wave) * (.97-.26*i) * min(1.,u*9,(1-u)*9)
                pts.extend([left+(right-left)*u+height*.09*math.sin(phase), 66-height])
            self.c.coords(item, *pts, right, 66)
        self.flame_job = self.c.after(85, self._next_frame)

    def _next_frame(self):
        self.flame_job = None
        self._animate()

    def sync(self, context, species):
        if self.follow_latest:
            self.date = None
        self.context, self.sp = context, species
        self.draw()

    def clear_hover(self, event=None):
        if self.tip:
            self.tip.destroy()
            self.tip = None
        self.c.delete("tip")

    def close(self):
        self._hide()

    def change(self, mode, shift=0):
        if shift or mode == self.mode:
            self.follow_latest = False
            self.date = period(self.date or datetime.now(), mode, shift)[0] if shift else None
        self.mode = mode
        if self.date and self.date >= period(datetime.now(), mode)[0]:
            self.date = None
        self.draw()

    def select_gender(self, gender):
        self.gender = gender
        self.draw()

    def latest(self):
        if not self.db.exists() or not self.sp:
            return
        try:
            with closing(sqlite3.connect(self.db, timeout=.15)) as con:
                last = con.execute(f"SELECT max(modified) FROM {TABLES[self.gender]} WHERE account=? AND reserve=? AND species=?",
                                   (str(self.context[0]), self.context[1], self.sp.code)).fetchone()[0]
        except sqlite3.Error:
            return
        if last:
            self.date = datetime.fromtimestamp(last/1e9)
            if period(self.date, self.mode) == period(datetime.now(), self.mode):
                self.date = None
            self.draw()

    def draw(self):
        c = self.c
        self.clear_hover()
        self._stop_flame()
        self.flame = None
        c.delete("all")
        self.points = []
        w, h = c.winfo_width(), c.winfo_height()
        if w < 220 or h < 140:
            return

        def label(x, y, text, color=MUTED, size=11, anchor="w", bold=False):
            c.create_text(x, y, text=text, fill=color, anchor=anchor,
                          font=("Microsoft YaHei UI", -size, "bold" if bold else "normal"))

        def button(x, y, width, text, command, active=False):
            tag = f"choice{x}_{y}"
            c.create_rectangle(x, y-11, x+width, y+11, fill=GOLD if active else PANEL,
                               outline="", tags=tag)
            ink = BG if active else WHITE
            # Draw the sex symbols at a fixed size, independent of font fallback.
            cx = x + width/2
            if text == "♂":
                c.create_oval(cx-7, y-3, cx+3, y+7, outline=ink, width=2, tags=tag)
                c.create_line(cx+2, y-2, cx+7, y-7, fill=ink, width=2, tags=tag)
                c.create_line(cx+1, y-7, cx+7, y-7, cx+7, y-1, fill=ink, width=2, tags=tag)
            elif text == "♀":
                c.create_oval(cx-5, y-8, cx+5, y+2, outline=ink, width=2, tags=tag)
                c.create_line(cx, y+2, cx, y+9, fill=ink, width=2, tags=tag)
                c.create_line(cx-4, y+5, cx+4, y+5, fill=ink, width=2, tags=tag)
            else:
                c.create_text(cx, y, text=text, fill=ink,
                              font=("Microsoft YaHei UI", -12), tags=tag)
            c.tag_bind(tag, "<Button-1>", lambda _: command())

        label(10, 19, "出钻率", WHITE, 14, bold=True)
        c.create_oval(62, 11, 78, 27, outline=MUTED)
        label(70, 19, "?", MUTED, 12, "center")
        for i, name in enumerate(("♂", "♀"), 1):
            button(94+(i-1)*35, 19, 33, name, lambda g=i: self.select_gender(g), self.gender == i)
        for i, mode in enumerate("日月年"):
            button(w-104+32*i, 19, 30, mode, lambda m=mode: self.change(m), mode == self.mode)
        start, end = period(self.date or datetime.now(), self.mode)
        self.period_start = start
        button(w-151, 86, 23, "‹", lambda: self.change(self.mode, -1))
        date_fmt = {"日":"%Y-%m-%d", "月":"%Y-%m", "年":"%Y"}[self.mode]
        button(w-126, 86, 91, start.strftime(date_fmt), lambda: self.change(self.mode))
        if self.date:
            button(w-33, 86, 23, "›", lambda: self.change(self.mode, 1))
        else:
            label(w-22, 86, "›", "#897756", 14, "center")
        self.pair = self.sp and profile(self.context[1], self.sp.code)
        if not self.pair:
            label(w/2, h/2+15, "暂无分布参数", anchor="center")
            return
        self.bounds = self.pair[SEX[self.gender]]["weight"]
        try:
            counts = []
            rows = series(self.db, self.context, self.sp.code, start, end, self.mode, self.gender, counts)
        except sqlite3.Error:
            label(w/2, h/2, "历史记录暂不可用", anchor="center")
            return
        if not rows and self.follow_latest and self.previous and self.previous[0] == self.context:
            saved = datetime.fromtimestamp(self.previous[1][-1] / 1e9)
            if not start <= saved < end:
                self.date = saved
                self.draw()
                return
        if not rows:
            label(10, 47, "—", BLUE, 19)
            label(w/2, h/2+4, self.message or "该时段暂无快照", anchor="center")
            button(w//2-40, h//2+34, 80, "最近记录", self.latest)
            return
        low, high, bias = self.bounds
        ref = .5 + bias/(high-low)
        prob = diamond_probability(rows[-1][3], self.pair, self.gender)
        self.initial = diamond_probability(ref, self.pair, self.gender)
        delta = (prob - self.initial) * 100
        ratio, stage, tint = self.hm = hm_stage(prob, self.initial)
        hot = ratio is not None and ratio >= 2
        if hot:
            colors = (("#143156", "#1a5593", "#328ee6") if ratio < 3 else
                      ("#371b56", "#67309a", "#a24ae0") if ratio < 5 else
                      ("#532607", "#a24b09", "#f59922"))
            layers = [c.create_polygon(0,0,0,0,0,0, fill=color, outline="", smooth=True,
                                       splinesteps=3, tags="hm_fire") for color in colors]
        value = percent(prob)
        if hot:
            c.create_text(11, 51, text=value, anchor="w", fill="#100c19",
                          font=("Microsoft YaHei UI", -30, "bold"))
        label(10, 49, value, tint if hot else BLUE, 30, bold=True)
        if hot:
            self.flame = layers, 5, min(w-137, c.bbox(c.find_all()[-1])[2]+6)
            self._animate()
        color = "#82dda9" if delta > 0 else "#ff998c" if delta < 0 else MUTED
        shift = f"{delta:+.3f}" if abs(delta) >= .0005 else ("+<0.001" if delta > 0 else "−<0.001" if delta < 0 else "0.000")
        label(w-10, 51, f"({shift} 个百分点)", color, 12, "e", True)
        if self.message:
            label(85, 19, "!", GOLD, 13)
        c.create_line(10, 69, w-10, 69, fill="#695537")
        label(10, 86, "采样均值 μ", BLUE, 12, bold=True)
        c.create_line(82, 86, 97, 86, fill=GOLD, dash=(3, 2))
        label(102, 86, "初始", GOLD, 11)
        top = self.plot_top = 112
        bottom = self.plot_bottom = top + max(40, min(h-270, round(h*.32)))
        left, right = 42, w-15
        span = max(1, math.ceil(max(abs(row[3]-ref) for row in rows)*118)) / 100
        c.create_line(left, top, left, bottom, fill="#756141")
        mid = (top+bottom)/2
        for frac in (-1, 0, 1):
            yy = mid-frac*(bottom-top)/2
            label(left-6, yy, f"{ref+frac*span:.2f}", GOLD if not frac else MUTED, 11, "e")
            c.create_line(left, yy, right, yy, fill="#51452e" if frac else GOLD,
                          dash=() if frac else (4, 4), tags="grid" if frac else "baseline")
        for i in range(3):
            dt = start + (end-start)*i/2
            if i == 2:
                dt -= timedelta(seconds=1)
            fmt = {"日":"%H:%M", "月":"%d日", "年":"%m月"}[self.mode]
            label(left+(right-left)*i/2, bottom+14, dt.strftime(fmt), MUTED, 11, ("w","center","e")[i])
        for dt, n, kg, value in rows:
            x = left+(right-left)*(dt-start)/(end-start)
            y = mid-(value-ref)*(bottom-top)/(2*span)
            self.points.append((x, y, dt, n, kg, value))
        if len(rows)>1:
            c.create_line(*[v for p in self.points for v in p[:2]], fill=BLUE, width=2)
        for i, (x, y, *_) in enumerate(self.points):
            r = 4 if i == len(rows)-1 else 2
            c.create_oval(x-r,y-r,x+r,y+r,fill=BLUE,outline=BG)

        base = bottom + 34
        c.create_rectangle(0, base, w, h, fill="#30291e", outline="")
        c.create_line(0, base, w, base, fill="#756141")
        label(10, base+18, "预估等级", WHITE, 12, bold=True)
        label(w-12, base+18, f"共 {rows[-1][1]} 只", MUTED, 12, "e")
        if counts:
            pitch = (h-base-44)/len(counts)
            bar = min(15, pitch*.55)
            peak = max(counts) or 1
            c.create_line(34, base+35, 34, h-5, fill="#877453")
            for index, count in enumerate(reversed(counts)):
                y = base + 35 + pitch*(index+.5)
                label(24, y, str(len(counts)-index), WHITE, 12, "e")
                end = 35 + (w-83)*count/peak
                if count:
                    c.create_rectangle(35, y-bar/2, end, y+bar/2, fill=GOLD if not index else "#62cee3",
                                       outline="", tags="level")
                label(end+5, y, str(count), WHITE if count else "#d4c7b2", 12, "w", bool(count))
        else:
            label(w/2, (base+26+h)/2, "该快照未记录等级分布", MUTED, 11, "center")

    def help(self):
        self.c.delete("tip")
        if self.tip or not self.sp or not self.pair:
            return
        lo, hi, bias = self.bounds
        unit = {"日":"分钟", "月":"天", "年":"月"}[self.mode]
        name = "雄性" if self.gender == 1 else "雌性"
        settings = self.pair[SEX[self.gender]]
        a, b = settings["score"]
        line = diamond_line(self.pair)
        if b <= 0:
            reason = "该性别没有普通奖杯评分，出钻率为 0%。"
        elif b < line:
            reason = f"最高评分 {b:.2f} 低于钻石线 {line:.2f}，出钻率为 0%。"
        else:
            reason = f"评分 {a:.2f}–{b:.2f}，钻石线 {line:.2f}。"
        text = (f"{self.sp.zh_name}  ·  {name}普通补充采样\n"
                f"纵轴按同性体重归一化，0 和 1 对应 {lo:g} 和 {hi:g} kg。\n"
                "蓝线为采样均值，金色虚线为初始均值。\n"
                f"{reason}\n"
                f"按评分扰动 −{settings['variation']:.0%} 和 +{settings['variation']:.0%} 分别计算下限与上限。\n"
                "出钻率按最新点和均匀评分扰动估算，不含 G1 转换或收获降级。\n"
                "偏移为当前出钻率减去初始出钻率，单位为百分点。\n"
                "HM 倍率 = 当前出钻率 ÷ 初始出钻率，分级为经验参考。\n"
                "轻度 ≥ 1.2×，中度 ≥ 2×，深度 ≥ 3×，极限 ≥ 5×。\n"
                "预估等级按物种体重范围线性映射到普通等级后取整。\n"
                "柱长表示所选时段最后一次快照的数量，未单列 G1。\n"
                f"每{unit}取最后一份快照，点日期回到当前。")
        if self.message:
            text += "\n" + self.message
        tip = self.tip = tk.Toplevel(self.c)
        tip.withdraw()
        tip.overrideredirect(True)
        tip.attributes("-topmost", True)
        tk.Label(tip, text=text, justify="left", font=("Microsoft YaHei UI",-12),
                 fg=WHITE, bg=BG, padx=13, pady=10, highlightthickness=1,
                 highlightbackground="#96723b").pack()
        tip.update_idletasks()
        x = self.c.winfo_rootx()-6-tip.winfo_reqwidth()
        y = min(self.c.winfo_rooty()+33, tip.winfo_screenheight()-tip.winfo_reqheight())
        tip.geometry(f"+{max(0,x)}+{max(0,y)}")
        tip.deiconify()

    def hover(self, event):
        c = self.c
        if 58 <= event.x <= 82 and 7 <= event.y <= 31:
            self.help()
            return
        self.clear_hover()
        if self.points and 5 <= event.x <= c.winfo_width()-5 and 33 <= event.y <= 67:
            limits = interval(self.points[-1][-1], self.pair, self.gender)
            ratio, stage, tint = self.hm
            title = f"{stage}    {ratio:.2f}×" if ratio is not None else "HM —  ·  初始概率为零"
            c.create_rectangle(4, 69, c.winfo_width()-4, 124, fill="#18161b", outline=tint, tags="tip")
            c.create_text(12, 84, anchor="w", font=("Microsoft YaHei UI",-14,"bold"),
                          fill=tint, text=title, tags="tip")
            c.create_text(12, 108, anchor="w", font=("Microsoft YaHei UI",-12), fill=WHITE,
                          text=f"初始 {percent(self.initial)}   ·   浮动范围 {limits}", tags="tip")
            return
        if not self.points or not self.plot_top-6 <= event.y <= self.plot_bottom+6:
            return
        x,y,dt,n,kg,v = min(self.points, key=lambda p: (event.x-p[0])**2 + (event.y-p[1])**2)
        if math.hypot(event.x-x, event.y-y) > 18:
            return
        mu = sampling_mu(kg, self.bounds)
        c.create_line(x, self.plot_top, x, self.plot_bottom, fill=BLUE, dash=(2,3), tags="tip")
        c.create_rectangle(3, 2, c.winfo_width()-3, 83, fill=BG, outline="#6c5936", tags="tip")
        c.create_text(12, 42, anchor="w", font=("Microsoft YaHei UI",-12), fill=WHITE, tags="tip",
                      text=f"{dt:%Y-%m-%d %H:%M}   ·   {'公' if self.gender == 1 else '母'} {n} 只   ·   均重 {kg:.2f} kg\n"
                           f"采样 μ  {v:.2f}    ·    {mu:.2f} kg\n"
                           f"◆ 出钻率    {percent(diamond_probability(v, self.pair, self.gender))}")
