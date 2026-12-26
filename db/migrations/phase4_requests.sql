-- Upgrade an existing Phase 1-3 database to the Phase 4 schema. Run once:
--   mysql -u textswap -p textswap < db/migrations/phase4_requests.sql
-- (Fresh installs get all of this from schema.sql via `flask init-db`.)
ALTER TABLE exchange_requests
  ADD COLUMN buyer_share ENUM('email','phone') NOT NULL DEFAULT 'email' AFTER offered_price,
  ADD COLUMN seller_share ENUM('email','phone') NULL AFTER buyer_share,
  ADD COLUMN accepted_key TINYINT GENERATED ALWAYS AS (CASE WHEN status = 'accepted' THEN 1 ELSE NULL END) STORED,
  ADD COLUMN updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  ADD UNIQUE KEY uq_requests_one_accepted (listing_id, accepted_key);

ALTER TABLE notifications
  ADD COLUMN ref VARCHAR(80) NULL AFTER payload,
  ADD KEY idx_notifications_ref (user_id, type, ref);
