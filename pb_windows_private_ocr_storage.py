"""Windows-only private OCR storage using native ACLs, DPAPI and CRT locks.

No source authority is stored here. No pywin32 dependency. An owner-private
local directory is required; existing directory permissions are never changed.
DPAPI uses current-user protection, not machine-wide protection.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as w
from contextlib import contextmanager
from functools import lru_cache
import os
from pathlib import Path
import stat
import tempfile

if os.name != "nt":
    raise ImportError("Windows OCR storage requires Windows")

import msvcrt

_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_adv = ctypes.WinDLL("advapi32", use_last_error=True)
_crypt = ctypes.WinDLL("crypt32", use_last_error=True)
_P = ctypes.c_void_p
_DWORD = w.DWORD
_BOOL = w.BOOL
_OWNER_DACL = 0x00000001 | 0x00000004
_DACL_PROTECTED = 0x1000
_FILE_ALL_ACCESS = 0x1F01FF
_REPARSE = 0x400
_OVERHEAD = 16384


def _api(lib, name, restype, *argtypes):
    fn = getattr(lib, name)
    fn.restype = restype
    fn.argtypes = argtypes
    return fn


_local_free = _api(_kernel, "LocalFree", _P, _P)
_close_handle = _api(_kernel, "CloseHandle", _BOOL, w.HANDLE)
_process = _api(_kernel, "GetCurrentProcess", w.HANDLE)
_open_token = _api(_adv, "OpenProcessToken", _BOOL, w.HANDLE, _DWORD, ctypes.POINTER(w.HANDLE))
_token_info = _api(_adv, "GetTokenInformation", _BOOL, w.HANDLE, ctypes.c_int, _P, _DWORD, ctypes.POINTER(_DWORD))
_sid_to_string = _api(_adv, "ConvertSidToStringSidW", _BOOL, _P, ctypes.POINTER(_P))
_get_security = _api(_adv, "GetNamedSecurityInfoW", _DWORD, w.LPCWSTR, ctypes.c_int, _DWORD,
                    ctypes.POINTER(_P), _P, ctypes.POINTER(_P), _P, ctypes.POINTER(_P))
_get_control = _api(_adv, "GetSecurityDescriptorControl", _BOOL, _P,
                    ctypes.POINTER(w.WORD), ctypes.POINTER(_DWORD))
_get_ace = _api(_adv, "GetAce", _BOOL, _P, _DWORD, ctypes.POINTER(_P))


class _AclInfo(ctypes.Structure):
    _fields_ = [("AceCount", _DWORD), ("AclBytesInUse", _DWORD), ("AclBytesFree", _DWORD)]


_get_acl = _api(_adv, "GetAclInformation", _BOOL, _P, _P, _DWORD, ctypes.c_int)
_convert_sd = _api(_adv, "ConvertStringSecurityDescriptorToSecurityDescriptorW", _BOOL,
                  w.LPCWSTR, _DWORD, ctypes.POINTER(_P), ctypes.POINTER(_DWORD))


class _SecurityAttributes(ctypes.Structure):
    _fields_ = [("nLength", _DWORD), ("lpSecurityDescriptor", _P), ("bInheritHandle", _BOOL)]


_create_dir = _api(_kernel, "CreateDirectoryW", _BOOL, w.LPCWSTR, ctypes.POINTER(_SecurityAttributes))


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", _DWORD), ("pbData", _P)]


_protect = _api(_crypt, "CryptProtectData", _BOOL, ctypes.POINTER(_Blob), w.LPCWSTR,
                _P, _P, _P, _DWORD, ctypes.POINTER(_Blob))
_unprotect = _api(_crypt, "CryptUnprotectData", _BOOL, ctypes.POINTER(_Blob), _P,
                  _P, _P, _P, _DWORD, ctypes.POINTER(_Blob))


def _require(ok):
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())


def _sid_string(sid):
    text = _P()
    _require(_sid_to_string(sid, ctypes.byref(text)))
    try:
        return ctypes.wstring_at(text)
    finally:
        _local_free(text)


@lru_cache(maxsize=1)
def _user_sid():
    token = w.HANDLE()
    _require(_open_token(_process(), 0x0008, ctypes.byref(token)))  # TOKEN_QUERY
    try:
        needed = _DWORD()
        _token_info(token, 1, None, 0, ctypes.byref(needed))  # TokenUser
        if not needed.value:
            raise ValueError("Windows user SID unavailable")
        buf = ctypes.create_string_buffer(needed.value)
        _require(_token_info(token, 1, buf, needed, ctypes.byref(needed)))
        # TOKEN_USER starts with SID_AND_ATTRIBUTES, whose first field is PSID.
        sid = ctypes.cast(buf, ctypes.POINTER(_P))[0]
        return _sid_string(sid)
    finally:
        _close_handle(token)


def _no_reparse(path):
    path = Path(path).absolute()
    if len(path.drive) != 2 or path.drive[1] != ":":
        raise ValueError("OCR cache requires a local Windows drive")
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & _REPARSE:
            raise ValueError("OCR cache reparse point is forbidden")
    return path


def _validate_acl(path, *, protected=False):
    owner, dacl, descriptor = _P(), _P(), _P()
    rc = _get_security(str(path), 1, _OWNER_DACL, ctypes.byref(owner), None,
                       ctypes.byref(dacl), None, ctypes.byref(descriptor))
    if rc:
        if descriptor:
            _local_free(descriptor)
        raise ctypes.WinError(rc)
    try:
        sid = _user_sid()
        if not owner or not dacl or _sid_string(owner) != sid:
            raise ValueError("Windows OCR cache is not owned by current user")
        control, revision = w.WORD(), _DWORD()
        _require(_get_control(descriptor, ctypes.byref(control), ctypes.byref(revision)))
        if protected and not control.value & _DACL_PROTECTED:
            raise ValueError("Windows OCR cache directory requires protected private DACL")
        info = _AclInfo()
        _require(_get_acl(dacl, ctypes.byref(info), ctypes.sizeof(info), 2))
        full = False
        for index in range(info.AceCount):
            ace = _P()
            _require(_get_ace(dacl, index, ctypes.byref(ace)))
            header = ctypes.string_at(ace, 8)
            # Accept only ordinary ACCESS_ALLOWED_ACE for this user.
            if header[0] != 0 or int.from_bytes(header[2:4], "little") < 12:
                raise ValueError("unsupported Windows OCR cache ACL")
            if _sid_string(ace.value + 8) != sid:
                raise ValueError("Windows OCR cache ACL grants another principal")
            mask = int.from_bytes(header[4:8], "little")
            if not header[1] & 0x08 and mask & _FILE_ALL_ACCESS == _FILE_ALL_ACCESS:
                full = True
        if not full:
            raise ValueError("Windows OCR cache owner access is incomplete")
    finally:
        if descriptor:
            _local_free(descriptor)


def private_directory(root):
    root = _no_reparse(root)
    if not stat.S_ISDIR(root.stat().st_mode):
        raise ValueError("Windows OCR cache root is not a directory")
    _validate_acl(root, protected=True)
    return root


def create_private_directory(root):
    root = Path(root).absolute()
    _no_reparse(root.parent)
    sid = _user_sid()
    descriptor = _P()
    # Explicit owner and protected DACL inherited only by child files/dirs.
    sddl = f"O:{sid}D:P(A;OICI;FA;;;{sid})"
    _require(_convert_sd(sddl, 1, ctypes.byref(descriptor), None))
    try:
        attrs = _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), descriptor, False)
        if not _create_dir(str(root), ctypes.byref(attrs)):
            error = ctypes.get_last_error()
            if error != 183:  # ERROR_ALREADY_EXISTS
                raise ctypes.WinError(error)
    finally:
        _local_free(descriptor)
    return private_directory(root)


def trusted_file(path):
    path = _no_reparse(path)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("untrusted Windows OCR cache file")
    _validate_acl(path)
    return info


def _transform(payload, *, encrypt):
    source = ctypes.create_string_buffer(payload)
    incoming = _Blob(len(payload), ctypes.cast(source, _P))
    outgoing = _Blob()
    if encrypt:
        ok = _protect(ctypes.byref(incoming), "PlanReader private OCR", None, None,
                      None, 1, ctypes.byref(outgoing))
    else:
        ok = _unprotect(ctypes.byref(incoming), None, None, None,
                        None, 1, ctypes.byref(outgoing))
    _require(ok)
    try:
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        if outgoing.pbData:
            _local_free(outgoing.pbData)


def seal(data):
    encrypted = _transform(data, encrypt=True)
    if len(encrypted) > len(data) + _OVERHEAD:
        raise ValueError("unexpected DPAPI envelope size")
    return encrypted


def read(path, limit):
    info = trusted_file(path)
    if info.st_size > limit + _OVERHEAD:
        raise ValueError("oversized Windows OCR checkpoint")
    with open(path, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_nlink) != (info.st_dev, info.st_ino, 1):
            raise ValueError("Windows OCR checkpoint changed during open")
        raw = stream.read(limit + _OVERHEAD + 1)
    if len(raw) > limit + _OVERHEAD:
        raise ValueError("oversized Windows OCR checkpoint")
    data = _transform(raw, encrypt=False)
    if len(data) > limit:
        raise ValueError("oversized decrypted OCR checkpoint")
    return data


@contextmanager
def writer_lock(directory):
    directory = private_directory(directory)
    lock_path = directory / ".ocr-lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_BINARY, 0o600)
    try:
        info = trusted_file(lock_path)
        opened = os.fstat(fd)
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            raise ValueError("Windows OCR lock changed during open")
        if not opened.st_size:
            os.write(fd, b"\0")
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)


def publish_encrypted(path, encrypted):
    """Caller holds the directory lock. Input is already DPAPI-protected."""
    private_directory(path.parent)
    stage = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            stage = Path(stream.name)
            trusted_file(stage)
            stream.write(encrypted)
            stream.flush()
            os.fsync(stream.fileno())
        if path.exists():
            trusted_file(path)
        os.replace(stage, path)
        trusted_file(path)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)
