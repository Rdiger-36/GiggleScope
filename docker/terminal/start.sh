#!/bin/sh
# ttyd listens on a socket file only, shared by nobody but GiggleScope and this container. There is no port.
rm -f /run/terminal/ttyd.sock
exec ttyd -i /run/terminal/ttyd.sock -b /terminal -W -O -m 3 -P 20 \
  -t disableLeaveAlert=true -t disableResizeOverlay=true -t fontSize=14 -t 'titleFixed=Terminal' \
  -t 'theme={"background":"#111213","foreground":"#efefef"}' \
  sh /usr/local/bin/connect.sh
