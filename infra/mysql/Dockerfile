# =============================================================================
# MySQL image for hotspot.kubifa - schema and server config baked in.
# Used by docker-compose.prod.yml so production needs no bind mounts.
#
# The init scripts still run only on FIRST boot (empty data directory), which
# is exactly what we want: the data lives in the hotspot.kubifa_mysql_data volume.
# =============================================================================
FROM mysql:8.0.40

LABEL org.opencontainers.image.title="hotspot.kubifa-mysql" \
      org.opencontainers.image.description="hotspot.kubifa shared MySQL 8 (FreeRADIUS + hotspot.kubifa schema)"

COPY conf.d/hotspot.kubifa.cnf /etc/mysql/conf.d/hotspot.kubifa.cnf

# 01-radiusschema.sql  02-hotspot.kubifa-extension.sql
# 03-hotspot.kubifa-roles.sh  04-hotspot.kubifa-role-passwords.sh
# (executed in filename order on first boot)
COPY init/ /docker-entrypoint-initdb.d/
RUN chmod 0644 /docker-entrypoint-initdb.d/*.sql \
 && chmod 0755 /docker-entrypoint-initdb.d/*.sh
