-- =============================================================================
-- 02-hotspot.kubifa-extension.sql  |  hotspot.kubifa
--
-- hotspot.kubifa OWN tables, living in the SAME database as the FreeRADIUS tables
-- (shared-database pattern - never a second database).
--
-- Rules obeyed here:
--   * columns only - NO seed data, NO business logic, NO triggers
--   * every table is ENGINE=InnoDB (transactional, FK-capable)
--   * every business table is branch-scoped via `branch_id`
--   * foreign keys point back to the RADIUS source of truth:
--       - alerts.radacctid -> radacct.radacctid
--     (vouchers reference a RADIUS user by name, not by FK:
--      `vouchers.hidden_username` is the radcheck user a plan is bound to.)
--
-- ALEMBIC BASELINE:
--   This file creates the base schema used by Alembic revisions 0001..0005,
--   plus `devices.public_id` from revision 0007. MySQL init scripts only run
--   once (empty data dir), so existing volumes are never re-created; later
--   revisions apply normally through `alembic upgrade head`.
--
-- WHY ON DELETE SET NULL FOR radacct:
--   Session rows are purged by the retention job; incident records must
--   outlive them.
-- =============================================================================

SET NAMES utf8mb4;
SET SESSION group_concat_max_len = 100000;

-- -----------------------------------------------------------------------------
-- admin_users - operator logins (no self-service signup)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS admin_users (
  id            BIGINT       NOT NULL AUTO_INCREMENT,
  email         VARCHAR(255) NOT NULL,
  phone         VARCHAR(32)  DEFAULT NULL,
  password_hash VARCHAR(255) NOT NULL,
  is_active     TINYINT(1)   NOT NULL DEFAULT 1,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                                ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_admin_users_email (email),
  UNIQUE KEY uq_admin_users_phone (phone)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- transactions - ExpressPay gross revenue ledger (no refunds, no fees)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS transactions (
  id              BIGINT       NOT NULL AUTO_INCREMENT,
  express_pay_ref VARCHAR(64)  NOT NULL,
  amount_minor    BIGINT       NOT NULL,
  currency        CHAR(3)      NOT NULL DEFAULT 'GHS',
  status          ENUM('PENDING','SUCCESS','FAILED') NOT NULL DEFAULT 'PENDING',
  mac_address     VARCHAR(17)  DEFAULT NULL,
  plan_id         BIGINT       DEFAULT NULL,
  phone           VARCHAR(32)  DEFAULT NULL,
  express_pay_token VARCHAR(1024) DEFAULT NULL,
  paid_at         DATETIME     DEFAULT NULL,
  fulfillment_status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
  voucher_id      BIGINT       DEFAULT NULL,
  fulfilled_at    DATETIME     DEFAULT NULL,
  fulfillment_attempts INT     NOT NULL DEFAULT 0,
  last_fulfillment_error VARCHAR(255) DEFAULT NULL,
  created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                               ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_transactions_express_pay_ref (express_pay_ref),
  KEY ix_transactions_status_created (status, created_at),
  KEY ix_transactions_plan_id (plan_id),
  KEY ix_transactions_paid_at (paid_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- branches - one row per physical hotspot site
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS branches (
  id          BIGINT       NOT NULL AUTO_INCREMENT,
  name        VARCHAR(128) NOT NULL,
  branch_slug VARCHAR(64)  NOT NULL,
  portal_key  VARCHAR(32)  NOT NULL,
  location    VARCHAR(128) NOT NULL,
  timezone    VARCHAR(64)  NOT NULL DEFAULT 'UTC',
  subnet      VARCHAR(32)  DEFAULT NULL,
  device_ip   VARCHAR(45)  DEFAULT NULL,
  max_clients INT          DEFAULT NULL,
  upload_capacity_mbps   DECIMAL(10,2) DEFAULT NULL,
  download_capacity_mbps DECIMAL(10,2) DEFAULT NULL,
  -- Per-branch PCQ queue types (0 = no per-user PCQ cap).
  pcq_download_rate      DECIMAL(10,2) NOT NULL DEFAULT 0,
  pcq_upload_rate        DECIMAL(10,2) NOT NULL DEFAULT 0,
  -- Total PCQ buffer in KiB (50 KiB per expected concurrent user).
  pcq_total_limit_kib    INT NOT NULL DEFAULT 15000,
  device_status ENUM('ACTIVE','INACTIVE','UNREACHABLE','UNKNOWN') NOT NULL DEFAULT 'UNKNOWN',
  is_active   TINYINT(1)   NOT NULL DEFAULT 1,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                                ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_branches_name (name),
  UNIQUE KEY uq_branches_portal_key (portal_key),
  KEY ix_branches_branch_slug (branch_slug),
  KEY ix_branches_is_active (is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- devices - one row per MikroTik router (Device Management context)
-- `public_id` is the URL-safe, non-sequential identifier used by the admin UI
-- (`/devices/<32 hex>`); it is generated by the backend, never by SQL.
-- `password_encrypted` is Fernet ciphertext; the JSON columns hold the
-- auto-discovery snapshot and are rewritten by every health probe.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS devices (
  id                          BIGINT       NOT NULL AUTO_INCREMENT,
  public_id                   VARCHAR(32)  NOT NULL,
  branch_id                   BIGINT       NOT NULL,
  host_ip                     VARCHAR(45)  NOT NULL,
  api_port                    INT          NOT NULL DEFAULT 8728,
  protocol                    VARCHAR(16)  NOT NULL DEFAULT 'binary',
  os_version                  VARCHAR(64)  DEFAULT NULL,
  username                    VARCHAR(64)  NOT NULL,
  password_encrypted          VARCHAR(512) NOT NULL,
  capacity                    INT          DEFAULT NULL,
  nas_secret                  VARCHAR(60)  NOT NULL DEFAULT '',
  status                      VARCHAR(16)  NOT NULL DEFAULT 'INACTIVE',
  radius_status               VARCHAR(16)  NOT NULL DEFAULT 'PENDING',
  last_check                  DATETIME     DEFAULT NULL,
  discovered_lan_ips          JSON         NOT NULL,
  discovered_hotspot_addresses JSON        NOT NULL,
  discovered_services         JSON         NOT NULL,
  discovered_hotspot_subnets  JSON         DEFAULT NULL,
  latency_ms                  INT          DEFAULT NULL,
  created_at                  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at                  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                                           ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_devices_host_ip (host_ip),
  UNIQUE KEY ix_devices_public_id (public_id),
  KEY ix_devices_branch_id (branch_id),
  KEY ix_devices_status (status),
  CONSTRAINT fk_devices_branch_id_branches
    FOREIGN KEY (branch_id) REFERENCES branches (id)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- radius_configs - the RADIUS Registry (RADIUS context)
-- The row marked `is_default` is seeded from .env on first boot; it cannot be
-- deleted but may be edited. `status` is the Single Source Of Truth for RADIUS
-- health (ACTIVE / UNREACHABLE / UNKNOWN) and is refreshed by the Celery
-- `radius.check_health` probe - dashboards read it from here, never from the
-- per-device `nas` mirror.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS radius_configs (
  id           BIGINT       NOT NULL AUTO_INCREMENT,
  name         VARCHAR(120) NOT NULL,
  server_ip    VARCHAR(253) NOT NULL,
  secret       VARCHAR(128) NOT NULL DEFAULT '',
  auth_port    INT          NOT NULL DEFAULT 1812,
  acct_port    INT          NOT NULL DEFAULT 1813,
  is_default   TINYINT(1)   NOT NULL DEFAULT 0,
  status       VARCHAR(16)  NOT NULL DEFAULT 'UNKNOWN',
  last_checked DATETIME     DEFAULT NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                                        ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_radius_configs_name (name),
  KEY ix_radius_configs_is_default (is_default),
  KEY ix_radius_configs_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- hotspot_templates - the Templates Registry (Templates context)
-- The six RouterOS pages are seeded from the repo on first boot and cannot be
-- deleted (403), but may be edited. `content_hash` is the SHA-256 of `content`
-- so "local vs live on the router" comparisons do not re-read the body.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS hotspot_templates (
  id           BIGINT       NOT NULL AUTO_INCREMENT,
  name         VARCHAR(120) NOT NULL,
  filename     VARCHAR(120) NOT NULL,
  content      TEXT         NOT NULL,
  is_default   TINYINT(1)   NOT NULL DEFAULT 0,
  content_hash CHAR(64)     NOT NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                                        ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_hotspot_templates_name (name),
  UNIQUE KEY uq_hotspot_templates_filename (filename)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- vpn_peers - one WireGuard tunnel per router (VPN context)
-- The hub container (wg-easy) owns the keypairs; this table keeps only what
-- the admin UI needs: which device is tunnelled, the ROUTER's public key, the
-- tunnel address and the last handshake we observed. The router's private key
-- is never stored here.
--   * device_id NULL - VPN-first onboarding: the tunnel exists (PENDING) before
--                      the router has a device row. MySQL allows many NULLs
--                      under a UNIQUE key, so pending peers never collide.
--   * uq_device      - a router has at most one tunnel
--   * uq_public_key  - the hub can never hold the same router key twice
--   * uq_vpn_ip      - two routers can never share a tunnel address
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vpn_peers (
  id             BIGINT       NOT NULL AUTO_INCREMENT,
  device_id      BIGINT       DEFAULT NULL,
  router_name    VARCHAR(120) NOT NULL,
  hub_client_id  VARCHAR(64)  NOT NULL DEFAULT '',
  public_key     VARCHAR(128) NOT NULL,
  vpn_ip         VARCHAR(45)  NOT NULL,
  status         VARCHAR(16)  NOT NULL DEFAULT 'UNKNOWN',
  last_handshake DATETIME     DEFAULT NULL,
  created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                                         ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_vpn_peers_device (device_id),
  UNIQUE KEY uq_vpn_peers_public_key (public_key),
  UNIQUE KEY uq_vpn_peers_vpn_ip (vpn_ip),
  KEY ix_vpn_peers_hub_client (hub_client_id),
  KEY ix_vpn_peers_status (status),
  CONSTRAINT fk_vpn_peers_device
    FOREIGN KEY (device_id) REFERENCES devices (id)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- plans - what a branch sells; vouchers snapshot these values at generation
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS plans (
  id                  BIGINT       NOT NULL AUTO_INCREMENT,
  branch_id           BIGINT       NOT NULL,
  name                VARCHAR(128) NOT NULL,
  price_minor         BIGINT       NOT NULL,
  currency            VARCHAR(3)   NOT NULL DEFAULT 'GHS',
  billing_cycle       VARCHAR(8)   NOT NULL,
  duration            INT          NOT NULL,
  upload_speed_mbps   DECIMAL(10,2) NOT NULL,
  download_speed_mbps DECIMAL(10,2) NOT NULL,
  max_devices         INT          NOT NULL DEFAULT 1,
  plan_type           VARCHAR(16)  NOT NULL DEFAULT 'PAID',
  idle_timeout_minutes INT         DEFAULT NULL,
  data_limit_gb       DECIMAL(12,2) DEFAULT NULL,
  expiry_days         INT          NOT NULL DEFAULT 30,
  trial_daily_cap     INT          NOT NULL DEFAULT 50,
  trial_cooldown_hours INT         NOT NULL DEFAULT 24,
  after_trial_policy  VARCHAR(16)  NOT NULL DEFAULT 'CUT_OFF',
  burst_enabled       TINYINT(1)   NOT NULL DEFAULT 0,
  burst_multiplier    INT          DEFAULT NULL,
  burst_upload_mbps   DECIMAL(10,2) DEFAULT NULL,
  burst_download_mbps DECIMAL(10,2) DEFAULT NULL,
  burst_threshold_upload_mbps   DECIMAL(10,2) DEFAULT NULL,
  burst_threshold_download_mbps DECIMAL(10,2) DEFAULT NULL,
  burst_time_seconds  INT          DEFAULT NULL,
  fup_enabled         TINYINT(1)   NOT NULL DEFAULT 0,
  fup_trigger_gb      INT          DEFAULT NULL,
  fup_reduced_upload_mbps   DECIMAL(10,2) DEFAULT NULL,
  fup_reduced_download_mbps DECIMAL(10,2) DEFAULT NULL,
  is_active           TINYINT(1)   NOT NULL DEFAULT 1,
  created_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                                   ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_plans_branch_id (branch_id),
  CONSTRAINT fk_plans_branch_id_branches
    FOREIGN KEY (branch_id) REFERENCES branches (id)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- voucher_batches - a generation run for one plan and branch
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS voucher_batches (
  id         BIGINT NOT NULL AUTO_INCREMENT,
  branch_id  BIGINT NOT NULL,
  plan_id    BIGINT NOT NULL,
  quantity   INT NOT NULL,
  name       VARCHAR(128) DEFAULT NULL,
  created_by VARCHAR(255) DEFAULT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                      ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_voucher_batches_plan_id (plan_id),
  KEY ix_voucher_batches_branch_id (branch_id),
  CONSTRAINT fk_voucher_batches_branch_id_branches
    FOREIGN KEY (branch_id) REFERENCES branches (id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_voucher_batches_plan_id_plans
    FOREIGN KEY (plan_id) REFERENCES plans (id)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- vouchers - printable codes; plan limits are snapshotted at generation time
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vouchers (
  id                  BIGINT      NOT NULL AUTO_INCREMENT,
  branch_id           BIGINT      NOT NULL,
  batch_id            BIGINT      DEFAULT NULL,
  plan_id             BIGINT      NOT NULL,
  code                VARCHAR(32) NOT NULL,
  hidden_username     VARCHAR(64) NOT NULL,
  status              ENUM('UNUSED','LOCKED','USED','IN_USE','VOID','EXPIRED')
                                  NOT NULL DEFAULT 'UNUSED',
  mac_address         VARCHAR(17) DEFAULT NULL,
  locked_at           DATETIME    DEFAULT NULL,
  used_at             DATETIME    DEFAULT NULL,
  voided_at           DATETIME    DEFAULT NULL,
  expires_at          DATETIME    DEFAULT NULL,
  last_switched_at    DATETIME    DEFAULT NULL,
  switch_secret       VARCHAR(16) NOT NULL DEFAULT '',
  switch_secret_enc   VARCHAR(512) DEFAULT NULL,
  switch_secret_regenerated_at DATETIME DEFAULT NULL,
  switch_failed_attempts INT NOT NULL DEFAULT 0,
  switch_locked_until DATETIME    DEFAULT NULL,
  billing_cycle       VARCHAR(8)  NOT NULL,
  duration            INT         NOT NULL,
  upload_speed_mbps   DECIMAL(10,2) NOT NULL,
  download_speed_mbps DECIMAL(10,2) NOT NULL,
  max_devices         INT         NOT NULL,
  plan_type           VARCHAR(16) NOT NULL DEFAULT 'PAID',
  idle_timeout_minutes INT        DEFAULT NULL,
  data_limit_gb       DECIMAL(12,2) DEFAULT NULL,
  burst_enabled       TINYINT(1)  NOT NULL DEFAULT 0,
  burst_multiplier    INT         DEFAULT NULL,
  burst_upload_mbps   DECIMAL(10,2) DEFAULT NULL,
  burst_download_mbps DECIMAL(10,2) DEFAULT NULL,
  burst_threshold_upload_mbps   DECIMAL(10,2) DEFAULT NULL,
  burst_threshold_download_mbps DECIMAL(10,2) DEFAULT NULL,
  burst_time_seconds  INT         DEFAULT NULL,
  fup_enabled         TINYINT(1)  NOT NULL DEFAULT 0,
  fup_trigger_gb      INT         DEFAULT NULL,
  fup_reduced_upload_mbps   DECIMAL(10,2) DEFAULT NULL,
  fup_reduced_download_mbps DECIMAL(10,2) DEFAULT NULL,
  fup_throttled_at    DATETIME    DEFAULT NULL,
  radius_username     VARCHAR(64) DEFAULT NULL,
  radius_password_encrypted VARCHAR(512) DEFAULT NULL,
  trial_expires_at    DATETIME    DEFAULT NULL,
  deactivated_at      DATETIME    DEFAULT NULL,
  -- When the voucher became terminally EXPIRED; retention ages on this.
  expired_at          DATETIME    DEFAULT NULL,
  after_trial_policy  VARCHAR(16) DEFAULT NULL,
  expiry_days         INT         NOT NULL DEFAULT 30,
  created_at          DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP
                                  ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_vouchers_code (code),
  UNIQUE KEY uq_vouchers_hidden_username (hidden_username),
  KEY ix_vouchers_branch_id_status (branch_id, status),
  KEY ix_vouchers_plan_id_status (plan_id, status),
  KEY ix_vouchers_status_locked_at (status, locked_at),
  KEY ix_vouchers_status_expired_at (status, expired_at),
  KEY ix_vouchers_mac_address (mac_address),
  CONSTRAINT fk_vouchers_branch_id_branches
    FOREIGN KEY (branch_id) REFERENCES branches (id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_vouchers_batch_id_voucher_batches
    FOREIGN KEY (batch_id) REFERENCES voucher_batches (id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT fk_vouchers_plan_id_plans
    FOREIGN KEY (plan_id) REFERENCES plans (id)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- voucher_device_bindings - router-authoritative multi-device voucher bindings.
-- `vouchers.mac_address` remains the legacy primary-device alias; this table
-- is the authority for every device currently bound to a voucher.
-- One device bind/unbind must never remove another active device's rules.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS voucher_device_bindings (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  voucher_id     BIGINT      NOT NULL,
  branch_id      BIGINT      NOT NULL,
  mac_address    VARCHAR(17) NOT NULL,
  router_id      BIGINT      DEFAULT NULL,
  ip_address     VARCHAR(45) DEFAULT NULL,
  state          ENUM('ACTIVE','RELEASED') NOT NULL DEFAULT 'ACTIVE',
  bound_at       DATETIME    NOT NULL,
  released_at    DATETIME    DEFAULT NULL,
  release_reason VARCHAR(32) DEFAULT NULL,
  last_seen_at   DATETIME    DEFAULT NULL,
  created_at     DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at     DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP
                             ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_voucher_bindings_voucher_state (voucher_id, state),
  KEY ix_voucher_bindings_mac_state (mac_address, state),
  KEY ix_voucher_bindings_branch_state (branch_id, state),
  CONSTRAINT fk_voucher_bindings_voucher
    FOREIGN KEY (voucher_id) REFERENCES vouchers (id)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT fk_voucher_bindings_branch
    FOREIGN KEY (branch_id) REFERENCES branches (id)
    ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- alerts - operational incidents (Alerts & Incidents context)
-- `source` is "Device Offline", "HTML Mismatch", etc. Workflow states are
-- ACTIVE / ACKNOWLEDGED / SNOOZED / RESOLVED; `dedup_key` prevents duplicate
-- open incidents for the same device + condition.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS alerts (
  alert_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  branch_id       BIGINT DEFAULT NULL,
  device_id       BIGINT DEFAULT NULL,
  radacctid       BIGINT DEFAULT NULL,
  severity        VARCHAR(16) NOT NULL DEFAULT 'INFO',
  source          VARCHAR(64) NOT NULL,
  message         VARCHAR(512) NOT NULL,
  status          VARCHAR(16) NOT NULL DEFAULT 'ACTIVE',
  dedup_key       VARCHAR(160) DEFAULT NULL,
  acknowledged_at DATETIME DEFAULT NULL,
  snoozed_until   DATETIME DEFAULT NULL,
  resolved_at     DATETIME DEFAULT NULL,
  last_seen_at    DATETIME DEFAULT NULL,
  created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                            ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (alert_id),
  KEY ix_alerts_branch_created (branch_id, created_at),
  KEY ix_alerts_device_status (device_id, status),
  KEY ix_alerts_source_status (source, status),
  KEY ix_alerts_dedup_key (dedup_key),
  KEY ix_alerts_radacctid (radacctid),
  CONSTRAINT fk_alerts_branch
    FOREIGN KEY (branch_id) REFERENCES branches (id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT fk_alerts_device
    FOREIGN KEY (device_id) REFERENCES devices (id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT fk_alerts_radacct
    FOREIGN KEY (radacctid) REFERENCES radacct (radacctid)
    ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- Alembic baseline - the base schema above matches revisions 0001..0005 plus
-- the 0007 `devices.public_id` column. The insert below is intentionally
-- disabled: `alembic upgrade head` remains the source of truth for migration
-- state, and MySQL init scripts only run once per empty data directory.
-- -----------------------------------------------------------------------------
-- CREATE TABLE IF NOT EXISTS alembic_version (
--   version_num VARCHAR(32) NOT NULL,
--   CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
-- ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- INSERT INTO alembic_version (version_num)
-- SELECT '0005_devices'
--  WHERE NOT EXISTS (SELECT 1 FROM alembic_version);

-- -----------------------------------------------------------------------------
-- Infrastructure topology & device manager
--
-- Adds:
--   * branches.subnet - the hotspot/branch IPv4 subnet (CIDR). The first 20
--     usable host IPs after the gateway are reserved for infrastructure.
--   * infrastructure_devices - child hardware under a branch's MikroTik router
--     (managed/unmanaged switches, outdoor APs, PtP radios).
--
-- Idempotent: also applies to an existing volume when bootstrap.sh re-runs
-- the extension script.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS infrastructure_devices (
  id                      BIGINT       NOT NULL AUTO_INCREMENT,
  public_id               VARCHAR(32)  NOT NULL,
  branch_id               BIGINT       NOT NULL,
  parent_router_id        BIGINT       DEFAULT NULL,
  parent_infra_device_id  BIGINT       DEFAULT NULL,
  name                    VARCHAR(128) NOT NULL,
  device_type             VARCHAR(32)  NOT NULL,
  static_ip               VARCHAR(45)  DEFAULT NULL,
  status                  VARCHAR(16)  NOT NULL DEFAULT 'UNKNOWN',
  latency_ms              INT          DEFAULT NULL,
  last_check              DATETIME     DEFAULT NULL,
  created_at              DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at              DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
                                       ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_infrastructure_devices_public_id (public_id),
  UNIQUE KEY uq_infrastructure_branch_static_ip (branch_id, static_ip),
  KEY ix_infrastructure_branch_id (branch_id),
  KEY ix_infrastructure_status (status),
  KEY ix_infrastructure_parent_router (parent_router_id),
  KEY ix_infrastructure_parent_infra (parent_infra_device_id),
  CONSTRAINT fk_infrastructure_devices_branch
    FOREIGN KEY (branch_id) REFERENCES branches (id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_infrastructure_devices_parent_router
    FOREIGN KEY (parent_router_id) REFERENCES devices (id)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT fk_infrastructure_devices_parent_infra
    FOREIGN KEY (parent_infra_device_id) REFERENCES infrastructure_devices (id)
    ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

SELECT '02-hotspot.kubifa-extension.sql: infrastructure topology schema ready' AS event;

-- -----------------------------------------------------------------------------
-- Creation report - printed into `docker compose logs mysql` so acceptance
-- criterion (e) can be verified from the container log alone.
-- -----------------------------------------------------------------------------
SELECT '02-hotspot.kubifa-extension.sql: hotspot.kubifa extension tables created' AS event;

SELECT TABLE_NAME       AS hotspot_table,
       ENGINE           AS storage_engine,
       TABLE_COLLATION  AS collation
  FROM information_schema.TABLES
 WHERE TABLE_SCHEMA = DATABASE()
   AND TABLE_NAME IN ('admin_users','transactions','branches','devices','radius_configs',
                      'hotspot_templates','vpn_peers','plans','voucher_batches',
                      'vouchers','voucher_device_bindings','alerts',
                       'voucher_transactions','trial_claims','infrastructure_devices',
                       'task_run_logs')
 ORDER BY TABLE_NAME;

SELECT k.TABLE_NAME            AS child_table,
       k.CONSTRAINT_NAME       AS foreign_key,
       k.COLUMN_NAME           AS child_column,
       k.REFERENCED_TABLE_NAME AS parent_table,
       k.REFERENCED_COLUMN_NAME AS parent_column
  FROM information_schema.KEY_COLUMN_USAGE AS k
 WHERE k.TABLE_SCHEMA = DATABASE()
   AND k.REFERENCED_TABLE_NAME IN ('radcheck', 'radacct')
 ORDER BY k.TABLE_NAME, k.CONSTRAINT_NAME;

-- -----------------------------------------------------------------------------
-- voucher_transactions - every redemption attempt (Vouchers -> Finance audit)
-- One row per attempt, successful or not. `channel` is ONLINE (auto-redeem
-- after an ExpressPay payment) or MANUAL (code typed / printed voucher).
-- `result` is SUCCESS / FAILED / ALREADY_ACTIVE. Rows are snapshots: the plan
-- name and price are copied so later plan edits cannot rewrite history.
-- No foreign keys on purpose - the audit row must survive a plan rename, a
-- batch cleanup or a voucher deletion.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS voucher_transactions (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  voucher_id     BIGINT DEFAULT NULL,
  code           VARCHAR(32) NOT NULL,
  branch_id      BIGINT DEFAULT NULL,
  plan_id        BIGINT DEFAULT NULL,
  plan_name      VARCHAR(128) DEFAULT NULL,
  mac_address    VARCHAR(17) DEFAULT NULL,
  amount_minor   BIGINT NOT NULL DEFAULT 0,
  currency       CHAR(3) NOT NULL DEFAULT 'GHS',
  channel        VARCHAR(16) NOT NULL,
  payment_ref    VARCHAR(64) DEFAULT NULL,
  result         VARCHAR(16) NOT NULL,
  failure_reason VARCHAR(32) DEFAULT NULL,
  occurred_at    DATETIME NOT NULL,
  created_at     TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_voucher_tx_occurred (occurred_at),
  KEY ix_voucher_tx_plan_occurred (plan_id, occurred_at),
  KEY ix_voucher_tx_result_occurred (result, occurred_at),
  KEY ix_voucher_tx_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- trial_claims - one free-trial claim per phone/MAC per trial plan
-- Unique indexes are the race-safe guard used by purchase/redeem.
-- `phone` stays NULL for manual voucher redemption (code + MAC only).
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS trial_claims (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  plan_id     BIGINT NOT NULL,
  branch_id   BIGINT NOT NULL,
  voucher_id  BIGINT DEFAULT NULL,
  mac_address VARCHAR(17) NOT NULL,
  phone       VARCHAR(32) NOT NULL,
  claimed_at  DATETIME NOT NULL,
  trial_expires_at DATETIME DEFAULT NULL,
  deactivated_at   DATETIME DEFAULT NULL,
  after_trial_policy VARCHAR(16) DEFAULT NULL,
  created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_trial_claims_plan_branch_mac (plan_id, branch_id, mac_address),
  UNIQUE KEY uq_trial_claims_plan_branch_phone (plan_id, branch_id, phone),
  KEY ix_trial_claims_voucher (voucher_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ------------------------------------------------------------ handoff/OTP ---
CREATE TABLE IF NOT EXISTS voucher_handoff_tokens (
  id         BIGINT       NOT NULL AUTO_INCREMENT,
  token      VARCHAR(128) NOT NULL,
  voucher_id BIGINT       NOT NULL,
  expires_at DATETIME     NOT NULL,
  used_at    DATETIME     DEFAULT NULL,
  created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_voucher_handoff_tokens_token (token),
  KEY ix_voucher_handoff_tokens_voucher_id (voucher_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS trial_phone_otps (
  id          BIGINT       NOT NULL AUTO_INCREMENT,
  phone       VARCHAR(32)  NOT NULL,
  plan_id     BIGINT       NOT NULL,
  branch_id   BIGINT       NOT NULL,
  mac_address VARCHAR(17)  DEFAULT NULL,
  code_hash   VARCHAR(128) NOT NULL,
  expires_at  DATETIME     NOT NULL,
  verified_at DATETIME     DEFAULT NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_trial_otp_lookup (phone, plan_id, branch_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------
-- task_run_logs - durable, sanitized Celery execution history
--
-- Written by Celery task signals for the read-only Schedules & Logs page.
-- Never store raw task args/kwargs or raw tracebacks: summary_json holds
-- aggregate counts only, and error_message is sanitized + capped in code.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS task_run_logs (
  id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  task_name            VARCHAR(128) NOT NULL,
  task_id              VARCHAR(128) NOT NULL,
  queue                VARCHAR(64) DEFAULT NULL,
  status               ENUM('STARTED','SUCCESS','FAILURE') NOT NULL,
  started_at           DATETIME NOT NULL,
  finished_at          DATETIME DEFAULT NULL,
  duration_ms          INT DEFAULT NULL,
  summary_json         JSON DEFAULT NULL,
  error_type           VARCHAR(128) DEFAULT NULL,
  error_message        TEXT DEFAULT NULL,
  triggered_by         VARCHAR(32) NOT NULL DEFAULT 'beat',
  triggered_by_admin_id BIGINT DEFAULT NULL,
  created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_task_run_logs_task_id (task_id),
  KEY ix_task_run_logs_started_at (started_at),
  KEY ix_task_run_logs_task_name_started_at (task_name, started_at),
  KEY ix_task_run_logs_status_started_at (status, started_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

SELECT '02-hotspot.kubifa-extension.sql: trial and fair-share schema ready' AS event;
