"""Use the login keychain. No command-line arguments, files or logs contain secret values."""
from __future__ import annotations

import ctypes as c
from functools import lru_cache
import sys


class VaultError(Exception):
    pass


@lru_cache
def _security():
    if sys.platform != 'darwin':
        raise VaultError()
    sec = c.CDLL('/System/Library/Frameworks/Security.framework/Security')
    ptr, size, text = c.c_void_p, c.c_uint32, c.c_char_p
    sec.SecKeychainFindGenericPassword.argtypes = [
        ptr, size, text, size, text, c.POINTER(size), c.POINTER(ptr), c.POINTER(ptr)]
    sec.SecKeychainAddGenericPassword.argtypes = [ptr, size, text, size, text, size, text, ptr]
    sec.SecKeychainItemModifyAttributesAndData.argtypes = [ptr, ptr, size, text]
    sec.SecKeychainItemFreeContent.argtypes = [ptr, ptr]
    cf = c.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
    cf.CFRelease.argtypes = [ptr]
    cf.CFRelease.restype = None
    return sec, cf


class Keychain:
    def _access(self, service, account, operation, value=None):
        sec, cf = _security()
        if not service.startswith('ai.journeybench.'):
            raise VaultError()
        name, owner = service.encode(), account.encode()
        args = (None, len(name), name, len(owner), owner)
        n, buf, item = c.c_uint32(), c.c_void_p(), c.c_void_p()
        read = operation == 'read'
        try:
            code = sec.SecKeychainFindGenericPassword(
                *args, c.byref(n) if read else None, c.byref(buf) if read else None, c.byref(item))
            if code not in (0, -25300):  # errSecItemNotFound
                raise VaultError()
            if operation == 'exists':
                return code == 0
            if read:
                if code or not n.value or not buf.value:
                    raise VaultError()
                return c.string_at(buf, n.value).decode('utf-8')
            data = value.encode()
            result = (sec.SecKeychainAddGenericPassword(*args, len(data), data, None)
                      if code else sec.SecKeychainItemModifyAttributesAndData(item, None, len(data), data))
            if result:
                raise VaultError()
        finally:
            if buf.value:
                sec.SecKeychainItemFreeContent(None, buf)
            if item.value:
                cf.CFRelease(item)

    def exists(self, service, account):
        return self._access(service, account, 'exists')

    def read(self, service, account):
        return self._access(service, account, 'read')

    def save(self, service, account, value):
        self._access(service, account, 'write', value)
