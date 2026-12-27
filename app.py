"""Bakuga Content Factory — Windows desktop application."""
from __future__ import annotations
import math, os, pathlib, queue, shutil, subprocess, sys, threading, tkinter as tk
from tkinter import ttk, filedialog, messagebox
from engine import Clip, Engine, Cancelled

BASE=pathlib.Path(__file__).resolve().parent
EXT={".mp4",".mkv",".mov",".flv",".webm",".ts",".avi"}

def clock(x):
    m,s=divmod(int(x),60); h,m=divmod(m,60)
    return f"{h:02}:{m:02}:{s:02}"

def parse(s):
    vals=[float(v) for v in s.strip().replace(",",".").split(":")]
    if len(vals)>3 or any(not math.isfinite(v) or v<0 for v in vals): raise ValueError("Время: секунды или ЧЧ:ММ:СС")
    return sum(v*60**i for i,v in enumerate(reversed(vals)))

def reveal(path):
    if sys.platform=="win32": os.startfile(str(path))
    elif sys.platform=="darwin": subprocess.Popen(["open",str(path)])
    else: subprocess.Popen(["xdg-open",str(path)])

class App:
    def __init__(self, root):
        self.root=root; self.root.title("Bakuga Content Factory"); root.geometry("1110x755"); root.minsize(940,670)
        self.bg="#17151e"; root.configure(bg=self.bg)
        style=ttk.Style(); style.theme_use("clam")
        style.configure(".",background=self.bg,foreground="#f4f0fa",fieldbackground="#262330",font=("Segoe UI",10))
        style.configure("TFrame",background=self.bg)
        style.configure("TLabel",background=self.bg,foreground="#eeeaf5")
        style.configure("Muted.TLabel",foreground="#b4adbf")
        style.configure("Title.TLabel",font=("Segoe UI",22,"bold"))
        style.configure("Section.TLabel",font=("Segoe UI",12,"bold"))
        style.configure("TButton",background="#302a3d",foreground="#f6f2ff",padding=7)
        style.configure("Accent.TButton",background="#7646ce",foreground="#ffffff",font=("Segoe UI",10,"bold"))
        style.map("TButton",background=[("active","#4a3a61"),("disabled","#25232b")],foreground=[("disabled","#827b8c")])
        style.map("Accent.TButton",background=[("active","#875de0"),("disabled","#30263f")])
        style.configure("Treeview",background="#201d28",fieldbackground="#201d28",rowheight=32,foreground="#eeeaf5")
        style.configure("Treeview.Heading",background="#302a3d",foreground="#f2eef9",padding=6)
        style.map("Treeview",background=[("selected","#594082")])
        style.configure("TCombobox",fieldbackground="#302a3d",foreground="#ffffff",selectbackground="#302a3d")
        style.map("TCombobox",fieldbackground=[("readonly","#302a3d")],foreground=[("readonly","#ffffff")])
        self.path=None; self.duration=0; self.tracks=[]; self.clips=[]; self.busy=False
        self.events=queue.Queue(); self.cancel=threading.Event(); self.engine=Engine(self.cancel,lambda s:self.events.put(("status",s)))
        self.output=tk.StringVar(value=str(pathlib.Path.home()/"Videos"/"Bakuga Clips"))
        self.track=tk.StringVar(); self.length=tk.StringVar(value="30"); self.count=tk.StringVar(value="8")
        self.layout=tk.StringVar(value="Весь кадр"); self.quality=tk.StringVar(value="720"); self.model=tk.StringVar(value="small")
        self.subs=tk.BooleanVar(value=True); self.logo=tk.BooleanVar(value=True)
        self.start=tk.StringVar(value="00:00:00"); self.end=tk.StringVar(value="00:00:30")
        self.status=tk.StringVar(value="Импортируй запись Streamlabs, чтобы начать.")
        self.info=tk.StringVar(value="Запись не выбрана")
        self.buttons=[]; self.build(); root.after(100,self.poll); root.protocol("WM_DELETE_WINDOW",self.close)
    def button(self, parent,text,fn,accent=False):
        b=ttk.Button(parent,text=text,command=fn,style="Accent.TButton" if accent else "TButton")
        self.buttons.append(b); return b
    def combo(self, parent, var, values, width=12):
        return ttk.Combobox(parent,textvariable=var,values=values,state="readonly",width=width)
    def build(self):
        top=ttk.Frame(self.root,padding=(22,16)); top.pack(fill="x")
        ttk.Label(top,text="BAKUGA / CONTENT FACTORY",style="Title.TLabel").pack(anchor="w")
        ttk.Label(top,text="Локальная студия нарезки стримов  •  CPU / без загрузки видео в облако",style="Muted.TLabel").pack(anchor="w",pady=(3,0))
        bar=ttk.Frame(self.root,padding=(22,0,22,10)); bar.pack(fill="x")
        self.button(bar,"Открыть запись",self.import_file,True).pack(side="left")
        self.button(bar,"Папка Streamlabs",self.import_folder).pack(side="left",padx=8)
        ttk.Label(bar,textvariable=self.info,wraplength=650).pack(side="left",padx=10)
        main=ttk.Frame(self.root,padding=(22,0,22,0)); main.pack(fill="both",expand=True)
        left=ttk.Frame(main); left.pack(side="left",fill="both",expand=True,padx=(0,20))
        ttk.Label(left,text="Моменты",style="Section.TLabel").pack(anchor="w",pady=(0,8))
        opts=ttk.Frame(left); opts.pack(fill="x",pady=(0,8))
        ttk.Label(opts,text="Длина, с").pack(side="left")
        self.combo(opts,self.length,["15","20","30","45","60"],5).pack(side="left",padx=(5,12))
        ttk.Label(opts,text="Количество").pack(side="left")
        self.combo(opts,self.count,["3","5","8","12","20"],5).pack(side="left",padx=5)
        self.button(opts,"Найти моменты",self.scan,True).pack(side="right")
        table=ttk.Frame(left); table.pack(fill="both",expand=True)
        self.tree=ttk.Treeview(table,columns=("start","end","score","reason"),show="headings",selectmode="extended",height=8)
        for name,title,width in [("start","Начало",90),("end","Конец",90),("score","Балл",60),("reason","Причина",200)]:
            self.tree.heading(name,text=title); self.tree.column(name,width=width,stretch=name=="reason",anchor="w")
        sb=ttk.Scrollbar(table,orient="vertical",command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left",fill="both",expand=True); sb.pack(side="right",fill="y")
        self.tree.bind("<<TreeviewSelect>>",self.select)
        ttk.Label(left,text="Границы момента (секунды или ЧЧ:ММ:СС)",style="Muted.TLabel").pack(anchor="w",pady=(12,4))
        row=ttk.Frame(left); row.pack(fill="x")
        ttk.Entry(row,textvariable=self.start,width=13).pack(side="left")
        ttk.Label(row,text="—").pack(side="left",padx=7)
        ttk.Entry(row,textvariable=self.end,width=13).pack(side="left")
        self.button(row,"Добавить",self.add).pack(side="left",padx=6)
        self.button(row,"Изменить",self.edit).pack(side="left")
        self.button(row,"Удалить",self.delete).pack(side="left",padx=6)
        row=ttk.Frame(left); row.pack(fill="x",pady=10)
        self.button(row,"Смотреть оригинал",self.preview_source).pack(side="left")
        self.button(row,"Вертикальный предпросмотр",self.preview).pack(side="left",padx=6)
        right=ttk.Frame(main,width=320); right.pack(side="right",fill="y"); right.pack_propagate(False)
        ttk.Label(right,text="Настройки клипа",style="Section.TLabel").pack(anchor="w",pady=(0,8))
        ttk.Label(right,text="Аудиодорожка (анализ и экспорт)").pack(anchor="w")
        self.trackbox=self.combo(right,self.track,[],28); self.trackbox.pack(fill="x",pady=(4,12))
        ttk.Label(right,text="Вертикальный формат 9:16").pack(anchor="w")
        self.combo(right,self.layout,["Весь кадр","Обрезка по центру"],28).pack(fill="x",pady=(4,4))
        ttk.Label(right,text="Весь кадр сохраняет HUD и камеру, но добавляет поля.",wraplength=310,style="Muted.TLabel").pack(anchor="w",pady=(0,12))
        ttk.Label(right,text="Разрешение / 30 FPS").pack(anchor="w")
        self.combo(right,self.quality,["720","1080"],28).pack(fill="x",pady=(4,12))
        ttk.Checkbutton(right,text="Русские субтитры",variable=self.subs).pack(anchor="w")
        self.combo(right,self.model,["tiny","base","small","medium"],28).pack(fill="x",pady=(4,5))
        ttk.Label(right,text="small — качество; base — быстрее. CPU INT8.",wraplength=310,style="Muted.TLabel").pack(anchor="w",pady=(0,10))
        ttk.Checkbutton(right,text="Текстовый логотип BakugaSIL",variable=self.logo).pack(anchor="w")
        ttk.Label(right,text="Папка экспорта").pack(anchor="w",pady=(12,4))
        ttk.Entry(right,textvariable=self.output).pack(fill="x")
        self.button(right,"Выбрать папку",self.choose_output).pack(fill="x",pady=5)
        self.button(right,"Экспорт выбранных",lambda:self.export(False),True).pack(fill="x",pady=(8,4))
        self.button(right,"Экспорт всех",lambda:self.export(True)).pack(fill="x",pady=4)
        self.button(right,"Открыть готовые файлы",self.open_output).pack(fill="x",pady=4)
        bottom=ttk.Frame(self.root,padding=(22,6,22,14)); bottom.pack(fill="x")
        self.progress=ttk.Progressbar(bottom,mode="indeterminate"); self.progress.pack(fill="x",pady=(0,7))
        self.stop=ttk.Button(bottom,text="Остановить",command=self.cancel.set,state="disabled"); self.stop.pack(side="right")
        ttk.Label(bottom,textvariable=self.status,wraplength=850).pack(side="left",fill="x")
    def run(self,fn,done):
        if self.busy:return
        self.busy=True; self.cancel.clear()
        for b in self.buttons:b.configure(state="disabled")
        self.stop.configure(state="normal"); self.progress.start(12)
        def worker():
            try:self.events.put(("done",(done,fn())))
            except Cancelled as e:self.events.put(("cancel",str(e)))
            except Exception as e:self.events.put(("error",str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def poll(self):
        try:
            while True:
                k,v=self.events.get_nowait()
                if k=="status":self.status.set(v);continue
                self.busy=False;self.progress.stop();self.stop.configure(state="disabled")
                for b in self.buttons:b.configure(state="normal")
                if k=="done":
                    try:v[0](v[1])
                    except Exception as e: self.error(str(e))
                elif k=="error":self.error(v)
                else:self.status.set(v)
        except queue.Empty:pass
        self.root.after(100,self.poll)
    def error(self,msg): self.status.set("Ошибка: "+msg[:200]); messagebox.showerror("Bakuga Content Factory",msg)
    def import_file(self):
        p=filedialog.askopenfilename(filetypes=[("Видео","*.mp4 *.mkv *.mov *.flv *.webm *.ts *.avi"),("Все файлы","*.*")])
        if p:self.load(pathlib.Path(p))
    def import_folder(self):
        p=filedialog.askdirectory(title="Выбери папку записей Streamlabs")
        if not p:return
        try: files=sorted((x for x in pathlib.Path(p).iterdir() if x.is_file() and x.suffix.lower() in EXT),key=lambda x:x.stat().st_mtime,reverse=True)
        except OSError as e:self.error(str(e));return
        if not files:messagebox.showinfo("Записи","В папке нет видео");return
        win=tk.Toplevel(self.root);win.title("Записи Streamlabs");win.geometry("700x400");win.transient(self.root);win.grab_set()
        lb=tk.Listbox(win,font=("Segoe UI",11));lb.pack(fill="both",expand=True,padx=12,pady=12)
        for x in files:lb.insert("end",x.name)
        def choose(event=None):
            if lb.curselection(): p=files[lb.curselection()[0]];win.destroy();self.load(p)
        lb.selection_set(0);lb.bind("<Double-Button-1>",choose)
        ttk.Button(win,text="Открыть выбранную",command=choose).pack(pady=8)
    def load(self,p):
        if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
            self.error("FFmpeg и FFprobe не найдены. Установи их по инструкции, затем перезапусти приложение.");return
        self.status.set("Проверка файла…")
        def done(data):
            self.duration,self.tracks,video=data;self.path=p
            self.info.set(f"{p.name}  •  {clock(self.duration)}  •  {video.get('width')}×{video.get('height')}")
            self.trackbox["values"]=[f"{i+1}: {x.get('tags',{}).get('title','Аудио')} ({x.get('codec_name','')})" for i,x in enumerate(self.tracks)] or ["Нет аудио"]
            self.trackbox.current(0);self.clips=[];self.refresh();self.start.set("0");self.end.set(str(min(30,self.duration)))
            self.status.set("Запись готова. Найди моменты или добавь вручную.")
        self.run(lambda:self.engine.probe(p),done)
    def track_index(self):return self.trackbox.current() if self.tracks else None
    def scan(self):
        if not self.path:return self.error("Сначала открой запись")
        p,d,t,l,n=self.path,self.duration,self.track_index(),int(self.length.get()),int(self.count.get())
        self.status.set("Анализ аудио…")
        def done(clips):
            self.clips=clips;self.refresh();self.status.set(f"Найдено моментов: {len(clips)}. Проверь их перед экспортом.")
        self.run(lambda:self.engine.scan(p,d,t,l,n),done)
    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        for i,c in enumerate(self.clips):
            self.tree.insert("", "end",iid=str(i),values=(clock(c.start),clock(c.end),f"{c.score:.1f}" if c.score else "—",c.reason))
        if self.clips:self.tree.selection_set("0");self.select()
    def select(self,event=None):
        sel=self.tree.selection()
        if sel:
            c=self.clips[int(sel[0])];self.start.set(f"{c.start:.3f}");self.end.set(f"{c.end:.3f}")
    def bounds(self):
        if not self.path:raise ValueError("Сначала открой запись")
        a,b=parse(self.start.get()),parse(self.end.get())
        if not 0<=a<b<=self.duration+.001 or b-a>60:raise ValueError("Границы должны быть внутри видео; длина не более 60 секунд")
        return Clip(a,min(b,self.duration))
    def add(self):
        try:self.clips.append(self.bounds());self.refresh();self.tree.selection_set(str(len(self.clips)-1))
        except ValueError as e:self.error(str(e))
    def edit(self):
        try:
            if len(self.tree.selection())!=1:raise ValueError("Выбери один момент")
            i=int(self.tree.selection()[0]);self.clips[i]=self.bounds();self.refresh();self.tree.selection_set(str(i))
        except ValueError as e:self.error(str(e))
    def delete(self):
        ids={int(i) for i in self.tree.selection()}; self.clips=[c for i,c in enumerate(self.clips) if i not in ids];self.refresh()
    def play(self,p,c=None):
        if shutil.which("ffplay"):
            args=["ffplay","-autoexit","-loglevel","error"]
            if c:
                args+=["-ss",str(c.start),"-t",str(c.end-c.start)]
                if self.tracks: args+=["-ast",f"a:{self.track_index()}"]
            args+=[str(p)]
            subprocess.Popen(args,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        elif not c:reveal(p)
        else:self.error("Для просмотра фрагмента нужен ffplay из полной сборки FFmpeg.")
    def preview_source(self):
        try:self.play(self.path,self.bounds())
        except (ValueError,OSError) as e:self.error(str(e))
    def options(self):
        return (self.track_index(),"crop" if self.layout.get()=="Обрезка по центру" else "fit",self.quality.get(),self.model.get(),self.subs.get(),self.logo.get())
    def preview(self):
        try:c=self.bounds()
        except ValueError as e:return self.error(str(e))
        p,opts=self.path,self.options();out=BASE/".preview"
        self.run(lambda:self.engine.render(p,c,out,*opts,preview=True),lambda f:(self.status.set("Предпросмотр готов."),self.play(f)))
    def export(self,all_clips):
        if not self.path:return self.error("Сначала открой запись")
        clips=list(self.clips) if all_clips else [self.clips[int(i)] for i in self.tree.selection()]
        if not clips:return self.error("Выбери или добавь моменты")
        if not self.output.get().strip():return self.error("Укажи папку экспорта")
        p,opts,out=self.path,self.options(),pathlib.Path(self.output.get()).expanduser()
        def work():
            results=[]
            for i,c in enumerate(clips,1):
                self.engine.progress(f"Клип {i}/{len(clips)}")
                results.append(self.engine.render(p,c,out,*opts))
            return results
        self.run(work,lambda files:self.status.set(f"Готово: {len(files)} клипов. Открой папку экспорта."))
    def choose_output(self):
        p=filedialog.askdirectory()
        if p:self.output.set(p)
    def open_output(self):
        try:p=pathlib.Path(self.output.get());p.mkdir(parents=True,exist_ok=True);reveal(p.resolve())
        except OSError as e:self.error(str(e))
    def close(self):
        if self.busy:
            self.cancel.set(); self.status.set("Остановка обработки. Дождись завершения, затем закрой окно.");return
        self.root.destroy()

if __name__=="__main__":
    App(tk.Tk()).root.mainloop()
