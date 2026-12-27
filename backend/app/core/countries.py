from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class CountryTaxConfig:
    code: str
    name: str
    currency: str
    standard_vat_rate: Decimal
    valid_vat_rates: tuple[Decimal, ...]
    default_auto_approve_cap: Decimal


COUNTRY_CONFIGS: dict[str, CountryTaxConfig] = {
    "EG": CountryTaxConfig(
        code="EG",
        name="Egypt",
        currency="EGP",
        standard_vat_rate=Decimal("0.14"),
        valid_vat_rates=(Decimal("0.00"), Decimal("0.14")),
        default_auto_approve_cap=Decimal("50000.00"),
    ),
    "SA": CountryTaxConfig(
        code="SA",
        name="Saudi Arabia",
        currency="SAR",
        standard_vat_rate=Decimal("0.15"),
        valid_vat_rates=(Decimal("0.00"), Decimal("0.15")),
        default_auto_approve_cap=Decimal("4000.00"),
    ),
    "AE": CountryTaxConfig(
        code="AE",
        name="United Arab Emirates",
        currency="AED",
        standard_vat_rate=Decimal("0.05"),
        valid_vat_rates=(Decimal("0.00"), Decimal("0.05")),
        default_auto_approve_cap=Decimal("4000.00"),
    ),
}
