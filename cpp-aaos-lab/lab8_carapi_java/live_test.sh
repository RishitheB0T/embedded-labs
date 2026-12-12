#!/usr/bin/env bash
# live_test.sh - start the mini VHAL server, run the Java live checks against it, stop it.
#   live_test.sh <vhal_server> <java classes dir> [java] [port]
set -u
server=$1; classes=$2; java=${3:-java}; port=${4:-47113}
VCAN_BACKEND=${VCAN_BACKEND:-udp} "$server" --port "$port" --seconds 30 > /dev/null 2>&1 &
pid=$!
for _ in $(seq 50); do  # wait until the server accepts connections
  (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null && break
  sleep 0.1
done
"$java" -cp "$classes" lab.app.SelfTest --live "$port" 2>&1 | grep -v '^Picked up'
rc=${PIPESTATUS[0]}
kill -INT "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
exit "$rc"
