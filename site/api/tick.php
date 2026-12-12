<?php
// Every 15 minutes from Hostinger's cron: start the data refresh on GitHub (see gh_tick in lib.php).
// Command: /usr/bin/php /home/<username>/domains/keelratings.com/public_html/api/tick.php
if (PHP_SAPI !== 'cli') { http_response_code(404); exit; }
require __DIR__ . '/lib.php';
echo gmdate('c') . ' github: ' . gh_tick() . "\n";
