"""Looking through a game client's memory, read-only: the Windows calls and the walk over its
readable regions, shared by every search (gear.py, digitalize.py, zones.py, quests.py, bazaar.py).

Nothing here writes to the game: handles are opened with query and read rights only.
"""
import ctypes
import ctypes.wintypes as W

PROCESS_VM_READ, PROCESS_QUERY_INFORMATION = 0x0010, 0x0400
MEM_COMMIT, PAGE_GUARD, PAGE_NOACCESS = 0x1000, 0x100, 0x01
READABLE = 0x02 | 0x04 | 0x20 | 0x40          # PAGE_READONLY, READWRITE, EXECUTE_READ, EXECUTE_READWRITE
TOP = 0x7FFF0000                               # the end of a 32-bit client's own memory


class MBI(ctypes.Structure):
    """Windows' MEMORY_BASIC_INFORMATION."""
    _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p), ("AllocationProtect", W.DWORD),
                ("PartitionId", W.WORD), ("RegionSize", ctypes.c_size_t), ("State", W.DWORD),
                ("Protect", W.DWORD), ("Type", W.DWORD)]


def kernel32():
    """kernel32 with the argument types of the calls used here (a 64-bit Python reads a 32-bit game)."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    k32.VirtualQueryEx.restype = ctypes.c_size_t
    k32.VirtualQueryEx.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    k32.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                      ctypes.POINTER(ctypes.c_size_t)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    return k32


def readable(mbi):
    """Whether a region can be read: committed, readable, not a guard page."""
    return mbi.State == MEM_COMMIT and bool(mbi.Protect & READABLE) and not mbi.Protect & PAGE_GUARD


def regions(k32, h, start=0, end=TOP):
    """(base, size) of each readable region of the process `h` from `start` up to `end`."""
    addr, mbi = start, MBI()
    while h and addr < end and k32.VirtualQueryEx(h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        base, size = mbi.BaseAddress or 0, mbi.RegionSize
        if size == 0:
            break
        if readable(mbi):
            yield base, size
        addr = base + size
