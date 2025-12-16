# Stripe Integration - UI Requirements Document

## 1. Overview

This document describes the UI requirements for implementing Stripe payment integration in ContentPub. The system supports two payment modes and a tiered fee structure.

### 1.1 Key Concepts

| Concept | Description |
|---------|-------------|
| **Platform Mode** | Tenants use ContentPub's Stripe account. Higher fees, no setup required. |
| **Connect Mode** | Tenants use their own Stripe account. Lower fees, requires Stripe onboarding. |
| **Fee Tiers** | Bronze (default), Silver, Gold, Custom - determines fee percentages |
| **Approval Status** | Applications must be approved before accepting payments |

### 1.2 User Roles

| Role | Description | Capabilities |
|------|-------------|--------------|
| **Platform Admin** | ContentPub staff | Approve/reject apps, set fee tiers |
| **Tenant Owner** | Application owner | Configure Stripe mode, manage products |
| **Tenant Admin** | Application admin | Manage products, view purchases |
| **End User** | Buyer/customer | Purchase products, manage subscriptions |

---

## 2. Tenant Owner Pages

### 2.1 Payment Settings Page

**Route:** `/admin/settings/payments`

**Purpose:** Configure how the application accepts payments.

#### 2.1.1 States

```
┌─────────────────────────────────────────────────────────────────┐
│ STATE 1: Pending Approval                                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ⏳ Payment Setup                                               │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Your application is pending approval.                  │   │
│  │                                                         │   │
│  │  Our team will review your application within 2-3       │   │
│  │  business days. You'll be notified once approved.       │   │
│  │                                                         │   │
│  │  Status: ⏳ Pending Review                               │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│ STATE 2: Rejected                                               │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ❌ Payment Setup                                               │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Your application was not approved for payments.        │   │
│  │                                                         │   │
│  │  Reason: Content policy violation                       │   │
│  │                                                         │   │
│  │  Please contact support@contentpub.io for assistance.   │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│ STATE 3: Approved - Choose Mode                                 │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ✅ Payment Setup                                               │
│                                                                 │
│  Your application is approved! Choose how to accept payments:   │
│                                                                 │
│  ┌─────────────────────────┐  ┌─────────────────────────┐      │
│  │ 📦 Platform Mode        │  │ 🔗 Connect Mode         │      │
│  │                         │  │                         │      │
│  │ Use our Stripe account  │  │ Use your Stripe account │      │
│  │                         │  │                         │      │
│  │ • Quick setup           │  │ • Lower fees            │      │
│  │ • No Stripe account     │  │ • Direct payouts        │      │
│  │   needed                │  │ • Full control          │      │
│  │                         │  │                         │      │
│  │ Fee: 20% (Bronze tier)  │  │ Fee: 10% (Bronze tier)  │      │
│  │                         │  │                         │      │
│  │ [Select Platform Mode]  │  │ [Set Up Stripe Connect] │      │
│  └─────────────────────────┘  └─────────────────────────┘      │
│                                                                 │
│  Your current tier: Bronze                                      │
│  Learn about tier upgrades →                                    │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│ STATE 4: Platform Mode Active                                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ✅ Payment Setup                                               │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Mode: Platform Account                                 │   │
│  │  Status: ✅ Active                                       │   │
│  │  Fee Tier: Bronze (20%)                                  │   │
│  │                                                         │   │
│  │  Payments go through ContentPub's Stripe account.       │   │
│  │  Payouts are processed weekly to your bank account.     │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  Want lower fees? [Switch to Connect Mode]                      │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│ STATE 5: Connect Mode Active                                    │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ✅ Payment Setup                                               │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Mode: Your Stripe Account                              │   │
│  │  Status: ✅ Active                                       │   │
│  │  Fee Tier: Bronze (10%)                                  │   │
│  │  Connected Account: acct_1234...                        │   │
│  │                                                         │   │
│  │  [Open Stripe Dashboard ↗]                              │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  [Switch to Platform Mode]                                      │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

#### 2.1.2 API Calls

| Action | Endpoint | Method |
|--------|----------|--------|
| Get status | `GET /admin/applications/{id}` | GET |
| Select platform mode | `PUT /admin/applications/{id}/stripe-mode` | PUT |
| Start Connect onboarding | `POST /admin/stripe/connect` | POST |
| Check Connect status | `GET /admin/stripe/connect/status` | GET |

---

### 2.2 Stripe Connect Onboarding Flow

**Purpose:** Guide tenant through Stripe Connect account setup.

```
┌─────────────────────────────────────────────────────────────────┐
│ STEP 1: Introduction                                            │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  🔗 Connect Your Stripe Account                                 │
│                                                                 │
│  To receive payments directly, you need to connect or create    │
│  a Stripe account. This process takes about 5-10 minutes.       │
│                                                                 │
│  You'll need:                                                   │
│  • Business information                                         │
│  • Bank account details                                         │
│  • Government-issued ID (for verification)                      │
│                                                                 │
│  [Continue to Stripe →]                                         │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
                              ↓
                   (Redirect to Stripe)
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ STEP 2: Return from Stripe                                      │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  A) SUCCESS:                                                    │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  ✅ Stripe Account Connected!                            │   │
│  │                                                         │   │
│  │  Your Stripe account is now connected and verified.     │   │
│  │                                                         │   │
│  │  [Activate Connect Mode]                                │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  B) INCOMPLETE:                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  ⏳ Stripe Setup Incomplete                              │   │
│  │                                                         │   │
│  │  Your Stripe account needs additional information.      │   │
│  │                                                         │   │
│  │  [Continue Setup on Stripe →]                           │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

