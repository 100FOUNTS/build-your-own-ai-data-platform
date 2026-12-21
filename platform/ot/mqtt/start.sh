#!/bin/sh
set -eu
umask 077
rm -f /tmp/ot-passwords
mosquitto_passwd -b -c /tmp/ot-passwords edge "$OT_EDGE_PASSWORD"
mosquitto_passwd -b /tmp/ot-passwords historian "$OT_READER_PASSWORD"
chown mosquitto /tmp/ot-passwords
exec mosquitto -c /lab/mosquitto.conf
