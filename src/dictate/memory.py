"""Keep the process small: return freed model buffers, and notice growth that survives that."""
import ctypes
import os

GIGABYTE = 1_000_000_000
CACHE_LIMIT_BYTES = GIGABYTE // 2
MAX_GROWTH_BYTES = 3 * GIGABYTE
RUSAGE_INFO_V0 = 0


class ProcessUsage(ctypes.Structure):
    """rusage_info_v0 from <sys/resource.h>."""

    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(name, ctypes.c_uint64) for name in (
        "user_time", "system_time", "package_idle_wakeups", "interrupt_wakeups", "pageins", "wired_size",
        "resident_size", "physical_footprint", "start_time", "exit_time")]


def footprint_bytes() -> int:
    """Memory macOS charges to this process, the figure Activity Monitor shows."""
    usage = ProcessUsage()
    library = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
    if library.proc_pid_rusage(os.getpid(), RUSAGE_INFO_V0, ctypes.byref(usage)):
        raise OSError(ctypes.get_errno(), "Could not read this process's memory use")
    return usage.physical_footprint


def limit_inference_cache():
    """Cap the buffers MLX may hold during one dictation. Its own limit is most of the Mac's memory."""
    import mlx.core as mx

    mx.set_cache_limit(CACHE_LIMIT_BYTES)


def release_inference_memory():
    """Return freed buffers to macOS.

    MLX keeps every freed buffer for reuse. Dictations differ in length, so few buffers fit the next one and
    the process grows by gigabytes a day without this.
    """
    import mlx.core as mx

    mx.clear_cache()
