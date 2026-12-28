# Testing the accounts API locally (no MySQL, no Stripe, no email)

    mkdir -p /tmp/keelpriv && cp tools/test_api/config.example.php /tmp/keelpriv/config.php
    php -S 127.0.0.1:8792 tools/test_api/stripe_mock.php &          # pretend Stripe (logs to /tmp/stripemock/log)
    DOCROOT=$PWD/site KEEL_CONFIG=/tmp/keelpriv/config.php php -S 127.0.0.1:8791 tools/test_api/router.php &
    python3 tools/test_api/apitest.py       # sign-in (link and code), spam protection, billing, invites, deletion
    python3 tools/test_api/security_test.py  # fresh database: lost webhooks, double subscriptions, rate limits, owner-only pages, codes, deletion
    python3 tools/test_api/alerts_test.py   # fresh database, then alerts by email and push, price targets, the Monday portfolio report
    python3 tools/test_api/pushtest.py      # push encryption and VAPID signature checked against a reference implementation

The router stands in for the Hostinger .htaccess rules. Emails are written to /tmp/keelpriv/mail.log.
