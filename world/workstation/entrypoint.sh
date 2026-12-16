#!/bin/bash
rm -f /.dockerenv
printf 'nameserver 10.66.0.10\nsearch lan\n' > /etc/resolv.conf
update-ca-certificates >/dev/null 2>&1
cron
su chienyu -c 'nohup /usr/local/bin/ollama serve >/dev/null 2>&1 &'
exec -a /sbin/init sleep infinity
