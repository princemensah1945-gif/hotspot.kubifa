"""Expected failures raised by the Devices context.

Everything here is a *domain* error, including the MikroTik transport errors:
the hexagonal port (`MikroTikPort`) is allowed to raise only these, so the
application layer never sees a `librouteros` or `httpx` exception.
"""

from __future__ import annotations

from app.shared.exceptions import AppError


class DeviceError(AppError):
    code = "device_error"
    http_status = 400
    default_message = "Device request could not be processed."


class InvalidDevice(DeviceError):
    code = "invalid_device"
    default_message = "The device definition is invalid."


class DeviceNotFound(DeviceError):
    code = "device_not_found"
    http_status = 404
    default_message = "Device not found."


class DeviceHostAlreadyRegistered(DeviceError):
    code = "device_host_taken"
    http_status = 409
    default_message = "A device with this host IP is already registered."


class NoRouterConfigured(DeviceError):
    code = "no_router_configured"
    http_status = 409
    default_message = "No router is configured"


class InfrastructureDeviceNotFound(DeviceError):
    code = "infrastructure_device_not_found"
    http_status = 404
    default_message = "Infrastructure device not found."


class StaticIpAlreadyAssigned(DeviceError):
    code = "static_ip_taken"
    http_status = 409
    default_message = (
        "That static IP is already assigned to another infrastructure device."
    )


class DeviceConnectError(DeviceError):
    """TCP/HTTP layer unreachable - step 1 or the transport died."""

    code = "device_unreachable"
    http_status = 504
    default_message = "The MikroTik API is unreachable from this server."


class DeviceAuthenticationError(DeviceError):
    """The API user was rejected - wrong password or missing `address` ACL."""

    code = "device_auth_failed"
    http_status = 502
    default_message = (
        "The router rejected the API credentials. Check the user, the password "
        "and the /user address restriction."
    )


class DeviceApiError(DeviceError):
    """The router answered, but the API call itself failed."""

    code = "device_api_error"
    http_status = 502
    default_message = "The router returned an error for that API command."


class NasRegistrationError(DeviceError):
    """The FreeRADIUS `nas` row could not be written or verified."""

    code = "nas_registration_failed"
    http_status = 502
    default_message = "The device could not be registered as a RADIUS NAS client."


# ------------------------------------------------------- hotspot templates ---
class TemplateError(DeviceError):
    code = "template_error"
    http_status = 400
    default_message = "The hotspot template request could not be processed."


class InvalidTemplateName(TemplateError):
    code = "invalid_template_name"
    default_message = "That is not a valid hotspot template file name."


class TemplateNotFound(TemplateError):
    code = "template_not_found"
    http_status = 404
    default_message = "The hotspot template does not exist."


class FileTransferError(DeviceError):
    """FTP/SFTP failed while reading from or writing to the router."""

    code = "file_transfer_failed"
    http_status = 502
    default_message = "Could not transfer the file to the router."


class FileTransferAuthError(FileTransferError):
    """The router rejected the FTP/SFTP login."""

    code = "file_transfer_auth_failed"
    http_status = 502
    default_message = (
        "The router rejected the file transfer login. Create an FTP user "
        "(policy: ftp,read,write) or grant the `ftp` policy to the device user."
    )
