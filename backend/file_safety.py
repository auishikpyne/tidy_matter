"""Safe handling of anything from a request that becomes part of a file path.

Rule: never build a path from user input directly. Clean the name, give the
stored file a unique name, and confirm the final path is inside the folder we
meant to write to.
"""
import os
import re
import uuid

from fastapi import HTTPException, UploadFile

# Client and firm case documents (passports, certificates, scans, photos)
CASE_DOC_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}
# Legal research library uploads
RESEARCH_EXTENSIONS = {".pdf", ".docx", ".txt"}

MAX_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB

_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str | None) -> str:
    """Return a display-safe file name: no folders, no odd characters."""
    # Take only the last part, whether the client used / or \
    base = (name or "").replace("\\", "/").split("/")[-1]
    base = _UNSAFE_CHARS.sub("_", base).strip("._")
    if not base:
        base = "upload"
    stem, ext = os.path.splitext(base)
    return stem[:100] + ext.lower()[:10]


def safe_id(value: str, field: str = "id") -> str:
    """Accept only simple ids (letters, digits, - and _), used as folder or file names."""
    if not isinstance(value, str) or not _ID_PATTERN.match(value):
        raise HTTPException(status_code=400, detail=f"Invalid {field}.")
    return value


def path_inside(base_dir: str, *parts: str) -> str:
    """Join parts onto base_dir and refuse any result that lands outside it."""
    base = os.path.realpath(base_dir)
    target = os.path.realpath(os.path.join(base, *parts))
    if os.path.commonpath([base, target]) != base:
        raise HTTPException(status_code=400, detail="Invalid file path.")
    return target


def check_extension(filename: str, allowed: set[str]) -> str:
    ext = os.path.splitext(filename)[1].lower()
    if ext not in allowed:
        allowed_list = ", ".join(sorted(allowed))
        raise HTTPException(status_code=415, detail=f"File type not allowed. Use one of: {allowed_list}.")
    return ext


async def save_upload(file: UploadFile, target_dir: str, allowed: set[str]) -> tuple[str, str]:
    """Save an upload under a unique name inside target_dir.

    Returns (saved_path, display_name). The display name is the cleaned
    original name for showing to people; the stored name adds a random prefix
    so two uploads with the same name never overwrite each other.
    """
    display_name = safe_filename(file.filename)
    check_extension(display_name, allowed)

    os.makedirs(target_dir, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex[:12]}_{display_name}"
    saved_path = path_inside(target_dir, stored_name)

    size = 0
    try:
        with open(saved_path, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="File is larger than 25 MB.")
                out.write(chunk)
    except BaseException:
        # Never leave a partial file behind
        if os.path.exists(saved_path):
            os.remove(saved_path)
        raise

    if size == 0:
        os.remove(saved_path)
        raise HTTPException(status_code=400, detail="The file is empty.")

    return saved_path, display_name
