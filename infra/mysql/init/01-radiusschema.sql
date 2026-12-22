-- =============================================================================
-- 01-radiusschema.sql  |  hotspot.kubifa
--
-- The STANDARD FreeRADIUS 3 MySQL schema (raddb/mods-config/sql/main/mysql/
-- schema.sql from freeradius-server 3.2.10, plus the stock ippool schema).
-- Table and column names are untouched: FreeRADIUS' own queries.conf expects
-- exactly these. Do not "improve" them.
--
-- DELIBERATE DEVIATIONS (all documented, all safe):
--   1. ENGINE = InnoDB is written explicitly on EVERY table.
--      The stock file leaves the engine to the server default, which means a
--      server configured with default-storage-engine=MyISAM would silently
--      create non-transactional tables. MyISAM is unacceptable here: RADIUS
--      accounting writes and hotspot.kubifa voucher redemption must share transactions
--      and survive crashes. Verify with:
--        SELECT TABLE_NAME, ENGINE FROM information_schema.TABLES
--         WHERE TABLE_SCHEMA = DATABASE() AND ENGINE <> 'InnoDB';   -- 0 rows
--   2. `username` / `groupname` indexes are full-column instead of the stock
--      32-character PREFIX index. MySQL cannot build a foreign key against a
--      prefix index, and the hotspot.kubifa extension tables reference radcheck.username.
--      (Index width only - no column definition changed.)
--   3. radacct gets the composite index (username, acctstoptime) required by
--      hotspot.kubifa "active/closed session per user" reporting.
--   4. Charset/collation pinned to utf8mb4 / utf8mb4_0900_ai_ci so that
--      FreeRADIUS tables and hotspot.kubifa tables can be joined and FK'ed together.
-- =============================================================================

SET NAMES utf8mb4;

