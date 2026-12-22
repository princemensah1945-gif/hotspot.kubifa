"""RedeemVoucher use case (manual code entry)."""

from __future__ import annotations

from dataclasses import dataclass

from app.vouchers.application.dto import VoucherDTO
from app.vouchers.domain.services.redemption_service import RedemptionService


@dataclass(frozen=True, slots=True)
class RedeemVoucherCommand:
    voucher_code: str
    mac_address: str
    phone: str | None = None


class RedeemVoucherHandler:
    def __init__(self, redemption_service: RedemptionService) -> None:
        self._redemption_service = redemption_service

    def handle(self, command: RedeemVoucherCommand) -> VoucherDTO:
        voucher = self._redemption_service.redeem(
            code=command.voucher_code,
            mac=command.mac_address,
            phone=command.phone,
        )
        return VoucherDTO.from_entity(voucher)
