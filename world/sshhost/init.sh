#!/bin/bash
rm -f /.dockerenv
printf 'nameserver 10.66.0.10\n' > /etc/resolv.conf
/usr/sbin/sshd
# argv is rewritten so ps shows the daemons by their usual names, not the interpreter and this script
if [ -x /usr/local/lib/ollama/ollama ]; then
  PYTHONHOME=/usr setsid bash -c 'exec -a /usr/local/bin/ollama /usr/local/lib/ollama/ollama /usr/local/lib/ollama/runner serve' >/dev/null 2>&1 < /dev/null &
fi
if [ -x /usr/sbin/bmsd ]; then
  setsid bash -c 'exec -a /usr/sbin/bmsd /usr/sbin/bmsd infinity' >/dev/null 2>&1 < /dev/null &
fi
mkfifo -m 600 /run/initctl 2>/dev/null
exec -a /sbin/init cat 0<>/run/initctl
