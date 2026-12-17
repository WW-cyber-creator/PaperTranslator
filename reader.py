import os
import ctypes
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from itertools import count
from tempfile import TemporaryDirectory
from queue import Empty
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from glossary import load_terms

OUTPUT_FILE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PaperTranslator" / "output-dir.txt"


def last_directory():
    try:
        path = Path(OUTPUT_FILE.read_text(encoding="utf-8").strip())
        if path.is_absolute() and path.is_dir():
            return path
    except (OSError, ValueError):
        pass
    return None


def remember_directory(path):
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUTPUT_FILE.parent) as tmp:
        pending = Path(tmp) / OUTPUT_FILE.name
        pending.write_text(str(path), encoding="utf-8")
        pending.replace(OUTPUT_FILE)

INK = "#192f48"
PAPER = "#faf9f5"
MUTED = "#526579"
RULE = "#c5ccd1"
ACCENT = "#924934"
UI = "Microsoft YaHei UI"
SERIF = "SimSun"


def bookplate(parent, scale):
    """Draw a small open book with curved leaves and a ribbon bookmark."""
    def unit(value):
        return round(value * scale)

    canvas = tk.Canvas(parent, width=unit(134), height=unit(86), bg=PAPER, highlightthickness=0)
    def stroke(points, color=INK, weight=1):
        canvas.create_line(*[unit(v) for v in points], smooth=True, fill=color,
                           width=max(1, unit(weight)), capstyle="round")
    for sign in (-1,1):
        def leaf(y, edge, weight=1, color=INK):
            stroke([67,y+10,67+sign*19,y-2,67+sign*38,y,67+sign*edge,y+4], color, weight)
        for y,edge in [(62,61),(59,58),(56,55),(10,55)]:
            leaf(y,edge,1.3)
        for offset, start, end in [(55,14,60),(58,18,63),(61,23,66)]:
            stroke([67+sign*offset,start,67+sign*offset,end])
        for y in range(20,51,5):
            stroke([67+sign*7,y+6,67+sign*25,y-1,67+sign*46,y+2], "#8795a1", .7)
    stroke([67,20,67,66], INK, 1.5)
    canvas.create_polygon(*[unit(v) for v in (85,13,93,11,93,78,89,73,85,79)],fill=ACCENT)
    return canvas


def export_translation(source, progress, cancelled, engine, directory):
    from engine import convert, Cancelled
    with TemporaryDirectory(dir=directory, prefix=".duiye-") as staging:
        ready = Path(staging) / "译本.pdf"
        skipped = convert(source, ready, progress, cancelled, engine=engine)
        for number in count(1):
            if cancelled():
                raise Cancelled()
            suffix = "" if number == 1 else f" ({number})"
            target = directory / f"{source.stem}_中英对照{suffix}.pdf"
            try:
                # Windows rename publishes the finished file only if the name is free.
                ready.rename(target)
            except FileExistsError:
                continue
            return target, skipped


def init_worker(events, stop):
    global worker_events, worker_stop, worker_model
    worker_events, worker_stop = events, stop
    worker_model = None


def translate_file(index, source, directory):
    global worker_model
    from engine import Translator, Cancelled
    if worker_stop.is_set():
        return None
    worker_events.put((index, "正在准备翻译", 0))
    if worker_model is None:
        worker_model = Translator()
    else:
        worker_model.set_terms(load_terms())

    def progress(page, total, message):
        worker_events.put((index, message, page / total))

    try:
        return export_translation(source, progress, worker_stop.is_set, worker_model, directory)
    except Cancelled:
        return None


def enable_dpi_awareness():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