### 2.3 Fee Tier Information Modal

**Trigger:** Click "Learn about tier upgrades"

```
┌─────────────────────────────────────────────────────────────────┐
│ 💎 Fee Tiers                                              [X]  │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Earn lower fees as your business grows!                        │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │ TIER        │ PLATFORM FEE │ CONNECT FEE │ REQUIREMENTS  │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ 🥉 Bronze   │    20%       │    10%      │ Default       │  │
│  │ (Current)   │              │             │               │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ 🥈 Silver   │    15%       │     7%      │ 3+ months,    │  │
│  │             │              │             │ $1,000+ rev   │  │
│  ├──────────────────────────────────────────────────────────┤  │
│  │ 🥇 Gold     │    10%       │     5%      │ 6+ months,    │  │
│  │             │              │             │ $10,000+ rev  │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
│  Tier upgrades are reviewed automatically each month.           │
│  Contact us for custom enterprise pricing.                      │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3. End User Pages

### 3.1 Checkout Flow

**Purpose:** Allow users to purchase products or memberships.

```
┌─────────────────────────────────────────────────────────────────┐
│ STEP 1: Product Page - Purchase Button                         │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  📘 Advanced Python Course                                      │
│                                                                 │
│  Master Python with 50+ hours of content                        │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  Price Options:                                         │   │
│  │                                                         │   │
│  │  ○ One-time purchase         $99                        │   │
│  │  ● Monthly subscription      $19/month                  │   │
│  │  ○ Annual subscription       $149/year (save 35%)       │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  Have a coupon? [Enter code]                                    │
│                                                                 │
│  [Buy Now - $19/month]                                          │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
                              ↓
                   (API: POST /checkout)
                              ↓
                   (Redirect to Stripe Checkout)
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ STEP 2: Stripe Hosted Checkout                                  │
│ (Managed by Stripe - no UI needed)                              │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│ STEP 3: Success Page                                            │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ✅ Purchase Successful!                                        │
│                                                                 │
│  Thank you for your purchase.                                   │
│                                                                 │
│  Order Details:                                                 │
│  • Advanced Python Course (Monthly)                             │
│  • Amount: $19.00                                               │
│  • Next billing: January 15, 2025                               │
│                                                                 │
│  [Start Learning →]                                             │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────┐
│ STEP 3 (ALT): Cancel Page                                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Payment Cancelled                                              │
│                                                                 │
│  Your payment was not completed. No charges were made.          │
│                                                                 │
│  [Return to Course]  [Try Again]                                │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

