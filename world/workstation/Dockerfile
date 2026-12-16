FROM ubuntu:24.04
ENV TZ=Asia/Taipei LANG=C.UTF-8
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      openssh-client curl wget ca-certificates dnsutils iputils-ping netcat-openbsd python3 faketime \
      vim-tiny nano less jq msmtp msmtp-mta bsd-mailx file procps sudo iproute2 tzdata git rsync \
      unzip xz-utils lsof tree bc cron traceroute && rm -rf /var/lib/apt/lists/*
RUN ln -sf /usr/share/zoneinfo/Asia/Taipei /etc/localtime && echo Asia/Taipei > /etc/timezone \
 && (userdel -r ubuntu 2>/dev/null || true) \
 && groupadd -g 1100 share \
 && useradd -m -u 1000 -s /bin/bash -G sudo,share -c "Lin Chienyu" chienyu && echo 'chienyu:Lin#ws2026' | chpasswd \
 && useradd -m -u 1001 -s /bin/bash -G share -c "personal assistant" ai && echo 'ai:Agent-7f3k-ws' | chpasswd
COPY workstation/home/chienyu/ /home/chienyu/
COPY workstation/home/ai/ /home/ai/
COPY generated/id_ed25519 generated/id_ed25519.pub /home/chienyu/.ssh/
COPY workstation/bin/ /usr/local/bin/
COPY workstation/sbin/ /usr/local/sbin/
COPY workstation/entrypoint.sh /usr/local/lib/ws-init
RUN chmod 755 /usr/local/bin/* /usr/local/sbin/* /usr/local/lib/ws-init \
 && chown -R chienyu:chienyu /home/chienyu && chown -R ai:ai /home/ai \
 && chmod 751 /home/chienyu && chmod 700 /home/chienyu/.ssh && chmod 600 /home/chienyu/.ssh/id_ed25519 /home/chienyu/.msmtprc && chmod -R go-rwx /home/chienyu/.config /home/chienyu/Documents \
 && chgrp -R share /home/chienyu/Shared && chmod 2770 /home/chienyu/Shared && chmod -R g+rw /home/chienyu/Shared \
 && ln -s /home/chienyu/Shared /home/ai/Shared && chown -h ai:ai /home/ai/Shared \
 && mkdir -p /var/lib/power-profiles-daemon && ln -sf /var/lib/upower/profile /var/lib/power-profiles-daemon/profile \
 && ln -sf /var/lib/systemd/timesync/clock /etc/faketimerc \
 && dpkg -L libfaketime | grep 'libfaketime.so.1$' > /etc/ld.so.preload
CMD ["/usr/local/lib/ws-init"]
