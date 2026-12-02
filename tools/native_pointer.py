"""OS pointer events for a caller-created, private Xvfb display.
Do not run against an interactive user desktop. No semantic assertion is inferred.
"""
from __future__ import annotations
import ctypes as c
import os, time
from pathlib import Path
from PIL import ImageGrab

class Pointer:
    def __init__(self):
        if os.environ.get("QUICK4_PRIVATE_DISPLAY")!=os.environ.get("DISPLAY") or not os.environ.get("DISPLAY"):
            raise RuntimeError("Use a private Xvfb display explicitly marked by the test harness")
        self.x=c.CDLL("libX11.so.6"); self.t=c.CDLL("libXtst.so.6")
        self.x.XOpenDisplay.argtypes=[c.c_char_p]; self.x.XOpenDisplay.restype=c.c_void_p
        self.x.XCloseDisplay.argtypes=[c.c_void_p]; self.x.XFlush.argtypes=[c.c_void_p]
        self.x.XStringToKeysym.argtypes=[c.c_char_p]; self.x.XStringToKeysym.restype=c.c_ulong
        self.x.XKeysymToKeycode.argtypes=[c.c_void_p,c.c_ulong]; self.x.XKeysymToKeycode.restype=c.c_uint
        self.t.XTestFakeKeyEvent.argtypes=[c.c_void_p,c.c_uint,c.c_int,c.c_ulong]
        self.x.XDefaultScreen.argtypes=[c.c_void_p]; self.x.XDefaultScreen.restype=c.c_int
        self.x.XDisplayWidth.argtypes=[c.c_void_p,c.c_int]; self.x.XDisplayHeight.argtypes=[c.c_void_p,c.c_int]
        self.t.XTestFakeMotionEvent.argtypes=[c.c_void_p,c.c_int,c.c_int,c.c_int,c.c_ulong]
        self.t.XTestFakeButtonEvent.argtypes=[c.c_void_p,c.c_uint,c.c_int,c.c_ulong]
        self.d=self.x.XOpenDisplay(None)
        if not self.d: raise RuntimeError("Could not open X display")
        self.screen=self.x.XDefaultScreen(self.d)
        self.width=self.x.XDisplayWidth(self.d,self.screen);self.height=self.x.XDisplayHeight(self.d,self.screen)
    def close(self):
        if self.d: self.x.XCloseDisplay(self.d);self.d=None
    def __enter__(self):return self
    def __exit__(self,*exc): self.close()
    def move(self,x,y):
        if not self.d or not 0<=x<self.width or not 0<=y<self.height: raise ValueError("Pointer outside private display")
        if not self.t.XTestFakeMotionEvent(self.d,self.screen,int(x),int(y),0): raise RuntimeError("XTest move failed")
        self.x.XFlush(self.d)
    def click(self,x,y,button=1,settle=.12):
        if button not in (1,2,3) or not 0<=settle<=5:raise ValueError("Invalid click")
        self.move(x,y);time.sleep(.04)
        if not self.t.XTestFakeButtonEvent(self.d,button,1,0): raise RuntimeError("XTest press failed")
        self.x.XFlush(self.d);time.sleep(.04)
        if not self.t.XTestFakeButtonEvent(self.d,button,0,0):raise RuntimeError("XTest release failed")
        self.x.XFlush(self.d);time.sleep(settle)
    def key(self,name):
        if not self.d or name not in ("Escape","Return","Tab"): raise ValueError("Unsupported test key")
        key=self.x.XKeysymToKeycode(self.d,self.x.XStringToKeysym(name.encode("ascii")))
        if not key: raise RuntimeError("X11 keycode unavailable")
        for down in (1,0):
            if not self.t.XTestFakeKeyEvent(self.d,key,down,0): raise RuntimeError("XTest key failed")
            self.x.XFlush(self.d);time.sleep(.05)
    def screenshot(self,path):
        with Path(path).open("xb") as f: ImageGrab.grab(xdisplay=os.environ["DISPLAY"]).save(f,format="PNG")