#### 3.1.1 Error States

```
┌─────────────────────────────────────────────────────────────────┐
│ ERROR: Payments Not Enabled                                     │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ❌ Checkout Unavailable                                        │
│                                                                 │
│  This creator hasn't set up payments yet.                       │
│  Please check back later or contact the creator.                │
│                                                                 │
│  [Return to Store]                                              │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

### 3.2 User Purchases Page

**Route:** `/user/purchases` or `/account/purchases`

**Purpose:** View purchase history and manage subscriptions.

```
┌─────────────────────────────────────────────────────────────────┐
│ My Purchases                                                    │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Active Subscriptions                                           │
│  ───────────────────                                            │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ 📘 Advanced Python Course                               │   │
│  │                                                         │   │
│  │ Monthly · $19/month                                      │   │
│  │ Next billing: January 15, 2025                          │   │
│  │ Status: ✅ Active                                        │   │
│  │                                                         │   │
│  │ [Access Course]  [Cancel Subscription]                  │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  One-Time Purchases                                             │
│  ──────────────────                                             │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ 📗 JavaScript Basics                                    │   │
│  │                                                         │   │
│  │ Purchased: December 10, 2024                            │   │
│  │ Amount: $49.00                                          │   │
│  │ Status: ✅ Lifetime access                               │   │
│  │                                                         │   │
│  │ [Access Course]                                         │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

### 3.3 Cancel Subscription Modal

**Trigger:** Click "Cancel Subscription"

```
┌─────────────────────────────────────────────────────────────────┐
│ Cancel Subscription                                        [X]  │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Are you sure you want to cancel your subscription?             │
│                                                                 │
│  📘 Advanced Python Course                                      │
│  Monthly · $19/month                                            │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ ○ Cancel at end of billing period                       │   │
│  │   You'll have access until January 15, 2025             │   │
│  │                                                         │   │
│  │ ○ Cancel immediately                                    │   │
│  │   Access ends now. No refund for remaining days.        │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  [Keep Subscription]  [Cancel Subscription]                     │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

**After Cancellation:**

```
┌─────────────────────────────────────────────────────────────────┐
│ Subscription Cancelled                                          │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ✅ Your subscription has been cancelled.                       │
│                                                                 │
│  You'll continue to have access until January 15, 2025.         │
│                                                                 │
│  Changed your mind? You can resubscribe anytime.                │
│                                                                 │
│  [Close]                                                        │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 4. Platform Admin Pages

### 4.1 Application Review Queue

**Route:** `/platform-admin/applications/pending`

**Purpose:** Review and approve/reject tenant applications.

