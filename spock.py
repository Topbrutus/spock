"""SPOCK: local voice relay. The UI thread alone owns the dialogue state."""
import sys, os, json, time, math, wave, re, uuid, tempfile, threading, subprocess, logging, ctypes as c
from pathlib import Path
from ctypes import wintypes as w
from queue import Queue, Empty, Full
import tkinter as tk
from tkinter import ttk
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE/"vendor"))
import numpy as np
import sounddevice as sd
import webrtcvad
PS=["powershell.exe","-NoProfile","-NonInteractive","-File",str(BASE/"voice.ps1")]
DEFAULT=dict(voice="Windows : Microsoft Caroline (fr-CA)",rate=6,volume=100,muted=False,
    mic_x=1514,mic_y=974,send_x=1554,send_y=974,threshold=-32,delay=3,device=1)
u=c.windll.user32
u.SetCursorPos.argtypes=[c.c_int,c.c_int];u.SetCursorPos.restype=w.BOOL
u.GetCursorPos.argtypes=[c.POINTER(w.POINT)];u.GetCursorPos.restype=w.BOOL
u.mouse_event.argtypes=[w.DWORD,w.DWORD,w.DWORD,w.DWORD,c.c_size_t]
def click(x,y):
    if not u.SetCursorPos(x,y):raise OSError("Position souris inaccessible")
    u.mouse_event(2,0,0,0,0);u.mouse_event(4,0,0,0,0)

class PointMemory:
    def __init__(self):
        self.points=None;self.events=Queue(maxsize=32);self.ready=threading.Event()
        self.error=None;self.tid=0
        self.thread=threading.Thread(target=self.run,daemon=True);self.thread.start()
    def run(self):
        class Data(c.Structure):
            _fields_=[("pt",w.POINT),("mouseData",w.DWORD),("flags",w.DWORD),("time",w.DWORD),("extra",c.c_size_t)]
        k=c.windll.kernel32
        k.GetModuleHandleW.argtypes=[w.LPCWSTR];k.GetModuleHandleW.restype=w.HMODULE
        cbtype=c.WINFUNCTYPE(c.c_ssize_t,c.c_int,w.WPARAM,w.LPARAM)
        u.SetWindowsHookExW.argtypes=[c.c_int,cbtype,w.HINSTANCE,w.DWORD];u.SetWindowsHookExW.restype=c.c_void_p
        u.CallNextHookEx.argtypes=[c.c_void_p,c.c_int,w.WPARAM,w.LPARAM];u.CallNextHookEx.restype=c.c_ssize_t
        u.UnhookWindowsHookEx.argtypes=[c.c_void_p]
        u.PostThreadMessageW.argtypes=[w.DWORD,w.UINT,w.WPARAM,w.LPARAM]
        self.tid=k.GetCurrentThreadId()
        @cbtype
        def hook(n,wp,lp):
            if n>=0 and wp==0x202:
                try:
                    m=c.cast(lp,c.POINTER(Data)).contents;p=self.points
                    if p and not m.flags&1:
                        ds=[(m.pt.x-x)**2+(m.pt.y-y)**2 for x,y in p]
                        i=min(range(2),key=ds.__getitem__)
                        if ds[i]<=144:self.events.put_nowait(i)
                except Exception:pass
            return u.CallNextHookEx(None,n,wp,lp)
        h=None
        try:
            h=u.SetWindowsHookExW(14,hook,k.GetModuleHandleW(None),0)
            if not h:raise OSError("Memoire des clics indisponible")
            msg=w.MSG();u.PeekMessageW(c.byref(msg),None,0,0,0);self.ready.set()
            while u.GetMessageW(c.byref(msg),None,0,0)>0:
                u.TranslateMessage(c.byref(msg));u.DispatchMessageW(c.byref(msg))
        except Exception as e:self.error=str(e);self.ready.set()
        finally:
            if h:u.UnhookWindowsHookEx(h)
    def close(self):
        self.ready.wait(.5)
        if self.tid:u.PostThreadMessageW(self.tid,0x12,0,0)
        self.thread.join(.5)

def ps(args,payload=None):
    r=subprocess.run(PS+args,input=None if payload is None else json.dumps(payload,ensure_ascii=False).encode("utf-8"),
      stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW,timeout=120)
    if r.returncode:raise RuntimeError(r.stderr.decode("utf-8",errors="replace").strip()[-300:])
    return r.stdout.decode("utf-8-sig").strip()
