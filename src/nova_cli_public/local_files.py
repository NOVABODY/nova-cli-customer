"""Replace local text files without a predictable intermediate name."""

import os
import secrets
from pathlib import Path


def write_text_atomic(path: Path, text: str, *, mode: int = 0o666) -> None:
    """Write beside the destination, then replace it. The umask still applies to mode."""
    temporary = path.with_name(f".nova-{secrets.token_hex(16)}.tmp")
    # O_EXCL refuses an existing name, including a link.
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as target:
            target.write(text)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
