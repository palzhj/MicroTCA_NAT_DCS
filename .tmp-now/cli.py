import sys, time, socket
class MCH:
    def __init__(self, host, timeout=8):
        self.s = socket.create_connection((host, 23), timeout=timeout)
        self.s.settimeout(timeout); self.buf=b''
    def rd(self, wait=8.0, quiet=0.8):
        self.buf=b''; end=time.time()+wait; last=time.time()
        while time.time()<end:
            try:
                c=self.s.recv(8192)
                if not c: break
                self.buf+=c; last=time.time()
            except Exception:
                if self.buf and time.time()-last>quiet: break
        out=bytearray(); b=self.buf; i=0
        while i<len(b):
            if b[i]==255 and i+2<len(b):
                i+= 3 if b[i+1] in (251,252,253,254) else 2; continue
            out.append(b[i]); i+=1
        return out.decode('latin-1')
    def cmd(self, c, wait=10.0):
        self.s.sendall(c.encode()+b'\r\n'); return self.rd(wait)

m=MCH('192.168.1.41'); time.sleep(1.2); m.rd(2.0)
for c in sys.argv[1:]:
    print(f"===== {c} =====\n{m.cmd(c)}")
m.s.close()