def voices():
    result=json.loads(ps(["-List"]))
    if not result:raise RuntimeError("Aucune voix installee")
    return result if isinstance(result,list) else [result]
def decode_text(data):
    if data.startswith((b"\xff\xfe",b"\xfe\xff")):
        return data.decode("utf-16")
    try:return data.decode("utf-8-sig")
    except UnicodeError:return data.decode("cp1252")
def synthesize(text,voice,rate,folder):
    fd,name=tempfile.mkstemp(prefix="Spock_",suffix=".wav",dir=folder);os.close(fd);path=Path(name)
    try:
        text=re.sub(r"(?m)^#{1,6}\s+","",text).replace("**","").replace(chr(96),"")
        ps(["-WavePath",str(path)],dict(text=text,voice=voice,rate=rate))
        with wave.open(str(path),"rb") as f:
            if f.getsampwidth()!=2 or f.getcomptype()!="NONE" or not f.getnframes():raise ValueError("WAV invalide")
            sd.check_output_settings(channels=f.getnchannels(),dtype="int16",samplerate=f.getframerate())
        return path
    except BaseException:path.unlink(missing_ok=True);raise
def scale(data,gain):
    if gain<=0:return bytes(len(data))
    if gain>=1:return data
    return np.rint(np.frombuffer(data,dtype="<i2").astype(np.float32)*gain).astype("<i2").tobytes()
