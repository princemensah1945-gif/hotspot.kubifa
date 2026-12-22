"""Expected failures raised by the templates context."""

from __future__ import annotations

from app.shared.exceptions import AppError


class TemplateError(AppError):
    code = "template_error"
    http_status = 400
    default_message = "The hotspot template request could not be processed."


class InvalidTemplate(TemplateError):
    code = "invalid_template"
    default_message = "The hotspot template definition is invalid."


class TemplateNotFound(TemplateError):
    code = "template_not_found"
    http_status = 404
    default_message = "The hotspot template does not exist."


class TemplateProtected(TemplateError):
    """Default templates may be edited but never deleted."""

    code = "template_protected"
    http_status = 403
    default_message = "Default hotspot templates cannot be deleted."


class TemplateForbidden(TemplateError):
    """This admin account is not allowed to edit hotspot templates."""

    code = "template_forbidden"
    http_status = 403
    default_message = "You are not allowed to edit hotspot templates."


class TemplateNameTaken(TemplateError):
    code = "template_name_taken"
    http_status = 409
    default_message = "Another template already uses that name or file name."
