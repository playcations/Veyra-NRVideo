import ctypes as c, sys, time
x=c.CDLL('libX11.so.6'); t=c.CDLL('libXtst.so.6')
x.XOpenDisplay.restype=c.c_void_p; x.XOpenDisplay.argtypes=[c.c_char_p]
x.XKeysymToKeycode.argtypes=[c.c_void_p,c.c_ulong]; x.XKeysymToKeycode.restype=c.c_ubyte
x.XSetInputFocus.argtypes=[c.c_void_p,c.c_ulong,c.c_int,c.c_ulong]; x.XFlush.argtypes=[c.c_void_p]
t.XTestFakeKeyEvent.argtypes=[c.c_void_p,c.c_uint,c.c_int,c.c_ulong]
d=x.XOpenDisplay(None); wid=int(sys.argv[1],16); ks=int(sys.argv[2],16)
x.XSetInputFocus(d,wid,2,0); k=x.XKeysymToKeycode(d,ks)
t.XTestFakeKeyEvent(d,k,1,0); x.XFlush(d); time.sleep(0.05); t.XTestFakeKeyEvent(d,k,0,0); x.XFlush(d)
