"""Runtime configuration, read from environment variables.

PHOTO_ROOT     folder that holds the photos (inside the container: /photos)
DATA_DIR       where LPL keeps its database, previews and XMP backups (/data)
SCAN_INTERVAL  seconds between automatic rescans (0 = only on startup / on demand)
LPL_PASSWORD   optional shared password for the web UI and the PC agent
PREVIEW_WORKERS number of threads used to extract previews
WEB_DIR        folder with the built web UI (served at /)
LPL_MODE       "nas" (default: one photo folder, PHOTO_ROOT) or "local" (a PC's own library: several folders
               added in the web app, darktable opened directly, "Send to NAS") or "host" (a PC hosts its own photo
               folders for its other devices: the NAS server, unchanged, over that PC's folders; darktable on that PC
               edits in place. docs/host-from-pc.md)
EXIFTOOL       path of the exiftool program (default: "exiftool" on the PATH)
TZ             time zone, as Area/City (e.g. Europe/Lisbon): where a day ends for the list of edits (saves of one
               device on one photo on one day are one entry). Unset: the system's local time (UTC in Docker).
JOB_RETRY_SECONDS  a job an agent took but never reported done is handed to that agent again after this many
               seconds (default 1800 = 30 min; 0 = never, as before). Long enough for the longest normal job
               (an "edit" of many RAW files over a slow remote link, which the PC agent reports only when all are
               copied), short enough that a phone app that died with a job gets it back the next time it is opened.

Local mode only (set by the PC agent, which hosts the local library):
LPL_DARKTABLE  darktable program, LPL_DT_LIBRARY its library file, LPL_BRIDGE_DIR the bridge folder
LPL_NAS_URL / LPL_NAS_PASSWORD  where "Send to NAS" uploads to

Host mode only (set by the PC agent):
LPL_HOST_AGENT the id of the agent running on the hosting PC: its edit jobs open darktable in place, no copies
LPL_ROOTS      photo folders (separated by os.pathsep) added to the library at start
LPL_LOW_PRIORITY  "1": the preview threads run at low priority (the PC is in use while the first pass runs)
LPL_DT_LIBRARY may be "default": darktable is started with its own library (the one the PC's owner uses)
"""
import os
from pathlib import Path


class Config:
    def __init__(self) -> None:
        self.photo_root = Path(os.environ.get("PHOTO_ROOT", "/photos")).resolve()
        self.data_dir = Path(os.environ.get("DATA_DIR", "/data")).resolve()
        self.scan_interval = int(os.environ.get("SCAN_INTERVAL", "900"))
        self.password = os.environ.get("LPL_PASSWORD", "")
        self.preview_workers = int(os.environ.get("PREVIEW_WORKERS", "2"))
        self.web_dir = Path(os.environ.get("WEB_DIR", str(Path(__file__).resolve().parent.parent / "web_dist")))
        self.thumb_size = int(os.environ.get("THUMB_SIZE", "480"))
        self.large_size = int(os.environ.get("LARGE_SIZE", "1920"))
        self.write_series_tags = os.environ.get("WRITE_SERIES_TAGS", "1") != "0"
        self.mode = os.environ.get("LPL_MODE", "nas")
        self.exiftool = os.environ.get("EXIFTOOL", "exiftool")
        self.job_retry_seconds = int(os.environ.get("JOB_RETRY_SECONDS", "1800"))
        self.tz = os.environ.get("TZ", "").strip()
        self.darktable = os.environ.get("LPL_DARKTABLE", "")
        self.dt_library = os.environ.get("LPL_DT_LIBRARY", "")
        self.bridge_dir = Path(os.environ.get("LPL_BRIDGE_DIR", str(self.data_dir / "bridge")))
        self.nas_url = os.environ.get("LPL_NAS_URL", "").rstrip("/")
        self.nas_password = os.environ.get("LPL_NAS_PASSWORD", "")
        self.host_agent = os.environ.get("LPL_HOST_AGENT", "")
        self.host_roots = [r for r in os.environ.get("LPL_ROOTS", "").split(os.pathsep) if r.strip()]
        self.low_priority = os.environ.get("LPL_LOW_PRIORITY", "") == "1"

    @property
    def local(self) -> bool:
        return self.mode == "local"

    @property
    def host(self) -> bool:
        """A PC hosting its own folders for its other devices: everything else behaves as in NAS mode."""
        return self.mode == "host"

    @property
    def multi_root(self) -> bool:
        """Several photo folders added on the PC (local and host mode) instead of one PHOTO_ROOT."""
        return self.mode in ("local", "host")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "lpl.sqlite"

    @property
    def preview_dir(self) -> Path:
        return self.data_dir / "previews"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "xmp-backups"

    def ensure_dirs(self) -> None:
        for d in (self.data_dir, self.preview_dir, self.backup_dir):
            d.mkdir(parents=True, exist_ok=True)


RAW_EXTS = {
    "raf", "nef", "nrw", "cr2", "cr3", "crw", "arw", "srf", "sr2", "dng", "orf", "rw2", "rwl",
    "pef", "srw", "x3f", "3fr", "fff", "iiq", "mos", "mrw", "kdc", "dcr", "erf", "raw",
}
IMG_EXTS = {"jpg", "jpeg", "tif", "tiff", "png", "webp"}
SUPPORTED_EXTS = RAW_EXTS | IMG_EXTS
SKIP_DIRS = {"@eaDir", "#recycle", "#snapshot", ".@__thumb", "@Recycle", ".Trash-1000", "$RECYCLE.BIN", "System Volume Information"}

config = Config()
