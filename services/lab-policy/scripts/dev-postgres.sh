#!/bin/sh
# Start an isolated PostgreSQL cluster for tests, entirely in user space.
#
# It never touches a system cluster, never uses sudo, and listens only on
# loopback. Point PG_BIN at a postgres bin directory (either a system install
# or an unpacked package) and it creates target/pg on first use.
#
#   PG_BIN=/path/to/postgresql/16/bin sh services/lab-policy/scripts/dev-postgres.sh start
#   PG_BIN=... sh services/lab-policy/scripts/dev-postgres.sh stop
#
# The tests expect: LAB_POLICY_TEST_DSN=postgres://labpolicy@127.0.0.1:55432/labpolicy_test?sslmode=disable
set -eu

PG_BIN=${PG_BIN:?set PG_BIN to a postgres bin directory}
PORT=${PORT:-55432}
DATA=${DATA:-target/pg}
DB=${DB:-labpolicy_test}
export LD_LIBRARY_PATH=${PG_LIB:-/usr/lib/x86_64-linux-gnu}
export PATH="$PG_BIN:$PATH"

case "${1:-start}" in
start)
	mkdir -p "$(dirname "$DATA")"
	if [ ! -d "$DATA" ]; then
		initdb -D "$DATA" -U labpolicy --auth=trust --encoding=UTF8 --locale=C >/dev/null
	fi
	if pg_ctl -D "$DATA" status >/dev/null 2>&1; then
		echo "already running on port $PORT"
	else
		pg_ctl -D "$DATA" -o "-p $PORT -k /tmp -c listen_addresses=127.0.0.1" -l "$DATA.log" start
		sleep 1
	fi
	psql -h 127.0.0.1 -p "$PORT" -U labpolicy -d postgres -tAc \
		"SELECT 1 FROM pg_database WHERE datname='$DB'" | grep -q 1 || \
		createdb -h 127.0.0.1 -p "$PORT" -U labpolicy "$DB"
	echo "ready: postgres://labpolicy@127.0.0.1:$PORT/$DB?sslmode=disable"
	;;
stop)
	pg_ctl -D "$DATA" stop -m fast || true
	;;
status)
	pg_ctl -D "$DATA" status
	;;
*)
	echo "usage: $0 start|stop|status" >&2
	exit 2
	;;
esac
