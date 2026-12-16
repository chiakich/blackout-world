FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      python3 dnsmasq openssl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY services/world_services.py services/plant_model.py services/news_sites.py services/relay.py services/start.sh /opt/world/
COPY services/dnsmasq.conf /etc/dnsmasq.d/world.conf
RUN chmod +x /opt/world/start.sh
CMD ["/opt/world/start.sh"]
