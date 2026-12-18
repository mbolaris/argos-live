"""Owner-only native diagnostic files; never follow links or widen permissions."""
import os
from pathlib import Path
import re
import stat
import sys

from .storage import safe_local


def private_log(path):
    if sys.platform != 'linux':
        raise ValueError('Owner-only diagnostics require Linux')
    path = safe_local(Path(path))
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
            info.st_mode & 0o077 or info.st_nlink != 1):
        os.close(fd)
        raise ValueError('Diagnostic log must be an owner-only regular file')
    return os.fdopen(fd, 'ab', buffering=0)


def allocation_diagnostics(path):
    """Return bounded allocation labels and numbers without exposing log text."""
    path = safe_local(Path(path))
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
                    info.st_mode & 0o077 or info.st_nlink != 1):
                return {'available': False}
            with os.fdopen(fd, 'rb') as stream:
                fd = -1
                stream.seek(0, os.SEEK_END)
                stream.seek(max(0, stream.tell() - 65536))
                text = stream.read(65536).decode(errors='replace')
        finally:
            if fd >= 0:
                os.close(fd)
    except OSError:
        return {'available': False}
    pattern = (r'\b(CPU(?:_Mapped|_REPACK)?|AMX|BLAS|CUDA\d{1,2}|Vulkan\d{1,2})'
               r'\s+(model|KV|compute) buffer size\s*=\s*(\d{1,9}(?:\.\d{1,6})?) MiB')
    buffers = [{'backend': match[1], 'kind': match[2], 'mib': float(match[3])}
               for match in re.finditer(pattern, text)]
    layers = [{'offloaded': int(match[1]), 'total': int(match[2])}
              for match in re.finditer(r'offloaded (\d{1,4})/(\d{1,4}) layers to GPU', text)]
    return {'available': True, 'buffers': buffers[-32:], 'layers': layers[-4:]}


CPU_BUFFER_BACKENDS = frozenset({'CPU', 'CPU_Mapped', 'CPU_REPACK', 'AMX', 'BLAS'})


def cpu_only_allocations(allocations):
    """True when Ollama's own allocation log shows the model entirely on CPU buffers.

    AMX and CPU_REPACK are CPU weight layouts (Intel AMX tiles, repacked CPU
    tensors), not devices. Ollama can count them in size_vram, so ps then
    reports a CPU-only model as split.
    """
    if not isinstance(allocations, dict) or allocations.get('available') is not True:
        return False
    buffers = allocations.get('buffers') or []
    if not any(item.get('kind') == 'model' for item in buffers):
        return False
    if any(item.get('backend') not in CPU_BUFFER_BACKENDS for item in buffers):
        return False
    return all(item.get('offloaded') == 0 for item in allocations.get('layers') or [])
