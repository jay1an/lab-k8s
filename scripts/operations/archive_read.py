"""Sequential reader for offline build archives, never live databases or user files."""

import hashlib
import os
import stat


WINDOW = 8 << 20
BLOCK = 1 << 20


class ArchiveReader:
    """Stream from a newly opened regular file, optionally hashing the whole input.

    On 01 the archive disk and etcd share the host page cache. Advise only
    on ranges already consumed from this descriptor. Never flush caches
    system-wide. Advisory I/O support is independent of integrity checks.
    """

    def __init__(self, stream, *, checksum):
        self.stream = stream
        self.digest = hashlib.sha256() if checksum else None
        self.consumed = self.released = 0
        info = os.fstat(stream.fileno())
        self.release = (
            hasattr(os, 'posix_fadvise') and hasattr(os, 'POSIX_FADV_DONTNEED')
            and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and info.st_size >= WINDOW and stream.tell() == 0
        )

    def read(self, size):
        data = self.stream.read(size)
        if self.digest is not None:
            self.digest.update(data)
        self.consumed += len(data)
        if self.release and size:
            # Keep boundaries aligned even for uneven reads by tarfile.
            end = self.consumed if not data else self.consumed // WINDOW * WINDOW
            if end > self.released:
                try:
                    os.posix_fadvise(self.stream.fileno(), self.released, end - self.released, os.POSIX_FADV_DONTNEED)
                except OSError:
                    self.release = False
                self.released = end
        return data

    def finish(self):
        """Include any padding past the tar terminator and return the complete digest."""
        if self.digest is None:
            raise ValueError('archive checksum was not requested')
        while self.read(BLOCK):
            pass
        return self.digest.hexdigest()
