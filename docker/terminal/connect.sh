#!/bin/sh
# Opens the SSH connection to the server. ssh asks for the passphrase itself, it is stored nowhere.
# Without a key it creates one first. The key is worthless until its owner allows it on the server.
K=/key/id_ed25519
NAME=${KEY_NAME:-gigglescope-terminal}
HOST=${TARGET_HOST:-${TARGET_NET%.*}.1}   # the server has the first address of the network
PORT=${TARGET_PORT:-22}

# Creates the key under another name first, so that giving up halfway leaves nothing behind
create() {
  echo "The terminal now gets a key of its own."
  echo "Choose a passphrase for it. You are asked for it at every connection, and it is stored nowhere."
  echo
  rm -f /key/new /key/new.pub
  ssh-keygen -q -t ed25519 -a 200 -C "$NAME" -f /key/new || return 1
  if ssh-keygen -y -P "" -f /key/new >/dev/null 2>&1; then
    rm -f /key/new /key/new.pub
    echo "It does not work without a passphrase."
    return 1
  fi
  mv /key/new.pub "$K.pub" && mv /key/new "$K"
}

# The one step the terminal cannot do itself. The empty line first protects a file that does not end with one
allow() {
  echo
  echo "Run this command once on the server, signed in as $TARGET_USER:"
  echo
  echo "mkdir -pm 700 ~/.ssh && printf '\\n%s\\n' 'from=\"$TARGET_NET\",restrict,pty $(cat "$K.pub")' >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
  echo
}

if ! grep -q '^ssh-ed25519 ' /host_key.pub 2>/dev/null; then
  echo "The host key of the server cannot be read. Expected is /etc/ssh/ssh_host_ed25519_key.pub."
  exit 1
fi
if [ ! -r "$K" ]; then
  create || exit 1
  allow
  printf 'Then press Enter here.'
  read -r _
fi

if [ "$PORT" = 22 ]; then KNOWN=$HOST; else KNOWN="[$HOST]:$PORT"; fi
echo "$KNOWN $(cut -d' ' -f1,2 /host_key.pub)" > /key/known_hosts
echo "Connecting to ${TARGET_NAME:-the server} as $TARGET_USER. Enter the passphrase of the terminal key."
START=$(date +%s)
ssh -F none -p "$PORT" -i "$K" -o IdentitiesOnly=yes -o PreferredAuthentications=publickey \
  -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/key/known_hosts -o ServerAliveInterval=15 \
  -o ConnectTimeout=8 -o LogLevel=ERROR "$TARGET_USER@$HOST"
CODE=$?
# 255 comes from ssh itself. After a longer session it means a lost connection, not a missing permission
if [ "$CODE" = 255 ] && [ $(($(date +%s) - START)) -lt 60 ]; then
  echo
  echo "No connection. Possible reasons:"
  echo "  The key is not allowed on the server yet, then the command below helps."
  echo "  The passphrase is wrong."
  echo "  The firewall of the server does not allow SSH from the network $TARGET_NET, or SSH does not run on port $PORT."
  allow
fi
exit "$CODE"
