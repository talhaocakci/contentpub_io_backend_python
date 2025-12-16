"""
Fee tier configuration for Stripe payments.

Defines platform fees based on:
- stripe_mode: 'platform' (use our account) vs 'connect' (use their account)
- fee_tier: 'bronze', 'silver', 'gold', 'custom'
"""

from typing import Dict, Optional
from decimal import Decimal


# Fee percentages by tier and mode
# Format: {tier: {'platform': percentage, 'connect': percentage}}
FEE_TIERS: Dict[str, Dict[str, Decimal]] = {
    "bronze": {
        "platform": Decimal("20"),  # 20% when using platform account
        "connect": Decimal("10"),   # 10% when using own account
    },
    "silver": {
        "platform": Decimal("15"),  # 15% when using platform account
        "connect": Decimal("7"),    # 7% when using own account
    },
    "gold": {
        "platform": Decimal("10"),  # 10% when using platform account
        "connect": Decimal("5"),    # 5% when using own account
    },
}

# Tier upgrade requirements (for auto-upgrade consideration)
TIER_REQUIREMENTS = {
    "silver": {
        "min_months_active": 3,
        "min_total_revenue": Decimal("1000"),
    },
    "gold": {
        "min_months_active": 6,
        "min_total_revenue": Decimal("10000"),
    },
}


def get_fee_percent(
    stripe_mode: str,
    fee_tier: str,
    custom_platform_fee: Optional[Decimal] = None,
    custom_connect_fee: Optional[Decimal] = None
) -> Decimal:
    """
    Get the fee percentage for a given mode and tier.
    
    Args:
        stripe_mode: 'platform' or 'connect'
        fee_tier: 'bronze', 'silver', 'gold', or 'custom'
        custom_platform_fee: Custom fee for platform mode (used when tier='custom')
        custom_connect_fee: Custom fee for connect mode (used when tier='custom')
    
    Returns:
        Fee percentage as Decimal (e.g., Decimal("10") for 10%)
    """
    if stripe_mode not in ("platform", "connect"):
        raise ValueError(f"Invalid stripe_mode: {stripe_mode}")
    
    if fee_tier == "custom":
        if stripe_mode == "platform" and custom_platform_fee is not None:
            return custom_platform_fee
        elif stripe_mode == "connect" and custom_connect_fee is not None:
            return custom_connect_fee
        else:
            # Fallback to bronze if custom not set
            return FEE_TIERS["bronze"][stripe_mode]
    
    if fee_tier not in FEE_TIERS:
        # Default to bronze if unknown tier
        fee_tier = "bronze"
    
    return FEE_TIERS[fee_tier][stripe_mode]


def get_tier_info(fee_tier: str) -> Dict:
    """Get information about a fee tier."""
    if fee_tier == "custom":
        return {
            "tier": "custom",
            "platform_fee": None,
            "connect_fee": None,
            "description": "Custom negotiated rates",
        }
    
    tier_fees = FEE_TIERS.get(fee_tier, FEE_TIERS["bronze"])
    return {
        "tier": fee_tier,
        "platform_fee": float(tier_fees["platform"]),
        "connect_fee": float(tier_fees["connect"]),
        "description": f"{fee_tier.capitalize()} tier",
    }


def can_use_payments(approval_status: str, stripe_mode: str) -> bool:
    """
    Check if an application can accept payments.
    
    Args:
        approval_status: Application's approval status
        stripe_mode: Application's stripe mode
    
    Returns:
        True if payments are enabled
    """
    # Must be approved (either auto or manually)
    if approval_status not in ("auto_approved", "approved"):
        return False
    
    # Must have a stripe mode selected
    if stripe_mode == "none":
        return False
    
    return True

