"""Confinement des processus sous Windows : démarrage suspendu et un Job Object par worker.

Protocole : CreateProcess en état SUSPENDU -> AssignProcessToJobObject -> IsProcessInJob
(confirmation) -> reprise du processus. Aucune instruction du worker ne s'exécute avant que son
appartenance au job soit confirmée.

ATTENTION : ce module n'a pas pu être exécuté par son auteur (environnement Linux). Il est écrit
d'après la documentation Win32 et c'est précisément ce que le spike doit valider.
"""

from __future__ import annotations

import sys

if sys.platform != "win32":  # pragma: no cover
    msg = "module réservé à Windows"
    raise ImportError(msg)

import ctypes
import subprocess
from ctypes import wintypes
from pathlib import Path
from typing import Any

import psutil  # type: ignore[import-untyped]

from sensoriq.execution.limits import job_limits

START_MODE = "création suspendue -> Job Object -> appartenance confirmée -> reprise"

CREATE_SUSPENDED = 0x00000004
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
PROCESS_SET_QUOTA = 0x0100
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SEM_FAILCRITICALERRORS = 0x0001
SEM_NOGPFAULTERRORBOX = 0x0002
SEM_NOOPENFILEERRORBOX = 0x8000

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class IoCounters(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_ulonglong),
        ("WriteOperationCount", ctypes.c_ulonglong),
        ("OtherOperationCount", ctypes.c_ulonglong),
        ("ReadTransferCount", ctypes.c_ulonglong),
        ("WriteTransferCount", ctypes.c_ulonglong),
        ("OtherTransferCount", ctypes.c_ulonglong),
    ]


class JobBasicLimitInformation(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
        ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class JobExtendedLimitInformation(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JobBasicLimitInformation),
        ("IoInfo", IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),  # limite PAR PROCESSUS
        ("JobMemoryLimit", ctypes.c_size_t),  # limite AGRÉGÉE du job
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class JobBasicAccountingInformation(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", wintypes.LARGE_INTEGER),
        ("TotalKernelTime", wintypes.LARGE_INTEGER),
        ("ThisPeriodTotalUserTime", wintypes.LARGE_INTEGER),
        ("ThisPeriodTotalKernelTime", wintypes.LARGE_INTEGER),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


_kernel32.CreateJobObjectW.restype = wintypes.HANDLE
_kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
_kernel32.SetInformationJobObject.restype = wintypes.BOOL
_kernel32.SetInformationJobObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
]
_kernel32.QueryInformationJobObject.restype = wintypes.BOOL
_kernel32.QueryInformationJobObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    wintypes.LPVOID,
    wintypes.DWORD,
    wintypes.LPVOID,
]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
_kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_kernel32.IsProcessInJob.restype = wintypes.BOOL
_kernel32.IsProcessInJob.argtypes = [
    wintypes.HANDLE,
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.BOOL),
]
_kernel32.TerminateJobObject.restype = wintypes.BOOL
_kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
_kernel32.CloseHandle.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.SetErrorMode.restype = wintypes.UINT
_kernel32.SetErrorMode.argtypes = [wintypes.UINT]


def popen_kwargs() -> dict[str, Any]:
    """Nouveau groupe de processus : Ctrl+C du superviseur ne se propage pas."""
    return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}


def spawn(cmd: list[str], *, cwd: Path, stdout: Any) -> subprocess.Popen[bytes]:
    """Crée le worker SUSPENDU : son thread principal ne s'exécute pas avant ``resume``."""
    return subprocess.Popen(  # noqa: S603  (commande construite par le banc, sans entrée externe)
        cmd,
        cwd=cwd,
        stdout=stdout,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | CREATE_SUSPENDED,
    )


def resume(popen: subprocess.Popen[bytes]) -> None:
    """Reprend le processus suspendu (psutil appelle NtResumeProcess)."""
    psutil.Process(popen.pid).resume()


class Containment:
    """Un Job Object par worker : fils inclus, arrêt garanti, fermeture = mort des membres.

    Deux limites mémoire DISTINCTES existent (voir ``limits.MECHANISMS``) :
    - ``process_memory_limit_mb`` : JOB_OBJECT_LIMIT_PROCESS_MEMORY, appliquée à CHAQUE processus ;
    - ``aggregate_memory_limit_mb`` : JOB_OBJECT_LIMIT_JOB_MEMORY, appliquée au TOTAL du job.
    """

    def __init__(
        self,
        process_memory_limit_mb: int | None = None,
        aggregate_memory_limit_mb: int | None = None,
    ) -> None:
        job = _kernel32.CreateJobObjectW(None, None)
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        self._job: Any = job
        limits = job_limits(process_memory_limit_mb, aggregate_memory_limit_mb)
        info = JobExtendedLimitInformation()
        info.BasicLimitInformation.LimitFlags = limits.flags
        info.ProcessMemoryLimit = limits.process_memory_bytes
        info.JobMemoryLimit = limits.job_memory_bytes
        ok = _kernel32.SetInformationJobObject(
            self._job,
            JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            error = ctypes.WinError(ctypes.get_last_error())
            _kernel32.CloseHandle(self._job)
            self._job = None
            raise error

    def attach(self, pid: int) -> None:
        handle = _kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not _kernel32.AssignProcessToJobObject(self._job, handle):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            _kernel32.CloseHandle(handle)

    def contains(self, pid: int) -> bool:
        """Confirme l'appartenance au job (IsProcessInJob) : condition de la reprise."""
        if not self._job:
            return False
        handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            result = wintypes.BOOL(0)
            ok = _kernel32.IsProcessInJob(handle, self._job, ctypes.byref(result))
            return bool(ok) and bool(result.value)
        finally:
            _kernel32.CloseHandle(handle)

    def active_processes(self) -> int:
        """Nombre de processus encore actifs dans le job (-1 si la requête échoue)."""
        if not self._job:
            return -1
        info = JobBasicAccountingInformation()
        ok = _kernel32.QueryInformationJobObject(
            self._job,
            JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
            None,
        )
        return int(info.ActiveProcesses) if ok else -1

    def kill_tree(self) -> None:
        if self._job and not _kernel32.TerminateJobObject(self._job, 1):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self) -> None:
        if self._job:
            if not _kernel32.CloseHandle(self._job):
                raise ctypes.WinError(ctypes.get_last_error())
            self._job = None


def die_with_parent() -> bool:
    """Sous Windows, c'est le Job Object (KILL_ON_JOB_CLOSE) du superviseur qui s'en charge."""
    return False


def suppress_crash_dialogs() -> None:
    """Évite qu'une boîte de dialogue d'erreur bloque un worker qui plante (hérité par les fils)."""
    _kernel32.SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX)


def apply_address_space_limit(limit_mb: int) -> None:
    msg = "sous Windows, les limites sont posées par le Job Object du superviseur"
    raise NotImplementedError(msg)


def cgroup_probe() -> dict[str, Any]:
    return {"cgroup_v2": False, "note": "sans objet sous Windows"}
