FROM python:3.15-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends openssh-server && rm -rf /var/lib/apt/lists/* /etc/ssh/ssh_host_* && mkdir -p /run/sshd && useradd -m replica && passwd -d replica && install -d -m 0700 -o replica /home/replica/archives
COPY verification/backup_expiry.py verification/backup_replica.py /home/replica/verification/
CMD ["sh","-ec","install -m 0644 /run/replica.pub /etc/ssh/replica.pub; ssh-keygen -A; exec /usr/sbin/sshd -D -e -o UsePAM=no -o PermitRootLogin=no -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no -o AuthorizedKeysFile=/etc/ssh/replica.pub -o DisableForwarding=yes"]
