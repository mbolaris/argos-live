#!/bin/sh
set -eu

# Match the X server's live timers to the reviewed XFCE channel defaults.
/usr/bin/xset s 3600 3600
/usr/bin/xset +dpms
/usr/bin/xset dpms 7200 7200 10800
