"""File transfer to the router (hexagonal port + adapters).

`FileTransferPort` is the port the template service depends on. Two adapters
implement it:

  * `FtpAdapter`  - Python `ftplib`, port 21 (default, and the supported path on
                    RouterOS 7 / L009).
  * `SftpAdapter` - `paramiko`, port 22.

The port owns the remote layout: callers pass a bare file name and the adapter
resolves it to `flash/hotspot/<name>` (with a fallback to `hotspot/<name>` for
images where the flash directory is not exposed over FTP).

Credentials: the device row is authoritative. `MIKROTIK_FTP_USERNAME` /
`MIKROTIK_FTP_PASSWORD` in the environment override it when an admin wants a
dedicated least-privilege transfer user; otherwise the device's API credentials
are used, which requires the `ftp` policy on that MikroTik user.
"""

from __future__ import annotations

import ftplib
import io
from typing import TYPE_CHECKING, Any, Callable, Protocol

from app.core.config import Settings, get_settings
from app.devices.domain.entities.device import Device
from app.devices.domain.entities.hotspot_template import validate_filename
from app.devices.domain.exceptions import (
    FileTransferAuthError,
    FileTransferError,
    TemplateNotFound,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    import paramiko

try:  # pragma: no cover - exercised through the adapter itself
    import paramiko as _paramiko
except ModuleNotFoundError:  # pragma: no cover
    _paramiko = None  # type: ignore[assignment]


#: Candidate directories, in the order they are tried.
REMOTE_DIRECTORIES: tuple[str, ...] = ("flash/hotspot", "hotspot")


def _file_candidates(filename: str) -> tuple[str, ...]:
    """Remote paths to try for a generic file download.

    `/file` reports bare names (`auto-before-reset.backup`) while the UI shows a
    `flash/` prefix, and FTP roots differ between images - try both.
    """
    clean = (filename or "").strip().lstrip("/")
    if clean.startswith("flash/"):
        stripped = clean[len("flash/") :]
        return (clean, stripped)
    return (f"flash/{clean}", clean)


def _is_unavailable(exc: ftplib.error_perm) -> bool:
    """550/553 = absent file/directory or no access; try the next candidate."""
    return str(exc).startswith(("550", "553"))


class FileTransferPort(Protocol):
    def open(self) -> None: ...

    def close(self) -> None: ...

    def read_template(self, filename: str) -> str: ...

    def write_template(self, filename: str, content: str) -> int:
        """Overwrite the remote template and return the bytes written."""
        ...

    def list_templates(self) -> list[str]: ...

    def download_file(self, filename: str) -> bytes:
        """Fetch an arbitrary file (used for `.backup` downloads)."""
        ...


FileTransferFactory = Callable[[Device], FileTransferPort]


# --------------------------------------------------------------------------- #
# FTP (port 21) - the default transport
# --------------------------------------------------------------------------- #
class FtpAdapter:
    """MikroTik FTP. Reads and writes `flash/hotspot/<name>`."""

    def __init__(
        self,
        *,
        host: str,
        username: str,
        password: str,
        port: int = 21,
        timeout: float = 10.0,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._timeout = timeout
        self._ftp: ftplib.FTP | None = None
        #: Directory that actually worked for this session, once discovered.
        self._directory: str | None = None

    # --------------------------------------------------------------- lifecycle
    def open(self) -> None:
        if self._ftp is not None:
            return
        client = ftplib.FTP(timeout=self._timeout)
        try:
            client.connect(self._host, self._port)
            client.login(self._username, self._password)
            client.set_pasv(True)
        except ftplib.error_perm as exc:
            self._close_quietly(client)
            raise FileTransferAuthError(str(exc) or None) from exc
        except (OSError, *ftplib.all_errors) as exc:
            self._close_quietly(client)
            if isinstance(exc, ConnectionRefusedError):
                raise FileTransferError(
                    f"FTP is not enabled on {self._host}:{self._port} "
                    "(connection refused). Enable the 'ftp' service under "
                    "/ip/service on the router, or set FILE_TRANSFER_PROTOCOL=sftp."
                ) from exc
            raise FileTransferError(
                f"Cannot open FTP to {self._host}:{self._port}: {exc}"
            ) from exc
        self._ftp = client

    def close(self) -> None:
        client, self._ftp = self._ftp, None
        self._directory = None
        if client is not None:
            self._close_quietly(client)

    # ------------------------------------------------------------------ reads
    def read_template(self, filename: str) -> str:
        name = validate_filename(filename)
        client = self._require()
        last_error: Exception | None = None

        for directory in self._candidates():
            chunks: list[bytes] = []
            try:
                client.retrbinary(f"RETR {directory}/{name}", chunks.append)
            except ftplib.error_perm as exc:
                last_error = exc
                if _is_unavailable(exc):
                    continue  # wrong/absent directory - try the next candidate
                raise self._translate(exc, f"/{directory}/{name}") from exc
            self._directory = directory
            return b"".join(chunks).decode("utf-8", errors="replace")

        raise TemplateNotFound(
            f"The router does not have /{REMOTE_DIRECTORIES[0]}/{name}."
        ) from last_error

    def list_templates(self) -> list[str]:
        client = self._require()
        for directory in self._candidates():
            try:
                names = client.nlst(directory)
            except ftplib.error_perm:
                continue
            self._directory = directory
            return sorted(
                entry.rsplit("/", 1)[-1]
                for entry in names
                if entry.lower().endswith((".html", ".htm"))
            )
        return []

    # ----------------------------------------------------------------- writes
    def write_template(self, filename: str, content: str) -> int:
        name = validate_filename(filename)
        client = self._require()
        payload = content.encode()
        last_error: Exception | None = None

        for directory in self._candidates():
            try:
                client.storbinary(f"STOR {directory}/{name}", io.BytesIO(payload))
            except ftplib.error_perm as exc:
                last_error = exc
                if not _is_unavailable(exc):
                    raise self._translate(exc, f"/{directory}/{name}") from exc
                # A fresh RouterOS install has no hotspot directory yet.
                # Create the leaf (never invent a `flash` storage root) and
                # retry once before moving to the next candidate.
                if not self._ensure_directory(directory):
                    continue
                try:
                    client.storbinary(
                        f"STOR {directory}/{name}", io.BytesIO(payload)
                    )
                except ftplib.error_perm as retry_exc:
                    last_error = retry_exc
                    continue
                self._directory = directory
                return len(payload)
            self._directory = directory
            return len(payload)

        raise FileTransferError(
            "The router refused the upload: no writable hotspot directory was "
            "found. Create /hotspot on the router, or grant the FTP user the "
            "ftp, read and write policies."
        ) from last_error

    def download_file(self, filename: str) -> bytes:
        """Download any file, e.g. `auto-before-reset.backup`."""
        client = self._require()
        last_error: Exception | None = None

        for candidate in _file_candidates(filename):
            chunks: list[bytes] = []
            try:
                client.retrbinary(f"RETR {candidate}", chunks.append)
            except ftplib.error_perm as exc:
                last_error = exc
                if _is_unavailable(exc):
                    continue
                raise self._translate(exc, f"/{candidate}") from exc
            return b"".join(chunks)

        raise FileTransferError(
            f"The router does not expose {filename} over FTP."
        ) from last_error

    # ---------------------------------------------------------------- helpers
    def _require(self) -> ftplib.FTP:
        if self._ftp is None:
            raise FileTransferError("The FTP session is not open.")
        return self._ftp

    def _candidates(self) -> tuple[str, ...]:
        # Once a directory is known, stick to it: retrying the wrong one on
        # every call only doubles the number of round trips.
        return (self._directory,) if self._directory else REMOTE_DIRECTORIES

    def _ensure_directory(self, directory: str) -> bool:
        """Create the hotspot directory if its parent already exists.

        A brand-new RouterOS image has no `/flash` mount, so we must never
        invent a `flash/` root. Single-segment `hotspot` is created at the FTP
        root; nested candidates are only created when the parent exists.
        """
        client = self._require()
        segments = [segment for segment in directory.strip("/").split("/") if segment]
        if not segments:
            return False

        if len(segments) == 1:
            try:
                client.mkd(segments[0])
            except ftplib.error_perm:
                pass  # already exists, or not creatable - STOR decides
            return True

        parent = "/".join(segments[:-1])
        try:
            client.cwd(parent)
        except ftplib.error_perm:
            return False
        finally:
            try:
                client.cwd("/")
            except ftplib.error_perm:
                pass
        try:
            client.mkd(directory)
        except ftplib.error_perm:
            pass
        return True

    @staticmethod
    def _close_quietly(client: ftplib.FTP) -> None:
        try:
            client.close()
        except Exception:  # noqa: BLE001 - closing must never raise
            pass

    @staticmethod
    def _translate(exc: Exception, path: str) -> Exception:
        message = str(exc)
        if message.startswith("530"):
            return FileTransferAuthError(message)
        if message.startswith("550"):
            return FileTransferError(f"The router refused {path}: {message}")
        return FileTransferError(f"{path}: {message}")


# --------------------------------------------------------------------------- #
# SFTP (port 22)
# --------------------------------------------------------------------------- #
class SftpAdapter:
    """MikroTik SFTP, used when `FILE_TRANSFER_PROTOCOL=sftp`."""

    def __init__(
        self,
        *,
        host: str,
        username: str,
        password: str,
        port: int = 22,
        timeout: float = 10.0,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._timeout = timeout
        self._client: "paramiko.SFTPClient | None" = None
        self._transport: Any = None

    def open(self) -> None:
        if self._client is not None:
            return
        if _paramiko is None:  # pragma: no cover
            raise FileTransferError(
                "paramiko is not installed in this image; use FTP or rebuild."
            )
        try:
            transport = _paramiko.Transport((self._host, self._port))
            transport.banner_timeout = self._timeout
            transport.connect(username=self._username, password=self._password)
            self._transport = transport
            self._client = _paramiko.SFTPClient.from_transport(transport)
        except _paramiko.AuthenticationException as exc:
            self._reset()
            raise FileTransferAuthError(str(exc) or None) from exc
        except _paramiko.SSHException as exc:
            self._reset()
            raise FileTransferError(
                f"Cannot open SFTP to {self._host}:{self._port}: {exc}"
            ) from exc
        except OSError as exc:
            self._reset()
            raise FileTransferError(
                f"Cannot open SFTP to {self._host}:{self._port}: {exc}"
            ) from exc

    def close(self) -> None:
        client, self._client = self._client, None
        transport, self._transport = self._transport, None
        try:
            if client is not None:
                client.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if transport is not None:
                transport.close()
        except Exception:  # noqa: BLE001
            pass

    def read_template(self, filename: str) -> str:
        name = validate_filename(filename)
        client = self._require()
        for directory in REMOTE_DIRECTORIES:
            try:
                with client.open(f"{directory}/{name}", "r") as handle:
                    return handle.read().decode("utf-8", errors="replace")
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise FileTransferError(f"/{directory}/{name}: {exc}") from exc
        raise TemplateNotFound(f"The router does not have {name}.")

    def write_template(self, filename: str, content: str) -> int:
        name = validate_filename(filename)
        client = self._require()
        payload = content.encode()
        last_error: Exception | None = None
        for directory in REMOTE_DIRECTORIES:
            try:
                with client.open(f"{directory}/{name}", "wb") as handle:
                    handle.write(payload)
                return len(payload)
            except OSError as exc:
                last_error = exc
                continue
        raise FileTransferError("The router refused the upload.") from last_error

    def list_templates(self) -> list[str]:
        client = self._require()
        for directory in REMOTE_DIRECTORIES:
            try:
                entries = client.listdir(directory)
            except OSError:
                continue
            return sorted(e for e in entries if e.lower().endswith((".html", ".htm")))
        return []

    def download_file(self, filename: str) -> bytes:
        client = self._require()
        last_error: Exception | None = None
        for candidate in _file_candidates(filename):
            try:
                with client.open(candidate, "rb") as handle:
                    return handle.read()
            except OSError as exc:
                last_error = exc
                continue
        raise FileTransferError(
            f"The router does not expose {filename} over SFTP."
        ) from last_error

    # ---------------------------------------------------------------- helpers
    def _require(self) -> "paramiko.SFTPClient":
        if self._client is None:
            raise FileTransferError("The SFTP session is not open.")
        return self._client

    def _reset(self) -> None:
        self.close()


# --------------------------------------------------------------------------- #
# Factory
# --------------------------------------------------------------------------- #
class FileTransferFactoryImpl:
    """Build the adapter selected by `FILE_TRANSFER_PROTOCOL` (default ftp)."""

    def __init__(
        self,
        *,
        protocol: str = "ftp",
        ftp_port: int = 21,
        sftp_port: int = 22,
        timeout: float = 10.0,
        username_override: str = "",
        password_override: str = "",
    ) -> None:
        self._protocol = (protocol or "ftp").strip().lower()
        self._ftp_port = ftp_port
        self._sftp_port = sftp_port
        self._timeout = timeout
        self._username_override = username_override
        self._password_override = password_override

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> "FileTransferFactoryImpl":
        settings = settings or get_settings()
        return cls(
            protocol=settings.file_transfer_protocol,
            ftp_port=settings.mikrotik_ftp_port,
            sftp_port=settings.mikrotik_sftp_port,
            timeout=settings.file_transfer_timeout_seconds,
            username_override=settings.mikrotik_ftp_username,
            password_override=settings.mikrotik_ftp_password,
        )

    def __call__(self, device: Device) -> FileTransferPort:
        username = self._username_override or device.username
        password = self._password_override or device.password
        if self._protocol == "sftp":
            return SftpAdapter(
                host=device.host_ip,
                username=username,
                password=password,
                port=self._sftp_port,
                timeout=self._timeout,
            )
        return FtpAdapter(
            host=device.host_ip,
            username=username,
            password=password,
            port=self._ftp_port,
            timeout=self._timeout,
        )


def build_file_transfer(
    device: Device, settings: Settings | None = None
) -> FileTransferPort:
    """One-off adapter for scripts and tests."""
    return FileTransferFactoryImpl.from_settings(settings)(device)
