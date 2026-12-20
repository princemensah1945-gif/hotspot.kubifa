"""Expected failures raised by the Finance context."""

from __future__ import annotations

from app.shared.exceptions import AppError


class FinanceError(AppError):
    code = "finance_error"
    http_status = 400
    default_message = "Finance request could not be processed."


class InvalidAmount(FinanceError):
    code = "invalid_amount"
    default_message = "The amount is invalid."


class UnsupportedCurrency(FinanceError):
    code = "unsupported_currency"
    default_message = "Only GHS is supported."


class InvalidTransaction(FinanceError):
    code = "invalid_transaction"
    default_message = "The transaction definition is invalid."


class TransactionNotFound(FinanceError):
    code = "transaction_not_found"
    http_status = 404
    default_message = "Transaction not found."


class DuplicateTransaction(FinanceError):
    code = "duplicate_transaction"
    http_status = 409
    default_message = "A transaction with this reference already exists."


class InvalidWebhookPayload(FinanceError):
    code = "invalid_webhook_payload"
    default_message = "The payment webhook payload is invalid."


class InvalidWebhookSignature(FinanceError):
    code = "invalid_webhook_signature"
    http_status = 401
    default_message = "The payment webhook signature is invalid."


class PaymentGatewayError(FinanceError):
    code = "payment_gateway_error"
    http_status = 502
    default_message = "The payment provider could not be reached."
