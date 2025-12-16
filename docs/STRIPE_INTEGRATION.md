# Stripe Integration Guide

## Overview

ContentPub supports two Stripe modes for tenants:

| Mode | Description | Fees |
|------|-------------|------|
| **Platform** | Use ContentPub's Stripe account | Higher fees (20-10% based on tier) |
| **Connect** | Use your own Stripe account | Lower fees (10-5% based on tier) |

## Fee Tiers

| Tier | Platform Mode | Connect Mode | Requirements |
|------|--------------|--------------|--------------|
| Bronze | 20% | 10% | Default for new tenants |
| Silver | 15% | 7% | 3+ months, $1,000+ revenue |
| Gold | 10% | 5% | 6+ months, $10,000+ revenue |
| Custom | Negotiated | Negotiated | Special agreement |

## Getting Started

### Step 1: Get Approved

New applications must be approved before accepting payments.

**Check approval status:**
```bash
curl https://api.contentpub.io/v1/admin/applications/YOUR_APP_ID \
  -H "Authorization: Bearer YOUR_TOKEN"
```

Response includes:
- `approval_status`: pending, approved, rejected, manual_review
- `stripe_mode`: none, platform, connect
- `fee_tier`: bronze, silver, gold, custom

### Step 2: Choose Your Stripe Mode

Once approved, choose how to accept payments:

**Option A: Platform Mode (Quick Start)**
```bash
curl -X PUT https://api.contentpub.io/v1/admin/applications/YOUR_APP_ID/stripe-mode \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "x-application-id: YOUR_APP_ID" \
  -d '{"stripe_mode": "platform"}'
```

**Option B: Connect Mode (Lower Fees)**

First, complete Stripe Connect onboarding:
```bash
curl -X POST https://api.contentpub.io/v1/admin/stripe/connect \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "x-application-id: YOUR_APP_ID" \
  -d '{
    "return_url": "https://yourapp.com/stripe/complete",
    "refresh_url": "https://yourapp.com/stripe/refresh"
  }'
```

Then, switch to connect mode:
```bash
curl -X PUT https://api.contentpub.io/v1/admin/applications/YOUR_APP_ID/stripe-mode \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "x-application-id: YOUR_APP_ID" \
  -d '{"stripe_mode": "connect"}'
```

### Step 3: Publish Products

Products sync to Stripe automatically when published:
```bash
curl -X PUT https://api.contentpub.io/v1/admin/products/PRODUCT_ID \
  -H "Authorization: Bearer YOUR_TOKEN" \
  -H "x-application-id: YOUR_APP_ID" \
  -d '{"status": "published"}'
```

### Step 4: Create Checkout Session

```bash
curl -X POST https://api.contentpub.io/v1/checkout \
  -H "Authorization: Bearer USER_TOKEN" \
  -H "x-application-id: YOUR_APP_ID" \
  -d '{
    "price_id": "uuid",
    "entity_type": "product",
    "entity_id": "uuid",
    "success_url": "https://yourapp.com/success",
    "cancel_url": "https://yourapp.com/cancel"
  }'
```

Response:
```json
{
  "checkout_url": "https://checkout.stripe.com/...",
  "session_id": "cs_xxx",
  "stripe_mode": "platform",
  "fee_percent": 20.0
}
```

## Platform Admin Operations

### Approve Application
```bash
curl -X POST https://api.contentpub.io/v1/admin/applications/APP_ID/approve \
  -H "Authorization: Bearer PLATFORM_ADMIN_TOKEN"
```

### Reject Application
```bash
curl -X POST https://api.contentpub.io/v1/admin/applications/APP_ID/reject \
  -H "Authorization: Bearer PLATFORM_ADMIN_TOKEN" \
  -d '{"reason": "Content policy violation"}'
```

### Set Fee Tier
```bash
curl -X PUT https://api.contentpub.io/v1/admin/applications/APP_ID/set-tier \
  -H "Authorization: Bearer PLATFORM_ADMIN_TOKEN" \
  -d '{"fee_tier": "gold"}'
```

For custom tiers:
```json
{
  "fee_tier": "custom",
  "custom_platform_fee_percent": 8,
  "custom_connect_fee_percent": 3
}
```

## Refunds & Cancellations

### Refund (Admin)
```bash
curl -X POST https://api.contentpub.io/v1/admin/purchases/PURCHASE_ID/refund \
  -H "Authorization: Bearer ADMIN_TOKEN" \
  -H "x-application-id: YOUR_APP_ID" \
  -d '{"reason": "requested_by_customer"}'
```

### Cancel Subscription (User)
```bash
curl -X POST https://api.contentpub.io/v1/purchases/PURCHASE_ID/cancel \
  -H "Authorization: Bearer USER_TOKEN" \
  -H "x-application-id: YOUR_APP_ID" \
  -d '{"cancel_at_period_end": true}'
```

## Webhook Events

| Event | Action |
|-------|--------|
| `checkout.session.completed` | Creates purchase |
| `invoice.paid` | Extends subscription |
| `charge.refunded` | Revokes access |
| `customer.subscription.deleted` | Ends subscription |

## Testing

Test card: `4242 4242 4242 4242` with any future expiry and CVC.
