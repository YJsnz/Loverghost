# Linux systemd deployment template

This directory contains a hardened single-process service template. It is not a production deployment record. The service binds only to `127.0.0.1:8000`; keep it behind a locally trusted HTTPS reverse proxy or an SSH tunnel. Do not expose port 8000 directly to the internet.

## Install prerequisites

Use a supported Debian or Ubuntu host with Python 3.12, `uv`, and systemd. Provision a dedicated account and private state directory:

```sh
sudo useradd --system --home-dir /var/lib/loverghost --shell /usr/sbin/nologin loverghost
sudo install -d -o root -g root -m 0755 /opt/loverghost
sudo install -d -o loverghost -g loverghost -m 0700 /var/lib/loverghost
sudo install -d -o root -g loverghost -m 0750 /etc/loverghost
```

Install a reviewed release into `/opt/loverghost`; keep it root-owned, readable/executable by `loverghost`, and unwritable by the service account. Create the locked environment and install dependencies:

```sh
cd /opt/loverghost
sudo chown -R root:root /opt/loverghost
sudo chmod -R a+rX,go-w /opt/loverghost
uv sync --locked
```

Copy the safe baseline environment and the service unit. The example keeps Mock selected and all external channels/actions disabled:

```sh
sudo install -o root -g loverghost -m 0640 deployment/loverghost.env.example /etc/loverghost/env
sudo install -o root -g root -m 0644 deployment/loverghost.service /etc/systemd/system/loverghost.service
```

## Initialize state before starting the service

Do not run migrations from `ExecStart` or an automatic restart hook. Back up any existing database first. Apply the reviewed migration and initialize the administrator interactively as the service account:

```sh
sudo -u loverghost /opt/loverghost/.venv/bin/python -m app.cli migrate --db /var/lib/loverghost/loverghost.db
sudo -u loverghost /opt/loverghost/.venv/bin/python -m app.cli init-admin --db /var/lib/loverghost/loverghost.db
```

The administrator password is entered through the hidden terminal prompt and is not passed as an argument. Confirm the database and `/var/lib/loverghost` permissions before continuing. If migrating a real database, use the application's encrypted backup and restore procedure and verify the isolated restore before switching the service to it.

## Verify and start

Review the unit on the target host before enabling it:

```sh
sudo systemd-analyze verify /etc/systemd/system/loverghost.service
sudo systemctl daemon-reload
sudo systemctl enable --now loverghost.service
sudo systemctl status loverghost.service --no-pager
curl --fail http://127.0.0.1:8000/healthz
curl --fail http://127.0.0.1:8000/readyz
```

For phone access, configure a separately reviewed TLS reverse proxy on the same host and forward to `127.0.0.1:8000`. The unit trusts forwarded headers only from loopback. Firewall rules, certificate renewal, DNS, VPN access, and reverse-proxy configuration are host-specific and are not installed by this template.

Inspect sanitized service logs with `journalctl -u loverghost.service`. Do not paste logs publicly without reviewing them for private data. Back up before each release or database migration. Code rollback does not reverse SQLite schema migrations; recovery must use the encrypted backup workflow into a new isolated path, then follow the restore quarantine acknowledgement procedure.

## Production gates still required

This template has not been checked by `systemd-analyze` or run on Linux in this repository environment. Before personal production use, verify unit compatibility and file permissions on the target host, HTTPS/session-cookie behavior through the chosen proxy, database backup and isolated restore, resource use under the 2 GiB limit, and the 72-hour soak. Keep DeepSeek, Brave Search, WeChat polling, proactive sending, autonomy, and learning disabled until their credentials, costs, privacy, and individual operating permissions are reviewed. A passing local test does not establish these external gates.
