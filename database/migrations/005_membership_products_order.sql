-- ContentPub Database Schema
-- Migration: 005_membership_products_order
-- Description: Add order_index to membership_products for consistent ordering

-- Add order_index column to membership_products
ALTER TABLE membership_products ADD COLUMN IF NOT EXISTS order_index INTEGER NOT NULL DEFAULT 0;

-- Add index for ordering
CREATE INDEX IF NOT EXISTS idx_membership_products_order ON membership_products(membership_id, order_index);