```
┌─────────────────────────────────────────────────────────────────┐
│ Application Review Queue                                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  [All] [Pending (3)] [Manual Review (1)] [Approved] [Rejected]  │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ 📱 TechSkills Academy                                   │   │
│  │                                                         │   │
│  │ Owner: john@techskills.com                              │   │
│  │ Created: December 10, 2024                              │   │
│  │ Products: 5  |  Content Items: 23                       │   │
│  │ Status: ⏳ Pending                                       │   │
│  │                                                         │   │
│  │ [View Details]  [✅ Approve]  [❌ Reject]               │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ 🎨 Creative Arts Hub                                    │   │
│  │                                                         │   │
│  │ Owner: sarah@creativehub.io                             │   │
│  │ Created: December 8, 2024                               │   │
│  │ Products: 2  |  Content Items: 8                        │   │
│  │ Status: ⏳ Pending                                       │   │
│  │                                                         │   │
│  │ [View Details]  [✅ Approve]  [❌ Reject]               │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

### 4.2 Application Detail (Admin View)

**Route:** `/platform-admin/applications/{id}`

```
┌─────────────────────────────────────────────────────────────────┐
│ ← Back to Queue                                                 │
│                                                                 │
│ TechSkills Academy                                              │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Application Info                                               │
│  ────────────────                                               │
│  Owner: john@techskills.com                                     │
│  Created: December 10, 2024                                     │
│  Domain: techskills.academy                                     │
│  Status: ⏳ Pending Approval                                    │
│                                                                 │
│  Statistics                                                     │
│  ──────────                                                     │
│  Products: 5                                                    │
│  Memberships: 2                                                 │
│  Content Items: 23                                              │
│                                                                 │
│  Payment Settings                                               │
│  ────────────────                                               │
│  Current Tier: Bronze                                           │
│  Stripe Mode: Not configured                                    │
│                                                                 │
│  ┌────────────────────────────────────────────────┐            │
│  │ Set Fee Tier:                                  │            │
│  │                                                │            │
│  │ ○ Bronze (20% platform / 10% connect)          │            │
│  │ ○ Silver (15% platform / 7% connect)           │            │
│  │ ○ Gold (10% platform / 5% connect)             │            │
│  │ ○ Custom: Platform [___]% Connect [___]%       │            │
│  │                                                │            │
│  │ [Save Tier]                                    │            │
│  └────────────────────────────────────────────────┘            │
│                                                                 │
│  Actions                                                        │
│  ───────                                                        │
│  [✅ Approve Application]  [❌ Reject Application]              │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

### 4.3 Reject Application Modal

```
┌─────────────────────────────────────────────────────────────────┐
│ Reject Application                                         [X]  │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Application: TechSkills Academy                                │
│                                                                 │
│  Rejection Reason:                                              │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │                                                         │   │
│  │ (Required - will be shown to the application owner)     │   │
│  │                                                         │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  Common Reasons:                                                │
│  [Content Policy] [Incomplete Info] [Suspicious Activity]       │
│                                                                 │
│  [Cancel]  [Reject Application]                                 │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 5. Tenant Admin Pages

### 5.1 Purchases Management

**Route:** `/admin/purchases`

**Purpose:** View all purchases and issue refunds.

```
┌─────────────────────────────────────────────────────────────────┐
│ Purchases                                                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  [All] [Completed] [Subscriptions] [Refunded]                   │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ #PUR-001                                    Dec 12, 2024│   │
│  │                                                         │   │
│  │ Customer: buyer@email.com                               │   │
│  │ Product: Advanced Python Course (Monthly)               │   │
│  │ Amount: $19.00                                          │   │
│  │ Status: ✅ Active Subscription                           │   │
│  │                                                         │   │
│  │ [View Details]  [Issue Refund]                          │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ #PUR-002                                    Dec 10, 2024│   │
│  │                                                         │   │
│  │ Customer: another@email.com                             │   │
│  │ Product: JavaScript Basics                              │   │
│  │ Amount: $49.00                                          │   │
│  │ Status: ✅ Completed                                     │   │
│  │                                                         │   │
│  │ [View Details]  [Issue Refund]                          │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

### 5.2 Refund Modal

