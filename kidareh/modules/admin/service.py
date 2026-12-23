"""Centralized platform-owner and super-admin identity policy.

The platform owner is configured out-of-band and is always a super admin.
Additional super admins may be delegated through SUPER_ADMIN_PHONES. Phone
verification is mandatory; user-selected buyer/seller roles never grant admin
privileges. ADMIN_PHONE remains a temporary backwards-compatible alias.
"""
import os
import re


_PHONE_TRANSLATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def normalize_admin_phone(value):
    """Normalize Iranian mobile numbers without accepting partial values."""
    digits = re.sub(r"[^0-9]", "", str(value or "").translate(_PHONE_TRANSLATION))
    if digits.startswith("0098"):
        digits = "0" + digits[4:]
    elif digits.startswith("98") and len(digits) == 12:
        digits = "0" + digits[2:]
    return digits if re.fullmatch(r"09\d{9}", digits) else ""


def platform_owner_phone():
    """Return the configured owner identity; legacy ADMIN_PHONE is fallback."""
    return normalize_admin_phone(
        os.environ.get("PLATFORM_OWNER_PHONE") or os.environ.get("ADMIN_PHONE")
    )


def super_admin_phones():
    """Return configured delegated super-admin identities plus the owner."""
    configured = os.environ.get("SUPER_ADMIN_PHONES", "")
    phones = {
        normalize_admin_phone(item)
        for item in configured.split(",")
    }
    phones.discard("")
    owner = platform_owner_phone()
    if owner:
        phones.add(owner)
    return phones


def platform_role(user):
    """Return owner, super_admin, or None for a verified authenticated user."""
    if not user or not user.get("phone_verified_at"):
        return None
    phone = normalize_admin_phone(user.get("phone"))
    if not phone:
        return None
    if phone == platform_owner_phone():
        return "owner"
    if phone in super_admin_phones():
        return "super_admin"
    return None


def is_platform_owner_phone(phone):
    """Check the configured owner phone after an independent OTP verification."""
    configured_owner = platform_owner_phone()
    return bool(configured_owner and normalize_admin_phone(phone) == configured_owner)


def is_platform_owner(user):
    return bool(user and user.get("phone_verified_at") and is_platform_owner_phone(user.get("phone")))


def is_super_admin(user):
    return platform_role(user) in {"owner", "super_admin"}
