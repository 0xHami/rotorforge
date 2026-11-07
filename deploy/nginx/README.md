# nginx in front of the Rotorforge api (DEP-005)

`rotorforge.conf` terminates TLS, redirects HTTP to HTTPS, proxies everything to the api on
`127.0.0.1:8000` (the compose `api` service's published port, or `make api`), upgrades the
Mode 2 WebSocket (`/ws/live`), caches the hashed Vite assets under `/static/` for a year and
allows 64 MB request bodies for candidate uploads. The api serves the pages, the assets and
`/docs` itself; nginx adds TLS and nothing else.

Private use, one box (docs/SERVICE.md "Production"): no public exposure until the licence audit
(CAT-022) is in place. Keep the firewall closed to everything but 80/443 from where the owner
works, or put the box behind a VPN and skip the certificate entirely.

## Install

```
sudo apt install nginx
sudo cp deploy/nginx/rotorforge.conf /etc/nginx/conf.d/rotorforge.conf
sudo sed -i 's/rotorforge.example.com/<the box name>/g' /etc/nginx/conf.d/rotorforge.conf
sudo rm -f /etc/nginx/sites-enabled/default        # Debian/Ubuntu ship a default server on port 80
```

`nginx -t` fails until the certificate files exist, so finish the TLS steps before
`systemctl reload nginx`.

## TLS with Let's Encrypt (certbot, webroot)

1. DNS: an A/AAAA record for the box name pointing at it; port 80 and 443 reachable from the
   internet while the certificate is issued (the HTTP-01 challenge needs it; a DNS-01 plugin
   for your DNS provider avoids opening port 80 at all).
2. Webroot and a temporary port-80-only server so certbot can answer the challenge:
   ```
   sudo mkdir -p /var/www/certbot
   sudo apt install certbot
   # comment out the `server { listen 443 ... }` block once, or use certbot's standalone mode with nginx stopped:
   sudo certbot certonly --webroot -w /var/www/certbot -d <the box name> --agree-tos -m <owner email>
   ```
   The certificate lands in `/etc/letsencrypt/live/<the box name>/` (`fullchain.pem`,
   `privkey.pem`), which is where `rotorforge.conf` looks.
3. Enable the full config and check it:
   ```
   sudo nginx -t && sudo systemctl reload nginx
   curl -sI https://<the box name>/health | head -1
   ```
4. Renewal: certbot installs a systemd timer (`systemctl list-timers certbot*`). Add a reload
   hook so nginx picks up the renewed files:
   ```
   echo 'systemctl reload nginx' | sudo tee /etc/letsencrypt/renewal-hooks/deploy/nginx-reload.sh
   sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/nginx-reload.sh
   sudo certbot renew --dry-run
   ```
5. Optional hardening already in the file: TLS 1.2/1.3 only, HSTS (two years), session tickets
   off. Uncomment the OCSP stapling lines once `chain.pem` exists.

## Self-signed certificate (LAN or VPN only)

```
sudo mkdir -p /etc/letsencrypt/live/<the box name>
sudo openssl req -x509 -newkey rsa:2048 -nodes -days 825 -subj "/CN=<the box name>" \
  -keyout /etc/letsencrypt/live/<the box name>/privkey.pem \
  -out    /etc/letsencrypt/live/<the box name>/fullchain.pem
```

The deployment test does exactly this with a throw-away pair and runs `nginx -t` inside the
official `nginx:alpine` image (`tests_deploy/test_nginx.py`).

## nginx version notes

- `listen 443 ssl http2;` is the portable form. nginx 1.25.1 and newer print a deprecation
  warning and prefer `listen 443 ssl;` + `http2 on;`; change it if the warning bothers you.
- When nginx runs as a compose service on the stack's network instead of on the host, change
  the upstream to `server api:8000;`.

## Checks

```
sudo nginx -t
curl -s https://<the box name>/health
# WebSocket upgrade (needs websocat or similar):
websocat wss://<the box name>/ws/live
```
