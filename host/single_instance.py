"""One desktop host per Windows logon session, independent of executable version/path."""
import ctypes as c
from ctypes import wintypes as w


class SingleInstance:
    def __init__(self,name=r'Local\NexusView.DesktopHost'):
        self.kernel=c.WinDLL('kernel32',use_last_error=True)
        self.kernel.CreateMutexW.argtypes=[c.c_void_p,w.BOOL,w.LPCWSTR]
        self.kernel.CreateMutexW.restype=w.HANDLE
        self.kernel.CloseHandle.argtypes=[w.HANDLE]
        self.handle=self.kernel.CreateMutexW(None,False,name)
        error=c.get_last_error()
        if not self.handle:raise c.WinError(error)
        self.primary=error!=183
        if not self.primary:self.close()

    def close(self):
        if getattr(self,'handle',None):self.kernel.CloseHandle(self.handle);self.handle=None

    def __del__(self):
        self.close()
