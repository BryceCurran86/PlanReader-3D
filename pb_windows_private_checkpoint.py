"""Strict Windows ACL checks for owner-private checkpoint storage.

Python 3.13 creates mode-0700 directories with a restricted DACL. Verify
rather than assume that policy, including on existing directories/files.
Administrators and SYSTEM are trusted OS principals, not ordinary users.
"""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
from functools import lru_cache
import os
import re
import stat

if os.name == "nt":
    adv = c.WinDLL("advapi32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.LocalFree.argtypes = [c.c_void_p]
    adv.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, c.POINTER(w.HANDLE)]
    adv.GetTokenInformation.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD, c.POINTER(w.DWORD)]
    adv.ConvertSidToStringSidW.argtypes = [c.c_void_p, c.POINTER(w.LPWSTR)]
    adv.GetSecurityInfo.argtypes = [w.HANDLE, c.c_int, w.DWORD, c.c_void_p, c.c_void_p,
                                   c.c_void_p, c.c_void_p, c.POINTER(c.c_void_p)]
    adv.GetSecurityInfo.restype = w.DWORD
    adv.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        c.c_void_p, w.DWORD, w.DWORD, c.POINTER(w.LPWSTR), c.c_void_p]
    kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p,
                                   w.DWORD, w.DWORD, w.HANDLE]
    kernel.CreateFileW.restype = w.HANDLE


@lru_cache(maxsize=1)
def _current_sid():
    token = w.HANDLE()
    if not adv.OpenProcessToken(kernel.GetCurrentProcess(), 8, c.byref(token)):
        raise c.WinError(c.get_last_error())
    try:
        size = w.DWORD()
        adv.GetTokenInformation(token, 1, None, 0, c.byref(size))
        buf = c.create_string_buffer(size.value)
        if not adv.GetTokenInformation(token, 1, buf, size, c.byref(size)):
            raise c.WinError(c.get_last_error())
        sid = c.cast(buf, c.POINTER(c.c_void_p))[0]
        output = w.LPWSTR()
        if not adv.ConvertSidToStringSidW(sid, c.byref(output)):
            raise c.WinError(c.get_last_error())
        try:
            return output.value
        finally:
            kernel.LocalFree(output)
    finally:
        kernel.CloseHandle(token)


def _validate_sddl(sddl, owner):
    match = re.fullmatch(r"O:([^:]+)D:([PAI]*)(.*)", sddl)
    if not match or match[1] != owner:
        raise ValueError("Windows checkpoint must be owner-private")
    acl = match[3]
    entries = re.findall(r"\(([^()]*)\)", acl)
    if not entries or "".join("(" + e + ")" for e in entries) != acl:
        raise ValueError("Windows checkpoint DACL unavailable or unsupported")
    for entry in entries:
        fields = entry.split(";")
        if len(fields) != 6 or fields[0] != "A" or fields[5] not in {owner, "OW", "SY", "BA"}:
            raise ValueError("Windows checkpoint DACL grants an untrusted principal")


def verify_handle(handle):
    descriptor = c.c_void_p()
    code = adv.GetSecurityInfo(handle, 1, 5, None, None, None, None, c.byref(descriptor))
    if code:
        raise c.WinError(code)
    try:
        output = w.LPWSTR()
        if not adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(
                descriptor, 1, 5, c.byref(output), None):
            raise c.WinError(c.get_last_error())
        try:
            _validate_sddl(output.value, _current_sid())
        finally:
            kernel.LocalFree(output)
    finally:
        kernel.LocalFree(descriptor)


def reject_reparse(path):
    for item in (path, *path.parents):
        if item.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Windows checkpoint reparse point")


def verify_directory(path):
    reject_reparse(path)
    if not path.is_dir():
        raise ValueError("Windows checkpoint is not a directory")
    handle = kernel.CreateFileW(str(path), 0x20000, 7, None, 3, 0x02200000, None)
    if handle == c.c_void_p(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        verify_handle(handle)
    finally:
        kernel.CloseHandle(handle)
