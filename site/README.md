# PolyGen private website

Read [owner setup](../docs/OWNER.md) before deploying. The private website gates all content, forms, counters and checkout behind an owner session. Health checks and the sign-in screen remain accessible. The Stripe sandbox webhook has its own signature check. Serve pages exclusively through app.public_site and never publish the generated static directory. Studio uses separate authentication. No public marketing or indexing is enabled.

## Local preview

From the repository root with Python 3.11 or 3.12, install backend/requirements.txt in a virtual environment. Run `python site/preview.py` and visit http://127.0.0.1:8080/. Enroll a temporary owner at the terminal prompt. This uses a disposable DB and suppresses WhatsApp, Stripe and email. Restart before repeating browser checks to avoid the form submission limit. Install Playwright and Chromium in your test environment, then run `python site/check.py` in a second terminal. Enter the temporary credentials and a fresh code. The script sends four sample requests to the preview.

## Launch checklist

| Layer | Implementation and remaining operator work |
|---|---|
| 01 Domain and mail | Set SITE_HOST to a domain you control, without a scheme or path. Point DNS at your server. Set SITE_EMAIL to your monitored business mailbox. The local preview uses the developer contact. Set up mailbox DNS and renewal separately. |
| 02 Design | Custom PolyGen mark and interactive model pipeline. The visualization explains the workflow without fabricating performance data. |
| 03 Copy | Three capabilities and a demo request. Confirm availability and the free demo offer before publishing. |
| 04 Mobile | Test at 320, 390, 768 and 1440 pixels. Check your own devices and installed Android client separately. |
| 05 Speed | Plain static HTML, CSS and JS, system fonts, SVG and Caddy compression. Studio bundles stay off the landing page. Run PageSpeed against the final domain. |
| 06 SEO | Build generates metadata, robots.txt and sitemap.xml. The owner gate blocks crawlers. Do not submit this private site for indexing. |
| 07 Business profile | Only pursue a profile for an eligible operation. No public address, hours or listing have been invented. |
| 08 Enquiries | SQLite persists requests. Configure SITE_WHATSAPP as an approved international number with digits only. Configure RESEND_API_KEY and verified SITE_FROM for notifications to SITE_EMAIL. Check a real test delivery and review failed rows. |
| 09 Payments | Sandbox only. Set STRIPE_TEST_PRICE, STRIPE_SECRET_KEY (test key only) and STRIPE_WEBHOOK_SECRET. Configure test events checkout.session.completed and checkout.session.async_payment_succeeded at /api/site/stripe. No entitlement, live payment or real pricing is enabled. |
| 10 Policy pages | Privacy, terms and refunds are drafts. Review business identity, retention and cancellation terms before publishing. |
| 11 Security | Isolated app and data volume, server validation, rate limits, honeypot, browser security headers, fixed email recipient and signed test events. Keep operator records and secrets private. Do not expose port 8080 directly. |
| 12 Hosting | deploy/public.yaml builds the public service separately with Caddy TLS. Set STUDIO_ORIGIN only for an access-controlled Studio host. Set VITE_PUBLIC_SITE_URL on Studio for its optional back link. |
| 13 Analytics | Opt-in daily counters in site_metrics. They count events, not unique visitors. No advertising cookies or session recordings. |
| 14 Backups | Use site/ops.py for snapshots and recovery. Include separate copies of private assets, model artifacts, R2 objects and config in your recovery plan. |
| 15 Maintenance | Use the monitor command and container health check. Schedule an external alert after launch. Review delivery failures, updates, permissions, restore tests, policy text, domain and TLS monthly. |

## Operator commands

Set server-only values through a protected environment file outside Git. From the root on a host with ports 80 and 443 available, validate with `docker compose --env-file /private/site.env -f deploy/public.yaml config --quiet`. Launch with the same command replacing `config --quiet` with `up -d --build`. Use a dedicated deployment. The sample subnet must not overlap existing networks. Use direct DNS with this proxy configuration. Upstream proxies require a trusted forwarding configuration.

The website database is /data/public.db in the public container. Run these commands where you have access to the database and the repository scripts. Keep all backups and reports outside the code tree. Schedule backups daily on the host with appropriate volume access and store encrypted offsite copies. Restore to a new path, verify contents, then stop writes before switching files.

```sh
python site/ops.py monitor https://YOUR-HOST
python site/ops.py backup /data/public.db /private/new-snapshot
python site/ops.py restore /private/new-snapshot/metadata.db /private/restored.db
python site/ops.py report /data/public.db > /private/PolyGen.md
```

The report contains aggregate counts for Obsidian. To read enquiries use a private SQLite client with a read-only connection to the database and select the site_leads table. A delivery status of accepted means the mail provider accepted the notification. It does not confirm inbox delivery. Local and failed records need operator follow-up. Define deletion and backup expiry procedures before accepting real enquiries.
