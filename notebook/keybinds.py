"""Supported single-button Windows shortcuts."""

KEYS = {chr(code): code for code in range(ord("A"), ord("Z") + 1)}
KEYS.update({f"F{number}": 0x6F + number for number in range(1, 13)})
KEYS.update({"鼠标中键": 0x04, "鼠标侧下键（后退）": 0x05, "鼠标侧上键（前进）": 0x06})

DEFAULT_CONSOLE = KEYS["C"]
DEFAULT_BINO = KEYS["鼠标侧上键（前进）"]


def label(code: int) -> str:
    return next(name for name, value in KEYS.items() if value == code)


def validated(code, default: int) -> int:
    return code if type(code) is int and code in KEYS.values() else default