def playback(path,gain,paused,stop):
    with wave.open(str(path),"rb") as f:
        rate=f.getframerate();ch=f.getnchannels();n=max(1,rate//50)
        with sd.RawOutputStream(samplerate=rate,channels=ch,dtype="int16",blocksize=n,latency="low") as out:
            while not stop.is_set():
                if paused.is_set():out.write(bytes(n*ch*2));continue
                data=f.readframes(n)
                if not data:break
                out.write(scale(data,gain()))
            if stop.is_set():out.abort();raise InterruptedError("Lecture interrompue")

class Spock:
    def __init__(self,root,base=BASE,clicker=click,clock=time.monotonic):
        self.root=root;self.base=Path(base);self.clicker=clicker;self.clock=clock
        self.inbox=self.base/"Parler";self.archive=self.base/"dit"
        self.inbox.mkdir(exist_ok=True);self.archive.mkdir(exist_ok=True)
        self.config=self.base/"settings.json";self.cfg=dict(DEFAULT)
        if self.config.exists():self.cfg.update(json.loads(self.config.read_text(encoding="utf-8")))
        self.stop=threading.Event();self.reading=threading.Event();self.paused=threading.Event()
        self.frames=Queue(maxsize=32);self.results=Queue();self.mouse=PointMemory()
        self.stream=None;self.sample_rate=16000;self.vad=webrtcvad.Vad(2);self.hits=0;self.detected=None;self.last_voice=None
        self.browser_open=False;self.cooldown=0.;self.capture_pending=False
        self.points=((int(self.cfg["mic_x"]),int(self.cfg["mic_y"])),(int(self.cfg["send_x"]),int(self.cfg["send_y"])))
        self.seen={};self.failed={};self.finished={};self.preparing=None;self.prepared=None;self.playing=None
        self.next_scan=0.;self.green_until=0.
        self.voices=voices();self.devices={i:v["name"]+" - "+sd.query_hostapis(v["hostapi"])["name"] for i,v in enumerate(sd.query_devices()) if v["max_input_channels"]>0}
        if not self.devices:raise RuntimeError("Aucun microphone")
        root.title("SPOCK - Lecteur vocal");root.geometry("680x800");root.minsize(600,680)
        self.mic=tk.BooleanVar(value=False);self.voice=tk.StringVar(value=self.cfg["voice"] if self.cfg["voice"] in self.voices else self.voices[0])
        self.rate=tk.IntVar(value=self.cfg["rate"]);self.volume=tk.IntVar(value=self.cfg["volume"]);self.muted=tk.BooleanVar(value=self.cfg["muted"])
        self.threshold=tk.IntVar(value=self.cfg["threshold"]);self.delay=tk.IntVar(value=self.cfg["delay"])
        dev=int(self.cfg["device"])
        if dev not in self.devices:dev=next(iter(self.devices))
        self.device=tk.StringVar(value=f"{dev}: {self.devices[dev]}")
        self.coords=[tk.StringVar(value=str(n)) for p in self.points for n in p]
        self.gain=0.;self.status=tk.StringVar(value="Pret");self.dialogue_status=tk.StringVar(value="Micro OFF")
        self.memory=tk.StringVar(value="Dictee ChatGPT : fermee (memoire)");self.db=tk.StringVar(value="- dBFS");self.level=tk.DoubleVar(value=0)
        self.build()
        for v in (self.voice,self.rate,self.volume,self.muted,self.threshold,self.delay):v.trace_add("write",self.save)
        self.save();root.protocol("WM_DELETE_WINDOW",self.close);root.after(25,self.tick)
        logging.info("READY voices=%s",len(self.voices))
    def build(self):
        f=ttk.Frame(self.root,padding=18);f.pack(fill="both",expand=True)
        ttk.Label(f,text="SPOCK",font=("Segoe UI",26,"bold")).pack(anchor="w")
        ttk.Label(f,textvariable=self.status,wraplength=610).pack(anchor="w",pady=(0,8))
        v=ttk.LabelFrame(f,text="Voix",padding=8);v.pack(fill="x")
        for i,name in enumerate(self.voices):
            ttk.Radiobutton(v,text=name,value=name,variable=self.voice).grid(row=i//2,column=i%2,sticky="w")
        self.test_button=ttk.Button(v,text="Essayer la voix",command=lambda:self.enqueue("Bonjour Gabriel. Ceci est un essai de voix.","Essai"));self.test_button.grid(row=(len(self.voices)+1)//2,column=0,sticky="w",pady=4)
        for label,var,lo,hi in (("Vitesse",self.rate,-10,10),("Volume",self.volume,0,100)):
            row=ttk.Frame(f);row.pack(fill="x",pady=5)
            ttk.Label(row,text=label,width=10).pack(side="left")
            ttk.Label(row,textvariable=var,width=4).pack(side="right")
            if var is self.volume:
                self.mute_button=ttk.Button(row,text="Muet",command=self.toggle_mute);self.mute_button.pack(side="right",padx=6)
            tk.Scale(row,from_=lo,to=hi,orient="horizontal",showvalue=False,variable=var,resolution=1,highlightthickness=0).pack(side="left",fill="x",expand=True)
        row=ttk.Frame(f);row.pack(fill="x",pady=8)
        self.paste_button=ttk.Button(row,text="Coller",command=self.paste);self.paste_button.pack(side="left",padx=3)
        ttk.Button(row,text="Pause",command=lambda:self.paused.set()).pack(side="left",padx=3)
        ttk.Button(row,text="Parler",command=self.resume).pack(side="left",padx=3)
        ttk.Button(row,text="Reessayer",command=self.retry).pack(side="left",padx=3)
        a=ttk.LabelFrame(f,text="Dialogue automatique",padding=10);a.pack(fill="x")
        self.mic_button=ttk.Checkbutton(a,text="Micro ON / OFF",variable=self.mic,command=self.toggle_mic);self.mic_button.pack(anchor="w")
        combo=ttk.Combobox(a,textvariable=self.device,values=[f"{i}: {n}" for i,n in self.devices.items()],state="readonly")
        combo.pack(fill="x");combo.bind("<<ComboboxSelected>>",self.change_device)
        for i,label in enumerate(("Micro ChatGPT","Envoyer")):
            row=ttk.Frame(a);row.pack(fill="x",pady=3);ttk.Label(row,text=label,width=17).pack(side="left")
            for var in self.coords[i*2:i*2+2]:ttk.Entry(row,textvariable=var,width=7).pack(side="left",padx=3)
            ttk.Button(row,text="Capturer",command=lambda i=i:self.capture(i)).pack(side="left",padx=3)
        ttk.Button(a,text="Appliquer les positions",command=self.apply_points).pack(anchor="w")
        ttk.Button(a,text="Memoire : micro ChatGPT ferme",command=self.reset_memory).pack(anchor="w",pady=3)
        row=ttk.Frame(a);row.pack(fill="x");ttk.Label(row,text="Seuil vocal (dBFS)").pack(side="left")
        ttk.Spinbox(row,from_=-65,to=-5,textvariable=self.threshold,width=6).pack(side="left",padx=5)
        ttk.Label(row,text="Silence (s)").pack(side="left",padx=4)
        ttk.Spinbox(row,from_=1,to=10,textvariable=self.delay,width=5).pack(side="left")
        ttk.Progressbar(a,variable=self.level,maximum=100).pack(fill="x",pady=5);ttk.Label(a,textvariable=self.db).pack(anchor="w")
        row=ttk.Frame(a);row.pack(fill="x",pady=4);self.lamps={}
        for k,label in (("red","Parole"),("yellow","Ecoute"),("green","Envoi")):
            cv=tk.Canvas(row,width=18,height=18,highlightthickness=0);cv.pack(side="left")
            self.lamps[k]=(cv,cv.create_oval(2,2,16,16,fill="#666666",outline=""));ttk.Label(row,text=label).pack(side="left",padx=(0,12))
        ttk.Label(a,textvariable=self.memory).pack(anchor="w")
        ttk.Label(a,textvariable=self.dialogue_status,wraplength=600).pack(anchor="w")
    def save(self,*_):
        try:
            self.gain=0. if self.muted.get() else max(0,min(100,self.volume.get()))/100.
            self.mute_button.configure(text="Retablir le son" if self.muted.get() else "Muet")
            self.cfg.update(voice=self.voice.get(),rate=self.rate.get(),volume=self.volume.get(),muted=self.muted.get(),
                threshold=self.threshold.get(),delay=self.delay.get(),device=int(self.device.get().split(":")[0]),
                mic_x=self.points[0][0],mic_y=self.points[0][1],send_x=self.points[1][0],send_y=self.points[1][1])
            tmp=self.config.with_suffix(".tmp");tmp.write_text(json.dumps(self.cfg,ensure_ascii=False),encoding="utf-8");os.replace(tmp,self.config)
        except (ValueError,tk.TclError):pass
    def toggle_mute(self):self.muted.set(not self.muted.get())
    def resume(self):self.paused.clear()
    def retry(self):self.failed.clear();self.paused.clear()
    def enqueue(self,text,prefix="Coller"):
        if not text.strip():return
        name=self.inbox/(prefix+"_"+uuid.uuid4().hex+".txt");tmp=name.with_suffix(".tmp")
        tmp.write_text(text,encoding="utf-8");os.replace(tmp,name);self.resume()
    def paste(self):
        try:self.enqueue(self.root.clipboard_get())
        except tk.TclError:self.status.set("Presse-papiers vide")
    def capture(self,i):
        self.capture_pending=True;self.mouse.points=None;self.clear_voice()
        self.dialogue_status.set("Place la souris sur le bouton : 3 secondes")
        def take():
            p=w.POINT()
            if u.GetCursorPos(c.byref(p)):
                self.coords[2*i].set(str(p.x));self.coords[2*i+1].set(str(p.y))
            self.capture_pending=False;self.apply_points()
        self.root.after(3000,take)
    def apply_points(self):
        try:
            a=tuple(int(v.get()) for v in self.coords)
            if a[:2]==a[2:]:raise ValueError("Les deux positions doivent etre distinctes")
            self.points=(a[:2],a[2:]);self.mouse.points=self.points if self.mic.get() else None
            self.save();self.dialogue_status.set("Positions enregistrees");return True
        except Exception as e:self.status.set(str(e));return False
    def clear_voice(self):
        self.hits=0;self.detected=None;self.last_voice=None;self.vad=webrtcvad.Vad(2)
        while True:
            try:self.frames.get_nowait()
            except Empty:break
    def remember(self,value,source):
        self.browser_open=bool(value);self.memory.set("Dictee ChatGPT : "+("ouverte" if value else "fermee")+" (memoire)")
        logging.info("MIC_MEMORY %s %s",value,source)
    def reset_memory(self):self.remember(False,"manual_reset");self.clear_voice()
    def action(self,kind,now):
        if kind=="OPEN" and self.browser_open:return
        if kind!="OPEN" and not self.browser_open:return
        point=self.points[1 if kind=="SEND" else 0];self.clicker(*point)
        self.remember(kind=="OPEN",kind);self.cooldown=now+.15
        if kind=="OPEN":self.last_voice=now;self.detected=None
        if kind=="SEND":self.green_until=now+1.;self.clear_voice()
        logging.info("CLICK %s %s",kind,point)
    def callback(self,indata,frames,timing,status):
        if self.reading.is_set() or self.stop.is_set():return
        try:self.frames.put_nowait((self.clock(),bytes(indata)))
        except Full:pass
    def open_input(self):
        if self.stream:return
        self.stream=sd.RawInputStream(device=int(self.device.get().split(":")[0]),samplerate=self.sample_rate,
            channels=1,dtype="int16",blocksize=480,callback=self.callback)
        try:self.stream.start()
        except BaseException:self.stream.close();self.stream=None;raise
        logging.info("MIC_OPEN")
    def close_input(self):
        s,self.stream=self.stream,None
        if s:
            try:s.abort()
            finally:s.close()
        self.clear_voice();self.level.set(0);self.db.set("- dBFS")
    def toggle_mic(self):
        try:
            if self.mic.get():
                if not self.apply_points():raise ValueError("Positions invalides")
                self.clear_voice()
                if self.browser_open:self.last_voice=self.clock()
                self.open_input();self.mouse.points=self.points;self.dialogue_status.set("Ecoute")
            else:self.mouse.points=None;self.close_input();self.dialogue_status.set("Micro OFF")
        except Exception as e:self.mic.set(False);self.mouse.points=None;self.close_input();self.status.set(str(e));logging.exception("MIC_ERROR")
    def change_device(self,*_):
        self.close_input();self.save()
        if self.mic.get():self.toggle_mic()
    def manual(self,now):
        while True:
            try:i=self.mouse.events.get_nowait()
            except Empty:break
            if not self.mic.get() or self.capture_pending:continue
            if i==0:
                opened=not self.browser_open
                self.clear_voice();self.remember(opened,"manual")
                if opened:self.last_voice=now
                if self.reading.is_set() and self.browser_open:self.action("CLOSE",now)
            else:self.remember(False,"manual_send");self.clear_voice();self.green_until=now+1
            self.cooldown=now+.15
    def audio(self,now):
        for _ in range(32):
            try:stamp,data=self.frames.get_nowait()
            except Empty:break
            if now-stamp>.25:self.hits=0;continue
            a=np.frombuffer(data,dtype="<i2").astype(np.float32)
            db=20*math.log10(max(float(np.sqrt(np.mean(a*a)))/32768.,1e-5))
            self.level.set(max(0,min(100,(db+70)*100/70)));self.db.set(f"{db:.0f} dBFS")
            yes=db>=self.threshold.get() and self.vad.is_speech(data,self.sample_rate)
            if yes:
                self.last_voice=stamp;self.hits+=1
                if self.hits>=3:self.detected=stamp
            else:self.hits=0
    def signature(self,p):
        s=p.stat();return s.st_size,s.st_mtime_ns
    def move_archive(self,p):
        target=self.archive/p.name
        if target.exists():target=self.archive/(p.stem+"_"+uuid.uuid4().hex+p.suffix)
        p.rename(target);logging.info("ARCHIVED %s",target.name)
    def scan(self):
        if self.preparing or self.prepared or self.playing or self.paused.is_set():return
        paths=sorted((p for p in self.inbox.iterdir() if p.is_file() and not p.is_symlink() and p.suffix.lower() in (".txt",".md")),key=lambda p:p.stat().st_mtime_ns)
        for p in paths:
            sig=self.signature(p)
            if self.seen.get(p)!=sig:self.seen[p]=sig;continue
            if self.failed.get(p)==sig:continue
            if self.finished.get(p)==sig:
                self.move_archive(p);self.finished.pop(p,None);continue
            self.preparing=(p,sig);voice=self.voice.get();rate=self.rate.get();self.status.set("Preparation : "+p.name)
            def work(p=p,sig=sig,voice=voice,rate=rate):
                try:
                    data=p.read_bytes()
                    if self.signature(p)!=sig:raise ValueError("Fichier modifie")
                    text=decode_text(data);wav=synthesize(text,voice,rate,self.base) if text.strip() else None
                    if self.stop.is_set():
                        if wav:wav.unlink(missing_ok=True)
                        return
                    self.results.put(("prepared",p,sig,wav,None))
                except Exception as e:self.results.put(("prepared",p,sig,None,str(e)))
            threading.Thread(target=work,daemon=True).start();break
    def collect(self):
        while True:
            try:kind,p,sig,wav,error=self.results.get_nowait()
            except Empty:break
            if kind=="prepared":
                self.preparing=None
                if error:self.failed[p]=sig;self.status.set("Erreur : "+error);logging.error("PREPARE %s",error)
                else:self.prepared=(p,sig,wav)
            else:
                self.playing=None;self.reading.clear()
                if wav:wav.unlink(missing_ok=True)
                if error:self.failed[p]=sig;self.status.set("Erreur : "+error);logging.error("PLAY %s",error)
                else:
                    self.finished[p]=sig
                    try:
                        if self.signature(p)!=sig:raise ValueError("Fichier modifie pendant la lecture")
                        self.move_archive(p);self.finished.pop(p,None);self.seen.pop(p,None);self.status.set("Lu et archive : "+p.name)
                    except Exception as e:self.failed[p]=sig;self.status.set("Archivage : "+str(e))
                self.clear_voice()
    def start_reading(self):
        p,sig,wav=self.prepared;self.prepared=None
        if not p.exists() or self.signature(p)!=sig:
            if wav:wav.unlink(missing_ok=True)
            return
        self.reading.set();self.clear_voice();self.playing=(p,sig,wav)
        self.status.set("Lecture : "+p.name);logging.info("START %s",p.name)
        def work():
            error=None
            try:
                if wav:playback(wav,lambda:self.gain,self.paused,self.stop)
            except Exception as e:error=str(e)
            finally:
                if self.stop.is_set() and wav:wav.unlink(missing_ok=True)
            self.results.put(("played",p,sig,wav,error))
        threading.Thread(target=work,daemon=True).start()
    def tick(self):
        if self.stop.is_set():return
        try:
            now=self.clock();self.collect();self.manual(now)
            if self.reading.is_set():msg="Lecture - detection suspendue"
            else:
                if self.mic.get() and not self.capture_pending:
                    self.audio(now)
                    if now>=self.cooldown:
                        if not self.browser_open and self.detected is not None and now-self.detected<.25:self.action("OPEN",now)
                        if self.browser_open and self.last_voice is not None and now-self.last_voice>=max(1,min(10,self.delay.get())):self.action("SEND",now)
                    msg="Dictee ouverte" if self.browser_open else "Ecoute"
                else:msg="Micro OFF" if not self.mic.get() else "Capture des positions"
                busy=self.mic.get() and (self.capture_pending or self.browser_open or
                    (self.last_voice is not None and now-self.last_voice<.25) or now<self.cooldown)
                if self.prepared and not self.paused.is_set() and not busy:
                    self.start_reading();msg="Lecture - detection suspendue"
            self.dialogue_status.set(msg)
            if now>=self.next_scan:self.next_scan=now+.25;self.scan()
            active="red" if self.reading.is_set() or self.browser_open else "green" if now<self.green_until else "yellow" if self.mic.get() else None
            for key,(cv,dot) in self.lamps.items():cv.itemconfigure(dot,fill={"red":"#ef4444","yellow":"#eab308","green":"#22c55e"}[key] if active==key else "#666666")
        except Exception as e:logging.exception("TICK");self.status.set("Erreur : "+str(e))
        finally:
            if not self.stop.is_set():self.root.after(25,self.tick)
    def close(self):
        self.stop.set();self.mouse.points=None;self.close_input();self.mouse.close()
        if self.prepared and self.prepared[2]:self.prepared[2].unlink(missing_ok=True)
        self.root.destroy()

if __name__=="__main__":
    k=c.windll.kernel32;k.CreateMutexW.argtypes=[c.c_void_p,w.BOOL,w.LPCWSTR];k.CreateMutexW.restype=c.c_void_p
    handle=k.CreateMutexW(None,False,"Local\\SPOCK_LOCAL_READER")
    if k.GetLastError()==183:sys.exit(0)
    logging.basicConfig(filename=str(BASE/"spock.log"),level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",encoding="utf-8")
    root=tk.Tk()
    try:app=Spock(root);root.mainloop()
    except Exception:
        logging.exception("STARTUP_ERROR")
        from tkinter import messagebox
        messagebox.showerror("Spock","Erreur de demarrage. Voir spock.log.")