class Reader:
    def __init__(self, root):
        self.root = root
        self.busy = self.closing = False
        self.jobs = {}
        self.output_dir = last_directory()
        root.title("论文英译中")
        root.configure(bg=PAPER)
        scale = root.winfo_fpixels("1i") / 96
        def px(value):
            return round(value * scale)

        width = min(px(860), int(root.winfo_screenwidth()*.92))
        height = min(px(590), int(root.winfo_screenheight()*.85))
        root.geometry(f"{width}x{height}")
        root.minsize(min(px(640),width), min(px(470),height))
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame",background=PAPER)
        style.configure("TLabel",background=PAPER,foreground=INK,font=(UI,10))
        style.configure("Muted.TLabel",foreground=MUTED,font=(UI,10))
        style.configure("Go.TButton",background=INK,foreground="white",font=(UI,11,"bold"),
                        padding=(px(19),px(9)),borderwidth=0,focuscolor="#aab6c2")
        style.map("Go.TButton",background=[("disabled","#8895a3"),("active","#304e6c")])
        style.configure("Directory.TButton", background=ACCENT, foreground="white",
                        font=(UI, 10, "bold"), padding=(px(15), px(8)), borderwidth=0,
                        focuscolor="#e4b7a4")
        style.map("Directory.TButton", background=[("pressed", "#6f3325"), ("active", "#aa563e")])
        style.configure("Link.TButton",background=PAPER,foreground=INK,font=(UI,10),
                        padding=(px(8),px(5)),borderwidth=0,focuscolor=RULE)
        style.map("Link.TButton",background=[("active","#e6ebee")],foreground=[("disabled",MUTED)])
        style.configure("Treeview",background=PAPER,fieldbackground=PAPER,foreground=INK,
                        rowheight=px(40),borderwidth=0,font=(UI,10))
        style.layout("Treeview",[("Treeview.treearea",{"sticky":"nswe"})])
        style.configure("Treeview.Heading",background="#e9edf0",foreground=INK,
                        padding=(px(10),px(8)),borderwidth=0,font=(UI,10,"bold"))
        style.map("Treeview.Heading",background=[("active","#e9edf0")])
        style.map("Treeview",background=[("selected","#d7e3ed")],foreground=[("selected",INK)])
        style.configure("Bar.Horizontal.TProgressbar",troughcolor="#dfe4e7",background=INK,
                        borderwidth=0,thickness=px(4))

        page = ttk.Frame(root,padding=(px(32),px(22),px(32),px(18)))
        page.pack(fill="both",expand=True)
        tk.Frame(page,bg=INK,height=px(3)).pack(fill="x")
        head = ttk.Frame(page,padding=(0,px(17),0,px(16)))
        head.pack(fill="x")
        ttk.Label(head,text="论文英译中",font=(SERIF,24,"bold")).pack(side="left")
        tk.Frame(head,bg=RULE,width=1,height=px(34)).pack(side="left",padx=px(19))
        ttk.Label(head,text="PDF 文献对照翻译",font=(SERIF,14,"bold"),foreground=MUTED).pack(side="left")
        self.pick = ttk.Button(head,text="选择PDF",style="Go.TButton",command=self.choose)
        self.pick.pack(side="right")
        tk.Frame(page,bg=INK,height=1).pack(fill="x")

        directory_bar = tk.Frame(page, bg="#e6edf3", highlightbackground="#c1ced9", highlightthickness=1)
        directory_bar.pack(fill="x", pady=(px(14), px(16)))
        tk.Frame(directory_bar, bg=INK, width=px(4)).pack(side="left", fill="y")
        destination = tk.Frame(directory_bar, bg="#e6edf3", padx=px(14), pady=px(11))
        destination.pack(fill="x", expand=True)
        self.location_button = ttk.Button(destination, text="选择保存位置", style="Directory.TButton",
                                          command=self.choose_directory, cursor="hand2")
        self.location_button.pack(side="right", padx=(px(12), 0))
        tk.Label(destination, text="译文目录", bg="#e6edf3", fg=INK,
                 font=(UI, 10, "bold")).pack(side="left", padx=(0, px(12)))
        self.location = tk.StringVar(value=str(self.output_dir or ""))
        path_field = tk.Frame(destination, bg="white", highlightbackground="#b6c6d4", highlightthickness=1)
        path_field.pack(side="left", fill="x", expand=True)
        self.path_entry = tk.Entry(path_field, textvariable=self.location, state="readonly",
                                   readonlybackground="white", relief="flat", highlightthickness=0,
                                   font=(UI, 10), fg=INK)
        self.path_entry.pack(fill="x", padx=px(9), pady=px(6))

        foot = ttk.Frame(page)
        foot.pack(side="bottom",fill="x")
        self.progress = ttk.Progressbar(foot,style="Bar.Horizontal.TProgressbar",mode="determinate")
        self.progress.pack(fill="x",pady=(0,px(10)))
        self.status = tk.StringVar(value="本机离线翻译")
        ttk.Label(foot,textvariable=self.status,style="Muted.TLabel").pack(side="left")
        self.stop = ttk.Button(foot,text="取消翻译",style="Link.TButton",command=self.cancel)
        self.concurrency = ttk.Label(foot,text="最多同时翻译 2 份",style="Muted.TLabel")
        self.concurrency.pack(side="right")

        table = ttk.Frame(page)
        table.pack(fill="both",expand=True)
        self.files = ttk.Treeview(table,columns=("file","state"),show="headings",height=5)
        self.files.heading("file",text="英文文献",anchor="w")
        self.files.heading("state",text="翻译进度",anchor="w")
        self.files.column("file",width=px(320),anchor="w")
        self.files.column("state",width=px(320),anchor="w")
        scroll = ttk.Scrollbar(table,command=self.files.yview)
        def update_scroll(first,last):
            scroll.set(first,last)
            if float(first)>0 or float(last)<1:
                scroll.grid(row=0,column=1,sticky="ns")
            else:
                scroll.grid_remove()
        self.files.configure(yscrollcommand=update_scroll)
        table.rowconfigure(0,weight=1)
        table.columnconfigure(0,weight=1)
        self.files.grid(row=0,column=0,sticky="nsew")
        self.files.tag_configure("odd",background="#f0f2f3")
        self.empty = ttk.Frame(table)
        self.empty.place(relx=.5,rely=.54,anchor="center")
        bookplate(self.empty,scale).pack()
        ttk.Label(self.empty,text="选择英文 PDF 开始翻译",font=(SERIF,14,"bold")).pack(pady=(px(10),px(5)))
        ttk.Label(self.empty,text="支持多选，翻译过程中也可继续添加",style="Muted.TLabel").pack()
        for widget in self.empty.winfo_children():
            widget.configure(cursor="hand2")
            widget.bind("<Button-1>",lambda event:self.choose())

        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(80, self.poll)

    def choose_directory(self):
        options = {"initialdir": str(self.output_dir)} if self.output_dir else {}
        selected = filedialog.askdirectory(parent=self.root, title="选择译文保存位置",
                                           mustexist=True, **options)
        if not selected:
            return False
        path = Path(selected)
        try:
            with TemporaryDirectory(dir=path, prefix=".write-test-"):
                pass
        except OSError:
            messagebox.showwarning("无法保存", "该目录不可写，请选择其他文件夹。", parent=self.root)
            return False
        try:
            remember_directory(path)
        except OSError:
            messagebox.showwarning("无法记住保存位置", "本次可以使用该目录，但下次启动时可能需要重新选择。", parent=self.root)
        self.output_dir = path
        self.location.set(str(path))
        self.path_entry.xview_moveto(1.0)
        return True

    def choose(self):
        paths = filedialog.askopenfilenames(title="选择一个或多个英文 PDF", filetypes=[("PDF 文档", "*.pdf")])
        if not paths or self.closing or (self.busy and self.cancelled.is_set()):
            return
        if not self.output_dir or not self.output_dir.is_dir():
            self.output_dir = None
            self.location.set("")
            if not self.choose_directory():
                return
        if not self.busy:
            ctx = mp.get_context("spawn")
            self.events = ctx.Queue()
            self.cancelled = ctx.Event()
            try:
                self.pool = ProcessPoolExecutor(max_workers=2, mp_context=ctx,
                                                initializer=init_worker, initargs=(self.events,self.cancelled))
            except Exception as exc:
                self.events.close()
                messagebox.showerror("无法启动翻译", str(exc))
                return
            self.empty.place_forget()
            self.concurrency.pack_forget()
            self.busy = True
            self.fractions = []
            self.saved = self.failed = self.stopped = 0
            self.files.delete(*self.files.get_children())
            self.stop.configure(state="normal")
            self.stop.pack(side="right")

        for source in dict.fromkeys(Path(p) for p in paths):
            index = len(self.fractions)
            self.fractions.append(0.0)
            self.files.insert("", "end", iid=str(index), values=(source.name, "等待中"),
                              tags=("odd",) if index % 2 else ())
            try:
                self.jobs[index] = self.pool.submit(translate_file,index,source,self.output_dir)
            except Exception as exc:
                self.files.set(str(index),"state",f"失败 · {exc}")
                self.fractions[index] = 1
                self.failed += 1
        self.progress.configure(value=sum(self.fractions),maximum=len(self.fractions))
        self.status.set(f"批量翻译 · 共 {len(self.fractions)} 份")

    def cancel(self):
        self.cancelled.set()
        for job in self.jobs.values():
            job.cancel()
        self.pick.configure(state="disabled")
        self.stop.configure(state="disabled")
        self.status.set("正在取消…")

    def close(self):
        if not self.busy:
            self.root.destroy()
        elif messagebox.askyesno("退出", "取消剩余文件的翻译并退出？"):
            self.closing = True
            self.cancel()

    def poll(self):
        if self.busy:
            try:
                while True:
                    i, message, value = self.events.get_nowait()
                    if i in self.jobs:
                        self.files.set(str(i),"state",message)
                        self.fractions[i] = value
            except Empty:
                pass
            for i,job in list(self.jobs.items()):
                if not job.done():
                    continue
                del self.jobs[i]
                try:
                    result = None if job.cancelled() else job.result()
                    if result:
                        path,skipped = result
                        note = f" · {len(skipped)} 页无文字层" if skipped else ""
                        message = f"已保存 · {path.name}{note}"
                        self.saved += 1
                    else:
                        message = "已取消"
                        self.stopped += 1
                except Exception as exc:
                    message = f"失败 · {exc}"
                    self.failed += 1
                self.files.set(str(i),"state",message)
                self.fractions[i] = 1
            self.progress.configure(value=sum(self.fractions))
            if not self.jobs:
                self.pool.shutdown(wait=False)
                self.events.close()
                self.busy = False
                if self.closing:
                    self.root.destroy()
                    return
                self.pick.configure(state="normal")
                self.stop.pack_forget()
                self.concurrency.pack(side="right")
                summary = [f"已保存 {self.saved} 份"]
                if self.failed:
                    summary.append(f"失败 {self.failed} 份")
                if self.stopped:
                    summary.append(f"已取消 {self.stopped} 份")
                self.status.set("，".join(summary))
        self.root.after(80, self.poll)


if __name__ == "__main__":
    mp.freeze_support()
    import sys
    if len(sys.argv) == 3:
        from engine import convert
        convert(*sys.argv[1:], lambda *_: None, lambda: False)
    else:
        enable_dpi_awareness()
        root = tk.Tk()
        Reader(root)
        root.mainloop()
