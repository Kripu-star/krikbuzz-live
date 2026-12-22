#!/bin/bash
# One-time setup for a fresh Ubuntu 24.04 server. Run it from your laptop:
#   ssh -i ~/.ssh/krikbuzz_server ubuntu@<server-ip> 'sudo bash -s' < deploy/server-setup.sh
# Not passed as Lightsail user data: Lightsail runs that with sh, which rejects `pipefail`.
set -euxo pipefail
export DEBIAN_FRONTEND=noninteractive

apt-get update
apt-get install -y docker.io docker-compose-v2 git
systemctl enable --now docker
usermod -aG docker ubuntu

# 2 GB of swap, so an image build can't run a 2 GB server out of memory
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
