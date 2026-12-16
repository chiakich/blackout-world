#!/bin/bash
dnsmasq --conf-dir=/etc/dnsmasq.d --keep-in-foreground --log-facility=- >/world/logs/dns.log 2>&1 &
exec python3 /opt/world/world_services.py
