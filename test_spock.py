import spock as s
import tkinter as tk
from tkinter import ttk
import tempfile,time,threading,wave,hashlib
from pathlib import Path
import numpy as np

def pump(root,seconds=.03):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        root.update();time.sleep(.003)
def until(root,predicate,seconds=15):
    end=time.monotonic()+seconds
    while time.monotonic()<end and not predicate():pump(root)
    assert predicate(),"timeout"

with tempfile.TemporaryDirectory(prefix="test_",dir=s.BASE) as td:
    base=Path(td);root=tk.Tk();root.withdraw()
    app=s.Spock(root,base=base)
    cur=s.w.POINT();s.u.GetCursorPos(s.c.byref(cur))
    target=tk.Toplevel(root);target.title("SPOCK - TEST LOCAL");target.geometry("360x150+30+40")
    target.attributes("-topmost",True)
    events=[];opened=[False]
    def mic():opened[0]=not opened[0];events.append(("MIC",time.monotonic(),opened[0]))
    def send():events.append(("SEND",time.monotonic(),opened[0]));opened[0]=False
    b1=ttk.Button(target,text="Micro test",command=mic);b2=ttk.Button(target,text="Envoi test",command=send)
    b1.pack(pady=8);b2.pack(pady=8);root.update()
    def center(b):return (b.winfo_rootx()+b.winfo_width()//2,b.winfo_rooty()+b.winfo_height()//2)
    pts=(center(b1),center(b2))
    def guarded_click(x,y):
        expected=b1 if (x,y)==pts[0] else b2
        assert (x,y) in pts and target.winfo_containing(x,y)==expected,"Unsafe test click"
        s.click(x,y)
    app.clicker=guarded_click
    for v,n in zip(app.coords,pts[0]+pts[1]):v.set(str(n))
    assert app.apply_points()
    app.volume.set(0)
    try:
        assert app.mouse.ready.wait(2) and not app.mouse.error,app.mouse.error
        app.capture_pending=True
        app.mic_button.invoke()
        until(root,lambda:app.frames.qsize()>2,3)
        assert app.stream is not None and app.mic.get()
        app.mic_button.invoke();assert app.stream is None
        app.capture_pending=False
        print("PASS actual microphone stream ON/OFF; mouse hook installed",flush=True)
        for name in app.voices:
            p=s.synthesize("Bonjour, ceci est un test.",name,6,base)
            with wave.open(str(p),"rb") as f:
                a=np.frombuffer(f.readframes(f.getnframes()),dtype="<i2")
                assert np.max(np.abs(a.astype(np.int32)))>0
            p.unlink()
            print("PASS synth",name,flush=True)
        p=s.synthesize("Bonjour Gabriel. Ceci est un test de parole pour le microphone.",app.voice.get(),0,base)
        with wave.open(str(p),"rb") as f:
            assert (f.getframerate(),f.getnchannels(),f.getsampwidth())==(16000,1,2)
            pcm=f.readframes(f.getnframes())
        p.unlink()
        app.open_input=lambda:None
        app.mic_button.invoke();assert app.mic.get()
        def feed(data):
            app.callback(data,480,None,None);pump(root,.03)
        def talk(queue=None):
            queued=False
            for i in range(0,len(pcm)-959,960):
                feed(pcm[i:i+960])
                if queue and opened[0] and not queued:
                    (app.inbox/"integration.md").write_bytes(queue);queued=True
            if queue:assert queued
        def send_after(n):
            last=app.last_voice
            end=time.monotonic()+5
            while len(events)<n and time.monotonic()<end:feed(bytes(960))
            assert len(events)==n and events[-1][0]=="SEND" and events[-1][2],events
            delta=events[-1][1]-last
            assert 2.95<=delta<=3.3,delta
            print("PASS actual SEND",round(delta,3),"seconds",flush=True)
        original="## Bonjour Gabriel\nRéponse intégrale.\n".encode("utf-8")
        talk(original);assert opened[0] and len(events)==1 and not app.reading.is_set(),events
        print("PASS real voice detection and OPEN; incoming text waits",flush=True)
        send_after(2)
        until(root,lambda:(app.archive/"integration.md").exists(),20)
        assert (app.archive/"integration.md").read_bytes()==original and not (app.inbox/"integration.md").exists()
        assert not opened[0] and len(events)==2
        print("PASS synthesis / actual muted output / byte-identical archive",flush=True)
        talk();assert opened[0] and len(events)==3
        send_after(4);assert not opened[0]
        print("PASS next full conversation cycle",flush=True)
        # Direct user command through actual widget, with isolated clipboard.
        original_clip=root.clipboard_get;root.clipboard_get=lambda:"Texte collé intégralement."
        app.paste_button.invoke();root.clipboard_get=original_clip
        until(root,lambda:any(app.archive.glob("Coller_*.txt")),20)
        assert next(app.archive.glob("Coller_*.txt")).read_text(encoding="utf-8")=="Texte collé intégralement."
        print("PASS Coller -> output -> archive",flush=True)
        app.volume.set(25);assert app.gain==.25
        app.mute_button.invoke();assert app.gain==0
        app.mute_button.invoke();assert app.gain==.25
        v=np.array([-20000,20000],dtype="<i2").tobytes()
        assert np.frombuffer(s.scale(v,.25),dtype="<i2").tolist()==[-5000,5000]
        assert s.scale(v,0)==bytes(4)
        print("PASS volume and mute",flush=True)
        app.volume.set(0);app.mic_button.invoke()
        assert not app.mic.get()
        app.test_button.invoke()
        until(root,lambda:any(app.archive.glob("Essai_*.txt")),20)
        print("PASS voice test button independent of microphone",flush=True)
        pump(root,.3);assert not app.reading.is_set() and not list(app.inbox.glob("*.txt"))
        print("PASS END-TO-END",flush=True)
    finally:
        app.close();s.u.SetCursorPos(cur.x,cur.y)
