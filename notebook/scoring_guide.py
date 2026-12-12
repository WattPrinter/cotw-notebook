"""Interactive, read-only walkthrough of the ordinary population model."""
import json
import math
import sqlite3
import tkinter as tk
from datetime import datetime

from . import male_trend as model, paths

GREAT = json.loads((paths.package_data_dir() / "great_one_profiles.json").read_text("utf8"))
BG, CARD, GRAPH = "#101315", "#232321", "#171b1e"
TEXT, DIM, GOLD, BLUE, PURPLE = "#fff6e3", "#c5c6bf", "#ffcb62", "#76e3ef", "#d9a1ff"
FONT = "Microsoft YaHei UI"


def clip(value):
    return min(1., max(0., value))


def example(pair, gender, mean, z, offset):
    """offset is a fraction of the configured maximum scoring variation."""
    spec = pair[model.SEX[gender]]
    lo, hi, bias = spec["weight"]
    a, b = spec["score"]
    mid = (lo + hi) / 2
    center = mid + bias
    mu = model.sampling_mu(mean, spec["weight"])
    sigma = (hi-lo)*.15
    raw = mu + sigma*z
    kg = min(hi, max(lo, raw))
    u = (kg-lo)/(hi-lo)
    e = spec["variation"] * offset
    v = clip(u + e)
    score = a + (b-a)*v
    lower = min(pair["male"]["score"][0], pair["female"]["score"][0]) or pair["male"]["score"][0]
    upper = max(pair["male"]["score"][1], pair["female"]["score"][1])
    q = (score-lower)/(upper-lower) if b > 0 else None
    return mid, center, mu, sigma, raw, kg, u, e, v, score, lower, upper, q


