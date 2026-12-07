# -*- coding: utf-8 -*-
"""用 ctypes 直接调 COM 的 IShellLink，创建 .lnk 快捷方式（不依赖 PowerShell / pywin32）"""
import ctypes
from ctypes import POINTER, byref, c_void_p, c_ulong
from ctypes import wintypes

ole32 = ctypes.WinDLL("ole32")
HRESULT = ctypes.c_long


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(text):
    p = text.strip("{}").split("-")
    g = GUID()
    g.Data1 = int(p[0], 16)
    g.Data2 = int(p[1], 16)
    g.Data3 = int(p[2], 16)
    rest = p[3] + p[4]
    for i in range(8):
        g.Data4[i] = int(rest[2 * i:2 * i + 2], 16)
    return g


CLSID_SHELLLINK = _guid("{00021401-0000-0000-C000-000000000046}")
IID_ISHELLLINKW = _guid("{000214F9-0000-0000-C000-000000000046}")
IID_IPERSISTFILE = _guid("{0000010B-0000-0000-C000-000000000046}")
CLSCTX_INPROC_SERVER = 1


def _method(ptr, index, restype, *argtypes):
    """取 COM 接口虚表里的第 index 个函数"""
    vtbl = ctypes.cast(ptr, POINTER(POINTER(c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)
    return proto(vtbl[index])


def create_shortcut(lnk_path, target, args="", workdir="", icon="", desc=""):
    """在当前用户桌面/开始菜单创建快捷方式。失败抛异常。"""
    ole32.CoInitialize(None)
    psl = c_void_p()
    hr = ole32.CoCreateInstance(byref(CLSID_SHELLLINK), None, CLSCTX_INPROC_SERVER,
                                byref(IID_ISHELLLINKW), byref(psl))
    if hr != 0:
        ole32.CoUninitialize()
        raise OSError(f"CoCreateInstance 失败 0x{hr & 0xFFFFFFFF:08X}")

    try:
        f = _method(psl, 20, HRESULT, wintypes.LPCWSTR, c_void_p, wintypes.DWORD)  # SetPath
        f(psl, target, None, 0)
        if args:
            _method(psl, 11, HRESULT, wintypes.LPCWSTR)(psl, args)                  # SetArguments
        if workdir:
            _method(psl, 9, HRESULT, wintypes.LPCWSTR)(psl, workdir)                # SetWorkingDirectory
        if icon:
            _method(psl, 17, HRESULT, wintypes.LPCWSTR, ctypes.c_int)(psl, icon, 0)  # SetIconLocation
        if desc:
            _method(psl, 7, HRESULT, wintypes.LPCWSTR)(psl, desc)                   # SetDescription

        ppf = c_void_p()
        hr = _method(psl, 0, HRESULT, c_void_p, POINTER(c_void_p))(
            psl, ctypes.cast(byref(IID_IPERSISTFILE), c_void_p), byref(ppf))
        if hr != 0 or not ppf:
            raise OSError(f"QueryInterface(IPersistFile) 失败 0x{hr & 0xFFFFFFFF:08X}")
        hr = _method(ppf, 6, HRESULT, wintypes.LPCWSTR, wintypes.BOOL)(ppf, lnk_path, True)
        if hr != 0:
            raise OSError(f"IPersistFile::Save 失败 0x{hr & 0xFFFFFFFF:08X}")
        _method(ppf, 2, c_ulong)(ppf)
    finally:
        _method(psl, 2, c_ulong)(psl)
        ole32.CoUninitialize()
    return lnk_path
