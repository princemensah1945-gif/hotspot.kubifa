"""Expected failures raised by the RADIUS context."""

from __future__ import annotations

from app.shared.exceptions import AppError


class RadiusError(AppError):
    code = "radius_error"
    http_status = 400
    default_message = "The RADIUS request could not be processed."


class InvalidRadiusConfig(RadiusError):
    code = "invalid_radius_config"
    default_message = "The RADIUS configuration is invalid."


class RadiusConfigNotFound(RadiusError):
    code = "radius_config_not_found"
    http_status = 404
    default_message = "The RADIUS configuration does not exist."


class RadiusConfigProtected(RadiusError):
    """The default configuration may be edited but never deleted."""

    code = "radius_config_protected"
    http_status = 403
    default_message = "The default RADIUS configuration cannot be deleted."


class RadiusNameTaken(RadiusError):
    code = "radius_name_taken"
    http_status = 409
    default_message = "Another RADIUS configuration already uses that name."


class RadiusApplyError(RadiusError):
    """The router rejected the `/radius/add` REST call."""

    code = "radius_apply_failed"
    http_status = 502
    default_message = "The RADIUS configuration could not be pushed to the router."
