"""Guarded native Windows input for explicitly launched disposable test windows.
No window activation, process discovery, background clicks, or live DAW automation.
"""
import ctypes as c
from ctypes import wintypes as w
import os, sys, time
from pathlib import Path
import psutil

ULONG_PTR=c.c_size_t
class MouseInput(c.Structure):
    _fields_=[("dx",w.LONG),("dy",w.LONG),("mouseData",w.DWORD),("dwFlags",w.DWORD),("time",w.DWORD),("dwExtraInfo",ULONG_PTR)]
class KeyInput(c.Structure):
    _fields_=[("wVk",w.WORD),("wScan",w.WORD),("dwFlags",w.DWORD),("time",w.DWORD),("dwExtraInfo",ULONG_PTR)]
class HardwareInput(c.Structure):
    _fields_=[("uMsg",w.DWORD),("wParamL",w.WORD),("wParamH",w.WORD)]
class InputData(c.Union):
    _fields_=[("mi",MouseInput),("ki",KeyInput),("hi",HardwareInput)]
class Input(c.Structure):
    _anonymous_=("data",)
    _fields_=[("type",w.DWORD),("data",InputData)]

def check_target(expected,foreground,hovered,identity_matches):
    if not identity_matches or expected<=0 or expected!=foreground or (hovered is not None and hovered!=expected):
        raise RuntimeError("Input refused: target process, foreground or hit-test identity changed")

def api():
    if sys.platform!="win32":raise RuntimeError("Win32 input requires Windows")
    u=c.WinDLL("user32",use_last_error=True)
    for name,args,result in [
        ("IsWindow",[w.HWND],w.BOOL),("IsWindowVisible",[w.HWND],w.BOOL),
        ("GetForegroundWindow",[],w.HWND),("GetWindowThreadProcessId",[w.HWND,c.POINTER(w.DWORD)],w.DWORD),
        ("WindowFromPoint",[w.POINT],w.HWND),("SetCursorPos",[c.c_int,c.c_int],w.BOOL),
        ("GetSystemMetrics",[c.c_int],c.c_int),("SendInput",[w.UINT,c.POINTER(Input),c.c_int],w.UINT),
        ("SetProcessDpiAwarenessContext",[c.c_void_p],w.BOOL),
        ("GetThreadDpiAwarenessContext",[],c.c_void_p),("GetAwarenessFromDpiAwarenessContext",[c.c_void_p],c.c_int)]:
        f=getattr(u,name);f.argtypes=args;f.restype=result
    return u

def prepare_dpi():
    # Must run before creating a native test window; coordinate system is physical pixels.
    u=api();u.SetProcessDpiAwarenessContext(c.c_void_p(-4))
    if u.GetAwarenessFromDpiAwarenessContext(u.GetThreadDpiAwarenessContext())!=2:
        raise RuntimeError("Per-monitor DPI awareness required")
    return u