class ScoringGuide(tk.Toplevel):
    def __init__(self, parent, tracker, species):
        super().__init__(parent)
        self.title(f"评分机制  ·  {species.zh_name}")
        self.configure(bg=BG)
        self.transient(parent)
        width = min(1040, self.winfo_screenwidth()-32)
        height = min(848, self.winfo_screenheight()-95)
        self.geometry(f"{width}x{height}+{max(0,(self.winfo_screenwidth()-width)//2)}+{max(0,(self.winfo_screenheight()-height)//2-15)}")
        self.minsize(min(850,width), min(480,height))
        self.bind("<Escape>", lambda _: self.destroy())
        self.gender = tracker.gender
        self.pair = model.profile(tracker.context[1], species.code)
        if not self.pair:
            tk.Label(self, text="该物种暂无评分参数", fg=TEXT, bg=BG).pack(pady=60)
            return
        key = model.TYPES.get((tracker.context[1],species.code), model.DATA["species"].get(species.code))
        self.great = GREAT.get(key)
        self.samples = {}
        start, end = model.period(tracker.date or datetime.now(), tracker.mode)
        for g in model.SEX:
            try:
                rows = model.series(tracker.db, tracker.context, species.code, start, end, tracker.mode, g)
            except sqlite3.Error:
                rows = []
            self.samples[g] = rows[-1] if rows else None

        head = tk.Frame(self,bg=BG,padx=19,pady=10)
        head.pack(fill="x")
        tk.Label(head,text="评分机制",font=(FONT,-21,"bold"),fg=GOLD,bg=BG).pack(side="left")
        tk.Label(head,text=species.zh_name,font=(FONT,-16,"bold"),fg=TEXT,bg=BG).pack(side="left",padx=14)
        self.source = tk.Label(head,fg=DIM,bg=BG,font=(FONT,-12))
        self.source.pack(side="left")
        self.buttons = {}
        for g, label in ((2,"雌性"),(1,"雄性")):
            btn = tk.Button(head,text=label,command=lambda sex=g:self.select(sex),relief="flat",
                            font=(FONT,-13,"bold"),bd=0,padx=16,pady=5,cursor="hand2")
            btn.pack(side="right",padx=2)
            self.buttons[g] = btn
        tools = tk.Frame(self,bg="#29261e",padx=18,pady=6)
        tools.pack(fill="x")
        self.z = tk.DoubleVar(self,2.5)
        self.jitter = tk.DoubleVar(self,0.)
        self.readout = tk.Label(tools,font=(FONT,-13,"bold"),fg=GOLD,bg="#29261e")
        self.readout.pack(side="right")
        for label,var,extent in (("体重采样 z",self.z,3.5),("评分扰动",self.jitter,1)):
            tk.Label(tools,text=label,fg=TEXT,bg="#29261e",font=(FONT,-12)).pack(side="left")
            tk.Scale(tools,from_=-extent,to=extent,resolution=.05,variable=var,showvalue=False,
                     orient="horizontal",length=142,width=6,sliderlength=15,highlightthickness=0,
                     bg=GOLD,troughcolor="#5c5039",bd=0,activebackground=BLUE,
                     command=lambda _:self.draw()).pack(side="left",padx=(8,18))
        self.page = tk.Canvas(self,bg=BG,highlightthickness=0)
        sb = tk.Scrollbar(self,command=self.page.yview)
        sb.pack(side="right",fill="y")
        self.page.configure(yscrollcommand=sb.set,yscrollincrement=12)
        self.page.pack(fill="both",expand=True)
        self.page.bind("<Configure>",lambda _:self.draw())
        self.bind("<MouseWheel>",lambda e:self.page.yview_scroll(-int(e.delta/120)*5,"units"))
        for key,direction in (("Next",1),("Prior",-1)):
            self.bind("<"+key+">",lambda _,n=direction:self.page.yview_scroll(n,"pages"))
        self.bind("<Home>",lambda _:self.page.yview_moveto(0))
        self.bind("<End>",lambda _:self.page.yview_moveto(1))
        self.select(self.gender)

    def select(self,g):
        self.gender = g
        for index,btn in self.buttons.items():
            btn.configure(bg=GOLD if index==g else CARD, fg=BG if index==g else TEXT)
        self.draw()

    def draw(self):
        c = self.page
        w = c.winfo_width()
        if w<600:
            return
        c.delete("all")
        p, g = self.pair, self.gender
        spec = p[model.SEX[g]]
        lo,hi,bias = spec["weight"]
        a,b = spec["score"]
        j = spec["variation"]
        row = self.samples[g]
        mean = row[2] if row else (lo+hi)/2+bias
        self.source.configure(text=(f"{row[0]:%Y-%m-%d %H:%M}   ·   {row[1]} 只   ·   均重 {mean:.2f} kg"
                                    if row else "该时段无快照，按初始均重演示"))
        z = self.z.get()
        mid,center,mu,sigma,raw,kg,u,e,v,score,L,H,q = example(p,g,mean,z,self.jitter.get())
        m = (mu-lo)/(hi-lo)
        ref = (center-lo)/(hi-lo)
        line = model.diamond_line(p)
        prob = model.diamond_probability(m,p,g)
        orig = model.diamond_probability(ref,p,g)
        ratio,stage,_ = model.hm_stage(prob,orig)
        result = "无普通评分" if q is None else ("达到钻石线" if q>=.9 else "未达钻石线")
        self.readout.configure(text=f"z {z:+.2f}    ε {e:+.3f}    {kg:.2f} kg   ·   {result}")
        split = int(w*.41)
        def text(x,y,value,color=DIM,size=13,bold=False,anchor="nw",**kw):
            return c.create_text(x,y,text=value,fill=color,font=(FONT,-size,"bold" if bold else "normal"),
                                 anchor=anchor,**kw)
        text(21,13,"拖动上方滑块，跟踪同一次模拟采样。图中金点代表示例值，虚线代表参照值。滑块不会改变存档或种群概率。",DIM,13)
        y = 47
        def section(title,formula,body,caption,xlabel,fn,point=None,mark=None,extra=None,color=BLUE):
            nonlocal y
            card = c.create_rectangle(14,y,w-14,y+200,fill=CARD,outline="#393732")
            text(split+16,y+14,title,TEXT,17,True,tags="heading")
            form = text(split+16,y+48,formula,color,14,True,width=w-split-48)
            note = text(split+16,c.bbox(form)[3]+10,body,DIM,13,width=w-split-48)
            h = max(198,c.bbox(note)[3]-y+18)
            c.coords(card,14,y,w-14,y+h)
            c.create_rectangle(24,y+10,split-5,y+h-10,fill=GRAPH,outline="")
            text(37,y+19,caption,color,12,True)
            x0,x1,top,bot = 88,split-29,y+53,y+h-49
            def xy(x,f):
                return x0+(x1-x0)*x,bot-(bot-top)*f
            for f in (0,.5,1):
                c.create_line(*xy(0,f),*xy(1,f),fill="#454744" if f==0 else "#303637")
            c.create_line(*xy(0,0),*xy(0,1),fill="#454744")
            ticks = ("1", "0")
            if title.startswith("05"):
                ticks = (f"{b:.2f}",f"{a:.2f}")
            elif title.startswith("07"):
                ticks = (model.percent(peak),"0%")
            elif title.startswith("08"):
                ticks = ("命中","未命中")
            for ytick,value in zip((top,bot),ticks):
                text(x0-7,ytick,value,DIM,10,False,"e")
            def path(func,tint,dash=()):
                coords=[xy(i/160,clip(func(i/160))) for i in range(161)]
                c.create_line(coords,fill=tint,width=2,dash=dash)
            if extra:
                path(extra,"#b8b2a1",(4,4))
            if mark is not None:
                c.create_line(*xy(mark,0),*xy(mark,1),fill=GOLD,dash=(3,4))
            if title.startswith("08"):
                c.create_rectangle(*xy(.95,1),*xy(1,0),fill="#634885",outline="")
                c.create_line(*xy(0,0),*xy(.95,0),*xy(.95,1),*xy(1,1),fill=color,width=2)
            else:
                path(fn,color)
            if point is not None:
                px,py=xy(clip(point),clip(fn(clip(point))))
                c.create_line(px,py,px,bot,fill=GOLD,dash=(2,3))
                c.create_oval(px-5,py-5,px+5,py+5,fill=GOLD,outline=GRAPH)
            for x,label,anchor in ((x0,xlabel[0],"w"),((x0+x1)/2,xlabel[1],"center"),(x1,xlabel[2],"e")):
                text(x,bot+18,label,DIM,11,False,anchor)
            y += h+12

        weights = (f"{lo:g}","体重 / kg",f"{hi:g}")
        unit = ("0","归一化体重","1")
        def bell(x,avg):
            return math.exp(-.5*((x-avg)/.15)**2)
        section("01   初始均值","M = (Wmin + Wmax) / 2",
                f"只取当前性别普通个体的体重界值。\n({lo:g} + {hi:g}) / 2 = {mid:.2f} kg。\n这是配置区间中点。本例的同性平均体重为 {mean:.2f} kg。",
                f"相对密度  ·  中点 {mid:.2f} kg",weights,lambda x:bell(x,.5),.5)
        section("02   偏置 bias 与种群反馈","C = M + bias      μ = C + k × (C − W̄)",
                f"bias = {bias:g} kg，初始中心 C = {center:.2f} kg。原版反馈分支取 k = 1。\n"
                f"μ = {center:.2f} + ({center:.2f} − {mean:.2f}) = {mu:.2f} kg。\nW̄ 是当前同性均重。保留较轻个体使 W̄ 下降，采样中心随之上移。图中灰线为初始分布。",
                f"采样中心 μ  ·  归一化 {m:.3f}",weights,lambda x:bell(x,m),m,ref,lambda x:bell(x,ref))
        section("03   高斯采样与体重边界","σ = 0.15 × (Wmax − Wmin)      W = 限幅(μ + σz)",
                f"z 为标准正态随机数，本次演示取 {z:+.2f}。σ = {sigma:.2f} kg。\n"
                f"原始体重 {raw:.2f} kg，限制在 [{lo:g}, {hi:g}] 后为 {kg:.2f} kg。曲线画的是限幅前的相对概率密度。",
                "相对概率密度  ·  标准正态",("−3.5","标准分数 z","+3.5"),lambda x:math.exp(-.5*(7*x-3.5)**2),(z+3.5)/7,.5)
        section("04   第一次归一化 · 同性体重","u = (W − Wmin) / (Wmax − Wmin)",
                f"u = ({kg:.2f} − {lo:g}) / ({hi:g} − {lo:g}) = {u:.4f}。\n"
                "把当前性别的体重区间压到 0 至 1。这里的 0.90 只表示体重所在的位置，钻石判定要等到评分换算后。",
                f"体重位置 u = {u:.4f}",weights,lambda x:x,u)
        section("05   评分扰动与线性映射","v = 限幅(u + ε, 0, 1)      S = A + (B − A) × v",
                (f"同性评分范围 [{a:.3f}, {b:.3f}]。扰动 ε 在 ±{j:.3f} 内，本次为 {e:+.3f}。\n"
                 f"v = {v:.4f}，评分 S = {score:.3f}。先加扰动再限幅，最后映射到评分。灰线为无扰动结果。"
                 if b>0 else "该性别没有有效普通评分区间，体重仍可采样，但普通评分为零。"),
                f"普通评分 S = {score:.3f}",unit,lambda x:clip(x+e) if b>0 else 0,u,extra=lambda x:x if b>0 else 0)
        section("06   第二次归一化 · 物种评分","Q = (S − L) / (H − L)      钻石线 D = L + 0.90 × (H − L)",
                f"L = {L:.3f}，H = {H:.3f}，D = {line:.3f}。取公母普通评分的配置端点，下限取较小值，若为零则回退到雄性下限。上限取较大值。\n"
                + (f"Q = {q:.4f}，{result}。雌雄数量比例不会改变这条线。" if q is not None else "该性别不进行普通钻石判定。"),
                "物种评分位置 Q  ·  虚线为钻石线",(f"{L:.2f}","普通评分",f"{H:.2f}"),lambda x:x,q,.9)
        start_mu, end_mu = min(.2,m-.04), max(.8,m+.04)
        peak = model.diamond_probability(end_mu,p,g)
        section("07   养猎如何影响出钻率","P = Pr(Q ≥ 0.90)      HM = P当前 / P初始",
                f"按均匀评分扰动估算，初始 {model.percent(orig)}，当前 {model.percent(prob)}，极端扰动范围 {model.interval(m,p,g)}。\n"
                + (f"HM = {ratio:.2f}×，{stage}（经验分级）。" if ratio is not None else "初始概率为零，倍率无定义。")
                + "曲线显示不同采样中心的普通达线概率，未计入 G1 转换或收获降级。",
                f"普通达线概率  ·  当前 {model.percent(prob)}",
                (f"{start_mu:.2f}","归一化 μ",f"{end_mu:.2f}"),lambda x:model.diamond_probability(start_mu+(end_mu-start_mu)*x,p,g)/(peak or 1),
                (m-start_mu)/(end_mu-start_mu),(ref-start_mu)/(end_mu-start_mu))
        special = self.great and self.great.get(model.SEX[g])
        detail = (f"本物种所选性别的 G1 配置为 {special[0]:g}–{special[1]:g} kg、评分 {special[2]:.2f}–{special[3]:.2f}。配置行本身不能证明该性别可生成 G1。"
                  if special else "本版本物种表未找到对应的 G1 分布，不能套用 5%。")
        section("08   G1 · 资格、数量限制与二次抽取","通过全部前置检查后，随机数 R ≥ 0.95 才进入 G1 分支",
                "普通评分归一化达到 0.90，还需物种支持、相关数量未达上限。部分生成路径还要检查所属群体。满足条件后，原版参数给出约 5% 的条件机会，命中后使用独立分布重新生成。\n"
                +detail+"\n不能直接用面板出钻率乘 5% 预测实际 G1 率。",
                "已具备资格时  ·  随机数判定",("0","R ≥ 0.95","1"),lambda x:1 if x>=.95 else 0,None,.95,color=PURPLE)
        text(20,y+4,"依据本机原版动物评分表与生成分支整理  ·  参数随游戏版本或模组而变  ·  计算使用未舍入值",DIM,12)
        c.configure(scrollregion=(0,0,w,y+45))