```
┌─────────────────────────────────────────────────────────────────┐
│ Issue Refund                                               [X]  │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  Purchase #PUR-002                                              │
│  Customer: another@email.com                                    │
│  Product: JavaScript Basics                                     │
│  Amount Paid: $49.00                                            │
│                                                                 │
│  Refund Amount:                                                 │
│  ○ Full refund ($49.00)                                         │
│  ○ Partial refund: $[_______]                                   │
│                                                                 │
│  Reason:                                                        │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ ▼ Select reason                                         │   │
│  │   ─────────────                                         │   │
│  │   Customer request                                      │   │
│  │   Duplicate charge                                      │   │
│  │   Fraudulent                                            │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ⚠️ This will revoke the customer's access immediately.         │
│                                                                 │
│  [Cancel]  [Process Refund]                                     │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

---

## 6. API Reference for UI

### 6.1 Tenant Owner Endpoints

| Action | Method | Endpoint | Request Body |
|--------|--------|----------|--------------|
| Get app status | GET | `/admin/applications/{id}` | - |
| Set Stripe mode | PUT | `/admin/applications/{id}/stripe-mode` | `{"stripe_mode": "platform"}` |
| Start Connect | POST | `/admin/stripe/connect` | `{"return_url": "...", "refresh_url": "..."}` |
| Check Connect status | GET | `/admin/stripe/connect/status` | - |

### 6.2 End User Endpoints

| Action | Method | Endpoint | Request Body |
|--------|--------|----------|--------------|
| Create checkout | POST | `/checkout` | `{"price_id": "...", "entity_type": "...", ...}` |
| List purchases | GET | `/user/purchases` | - |
| Cancel subscription | POST | `/purchases/{id}/cancel` | `{"cancel_at_period_end": true}` |

### 6.3 Platform Admin Endpoints

| Action | Method | Endpoint | Request Body |
|--------|--------|----------|--------------|
| Approve app | POST | `/admin/applications/{id}/approve` | - |
| Reject app | POST | `/admin/applications/{id}/reject` | `{"reason": "..."}` |
| Set tier | PUT | `/admin/applications/{id}/set-tier` | `{"fee_tier": "silver"}` |

### 6.4 Tenant Admin Endpoints

| Action | Method | Endpoint | Request Body |
|--------|--------|----------|--------------|
| List purchases | GET | `/admin/purchases` | - |
| Refund purchase | POST | `/admin/purchases/{id}/refund` | `{"reason": "...", "amount": 25.00}` |

---

## 7. Component Library Requirements

### 7.1 Status Badges

| Status | Color | Icon |
|--------|-------|------|
| Pending | Yellow | ⏳ |
| Approved / Active | Green | ✅ |
| Rejected / Cancelled | Red | ❌ |
| Manual Review | Orange | 👁️ |

### 7.2 Tier Badges

| Tier | Color | Icon |
|------|-------|------|
| Bronze | Bronze/Brown | 🥉 |
| Silver | Silver/Gray | 🥈 |
| Gold | Gold/Yellow | 🥇 |
| Custom | Purple | ⭐ |

### 7.3 Toast Notifications

| Event | Type | Message |
|-------|------|---------|
| Mode changed | Success | "Payment mode updated to {mode}" |
| Connect complete | Success | "Stripe account connected successfully" |
| Refund issued | Success | "Refund of ${amount} processed" |
| Subscription cancelled | Info | "Subscription cancelled. Access until {date}" |
| Payment failed | Error | "Payment could not be processed" |

---

## 8. Mobile Considerations

- All modals should be full-screen on mobile
- Stripe Checkout is already mobile-optimized
- Purchase cards should stack vertically
- Touch-friendly buttons (min 44px height)
- Bottom sheet for cancel/refund confirmations

---

## 9. Accessibility Requirements

- All interactive elements must be keyboard navigable
- Status badges must have aria-labels
- Form validation errors must be announced
- Color is not the only indicator of status (use icons too)
- Minimum contrast ratio of 4.5:1 for text

---

## 10. Analytics Events to Track

| Event | Properties |
|-------|------------|
| `checkout_initiated` | product_id, price_id, entity_type |
| `checkout_completed` | purchase_id, amount, stripe_mode |
| `checkout_cancelled` | product_id |
| `subscription_cancelled` | purchase_id, cancel_type |
| `refund_issued` | purchase_id, amount, reason |
| `stripe_mode_changed` | from_mode, to_mode |
| `connect_onboarding_started` | - |
| `connect_onboarding_completed` | - |

