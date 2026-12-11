"""Allow one Notebook process per Windows session and notify it on relaunch."""
from __future__ import annotations

import ctypes
from ctypes import wintypes


_NAME = r"Local\COTWNotebook-22fb6db7-1014-4f9b-89e0-6d015f13eac3"
_ERROR_ALREADY_EXISTS = 183
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 258


class SingleInstance:
    def __init__(self, kernel, mutex, activation):
        self._kernel = kernel
        self._mutex = mutex
        self._activation = activation

    @classmethod
    def acquire(cls, name: str = _NAME) -> SingleInstance | None:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateEventW.argtypes = (
            wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR,
        )
        kernel.CreateEventW.restype = wintypes.HANDLE
        kernel.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.SetEvent.argtypes = (wintypes.HANDLE,)
        kernel.SetEvent.restype = wintypes.BOOL
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.restype = wintypes.BOOL

        # Create the auto-reset event first so a relaunch can signal even during startup.
        activation = kernel.CreateEventW(None, False, False, name + "-activate")
        if not activation:
            raise ctypes.WinError(ctypes.get_last_error())

        ctypes.set_last_error(0)
        mutex = kernel.CreateMutexW(None, False, name)
        error = ctypes.get_last_error()
        if not mutex:
            kernel.CloseHandle(activation)
            raise ctypes.WinError(error)

        instance = cls(kernel, mutex, activation)
        if error != _ERROR_ALREADY_EXISTS:
            return instance
        try:
            if not kernel.SetEvent(activation):
                raise ctypes.WinError(ctypes.get_last_error())
            return None
        finally:
            instance.close()

    def take_activation_request(self) -> bool:
        result = self._kernel.WaitForSingleObject(self._activation, 0)
        if result == _WAIT_OBJECT_0:
            return True
        if result == _WAIT_TIMEOUT:
            return False
        raise ctypes.WinError(ctypes.get_last_error())

    def close(self) -> None:
        self._kernel.CloseHandle(self._activation)
        self._kernel.CloseHandle(self._mutex)
