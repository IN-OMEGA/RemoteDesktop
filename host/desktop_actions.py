"""Fixed, session-scoped desktop actions; no shell commands supplied by the web."""
import ctypes
from ctypes import wintypes
import sys
import os
from pathlib import Path
import subprocess
import winreg
import threading


class ScaleSnapshot(ctypes.Structure):
    _fields_=[('adapter_low',ctypes.c_uint32),('adapter_high',ctypes.c_int32),('source',ctypes.c_uint32),('relative',ctypes.c_int32)]


class DisplayScaleRange(ctypes.Structure):
    _fields_ = [
        ('type', ctypes.c_int32), ('size', ctypes.c_uint32),
        ('adapter_low', ctypes.c_uint32), ('adapter_high', ctypes.c_int32),
        ('source', ctypes.c_uint32), ('minimum', ctypes.c_int32),
        ('current', ctypes.c_int32), ('maximum', ctypes.c_int32),
    ]


class AppBarData(ctypes.Structure):
    _fields_=[
        ('cbSize',wintypes.DWORD), ('hWnd',wintypes.HWND),
        ('uCallbackMessage',wintypes.UINT), ('uEdge',wintypes.UINT),
        ('rc',wintypes.RECT), ('lParam',wintypes.LPARAM),
    ]


def prefer_high_performance(process):
    from psutil import HIGH_PRIORITY_CLASS
    process.nice(HIGH_PRIORITY_CLASS)
    exe=str(Path(sys.executable).resolve())
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\DirectX\UserGpuPreferences') as key:
        try:
            current=winreg.QueryValueEx(key,exe)[0]
        except FileNotFoundError:
            current=''
        options=[item for item in current.split(';') if item and not item.startswith('GpuPreference=')]
        preference=';'.join([*options,'GpuPreference=2',''])
        if current!=preference:
            winreg.SetValueEx(key,exe,0,winreg.REG_SZ,preference)


class DesktopActions:
    def __init__(self,native_path):
        self.native_path=native_path
        self.original_scale=None
        self.lock=threading.Lock()

    def taskbar(self, locked=None, *, toggle=False):
        get_window=ctypes.windll.user32.FindWindowW
        get_window.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR]
        get_window.restype=wintypes.HWND
        send=ctypes.windll.shell32.SHAppBarMessage
        send.argtypes=[wintypes.DWORD,ctypes.POINTER(AppBarData)]
        send.restype=ctypes.c_size_t
        with self.lock:
            data=AppBarData(ctypes.sizeof(AppBarData),get_window('Shell_TrayWnd',None))
            if not data.hWnd:raise RuntimeError('Windows taskbar not found.')
            current=send(4,ctypes.byref(data))
            if toggle:locked=bool(current & 1)
            if locked is not None:
                data.lParam=(current & ~1) | (0 if locked else 1)
                send(10,ctypes.byref(data))
                current=send(4,ctypes.byref(data))
            return not bool(current & 1)

    def scale_api(self):
        dll=ctypes.CDLL(str(self.native_path))
        for name in ('rc_save_scale','rc_restore_scale'):
            function=getattr(dll,name);function.argtypes=[ctypes.POINTER(ScaleSnapshot)];function.restype=ctypes.c_uint
        return dll

    @staticmethod
    def read_scale(dll):
        saved = ScaleSnapshot()
        code = dll.rc_save_scale(ctypes.byref(saved))
        if code:
            raise RuntimeError(f'Could not read Windows display scaling (error {code}).')
        return saved

    @staticmethod
    def scale_range(saved):
        # This is the same per-source DPI query used in the native capture bridge.
        query = DisplayScaleRange(-3, ctypes.sizeof(DisplayScaleRange),
                                  saved.adapter_low, saved.adapter_high, saved.source)
        get = ctypes.windll.user32.DisplayConfigGetDeviceInfo
        get.argtypes = [ctypes.POINTER(DisplayScaleRange)]
        get.restype = ctypes.c_long
        code = get(ctypes.byref(query))
        if code:
            raise RuntimeError(f'Could not read Windows display scaling limits (error {code}).')
        return query

    def set_scale(self, dll, saved, limits, percent):
        # The Windows DPI steps start at 100%, then 125%, then 150%.
        relative = limits.minimum + {100: 0, 125: 1, 150: 2}[percent]
        if relative > limits.maximum:
            raise RuntimeError(f'Windows does not support {percent}% scaling on this display.')
        if relative == limits.current:
            return percent
        original = ScaleSnapshot(saved.adapter_low, saved.adapter_high, saved.source, limits.current)
        target = ScaleSnapshot(saved.adapter_low, saved.adapter_high, saved.source, relative)
        code = dll.rc_restore_scale(ctypes.byref(target))
        if code:
            raise RuntimeError(f'Windows rejected {percent}% display scaling (error {code}).')
        if self.original_scale is None:
            self.original_scale = original
        if self.scale_range(target).current != relative:
            raise RuntimeError(f'Windows did not apply {percent}% display scaling.')
        return percent

    def set_display_scale(self, percent):
        with self.lock:
            dll = self.scale_api()
            saved = self.read_scale(dll)
            return self.set_scale(dll, saved, self.scale_range(saved), percent)

    @staticmethod
    def chrome_path():
        candidates=[]
        for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive,r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe') as key:
                    candidates.append(Path(winreg.QueryValue(key,None).strip('"')))
            except OSError:pass
        for root in ('PROGRAMFILES','PROGRAMFILES(X86)','LOCALAPPDATA'):
            if os.environ.get(root):candidates.append(Path(os.environ[root])/'Google/Chrome/Application/chrome.exe')
        for path in candidates:
            if path.is_file():return str(path)
        raise RuntimeError('Google Chrome was not found on the host PC.')

    def launch(self,action):
        if action=='cmd':
            subprocess.Popen([str(Path(os.environ['SYSTEMROOT'])/'System32/cmd.exe')],creationflags=subprocess.CREATE_NEW_CONSOLE)
        elif action in ('chrome','classroom'):
            url='https://classroom.google.com/' if action=='classroom' else 'chrome://newtab/'
            subprocess.Popen([self.chrome_path(),'--new-window',url])
        else:raise ValueError('Action not allowed')

    def prepare(self):
        with self.lock:return self._prepare()

    def _prepare(self):
        errors=[]
        try:
            dll=self.scale_api()
            saved = self.read_scale(dll)
            self.set_scale(dll, saved, self.scale_range(saved), 125)
        except Exception as exc:errors.append(str(exc))
        try:self.launch('chrome')
        except Exception as exc:errors.append(str(exc))
        return errors

    def restore(self):
        try:
            self.restore_scale()
            return []
        except Exception as exc:
            return [str(exc)]

    def restore_scale(self):
        with self.lock:
            if self.original_scale is None:return False
            code=self.scale_api().rc_restore_scale(ctypes.byref(self.original_scale))
            if code:raise RuntimeError(f'Windows rejected the original display scaling (error {code}).')
            self.original_scale=None
            return True
