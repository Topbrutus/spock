import spock as s, tkinter as tk, tempfile, time, wave, random
from pathlib import Path
from types import SimpleNamespace
import numpy as np
with tempfile.TemporaryDirectory(prefix="audit_",dir=s.BASE) as td:
    root=tk.Tk();root.withdraw()
    clock=[100.]
    clicks=[]
    app=s.Spock(root,base=Path(td),clicker=lambda x,y:clicks.append((clock[0],x,y)),clock=lambda:clock[0])
    app.open_input=lambda:None
    app.mic_button.invoke();app.next_scan=float("inf")
    def frame(data,dt=.03):
        clock[0]+=dt;app.callback(data,480,None,None);app.tick()
    def reset():
        app.prepared=None;app.reading.clear();app.reset_memory();app.cooldown=0.;clicks.clear()
    # Speech samples with real VAD, no changes to installed code.
    for word in ("OK","Bebe"):
        reset()
        p=s.synthesize(word,app.voice.get(),0,app.base)
        with wave.open(str(p),"rb") as f:data=f.readframes(f.getnframes())
        p.unlink()
        for i in range(0,len(data)-959,960):frame(data[i:i+960])
        assert app.browser_open and len(clicks)==1,(word,clicks)
        last=app.last_voice
        while clock[0]-last<3:frame(bytes(960))
        assert len(clicks)==2 and not app.browser_open,(word,clicks)
        print("PASS short word",word,"delay",round(clicks[-1][0]-last,3))
    # Exhaustive silence settings under variable poll intervals.
    vad=s.webrtcvad.Vad;s.webrtcvad.Vad=lambda mode:SimpleNamespace(is_speech=lambda data,rate:any(data))
    rng=random.Random(37);min_error=1;max_error=0
    signal=b'\x00\x40'*480;silence=bytes(960)
    for delay in range(1,11):
        app.delay.set(delay)
        for i in range(10):
            reset()
            for _ in range(3):frame(signal)
            assert app.browser_open and len(clicks)==1
            for _ in range(10):frame(signal)
            last=app.last_voice
            while clock[0]-last<delay:frame(silence,rng.uniform(.025,.045))
            assert len(clicks)==2 and not app.browser_open
            excess=clicks[-1][0]-last-delay
            assert 0<=excess<=.045001
            min_error=min(min_error,excess);max_error=max(max_error,excess)
    print("PASS 100 cycles 1-10s; overshoot ms",round(min_error*1000,2),round(max_error*1000,2))
    reset();app.delay.set(3)
    for _ in range(3):frame(signal)
    # File ready while user speaking: no start until send.
    file=app.inbox/"long.txt";file.write_text("test",encoding="utf-8")
    app.prepared=(file,app.signature(file),None)
    for _ in range(1200):
        frame(signal)
        assert len(clicks)==1 and app.browser_open and not app.reading.is_set()
    last=app.last_voice
    while clock[0]-last<3:frame(silence)
    assert len(clicks)==2 and not app.browser_open
    for _ in range(12):
        frame(silence)
        if app.reading.is_set():break
    assert app.reading.is_set()
    print("PASS 36s dictation with ready response, send before reading")
    # Simulate manual click event while reading without targeting any browser.
    app.playing=None;app.prepared=None
    while not app.results.empty():app.results.get_nowait()
    app.reading.set();app.mouse.events.put(0);frame(signal)
    assert not app.browser_open and clicks[-1][1:]==app.points[0]
    before=len(clicks)
    for _ in range(40):frame(signal)
    assert len(clicks)==before
    print("PASS manual opening closed once during reading; no self-trigger")
    app.reading.clear();reset()
    app.mouse.events.put(0);frame(silence)
    for _ in range(10):frame(signal)
    assert app.browser_open and not clicks
    app.mouse.events.put(1);frame(silence);assert not app.browser_open and not clicks
    print("PASS manual click memory")
    reset()
    for _ in range(14):frame(signal)
    assert app.browser_open
    app.mouse.events.put(0)
    for _ in range(12):frame(silence)
    assert not app.browser_open and len(clicks)==1
    print("PASS manual close cannot reopen from old audio")
    assert s.decode_text(bytes([233,120]))==chr(233)+"x"
    assert s.decode_text("bonjour".encode("utf-16"))=="bonjour"
    assert s.decode_text("bonjour".encode("utf-8"))=="bonjour"
    print("PASS UTF-8 / UTF-16 BOM / Windows-1252")
    s.webrtcvad.Vad=vad
    app.close()
print("PASS TIMING AUDIT")
