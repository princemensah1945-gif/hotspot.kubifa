# =============================================================================
# MySQL image for Kojo's Hotspot - schema and server config baked in.
# Used by docker-compose.prod.yml so production needs no bind mounts.
#
# The init scripts still run only on FIRST boot (empty data directory), which
# is exactly what we want: the data lives in the kojo_mysql_data volume.
# =============================================================================
FROM mysql:8.0.40

LABEL org.opencontainers.image.title="kojo-mysql" \
      org.opencontainers.image.description="Kojo's Hotspot shared MySQL 8 (FreeRADIUS + Kojo schema)"

COPY conf.d/kojo.cnf /etc/mysql/conf.d/kojo.cnf

# 01-radiusschema.sql  02-kojo-extension.sql  03-kojo-roles.sql
# 04-kojo-role-passwords.sh   (executed in filename order on first boot)
COPY init/ /docker-entrypoint-initdb.d/
RUN chmod 0644 /docker-entrypoint-initdb.d/*.sql \
 && chmod 0755 /docker-entrypoint-initdb.d/*.sh
