"""Expected failures raised by the Alerts context."""

from __future__ import annotations

from app.shared.exceptions import AppError


class AlertError(AppError):
    code = "alert_error"
    http_status = 422
    default_message = "The alert request could not be completed."


class InvalidAlert(AlertError):
    code = "invalid_alert"
    http_status = 400
    default_message = "The alert payload is invalid."


class AlertNotFound(AlertError):
    code = "alert_not_found"
    http_status = 404
    default_message = "That alert no longer exists."


class InvalidAlertTransition(AlertError):
    code = "invalid_alert_transition"
    http_status = 409
    default_message = "That state change is not allowed for this alert."
