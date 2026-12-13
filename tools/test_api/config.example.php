<?php return [
  'site' => 'http://127.0.0.1:8791',
  'secret' => str_repeat('ab12', 16),
  'db' => ['dsn' => 'sqlite:/tmp/keelpriv/keel.sqlite', 'user' => null, 'pass' => null],
  'mail' => ['transport' => 'log', 'log' => '/tmp/keelpriv/mail.log', 'address' => 'Lordan Labs LLC, 123 Test St, Ridgefield, NJ 07657'],
  'pro_open' => true,   // tests exercise checkout and trials; production leaves Pro to PRO_OPEN in lib.php
  'keel_free' => false,   // the paid plan (as production since Dec 13, 2026); free_test.py uses true
  'pro_announce' => true,   // tests exercise the opening email and the Monday offer
  'pro_hourly' => 25,   // tests: a low Pro detail limit, to check it
  'admins' => ['owner@example.com'],   // tests: the members page
  'stripe' => ['secret' => 'sk_test_x', 'webhook' => 'whsec_test', 'price_month' => 'price_m', 'price_year' => 'price_y', 'price_founding' => 'price_f', 'api' => 'http://127.0.0.1:8792'],
  'pow_bits' => 12, 'cookie_name' => 'keel', 'cookie_secure' => false, 'check_mx' => false, 'push_test_any' => true,
];