class WindowsPointer:
    def __init__(self,process,window,*,allow_disposable=False):
        if not allow_disposable:raise ValueError("Explicit disposable-session consent required")
        self.u=api();self.process=process;self.pid=process.pid;self.created=process.create_time();self.window=window
        if self.u.GetAwarenessFromDpiAwarenessContext(self.u.GetThreadDpiAwarenessContext())!=2:
            raise RuntimeError("Per-monitor DPI awareness required")
        self.guard()
    def pid_for(self,hwnd):
        value=w.DWORD()
        if hwnd:self.u.GetWindowThreadProcessId(hwnd,c.byref(value))
        return value.value
    def guard(self,x=None,y=None):
        try:live=self.process.is_running() and self.process.create_time()==self.created
        except (psutil.NoSuchProcess,psutil.AccessDenied):live=False
        live=live and bool(self.u.IsWindow(self.window)) and bool(self.u.IsWindowVisible(self.window)) and self.pid_for(self.window)==self.pid
        hit=None
        if x is not None:
            left,top,width,height=(self.u.GetSystemMetrics(i) for i in (76,77,78,79))
            if not left<=x<left+width or not top<=y<top+height:raise ValueError("Outside virtual desktop")
            hit=self.pid_for(self.u.WindowFromPoint(w.POINT(x,y)))
        check_target(self.pid,self.pid_for(self.u.GetForegroundWindow()),hit,live)
    def send(self,events):
        arr=(Input*len(events))(*events)
        sent=self.u.SendInput(len(arr),arr,c.sizeof(Input))
        if sent!=len(arr):raise RuntimeError(f"Native input incomplete ({sent}/{len(arr)}); abort test")
    def move(self,x,y):
        self.guard(x,y)
        if not self.u.SetCursorPos(x,y):raise RuntimeError("SetCursorPos failed")
    def click(self,x,y):
        self.move(x,y);self.guard(x,y)
        self.send([Input(type=0,mi=MouseInput(dwFlags=2)),Input(type=0,mi=MouseInput(dwFlags=4))])
    def key(self,name):
        keys={"Escape":27,"Return":13,"Tab":9}
        if name not in keys:raise ValueError("Unsupported test key")
        self.guard();vk=keys[name]
        self.send([Input(type=1,ki=KeyInput(wVk=vk)),Input(type=1,ki=KeyInput(wVk=vk,dwFlags=2))])

def self_test():
    # Actual native mouse and keyboard input to a disposable own-process Tk window.
    # No screenshots are made in CI. This is not a JUCE or FL Studio assertion.
    prepare_dpi()
    import tkinter as tk
    root=tk.Tk();root.title("Quick4 disposable Windows input test");root.geometry("440x220+100+100")
    state={"opened":0,"selected":0,"cancelled":0};popup=None;choice=None
    def cancel(_=None):
        nonlocal popup
        if popup is not None:popup.destroy();popup=None;state["cancelled"]+=1;root.focus_force()
    def select():
        nonlocal popup
        state["selected"]+=1;popup.destroy();popup=None;root.focus_force()
    def open_menu():
        nonlocal popup,choice
        popup=tk.Toplevel(root);popup.transient(root);popup.geometry("240x130+160+180")
        choice=tk.Button(popup,text="Choose preset",command=select);choice.pack(fill="both",expand=True)
        popup.bind("<Escape>",cancel);popup.update();popup.focus_force();state["opened"]+=1
    button=tk.Button(root,text="Open test popup",command=open_menu);button.pack(fill="both",expand=True)
    def wait(condition):
        until=time.monotonic()+5
        while time.monotonic()<until:
            root.update()
            if condition():return
            time.sleep(.025)
        raise RuntimeError("Native input assertion timed out: "+str(state))
    def click(widget,ptr):
        root.update();ptr.click(widget.winfo_rootx()+widget.winfo_width()//2,widget.winfo_rooty()+widget.winfo_height()//2)
    try:
        root.update();root.lift();root.focus_force();root.update()
        u=api();pid=os.getpid()
        def focused():
            v=w.DWORD();u.GetWindowThreadProcessId(u.GetForegroundWindow(),c.byref(v));return v.value==pid
        wait(focused)
        ptr=WindowsPointer(psutil.Process(pid),root.winfo_id(),allow_disposable=True)
        click(button,ptr);wait(lambda:state["opened"]==1)
        ptr.key("Escape");wait(lambda:state["cancelled"]==1)
        if state["selected"]:raise RuntimeError("Escape selected a preset")
        click(button,ptr);wait(lambda:state["opened"]==2)
        click(choice,ptr);wait(lambda:state["selected"]==1)
        print("PASS: native Win32 click, popup open, Escape cancel, reopen, selection")
    finally:root.destroy()

def main(argv=None):
    import argparse
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--disposable-self-test",action="store_true",required=True)
    p.parse_args(argv)
    try:self_test();return 0
    except (RuntimeError,OSError,ValueError) as e:print(f"Windows native input failed: {e}",file=sys.stderr);return 1
if __name__=="__main__":raise SystemExit(main())
