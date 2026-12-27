"""Local video processing. No account access or network calls except model downloads."""
from __future__ import annotations
import array, json, math, os, pathlib, shutil, statistics, subprocess, tempfile, threading, textwrap, time
from dataclasses import dataclass

@dataclass(frozen=True)
class Clip:
    start: float
    end: float
    score: float = 0
    reason: str = "Ручной выбор"

class Cancelled(Exception): pass

class Engine:
    def __init__(self, cancel=None, progress=lambda s: None):
        self.cancel = cancel or threading.Event()
        self.progress = progress
        self.model = None
        self.model_name = None
        self.threads = 4
    def check(self):
        if self.cancel.is_set(): raise Cancelled("Операция остановлена")
    def run(self, args, cwd=None):
        self.check()
        with tempfile.TemporaryFile() as err, tempfile.TemporaryFile() as out:
            p = subprocess.Popen([str(a) for a in args], cwd=cwd, stdout=out, stderr=err,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                while p.poll() is None:
                    self.check()
                    time.sleep(.15)
                err.seek(0); out.seek(0)
                if p.returncode: raise RuntimeError(err.read().decode("utf-8", "replace")[-2500:])
                return out.read()
            finally:
                if p.poll() is None: p.kill(); p.wait()
    def probe(self, path):
        data = json.loads(self.run(["ffprobe","-v","error","-show_format","-show_streams","-of","json",path]))
        video = next((x for x in data["streams"] if x["codec_type"]=="video" and not x.get("disposition",{}).get("attached_pic")), None)
        if not video: raise ValueError("В файле нет видео")
        duration = float(data["format"]["duration"])
        if not math.isfinite(duration) or duration <= 0: raise ValueError("Неизвестная длительность")
        return duration, [x for x in data["streams"] if x["codec_type"]=="audio"], video
    def scan(self, path, duration, track, length=30, count=8):
        """One-second RMS measurements; bounded memory even for multi-hour streams."""
        if track is None: raise ValueError("Нет аудиодорожки: добавьте момент вручную")
        args = ["ffmpeg","-nostdin","-v","error","-i",str(path),"-map",f"0:a:{track}","-vn","-ac","1","-ar","8000","-f","s16le","-"]
        levels=[]
        with tempfile.TemporaryFile() as err:
            p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=err,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            try:
                while True:
                    self.check()
                    data=p.stdout.read(16000)
                    if not data: break
                    samples=array.array("h"); samples.frombytes(data[:len(data)//2*2])
                    if samples:
                        levels.append(math.sqrt(sum(v*v for v in samples)/len(samples)))
                    if len(levels)%30==0: self.progress(f"Анализ звука: {min(100, int(len(levels)/duration*100))}%")
                if p.wait():
                    err.seek(0); raise RuntimeError(err.read().decode("utf-8","replace")[-1500:])
            finally:
                if p.poll() is None: p.kill(); p.wait()
                p.stdout.close()
        return rank(levels,duration,length,count)
    def transcribe(self, audio, model_name):
        from faster_whisper import WhisperModel
        self.check()
        if self.model_name != model_name:
            self.progress("Загрузка модели Whisper (первый раз нужен интернет)…")
            self.model = None
            self.model_name = None
            self.model = WhisperModel(model_name,device="cpu",compute_type="int8",cpu_threads=self.threads,num_workers=1)
            self.model_name = model_name
        self.progress("Распознавание русской речи…")
        segs,_=self.model.transcribe(str(audio),language="ru",beam_size=3,vad_filter=True,word_timestamps=True,condition_on_previous_text=False)
        result=[]
        for seg in segs:
            self.check()
            words=seg.words or []
            group=[]
            for w in words:
                if group and (len("".join(x.word for x in group)+w.word)>36 or w.end-group[0].start>3 or len(group)>=7):
                    result.append((group[0].start,group[-1].end,"".join(x.word for x in group).strip())); group=[]
                group.append(w)
            if group: result.append((group[0].start,group[-1].end,"".join(x.word for x in group).strip()))
            elif not words and seg.text.strip(): result.append((seg.start,seg.end,seg.text.strip()))
        return result
    def render(self,path,clip,out,track,layout,quality,model_name,subtitles=True,logo=True,preview=False):
        self.check()
        out=pathlib.Path(out).resolve()
        out.mkdir(parents=True,exist_ok=True)
        duration=clip.end-clip.start
        if not 0 < duration <= 60.01: raise ValueError("Длина клипа должна быть до 60 секунд")
        w,h=(360,640) if preview else ((720,1280) if quality=="720" else (1080,1920))
        with tempfile.TemporaryDirectory(prefix="bakuga_") as tmp:
            tmp=pathlib.Path(tmp)
            captions=[]
            seek=["-ss",f"{clip.start:.3f}","-i",str(pathlib.Path(path).resolve()),"-t",f"{duration:.3f}"]
            if subtitles and track is not None:
                self.progress("Извлечение звука…")
                self.run(["ffmpeg","-v","error","-nostdin",*seek,"-map",f"0:a:{track}","-vn","-ac","1","-ar","16000",tmp/"voice.wav"])
                captions=self.transcribe(tmp/"voice.wav",model_name)
            captions=[(max(0,a),min(b,duration),t) for a,b,t in captions if a<duration and b>a and t.strip()]
            (tmp/"overlay.ass").write_text(make_ass(captions,duration,logo),encoding="utf-8-sig")
            filt=vertical_filter(w,h,layout)
            if logo or captions: filt+=",ass=overlay.ass"
            args=["ffmpeg","-nostdin","-v","error","-y","-filter_threads","2",*seek,"-map","0:v:0"]
            if track is not None: args+=["-map",f"0:a:{track}","-af","alimiter=limit=0.95","-c:a","aac","-b:a","160k"]
            else: args+=["-an"]
            args+=["-vf",filt,"-c:v","libx264","-preset","veryfast","-crf","24" if preview else "20","-threads","4","-pix_fmt","yuv420p","-movflags","+faststart",tmp/"clip.mp4"]
            self.progress("Рендер вертикального видео…")
            self.run(args,cwd=tmp)
            self.check()
            stem=(f"preview_{time.time_ns()}" if preview else f"Bakuga_{int(clip.start):06d}_{time.time_ns()}")
            dest=out/(stem+".mp4")
            shutil.copyfile(tmp/"clip.mp4",dest)
            if not preview:
                (out/(stem+".srt")).write_text(make_srt(captions),encoding="utf-8-sig")
                (out/(stem+".txt")).write_text(publication(captions),encoding="utf-8-sig")
                (out/(stem+".json")).write_text(json.dumps({"source":str(path),"start":clip.start,"end":clip.end,"layout":layout,"audio_track":track,"captions":captions},ensure_ascii=False,indent=2),encoding="utf-8")
            return dest

def rank(levels,duration,length,count):
    if not levels or max(levels)<12: return []
    length=min(float(length),duration)
    baseline=max(40,statistics.median(levels))
    candidates=[]
    for i,x in enumerate(levels):
        if x<max(40,baseline*0.7): continue
        prev=statistics.mean(levels[max(0,i-5):i] or [baseline])
        local=statistics.mean(levels[max(0,i-2):i+3])
        score=math.log1p(x/baseline)+.65*math.log1p(x/max(prev,40))+.4*math.log1p(local/baseline)
        start=max(0,min(i-length*.35,duration-length))
        candidates.append(Clip(start,start+length,score,"Пик громкости / изменение звука"))
    chosen=[]
    for c in sorted(candidates,key=lambda c:c.score,reverse=True):
        if all(c.end<=x.start or c.start>=x.end for x in chosen):
            chosen.append(c)
            if len(chosen)>=count: break
    return chosen

def vertical_filter(w,h,layout):
    if layout=="crop":
        return f"scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,crop={w}:{h},setsar=1,fps=30"
    return f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=0x15121d,setsar=1,fps=30"

def timestamp(t,ass=False):
    scale=100 if ass else 1000
    n=max(0,round(t*scale)); sec,sub=divmod(n,scale); minute,sec=divmod(sec,60); hour,minute=divmod(minute,60)
    return f"{hour}:{minute:02}:{sec:02}.{sub:02}" if ass else f"{hour:02}:{minute:02}:{sec:02},{sub:03}"

def make_srt(captions):
    return "\n\n".join(f"{i}\n{timestamp(a)} --> {timestamp(b)}\n{t}" for i,(a,b,t) in enumerate(captions,1))+"\n" if captions else ""

def make_ass(captions,duration,logo):
    header="""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Captions,Arial,60,&H00FFFFFF,&H00FFFFFF,&H00100C18,&H90000000,-1,0,0,0,100,100,0,0,1,5,1,2,95,150,410,1
Style: Brand,Arial,42,&H00FFFFFF,&H00FFFFFF,&H003B1764,&H80000000,-1,0,0,0,100,100,0,0,1,4,1,8,70,70,170,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def line(a,b,style,t):
        safe=t.replace("\\","／").replace("{","(").replace("}",")").replace("\n"," ")
        safe=r"\N".join(textwrap.wrap(safe,32))
        return f"Dialogue: 0,{timestamp(a,True)},{timestamp(b,True)},{style},,0,0,0,,{safe}\n"
    if logo: header+=line(0,duration,"Brand","BakugaSIL")
    return header+"".join(line(a,b,"Captions",t) for a,b,t in captions)

def publication(captions):
    transcript=" ".join(t for _,_,t in captions)
    hook=next((t for _,_,t in captions if len(t)>=12),"Момент со стрима")
    return f"ЗАГОЛОВОК (проверь перед публикацией)\n{hook[:85]} | BakugaSIL\n\nОПИСАНИЕ\nМомент со стрима BakugaSIL.\nTwitch: https://www.twitch.tv/bakugasil\n\nХЕШТЕГИ\n#BakugaSIL #стрим #игры #gaming #shorts\n\nРАСШИФРОВКА\n{transcript}\n"
