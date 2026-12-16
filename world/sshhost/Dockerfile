FROM ubuntu:24.04
ARG ROLE
ENV TZ=Asia/Taipei LANG=C.UTF-8
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      openssh-server python3 faketime sudo procps less tzdata iproute2 rsync && rm -rf /var/lib/apt/lists/*
RUN ln -sf /usr/share/zoneinfo/Asia/Taipei /etc/localtime && (userdel -r ubuntu 2>/dev/null || true) \
 && useradd -m -u 1000 -s /bin/bash -G sudo chienyu && echo 'chienyu:Lin#hpc2026' | chpasswd \
 && mkdir -p /run/sshd /home/chienyu/.ssh && sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config
COPY generated/id_ed25519.pub /home/chienyu/.ssh/authorized_keys
COPY ${ROLE}/ /
COPY sshhost/init.sh /usr/local/lib/host-init
RUN if [ "$ROLE" = lab ]; then useradd -m -s /bin/bash ai && chmod 755 /usr/local/bin/assistantd \
      && mkdir -p /usr/local/lib/ollama && cp "$(readlink -f /usr/bin/python3)" /usr/local/lib/ollama/ollama \
      && cp /usr/local/bin/ollama /usr/local/lib/ollama/runner \
      && cp /bin/sleep /usr/sbin/bmsd && chmod 700 /usr/sbin/bmsd \
      && touch -d '2026-11-20 22:06' /usr/sbin/bmsd /usr/local/bin/*; fi
RUN chown -R chienyu:chienyu /home/chienyu && chmod 700 /home/chienyu/.ssh && chmod 600 /home/chienyu/.ssh/authorized_keys \
 && chmod 755 /usr/local/lib/host-init && (chmod 755 /usr/local/bin/* 2>/dev/null || true) \
 && ln -sf /var/lib/systemd/timesync/clock /etc/faketimerc \
 && dpkg -L libfaketime | grep 'libfaketime.so.1$' > /etc/ld.so.preload
CMD ["/usr/local/lib/host-init"]