-- -----------------------------------------------------------------------------
-- radacct - one row per RADIUS session (Start / Interim-Update / Stop)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS radacct (
  radacctid           bigint(21) NOT NULL auto_increment,
  acctsessionid       varchar(64) NOT NULL default '',
  acctuniqueid        varchar(32) NOT NULL default '',
  username            varchar(64) NOT NULL default '',
  realm               varchar(64) default '',
  nasipaddress        varchar(15) NOT NULL default '',
  nasportid           varchar(32) default NULL,
  nasporttype         varchar(32) default NULL,
  acctstarttime       datetime NULL default NULL,
  acctupdatetime      datetime NULL default NULL,
  acctstoptime        datetime NULL default NULL,
  acctinterval        int(12) default NULL,
  acctsessiontime     int(12) unsigned default NULL,
  acctauthentic       varchar(32) default NULL,
  connectinfo_start   varchar(128) default NULL,
  connectinfo_stop    varchar(128) default NULL,
  acctinputoctets     bigint(20) default NULL,
  acctoutputoctets    bigint(20) default NULL,
  calledstationid     varchar(50) NOT NULL default '',
  callingstationid    varchar(50) NOT NULL default '',
  acctterminatecause  varchar(32) NOT NULL default '',
  servicetype         varchar(32) default NULL,
  framedprotocol      varchar(32) default NULL,
  framedipaddress     varchar(15) NOT NULL default '',
  framedipv6address   varchar(45) NOT NULL default '',
  framedipv6prefix    varchar(45) NOT NULL default '',
  framedinterfaceid   varchar(44) NOT NULL default '',
  delegatedipv6prefix varchar(45) NOT NULL default '',
  class               varchar(64) default NULL,
  PRIMARY KEY (radacctid),
  UNIQUE KEY acctuniqueid (acctuniqueid),
  KEY username (username),
  -- hotspot.kubifa requirement: per-user, time-ordered session lookups.
  KEY username_acctstoptime (username, acctstoptime),
  KEY framedipaddress (framedipaddress),
  KEY framedipv6address (framedipv6address),
  KEY framedipv6prefix (framedipv6prefix),
  KEY framedinterfaceid (framedinterfaceid),
  KEY delegatedipv6prefix (delegatedipv6prefix),
  KEY acctsessionid (acctsessionid),
  KEY acctsessiontime (acctsessiontime),
  KEY acctstarttime (acctstarttime),
  KEY acctinterval (acctinterval),
  KEY acctstoptime (acctstoptime),
  KEY nasipaddress (nasipaddress),
  KEY class (class)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- radcheck - per-user check attributes (Cleartext-Password, Expiration, ...)
-- Parent table for hotspot.kubifa users_meta.username foreign key.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS radcheck (
  id        int(11) unsigned NOT NULL auto_increment,
  username  varchar(64) NOT NULL default '',
  attribute varchar(64) NOT NULL default '',
  op        char(2) NOT NULL DEFAULT '==',
  value     varchar(253) NOT NULL default '',
  PRIMARY KEY (id),
  KEY username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- radreply - per-user reply attributes (Session-Timeout, Framed-Pool, ...)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS radreply (
  id        int(11) unsigned NOT NULL auto_increment,
  username  varchar(64) NOT NULL default '',
  attribute varchar(64) NOT NULL default '',
  op        char(2) NOT NULL DEFAULT '=',
  value     varchar(253) NOT NULL default '',
  PRIMARY KEY (id),
  KEY username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- radgroupcheck - per-group check attributes
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS radgroupcheck (
  id        int(11) unsigned NOT NULL auto_increment,
  groupname varchar(64) NOT NULL default '',
  attribute varchar(64) NOT NULL default '',
  op        char(2) NOT NULL DEFAULT '==',
  value     varchar(253) NOT NULL default '',
  PRIMARY KEY (id),
  KEY groupname (groupname)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- radgroupreply - per-group reply attributes (rate limits, session limits)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS radgroupreply (
  id        int(11) unsigned NOT NULL auto_increment,
  groupname varchar(64) NOT NULL default '',
  attribute varchar(64) NOT NULL default '',
  op        char(2) NOT NULL DEFAULT '=',
  value     varchar(253) NOT NULL default '',
  PRIMARY KEY (id),
  KEY groupname (groupname)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- radusergroup - user -> group membership (drives SQL-Group)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS radusergroup (
  id        int(11) unsigned NOT NULL auto_increment,
  username  varchar(64) NOT NULL default '',
  groupname varchar(64) NOT NULL default '',
  priority  int(11) NOT NULL default '1',
  PRIMARY KEY (id),
  KEY username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- radpostauth - authentication attempts (accepted and rejected)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS radpostauth (
  id       int(11) NOT NULL auto_increment,
  username varchar(64) NOT NULL default '',
  pass     varchar(64) NOT NULL default '',
  reply    varchar(32) NOT NULL default '',
  authdate timestamp(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
             ON UPDATE CURRENT_TIMESTAMP(6),
  class    varchar(64) default NULL,
  PRIMARY KEY (id),
  KEY username (username),
  KEY class (class)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- nas - known RADIUS clients. Unused while `read_clients = no` in the SQL
-- module; created now so hotspot.kubifa device management can start writing to it.
-- `secret` stays empty on purpose: real secrets live in the secret store.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS nas (
  id          int(10) NOT NULL auto_increment,
  nasname     varchar(128) NOT NULL,
  shortname   varchar(32),
  type        varchar(30) DEFAULT 'other',
  ports       int(5),
  secret      varchar(60) NOT NULL DEFAULT '',
  server      varchar(64),
  community   varchar(50),
  description varchar(200) DEFAULT 'RADIUS Client',
  PRIMARY KEY (id),
  KEY nasname (nasname)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- nasreload - marker table used by FreeRADIUS to reload NAS lists
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS nasreload (
  nasipaddress varchar(15) NOT NULL,
  reloadtime   datetime NOT NULL,
  PRIMARY KEY (nasipaddress)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- radippool - stock FreeRADIUS ippool schema (mods-config/sql/ippool/mysql)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS radippool (
  id                int(11) unsigned NOT NULL auto_increment,
  pool_name         varchar(30) NOT NULL,
  framedipaddress   varchar(15) NOT NULL default '',
  nasipaddress      varchar(15) NOT NULL default '',
  calledstationid   varchar(30) NOT NULL default '',
  callingstationid  varchar(30) NOT NULL default '',
  expiry_time       datetime NOT NULL default NOW(),
  username          varchar(64) NOT NULL default '',
  pool_key          varchar(30) NOT NULL default '',
  PRIMARY KEY (id),
  KEY radippool_poolname_expire (pool_name, expiry_time),
  KEY framedipaddress (framedipaddress),
  KEY radippool_nasip_poolkey_ipaddress (nasipaddress, pool_key, framedipaddress)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- -----------------------------------------------------------------------------
-- Creation report (printed into `docker compose logs mysql` for acceptance (e))
-- -----------------------------------------------------------------------------
SELECT '01-radiusschema.sql: RADIUS tables' AS event;

SELECT TABLE_NAME            AS radius_table,
       ENGINE                AS storage_engine,
       TABLE_COLLATION       AS collation
  FROM information_schema.TABLES
 WHERE TABLE_SCHEMA = DATABASE()
   AND TABLE_NAME IN ('radacct','radcheck','radreply','radgroupcheck',
                      'radgroupreply','radusergroup','radpostauth','nas',
                      'nasreload','radippool')
 ORDER BY TABLE_NAME;

SELECT INDEX_NAME AS radacct_index, GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) AS columns
  FROM information_schema.STATISTICS
 WHERE TABLE_SCHEMA = DATABASE()
   AND TABLE_NAME = 'radacct'
   AND INDEX_NAME = 'username_acctstoptime'
 GROUP BY INDEX_NAME;
