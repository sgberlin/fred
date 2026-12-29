<?php
// Keel accounts: shared helpers. No framework, no Composer: plain PHP 8.1+ with PDO (MySQL on Hostinger, SQLite in tests).
declare(strict_types=1);

if (PHP_SAPI !== 'cli' && basename($_SERVER['SCRIPT_FILENAME'] ?? '') === 'lib.php') { http_response_code(404); exit; }

const SCHEMA_VERSION = 4;
// The owner's dashboard (/admin): open only to the accounts listed in keel-private/admins.json (["someone@example.com"]) or in
// config.php as 'admins'. Nothing about them is in this public code. With neither, the dashboard is closed to everyone.
function admins(): array {
    static $a = null;
    if ($a === null) {
        $f = private_dir() . '/admins.json';
        $a = array_map(fn($e) => norm_email((string)$e), array_merge((array)cfg('admins', []), is_file($f) ? (array)json_decode((string)file_get_contents($f), true) : []));
    }
    return $a;
}
function is_admin(array $u): bool { return in_array(norm_email((string)$u['email']), admins(), true); }
// The owner hears about every new account and every change to a paid plan, by email, sent after the visitor's page
// has already been answered (so it never slows a sign-in). It goes to the owner accounts (see
// admins()), found in the users table, or to cfg 'notify_to'. Turn it off with cfg 'notify' => false.
function owner_addresses(): array {
    $to = array_values(array_filter((array)cfg('notify_to', [])));
    if (!$to) foreach (q('SELECT email FROM users')->fetchAll() as $r) if (is_admin($r)) $to[] = $r['email'];
    return $to ?: [(string)cfg('contact_to', 'info@keelratings.com')];
}
function notify_owner(string $subject, array $lines): void {
    if (!cfg('notify', true)) return;
    static $queued = [];
    $queued[] = [$subject, $lines];
    if (count($queued) > 1) return;
    register_shutdown_function(function () use (&$queued) {
        if (function_exists('fastcgi_finish_request')) @fastcgi_finish_request(); elseif (function_exists('litespeed_finish_request')) @litespeed_finish_request();
        try {
            $to = owner_addresses();
            $n = (int)(one('SELECT COUNT(*) AS n FROM users')['n'] ?? 0);
            $paying = (int)(one("SELECT COUNT(*) AS n FROM users WHERE sub_status IN ('active','past_due')")['n'] ?? 0);
            foreach ($queued as [$subject, $lines]) {
                $body = '<p style="margin:0 0 10px">' . implode('<br>', array_map('esc', $lines)) . '</p>'
                    . '<p class="mut" style="font-size:13px">Now ' . number_format($n) . ($n === 1 ? ' account, ' : ' accounts, ') . number_format($paying) . ' paying.</p>'
                    . button(site() . '/app#members', 'Members');
                foreach ($to as $addr) send_mail($addr, $subject, email_html($subject, $body, null, ['address' => false]), implode("\n", $lines) . "\n\nNow $n account" . ($n === 1 ? '' : 's') . ", $paying paying.\n" . site() . '/app#members');
            }
        } catch (Throwable $e) { error_log('keel notify: ' . $e->getMessage()); }
    });
}
const MAX_DEVICES = 5;   // signed-in devices per account; a sixth sign-in signs out the one unused longest
const PRO_HOURLY = 300;  // Pro detail lookups per account per hour (far above one person's use; stops scraping and group sharing)
const SESSION_DAYS = 60;
const TOKEN_MINUTES = 30;
const FREE_ALERTS = 5;
const TRIAL_DAYS = 14;
// Keel Pro sign-ups (checkout and the free trial). false = "coming soon" everywhere; set true once Stripe live mode is set up.
// Also flip "proOpen" in site/config.json and restore the Pro buttons in pages_src/index.html and pricing.html (marked PRO-SOON).
const PRO_OPEN = true;   // reopened Dec 13, 2026 (owner's decision): Pro sells Keel's own work; every price shown stays free
const KEEL_FREE = false; // true = every feature with a free account (Dec 13, 2026, a few hours, while there was no good data)
const DAILY_ONLY = true;  // no free price source: the site rebuilds once each weekday morning (see gh_tick)
function keel_free(): bool { return cfg('keel_free', KEEL_FREE) === true; }   // keel_free in config: tests only
// The announcement: the one email to the waitlist and the open offer in the Monday email. false = payments work, but
// nobody is emailed yet (the owner tests a real subscription first). Set true to announce.
const PRO_ANNOUNCE = false;
function pro_announced(): bool { return payments_open() && (PRO_ANNOUNCE || cfg('pro_announce', false) === true); }   // pro_announce: tests
// The publisher's postal address in email footers: CAN-SPAM needs a valid postal address in marketing email (the Monday
// email, alerts, the trial reminder). Checked against the USPS ZIP Code lookup on Dec 14, 2026: 515 AURORA AVE,
// RIDGEFIELD NJ 07657-1401. Fixed in code, so a placeholder in config.php or the KEEL_POSTAL_ADDRESS secret is never shown.
// The website's pages show the town only (owner's choice).
const PUBLISHER = 'Lordan Labs LLC'; const PUBLISHER_ADDRESS = 'Lordan Labs LLC, 515 Aurora Ave, Ridgefield, NJ 07657-1401, USA';
// Keel Pro prices as shown to people (Stripe holds the charged prices: stripe.price_month, price_year, price_founding).
// Founding members: yearly at PRO_FOUNDING while the founding offer is open (stripe.price_founding set, and today on or
// before founding_until if that is set); Stripe renews each subscription at its own price, so they keep it while subscribed.
const PRO_MONTH = 15; const PRO_YEAR = 129; const PRO_FOUNDING = 79;
function et(int $t = 0): DateTime { $d = new DateTime('@' . ($t ?: now())); $d->setTimezone(new DateTimeZone('America/New_York')); return $d; }
function today_et(): string { return (new DateTime('now', new DateTimeZone('America/New_York')))->format('Y-m-d'); }
// The day Pro first opened is recorded automatically (kv pro_opened) the first time payments are open.
// Owner's decision (Dec 28, 2026): $79 a year stays the main offer until people are paying and staying, so it has no end
// date. To end it, set founding_until in the config to its last day, with notice; the site and emails then show that date.
function mark_pro_opened(): void { if (payments_open() && !kv_get('pro_opened')) kv_set('pro_opened', today_et()); }
function founding_until(): ?string { $u = (string)cfg('founding_until', ''); return $u !== '' ? $u : null; }
function founding_open(): bool { if (!cfg('stripe.price_founding', '')) return false; $u = founding_until(); return $u === null || today_et() <= $u; }
// The founding price is for a member's first subscription only: anyone who has ever had one (even if cancelled) resubscribes at the regular price.
function founding_for(array $u): bool { return founding_open() && !$u['stripe_sub'] && !kv_get('subbed|' . (int)$u['id']); }
function payments_open(): bool { return !keel_free() && cfg('pro_open', PRO_OPEN) === true && (bool)cfg('stripe.secret'); }   // pro_open in config: tests only
const GIFT_DAYS = 30;

// ---------- configuration (kept outside the public website) ----------
function private_dir(): string { return dirname((string)(getenv('KEEL_CONFIG') ?: dirname(__DIR__, 2) . '/keel-private/config.php')); }
function cfg(?string $key = null, $default = null) {
    static $C = null;
    if ($C === null) {
        $path = getenv('KEEL_CONFIG') ?: dirname(__DIR__, 2) . '/keel-private/config.php';
        if (!is_file($path)) { fail(503, 'Accounts are not set up yet.', 'noconfig'); }
        $C = require $path;
        // Keel is published by Lordan Labs LLC since Dec 12, 2026; an older config.php may still name Gizlen Global LLC
        // the address in email always comes from PUBLISHER_ADDRESS, whatever config.php says
        $C['mail']['address'] = PUBLISHER_ADDRESS;
        $C += ['pow_bits' => 16, 'cookie_name' => '__Host-keel', 'cookie_secure' => true, 'contact_to' => 'info@keelratings.com'];
        if (strlen($C['secret'] ?? '') < 32) { fail(503, 'Accounts are not set up yet.', 'nosecret'); }
    }
    if ($key === null) return $C;
    $v = $C;
    foreach (explode('.', $key) as $k) { if (!is_array($v) || !array_key_exists($k, $v)) return $default; $v = $v[$k]; }
    return $v;
}
function site(): string { return rtrim((string)cfg('site', 'https://keelratings.com'), '/'); }

// ---------- responses ----------
function out($data, int $code = 200): never {
    http_response_code($code);
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    header('X-Content-Type-Options: nosniff');
    echo json_encode($data, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
    exit;
}
function fail(int $code, string $msg, string $err = ''): never { out(['ok' => false, 'error' => $msg, 'code' => $err ?: $code], $code); }

function body(): array {
    $raw = file_get_contents('php://input', false, null, 0, 300000) ?: '';
    $j = json_decode($raw, true);
    return is_array($j) ? $j : [];
}

// requests that change something must come from Keel's own pages: a custom header (which other sites can't send
// without our permission) and, when the browser says where it came from, our own address
function same_origin(): void {
    if (($_SERVER['HTTP_X_KEEL'] ?? '') !== '1') fail(403, 'Please use the form on keelratings.com.', 'origin');
    $o = $_SERVER['HTTP_ORIGIN'] ?? '';
    if ($o !== '' && rtrim($o, '/') !== site() && !in_array(rtrim($o, '/'), (array)cfg('extra_origins', []), true)) fail(403, 'Please use the form on keelratings.com.', 'origin');
}

// ---------- database ----------
function db(): PDO {
    static $pdo = null;
    if ($pdo) return $pdo;
    $pdo = new PDO(cfg('db.dsn'), cfg('db.user'), cfg('db.pass'), [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION, PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC, PDO::ATTR_EMULATE_PREPARES => false]);
    if (driver() === 'sqlite') $pdo->exec('PRAGMA journal_mode=WAL; PRAGMA busy_timeout=3000;');
    migrate($pdo);
    return $pdo;
}
function driver(): string { return str_starts_with((string)cfg('db.dsn'), 'sqlite') ? 'sqlite' : 'mysql'; }
function q(string $sql, array $args = []): PDOStatement { $st = db()->prepare($sql); $st->execute($args); return $st; }
function one(string $sql, array $args = []): ?array { $r = q($sql, $args)->fetch(); return $r ?: null; }

function migrate(PDO $pdo): void {
    $marker = dirname((string)(getenv('KEEL_CONFIG') ?: dirname(__DIR__, 2) . '/keel-private/config.php')) . '/.schema-' . SCHEMA_VERSION . '-' . substr(md5((string)cfg('db.dsn')), 0, 8);
    if (is_file($marker)) return;
    $id = driver() === 'sqlite' ? 'id INTEGER PRIMARY KEY AUTOINCREMENT' : 'id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY';
    $tail = driver() === 'sqlite' ? '' : ' ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci';
    $sql = [
        "CREATE TABLE IF NOT EXISTS users ($id, email VARCHAR(254) NOT NULL UNIQUE, created INT NOT NULL, last_login INT NOT NULL DEFAULT 0,
          ref_code VARCHAR(16) NOT NULL UNIQUE, referred_by INT NULL, ref_rewarded TINYINT NOT NULL DEFAULT 0,
          pro_until INT NOT NULL DEFAULT 0, trial_used TINYINT NOT NULL DEFAULT 0,
          stripe_customer VARCHAR(64) NULL, stripe_sub VARCHAR(64) NULL, sub_status VARCHAR(24) NULL, sub_interval VARCHAR(8) NULL,
          period_end INT NOT NULL DEFAULT 0, cancel_at_end TINYINT NOT NULL DEFAULT 0,
          digest TINYINT NOT NULL DEFAULT 1, alerts TINYINT NOT NULL DEFAULT 1, news TINYINT NOT NULL DEFAULT 0,
          data MEDIUMTEXT NULL, data_updated INT NOT NULL DEFAULT 0, reminded INT NOT NULL DEFAULT 0)$tail",
        "CREATE TABLE IF NOT EXISTS tokens (hash CHAR(64) PRIMARY KEY, email VARCHAR(254) NOT NULL, exp INT NOT NULL, used INT NOT NULL DEFAULT 0, meta TEXT NULL)$tail",
        "CREATE TABLE IF NOT EXISTS sessions (hash CHAR(64) PRIMARY KEY, user_id INT NOT NULL, exp INT NOT NULL, created INT NOT NULL)$tail",
        "CREATE TABLE IF NOT EXISTS rl (k VARCHAR(90) PRIMARY KEY, n INT NOT NULL, exp INT NOT NULL)$tail",
        "CREATE TABLE IF NOT EXISTS used_ch (ch CHAR(32) PRIMARY KEY, exp INT NOT NULL)$tail",
        "CREATE TABLE IF NOT EXISTS events (id VARCHAR(80) PRIMARY KEY, at INT NOT NULL)$tail",
        "CREATE TABLE IF NOT EXISTS kv (k VARCHAR(40) PRIMARY KEY, v TEXT NULL)$tail",
        "CREATE TABLE IF NOT EXISTS devices (hash CHAR(64) PRIMARY KEY, user_id INT NOT NULL, ua VARCHAR(80) NOT NULL, seen INT NOT NULL)$tail",
        "CREATE TABLE IF NOT EXISTS alert_log ($id, user_id INT NOT NULL, at INT NOT NULL, t VARCHAR(12) NOT NULL, line VARCHAR(300) NOT NULL" . (driver() === 'sqlite' ? '' : ', KEY ua (user_id, at)') . ")$tail",
        "CREATE TABLE IF NOT EXISTS push_subs (hash CHAR(64) PRIMARY KEY, user_id INT NOT NULL, endpoint VARCHAR(1000) NOT NULL, p256dh VARCHAR(200) NOT NULL, auth VARCHAR(100) NOT NULL, created INT NOT NULL)$tail",
    ];
    foreach ($sql as $s) $pdo->exec($s);
    @file_put_contents($marker, (string)time());
}
function kv_get(string $k, $d = null) { $r = one('SELECT v FROM kv WHERE k=?', [$k]); return $r ? json_decode((string)$r['v'], true) : $d; }
function kv_set(string $k, $v): void {
    $j = json_encode($v);
    if (q('UPDATE kv SET v=? WHERE k=?', [$j, $k])->rowCount() === 0) { try { q('INSERT INTO kv (k, v) VALUES (?, ?)', [$k, $j]); } catch (PDOException $e) { q('UPDATE kv SET v=? WHERE k=?', [$j, $k]); } }
}

// what Keel notes about one account outside the users table (billing notes, alert state), by key prefix
const USER_KV = ['subamt', 'subbed', 'substart', 'xsub', 'prowait', 'near', 'annual', 'scr'];
function drop_user_kv(int $uid): void { foreach (USER_KV as $p) q('DELETE FROM kv WHERE k=? OR k LIKE ?', ["$p|$uid", "$p|$uid|%"]); }

// ---------- small utilities ----------
function now(): int { return time(); }
function rand_token(int $bytes = 32): string { return rtrim(strtr(base64_encode(random_bytes($bytes)), '+/', '-_'), '='); }
function h(string $s): string { return hash('sha256', $s); }
function mac(string $s): string { return hash_hmac('sha256', $s, (string)cfg('secret')); }
function client_ip(): string {
    // The connection's address. Anyone can send a CF-Connecting-IP header, so it counts only if Cloudflare is really in
    // front of the site: then set 'behind_cloudflare' => true in config.php.
    $ip = (cfg('behind_cloudflare', false) === true ? ($_SERVER['HTTP_CF_CONNECTING_IP'] ?? null) : null) ?? $_SERVER['REMOTE_ADDR'] ?? '0.0.0.0';
    return filter_var($ip, FILTER_VALIDATE_IP) ? $ip : '0.0.0.0';
}
function ip_key(): string { return substr(mac('ip|' . client_ip()), 0, 24); }   // hashed, never stored raw
function esc(string $s): string { return htmlspecialchars($s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'); }
function norm_email(string $e): string { return strtolower(trim($e)); }
function valid_email(string $e): bool {
    // quoted addresses ("a b"@example.com) are legal but unused, and can carry line breaks into email headers
    if (strlen($e) > 254 || preg_match('/[\x00-\x20\x7F"\\\\<>]/', $e) || !filter_var($e, FILTER_VALIDATE_EMAIL)) return false;
    $dom = substr(strrchr($e, '@'), 1);
    if (cfg('check_mx', true) && function_exists('checkdnsrr') && !checkdnsrr($dom . '.', 'MX') && !checkdnsrr($dom . '.', 'A')) return false;
    return true;
}

// ---------- rate limits: at most $limit hits per key in $window seconds ----------
function limited(string $key, int $limit, int $window): bool {
    // counted and checked in one statement, so requests sent at the same moment can't slip past the limit
    $t = now();
    $hit = fn() => q('UPDATE rl SET n=n+1 WHERE k=? AND exp>=? AND n<?', [$key, $t, $limit])->rowCount() === 1;
    if ($hit()) return false;
    q('DELETE FROM rl WHERE k=? AND exp<?', [$key, $t]);
    if (one('SELECT n FROM rl WHERE k=?', [$key])) return !$hit();
    try { q('INSERT INTO rl (k, n, exp) VALUES (?, 1, ?)', [$key, $t + $window]); return false; }
    catch (PDOException $e) { return !$hit(); }   // another request opened this window first
}

// ---------- spam protection: signed challenge + proof of work + single use ----------
function challenge(): array {
    $ts = now(); $ch = bin2hex(random_bytes(16)); $bits = (int)cfg('pow_bits', 16);
    return ['ts' => $ts, 'ch' => $ch, 'bits' => $bits, 'sig' => mac("ch|$ts|$ch|$bits")];
}
function check_proof(array $b): void {
    $ts = (int)($b['ts'] ?? 0); $ch = (string)($b['ch'] ?? ''); $nonce = (string)($b['nonce'] ?? ''); $sig = (string)($b['sig'] ?? '');
    $bits = (int)cfg('pow_bits', 16);
    $age = now() - $ts;
    if (!preg_match('/^[0-9a-f]{32}$/', $ch) || !preg_match('/^\d{1,12}$/', $nonce) || !hash_equals(mac("ch|$ts|$ch|$bits"), $sig))
        fail(400, 'This form has expired. Please reload the page and try again.', 'proof');
    if ($age < 1) fail(429, 'That was quick! Please try again in a moment.', 'fast');
    if ($age > 3 * 3600) fail(400, 'This form has expired. Please reload the page and try again.', 'stale');
    if (hexdec(substr(hash('sha256', "$ch:$nonce"), 0, 8)) >= 2 ** (32 - $bits)) fail(400, 'This form has expired. Please reload the page and try again.', 'pow');
    try { q('INSERT INTO used_ch (ch, exp) VALUES (?, ?)', [$ch, $ts + 4 * 3600]); }
    catch (PDOException $e) { fail(400, 'This form was already sent. Please reload the page.', 'replay'); }
}

// ---------- sessions ----------
// Each sign-in is one device: its session (sessions) and a short description of the browser (devices), shown on the
// account page. Up to MAX_DEVICES per account; signing in on one more signs out the one unused longest.
function current_user(): ?array {
    $c = $_COOKIE[cfg('cookie_name')] ?? '';
    if ($c === '' || strlen($c) > 100) return null;
    $hs = h($c);
    $s = one('SELECT user_id, exp FROM sessions WHERE hash=?', [$hs]);
    if (!$s || (int)$s['exp'] < now()) return null;
    $d = one('SELECT seen FROM devices WHERE hash=?', [$hs]);
    if (!$d) { try { q('INSERT INTO devices (hash, user_id, ua, seen) VALUES (?, ?, ?, ?)', [$hs, (int)$s['user_id'], device_name(), now()]); } catch (PDOException $e) {} }
    elseif ((int)$d['seen'] < now() - 600) q('UPDATE devices SET seen=? WHERE hash=?', [now(), $hs]);   // at most every 10 minutes
    return one('SELECT * FROM users WHERE id=?', [(int)$s['user_id']]);
}
function require_user(): array { $u = current_user(); if (!$u) fail(401, 'Please sign in again.', 'signin'); return $u; }
function set_cookie(string $val, int $exp): void {
    setcookie((string)cfg('cookie_name'), $val, ['expires' => $exp, 'path' => '/', 'secure' => (bool)cfg('cookie_secure'), 'httponly' => true, 'samesite' => 'Lax']);
}
// "Chrome on Mac", "Safari on iPhone": from the browser's own description, kept short; nothing else about the device is stored
function device_name(): string {
    $a = (string)($_SERVER['HTTP_USER_AGENT'] ?? '');
    $os = preg_match('/iPhone/', $a) ? 'iPhone' : (preg_match('/iPad/', $a) ? 'iPad' : (preg_match('/Android/', $a) ? 'Android' : (preg_match('/Mac OS X|Macintosh/', $a) ? 'Mac'
        : (preg_match('/Windows/', $a) ? 'Windows' : (preg_match('/CrOS/', $a) ? 'Chromebook' : (preg_match('/Linux/', $a) ? 'Linux' : ''))))));
    $br = preg_match('/Edg\//', $a) ? 'Edge' : (preg_match('/OPR\/|Opera/', $a) ? 'Opera' : (preg_match('/Firefox\/|FxiOS/', $a) ? 'Firefox'
        : (preg_match('/Chrome\/|CriOS/', $a) ? 'Chrome' : (preg_match('/Safari\//', $a) ? 'Safari' : 'A browser'))));
    return $br . ($os ? " on $os" : '');
}
function active_devices(int $uid): array {
    return q('SELECT s.hash, s.created, d.ua, d.seen FROM sessions s LEFT JOIN devices d ON d.hash = s.hash WHERE s.user_id=? AND s.exp > ? ORDER BY COALESCE(d.seen, s.created) DESC', [$uid, now()])->fetchAll();
}
function drop_session(string $hash): void { q('DELETE FROM sessions WHERE hash=?', [$hash]); q('DELETE FROM devices WHERE hash=?', [$hash]); }
function start_session(int $uid): void {
    $others = active_devices($uid);
    $tok = rand_token(); $exp = now() + SESSION_DAYS * 86400; $hs = h($tok);
    q('INSERT INTO sessions (hash, user_id, exp, created) VALUES (?, ?, ?, ?)', [$hs, $uid, $exp, now()]);
    q('INSERT INTO devices (hash, user_id, ua, seen) VALUES (?, ?, ?, ?)', [$hs, $uid, device_name(), now()]);
    q('UPDATE users SET last_login=? WHERE id=?', [now(), $uid]);
    set_cookie($tok, $exp);
    foreach (array_slice($others, MAX_DEVICES - 1) as $old) drop_session((string)$old['hash']);   // keep the newest MAX_DEVICES
    if ($others) { $u = one('SELECT * FROM users WHERE id=?', [$uid]); if ($u) send_signin_notice($u); }   // a new device while another is signed in
}
function end_session(): void {
    $c = $_COOKIE[cfg('cookie_name')] ?? '';
    if ($c !== '') drop_session(h($c));
    set_cookie('', 1);
}
// "New sign-in to your Keel account": the owner notices if their account is used elsewhere. The link opens a page with
// a button (mail scanners that open links can't sign anyone out by themselves).
function signout_all_link(int $uid): string { $t = now(); return site() . "/api/signout-all?u=$uid&t=$t&s=" . substr(mac("signout|$uid|$t"), 0, 32); }
function send_signin_notice(array $u): void {
    $when = et()->format('F j \a\t g:i a') . ' New York time';
    $dev = esc(device_name()); $link = signout_all_link((int)$u['id']);
    $html = email_html('New sign-in to your Keel account', "<p style=\"margin:0\">Your Keel account was just signed in on <b>$dev</b>, $when.</p><p>If this was you, there's nothing to do. If not, sign out every device now; the next sign-in needs a code sent to this email address.</p>"
        . button($link, 'Not me: sign out everywhere'), null, ['address' => false]);
    send_mail($u['email'], 'New sign-in to your Keel account', $html, "Your Keel account was just signed in on " . device_name() . ", $when.\nIf this was you, there's nothing to do. Not you? Sign out everywhere: $link");
}

// ---------- plans ----------
function is_pro(array $u): bool {
    if (keel_free()) return true;
    return in_array($u['sub_status'] ?? '', ['active', 'trialing', 'past_due'], true) || (int)$u['pro_until'] > now();
}
function me(array $u): array {
    $pro = is_pro($u);
    $paid = in_array($u['sub_status'] ?? '', ['active', 'trialing', 'past_due'], true);
    $inv = (int)(one('SELECT COUNT(*) n FROM users WHERE referred_by=?', [(int)$u['id']])['n'] ?? 0);
    $rew = (int)(one('SELECT COUNT(*) n FROM users WHERE referred_by=? AND ref_rewarded=1', [(int)$u['id']])['n'] ?? 0);
    return [
        'ok' => true, 'signedIn' => true, 'email' => $u['email'], 'plan' => $pro ? 'pro' : 'free',
        'paid' => $paid, 'status' => $u['sub_status'], 'interval' => $u['sub_interval'], 'periodEnd' => (int)$u['period_end'] ?: null,
        'cancelAtEnd' => (bool)$u['cancel_at_end'], 'proUntil' => (int)$u['pro_until'] > now() ? (int)$u['pro_until'] : null,
        'trialUsed' => (bool)$u['trial_used'], 'canTrial' => !$u['trial_used'] && !$paid,
        'refCode' => $u['ref_code'], 'refLink' => site() . '/?ref=' . $u['ref_code'], 'invited' => $inv, 'rewarded' => $rew,
        'prefs' => ['digest' => (bool)$u['digest'], 'alerts' => (bool)$u['alerts'], 'news' => (bool)$u['news']],
        'limits' => ['alerts' => $pro ? null : FREE_ALERTS, 'compare' => $pro ? 10 : 4],
        'data' => $u['data'] ? json_decode((string)$u['data'], true) : null, 'dataUpdated' => (int)$u['data_updated'] ?: null,
        'amount' => $paid ? kv_get('subamt|' . (int)$u['id']) : null,
        'admin' => is_admin($u) ?: null,
        'billing' => payments_open(), 'waiting' => (bool)kv_get('prowait|' . (int)$u['id']), 'prices' => ['month' => PRO_MONTH, 'year' => PRO_YEAR, 'founding' => founding_for($u) ? PRO_FOUNDING : null],
        'pushDevices' => (int)(one('SELECT COUNT(*) n FROM push_subs WHERE user_id=?', [(int)$u['id']])['n'] ?? 0),
    ];
}
function new_ref_code(): string {
    $abc = 'abcdefghjkmnpqrstuvwxyz23456789';
    for ($i = 0; $i < 20; $i++) {
        $c = ''; for ($j = 0; $j < 7; $j++) $c .= $abc[random_int(0, strlen($abc) - 1)];
        if (!one('SELECT id FROM users WHERE ref_code=?', [$c])) return $c;
    }
    return bin2hex(random_bytes(6));
}

// ---------- email ----------
function unsub_link(int $uid, string $kind): string {
    return site() . '/api/unsubscribe?u=' . $uid . '&k=' . $kind . '&s=' . substr(mac("unsub|$uid|$kind"), 0, 32);
}
// ---------- email design (one standard for every Keel email) ----------
// Built-in fonts only (web fonts fail in most mail apps): system sans for text, Georgia for headlines.
// Body 16px/1.5, small print 13px, two weights (400, 600), numbers in aligned digits. Every color pair is at
// least 4.5:1 in light and dark mode. Tables carry role="presentation"; data rows stack on narrow screens.
// Options: pre (inbox preview line), kicker (date line in the masthead), h1 (headline), why (why the reader
// gets this email), settings (link to email settings).
// Line breaks: headings are balanced (text-wrap:balance where the mail app supports it) and no heading or
// paragraph ends on a single short word (a non-breaking space joins the last two words, in every mail app).
const EMAIL_SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif";
const EMAIL_SERIF = "Georgia,'Times New Roman',serif";
function email_keep(string $html): string {   // join the last two words of each heading, paragraph and cell
    return preg_replace('~(?<=[^\s>])[ ]([^\s<>]{1,14})(?=</(?:p|h1|h2|h3|div|td|li)>)~u', '&nbsp;$1', $html);
}
function email_html(string $title, string $bodyHtml, ?string $unsub = null, array $o = []): string {
    // The postal address is required in marketing email (CAN-SPAM): the Monday email, alerts and the trial reminder.
    // Account emails (sign-in codes, renewal notices, invite rewards) show only the company name.
    $full = (string)cfg('mail.address', PUBLISHER_ADDRESS);
    $addr = esc(($o['address'] ?? true) ? $full : trim(explode(',', $full)[0]));
    $site = esc(site());
    $pre = isset($o['pre']) ? '<div style="display:none;max-height:0;max-width:0;overflow:hidden;opacity:0;mso-hide:all;font-size:1px;line-height:1px;color:#f5f6f9">'
        . esc((string)$o['pre']) . str_repeat('&#847;&zwnj;&nbsp;', 60) . '</div>' : '';
    $kicker = isset($o['kicker']) ? '<td class="mut" align="right" style="font-size:13px;color:#5f6b82;white-space:nowrap">' . esc((string)$o['kicker']) . '</td>' : '';
    $h1 = isset($o['h1']) ? '<tr><td class="px" style="padding:6px 28px 0"><h1 class="ink" style="margin:0;font:400 30px/1.15 ' . EMAIL_SERIF . ';color:#121826;letter-spacing:-0.01em;text-wrap:balance">' . esc((string)$o['h1']) . '</h1></td></tr>' : '';
    $links = [];
    if (!empty($o['settings'])) $links[] = '<a href="' . $site . '/app#account" class="brand" style="color:#8a5f0e;text-decoration:none">Email settings</a>';
    if ($unsub) $links[] = '<a href="' . esc($unsub) . '" class="brand" style="color:#8a5f0e;text-decoration:none">Unsubscribe</a>';
    $links[] = '<a href="' . $site . '/privacy" class="brand" style="color:#8a5f0e;text-decoration:none">Privacy</a>';
    $why = isset($o['why']) ? '<p style="margin:0 0 8px">' . esc((string)$o['why']) . '</p>' : '';
    $darkRules = ['.bg' => 'background:#0b1020;color:#e8ecf4', '.card' => 'background:#121a2e;border-color:#24304a', '.ink' => 'color:#e8ecf4', '.ink a' => 'color:#e8ecf4',
        '.soft' => 'color:#c3cbdb', '.mut' => 'color:#a3adc2', '.mut a' => 'color:#a3adc2', '.foot' => 'color:#a3adc2', '.foot a' => 'color:#e2b75c',
        '.line td' => 'border-color:#24304a', '.sum' => 'background:#182238', '.sum td' => 'border-color:#2f3d5a', '.brand' => 'color:#e2b75c',
        '.up' => 'color:#45c48e', '.down' => 'color:#ff8f75', '.btn' => 'background:#dcae4f;color:#151004', '.ink a.btn' => 'color:#151004'];
    $css = fn(string $prefix) => implode('', array_map(fn($sel, $d) => $prefix . $sel . '{' . preg_replace('/;|$/', '!important$0', $d, -1) . '}', array_keys($darkRules), $darkRules));
    $dark = $css('');
    return '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        . '<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark"><title>' . esc($title) . '</title>'
        . '<style>:root{color-scheme:light dark;supported-color-schemes:light dark}body{margin:0;padding:0;-webkit-text-size-adjust:100%}'
        . 'table{border-collapse:collapse}.num{font-variant-numeric:tabular-nums}h1,h2,.foot p{text-wrap:balance}p,td{text-wrap:pretty}'
        . '@media (max-width:520px){.px{padding-left:18px!important;padding-right:18px!important}.stack td{display:block!important;width:auto!important;text-align:left!important}'
        . '.stack td.r{padding-top:0!important;border-top:0!important}.stack td.l{border-bottom:0!important;padding-bottom:2px!important}.sum td{display:block!important;width:auto!important;border-left:0!important;padding:8px 0!important}}'
        . '@media (prefers-color-scheme:dark){' . $dark . '}' . $css('[data-ogsc] ') . '</style></head>'
        . '<body class="bg" style="margin:0;padding:0;background:#f5f6f9;font:16px/1.5 ' . EMAIL_SANS . ';color:#121826">' . $pre . email_keep(''
        . '<table role="presentation" class="bg" width="100%" cellpadding="0" cellspacing="0" style="background:#f5f6f9"><tr><td align="center" style="padding:24px 12px">'
        . '<table role="presentation" class="card" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:#ffffff;border:1px solid #dfe3ec;border-radius:14px">'
        . '<tr><td class="px" style="padding:22px 28px 6px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        . '<td style="width:40px;vertical-align:middle"><a href="' . $site . '"><img src="' . $site . '/icons/icon-192.png" width="32" height="32" alt="Keel" style="display:block;border:0;border-radius:8px"></a></td>'
        . '<td class="ink" style="vertical-align:middle;font-size:19px;font-weight:600;color:#121826">Keel Ratings</td>' . $kicker . '</tr></table></td></tr>'
        . $h1
        . '<tr><td class="px ink" style="padding:14px 28px 28px;color:#121826">' . $bodyHtml . '</td></tr></table>'
        . '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px"><tr><td class="foot" style="padding:18px 8px 0;font-size:13px;line-height:1.55;color:#5f6b82;text-align:center">'
        . $why . '<p style="margin:0 0 8px">' . implode(' &nbsp;·&nbsp; ', $links) . '</p>'
        . '<p style="margin:0 0 8px">Keel publishes general research, not personalized investment advice, and is not a broker or investment adviser. Investing involves risk, including loss of principal.</p>'
        . '<p style="margin:0">' . $addr . '</p></td></tr></table>'
        . '</td></tr></table>') . '</body></html>';
}
function button(string $href, string $label): string {
    return '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:24px 0 4px"><tr><td class="btn" style="background:#dcae4f;border-radius:10px">'
        . '<a href="' . esc($href) . '" class="btn" style="display:inline-block;padding:13px 24px;color:#151004;font-weight:600;font-size:16px;text-decoration:none;border-radius:10px">' . esc($label) . '</a></td></tr></table>';
}
// email building blocks: a section heading, rows of [left html, right html], a small note, a summary of key numbers
function email_h2(string $text, string $sub = ''): string {
    return '<h2 class="ink" style="margin:28px 0 4px;font-size:17px;line-height:1.3;font-weight:600;color:#121826;text-wrap:balance">' . esc($text) . '</h2>'
        . ($sub !== '' ? '<p class="mut" style="margin:0 0 6px;font-size:13px;color:#5f6b82">' . esc($sub) . '</p>' : '');
}
function email_rows(array $rows): string {
    $h = '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:15px">';
    foreach ($rows as [$l, $r]) $h .= '<tr class="stack line"><td class="l" style="padding:9px 12px 9px 0;border-bottom:1px solid #eef1f6;vertical-align:top">' . $l . '</td>'
        . '<td class="r num" style="padding:9px 0;border-bottom:1px solid #eef1f6;text-align:right;vertical-align:top;white-space:nowrap">' . $r . '</td></tr>';
    return $h . '</table>';
}
function email_stock(string $t, string $name, string $url): string {
    return '<a href="' . esc($url) . '" class="ink" style="color:#121826;font-weight:600;text-decoration:none">' . esc($t) . '</a> <span class="mut" style="color:#5f6b82">' . esc(trim(preg_replace(['/\s+/', '/(\s+(common stock|ordinary shares|class [a-c] (common|ordinary) (stock|shares)|american depositary shares|sponsored adr( \([^)]*\))?|ads|p\.?l\.?c\.?|s\.?a\.?|n\.?v\.?|ag|se))+$/i'], [' ', ''], $name))) . '</span>';
}
function email_note(string $html): string {
    return '<p class="mut" style="margin:20px 0 0;font-size:13px;line-height:1.55;color:#5f6b82">' . $html . '</p>';
}
function email_summary(array $cells): string {   // [[big number, label], ...] up to 3
    $h = '<table role="presentation" class="sum" width="100%" cellpadding="0" cellspacing="0" style="margin:18px 0 6px;background:#f6f1e6;border-radius:12px"><tr>';
    foreach ($cells as $i => [$big, $label]) $h .= '<td valign="top" style="padding:14px 16px;' . ($i ? 'border-left:1px solid #e9dfc8;' : '') . 'width:' . floor(100 / count($cells)) . '%">'
        . '<div class="ink num" style="font-size:22px;line-height:1.2;font-weight:600;color:#121826">' . $big . '</div><div class="soft" style="font-size:13px;line-height:1.4;color:#3a4356">' . esc($label) . '</div></td>';
    return $h . '</tr></table>';
}
function send_mail(string $to, string $subject, string $html, string $text, array $extra = []): bool {
    if (preg_match('/[\r\n]/', $to . implode('', $extra))) { error_log('keel mail: line break in an address or header, not sent'); return false; }
    $from = (string)cfg('mail.from', 'info@keelratings.com'); $name = (string)cfg('mail.from_name', 'Keel Ratings'); if ($name === 'Keel') $name = 'Keel Ratings';   // older configs
    $bnd = 'k' . bin2hex(random_bytes(12));
    $id = '<' . bin2hex(random_bytes(12)) . '@' . (substr(strrchr($from, '@'), 1) ?: 'keelratings.com') . '>';
    $hdr = ['From' => '"' . $name . '" <' . $from . '>', 'To' => $to, 'Subject' => '=?UTF-8?B?' . base64_encode($subject) . '?=', 'Date' => date(DATE_RFC2822),
            'Message-ID' => $id, 'MIME-Version' => '1.0', 'Content-Type' => 'multipart/alternative; boundary="' . $bnd . '"'] + $extra;
    $body = "--$bnd\r\nContent-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n" . chunk_split(base64_encode($text))
          . "--$bnd\r\nContent-Type: text/html; charset=UTF-8\r\nContent-Transfer-Encoding: base64\r\n\r\n" . chunk_split(base64_encode($html)) . "--$bnd--\r\n";
    $t = (string)cfg('mail.transport', 'smtp');
    if ($t === 'log') {
        $f = (string)cfg('mail.log', sys_get_temp_dir() . '/keel-mail.log');
        $raw = ''; foreach ($hdr as $k => $v) $raw .= "$k: $v\r\n";
        file_put_contents($f, json_encode(['to' => $to, 'subject' => $subject, 'text' => $text, 'html' => $html, 'headers' => $hdr]) . "\n", FILE_APPEND | LOCK_EX);
        return true;
    }
    if ($t === 'mail') {
        $h2 = $hdr; unset($h2['To'], $h2['Subject']);
        $hs = ''; foreach ($h2 as $k => $v) $hs .= "$k: $v\r\n";
        return mail($to, $hdr['Subject'], $body, rtrim($hs), '-f' . $from);
    }
    return smtp_send($from, $to, $hdr, $body);
}
function smtp_send(string $from, string $to, array $hdr, string $body): bool {
    $host = (string)cfg('mail.host', 'smtp.hostinger.com'); $port = (int)cfg('mail.port', 465);
    $ctx = stream_context_create(['ssl' => ['verify_peer' => true, 'verify_peer_name' => true]]);
    $s = @stream_socket_client(($port === 465 ? 'ssl://' : 'tcp://') . "$host:$port", $en, $es, 15, STREAM_CLIENT_CONNECT, $ctx);
    if (!$s) { error_log("keel smtp connect: $es"); return false; }
    stream_set_timeout($s, 20);
    $read = function () use ($s) { $r = ''; while (($l = fgets($s, 1024)) !== false) { $r .= $l; if (strlen($l) < 4 || $l[3] === ' ') break; } return $r; };
    $cmd = function (string $c, array $ok) use ($s, $read) { if ($c !== '') fwrite($s, $c . "\r\n"); $r = $read(); if (!in_array((int)substr($r, 0, 3), $ok, true)) throw new RuntimeException(trim($r)); return $r; };
    try {
        $cmd('', [220]); $cmd('EHLO keelratings.com', [250]);
        if ($port === 587) { $cmd('STARTTLS', [220]); stream_socket_enable_crypto($s, true, STREAM_CRYPTO_METHOD_TLS_CLIENT); $cmd('EHLO keelratings.com', [250]); }
        $cmd('AUTH LOGIN', [334]); $cmd(base64_encode((string)cfg('mail.user')), [334]); $cmd(base64_encode((string)cfg('mail.pass')), [235]);
        $cmd("MAIL FROM:<$from>", [250]); $cmd("RCPT TO:<$to>", [250, 251]); $cmd('DATA', [354]);
        $raw = ''; foreach ($hdr as $k => $v) $raw .= "$k: $v\r\n";
        $data = preg_replace('/^\./m', '..', $raw . "\r\n" . $body);
        $cmd($data . "\r\n.", [250]); $cmd('QUIT', [221]);
        fclose($s); return true;
    } catch (Throwable $e) { error_log('keel smtp: ' . $e->getMessage()); @fclose($s); return false; }
}

// ---------- Stripe (form-encoded REST, no SDK) ----------
function stripe(string $method, string $path, array $params = []): array {
    $key = (string)cfg('stripe.secret');
    if ($key === '') fail(503, 'Billing is not set up yet.', 'nobilling');
    $url = rtrim((string)cfg('stripe.api', 'https://api.stripe.com'), '/') . $path;
    $ch = curl_init();
    $opt = [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 25, CURLOPT_HTTPHEADER => ['Authorization: Bearer ' . $key, 'Stripe-Version: 2024-06-20']];
    if ($method === 'GET') $opt[CURLOPT_URL] = $url . ($params ? '?' . http_build_query($params) : '');
    else { $opt[CURLOPT_URL] = $url; $opt[CURLOPT_POST] = true; $opt[CURLOPT_POSTFIELDS] = http_build_query($params); }
    if ($method === 'DELETE') $opt[CURLOPT_CUSTOMREQUEST] = 'DELETE';
    curl_setopt_array($ch, $opt);
    $res = curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE); curl_close($ch);
    $j = json_decode((string)$res, true) ?: [];
    if ($code >= 400 || !$j) { error_log('keel stripe ' . $path . ': ' . substr((string)$res, 0, 400)); throw new RuntimeException($j['error']['message'] ?? 'Stripe error', ($j['error']['code'] ?? '') === 'resource_missing' ? 404 : $code); }
    return $j;
}
// Billing readiness, for the owner and for opening day: only yes/no answers, never keys. Cached 10 minutes.
function billing_check(bool $fresh = false): array {
    $c = kv_get('billing_check');
    if (!$fresh && is_array($c) && now() - (int)($c['at'] ?? 0) < 600) return $c;
    $r = ['at' => now(), 'key' => (string)cfg('stripe.secret') !== '', 'webhookSecret' => (string)cfg('stripe.webhook') !== '', 'live' => null, 'prices' => [], 'webhook' => null, 'portal' => null];
    if ($r['key']) {
        $want = ['month' => [PRO_MONTH, 'month'], 'year' => [PRO_YEAR, 'year'], 'founding' => [PRO_FOUNDING, 'year']];
        foreach ($want as $k => [$amt, $iv]) {
            $id = (string)cfg('stripe.price_' . $k);
            if ($id === '') { $r['prices'][$k] = 'missing'; continue; }
            try {
                $pr = stripe('GET', '/v1/prices/' . rawurlencode($id));
                $r['live'] = (bool)($pr['livemode'] ?? false);
                $ok = ($pr['active'] ?? false) && (int)($pr['unit_amount'] ?? 0) === $amt * 100 && ($pr['currency'] ?? '') === 'usd' && ($pr['recurring']['interval'] ?? '') === $iv;
                $r['prices'][$k] = $ok ? 'ok' : 'wrong amount or interval';
            } catch (Throwable $e) { $r['prices'][$k] = 'error: ' . substr($e->getMessage(), 0, 120); }
        }
        try {
            $need = ['checkout.session.completed', 'customer.subscription.created', 'customer.subscription.updated', 'customer.subscription.deleted', 'customer.subscription.paused', 'customer.subscription.resumed', 'invoice.paid', 'customer.deleted'];
            $r['webhook'] = 'no endpoint for ' . site() . '/api/stripe';
            foreach ((stripe('GET', '/v1/webhook_endpoints', ['limit' => 100])['data'] ?? []) as $w) {
                if (rtrim((string)($w['url'] ?? ''), '/') !== site() . '/api/stripe') continue;
                $ev = (array)($w['enabled_events'] ?? []);
                $miss = in_array('*', $ev, true) ? [] : array_values(array_diff($need, $ev));
                $r['webhook'] = ($w['status'] ?? '') !== 'enabled' ? 'disabled' : ($miss ? 'missing ' . implode(', ', $miss) : 'ok');
                if ($r['webhook'] === 'ok') break;
            }
        } catch (Throwable $e) { $r['webhook'] = 'error: ' . substr($e->getMessage(), 0, 120); }
        try {
            $pc = null;
            foreach ((stripe('GET', '/v1/billing_portal/configurations', ['limit' => 20])['data'] ?? []) as $c2) if (!empty($c2['is_default'])) $pc = $c2;
            if (!$pc) $r['portal'] = 'not saved yet';
            else {
                $f = $pc['features'] ?? [];
                $r['portal'] = [
                    'cancel' => (bool)($f['subscription_cancel']['enabled'] ?? false),
                    'switch' => (bool)($f['subscription_update']['enabled'] ?? false),
                    'invoices' => (bool)($f['invoice_history']['enabled'] ?? false),
                    'card' => (bool)($f['payment_method_update']['enabled'] ?? false),
                    'terms' => (string)($pc['business_profile']['terms_of_service_url'] ?? ''),
                    'privacy' => (string)($pc['business_profile']['privacy_policy_url'] ?? ''),
                ];
            }
        } catch (Throwable $e) { $r['portal'] = 'error: ' . substr($e->getMessage(), 0, 120); }
    }
    kv_set('billing_check', $r);
    return $r;
}
function stripe_verify(string $payload, string $header): bool {
    $secret = (string)cfg('stripe.webhook'); if ($secret === '') return false;
    $t = 0; $sigs = [];
    foreach (explode(',', $header) as $p) { [$k, $v] = array_pad(explode('=', trim($p), 2), 2, ''); if ($k === 't') $t = (int)$v; if ($k === 'v1') $sigs[] = $v; }
    if (!$t || abs(now() - $t) > 300) return false;
    $exp = hash_hmac('sha256', $t . '.' . $payload, $secret);
    foreach ($sigs as $s) if (hash_equals($exp, $s)) return true;
    return false;
}

// ---------- starting the data refresh on GitHub ----------
// GitHub's own schedule starts runs late or skips them when it's busy. If config.php has a GitHub token
// ('github' => ['token' => ..., 'repo' => 'sgberlin/fred']; fine-grained, Actions read and write on that repository
// only), the site's cron starts the workflow itself: at most every 14 minutes, never while a run is queued or
// running. The workflow picks the job by the clock (mode "auto"). Without a token nothing happens.
function gh_api(string $method, string $path, ?array $body = null): array {
    $ch = curl_init('https://api.github.com' . $path);
    curl_setopt_array($ch, [CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 20, CURLOPT_CUSTOMREQUEST => $method,
        CURLOPT_HTTPHEADER => ['Authorization: Bearer ' . cfg('github.token'), 'Accept: application/vnd.github+json', 'X-GitHub-Api-Version: 2022-11-28',
                               'User-Agent: keelratings.com', 'Content-Type: application/json'],
        CURLOPT_POSTFIELDS => $body === null ? null : json_encode($body)]);
    $res = curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE); curl_close($ch);
    return [$code, json_decode((string)$res, true) ?: []];
}
function gh_tick(): string {
    if (!cfg('github.token', '')) return 'no token';
    $repo = (string)cfg('github.repo', 'sgberlin/fred'); $wf = (string)cfg('github.workflow', 'nightly.yml');
    $last = (int)kv_get('gh_tick_at', 0);
    if (now() - $last < 14 * 60) return 'too soon';
    $et = et(); $m = (int)$et->format('G') * 60 + (int)$et->format('i');
    if (DAILY_ONLY) {
        // No price feed: one rebuild each weekday morning. Ask from 8am New York until today's has published
        // (GitHub sometimes skips its own schedule), then stay quiet until tomorrow.
        $sc = json_decode((string)@file_get_contents(__DIR__ . '/../scores.json'), true) ?: [];
        if ((int)$et->format('N') > 5 || $m < 480) return 'off hours';
        if (substr((string)($sc['fundamentalsAsOf'] ?? ''), 0, 10) >= $et->format('Y-m-d')) return 'done today';
        if (now() - $last < 55 * 60) return 'too soon';
    } else {
        // every 15 minutes on weekdays 7:45am to 5pm New York (the morning rebuild and market hours); otherwise every 2 hours (crypto)
        if (!((int)$et->format('N') <= 5 && $m >= 465 && $m <= 1020) && now() - $last < 115 * 60) return 'off hours';
    }
    foreach (['in_progress', 'queued'] as $st) {
        [$c, $j] = gh_api('GET', "/repos/$repo/actions/workflows/$wf/runs?status=$st&per_page=1");
        if ($c === 200 && ($j['total_count'] ?? 0) > 0) return "a run is $st";
    }
    [$c] = gh_api('POST', "/repos/$repo/actions/workflows/$wf/dispatches", ['ref' => 'main', 'inputs' => ['mode' => 'auto']]);
    if ($c === 204) { kv_set('gh_tick_at', now()); return 'started'; }
    error_log("keel github dispatch: HTTP $c");
    return "HTTP $c";
}

// The owner hears when a weekday morning's ratings rebuild hasn't published by 10am New York, whatever the reason: it
// crashed (GitHub still marks that run as a success), never started, or couldn't publish. The 8am and 9am attempts have
// both had their turn by then. One email a day; if sending fails, the next hourly run tries again.
function rebuild_check(string $siteDir, int $t = 0): string {
    $et = et($t); $today = $et->format('Y-m-d');
    if ((int)$et->format('N') > 5 || (int)$et->format('G') < 10) return 'not due';
    $sc = json_decode((string)@file_get_contents("$siteDir/scores.json"), true) ?: [];
    $done = substr((string)($sc['fundamentalsAsOf'] ?? ''), 0, 10);
    if ($done >= $today) return 'done today';
    if (!cfg('notify', true)) return 'late, owner emails are off';
    if (kv_get('rebuild_mailed') === $today) return 'late, already emailed';
    $last = (int)kv_get('gh_tick_at', 0); $runs = 'https://github.com/' . cfg('github.repo', 'sgberlin/fred') . '/actions/workflows/' . cfg('github.workflow', 'nightly.yml');
    $lines = ["This morning's ratings rebuild hasn't published. It normally finishes before 9am New York time.",
        $done ? 'The site still shows the ratings from ' . (new DateTime($done))->format('l, F j') . '.' : "The site's ratings file is missing or can't be read.",
        $last && et($last)->format('Y-m-d') === $today ? 'Last attempt asked for: ' . et($last)->format('g:ia') . ' New York time.' : 'The site itself has not started an attempt today.',
        'The site asks for a new attempt about every hour until one publishes. You get this email once a day at most.',
        'A crashed rebuild can still look successful on GitHub: open the latest run and look for the warning "Full rebuild failed".'];
    $subject = 'Keel: this morning\'s ratings rebuild failed'; $ok = false;
    $html = email_html($subject, '<p style="margin:0 0 10px">' . implode('</p><p style="margin:0 0 10px">', array_map('esc', $lines)) . '</p>' . button($runs, 'Open the rebuild runs')
        . email_note('<a href="' . esc(site()) . '/status" class="mut" style="color:#5f6b82">Status of every data source</a>'), null, ['address' => false]);
    foreach (owner_addresses() as $addr) $ok = send_mail($addr, $subject, $html, implode("\n\n", $lines) . "\n\nRebuild runs: $runs\nStatus: " . site() . "/status\n") || $ok;
    if ($ok) kv_set('rebuild_mailed', $today);
    return $ok ? 'late, owner emailed' : 'late, email not sent';
}

// "Tell me when Pro opens": kv prowait|<user id> = when they asked; cron.php emails them once the day Pro opens.
function pro_wait(int $uid): void { if (!kv_get("prowait|$uid")) kv_set("prowait|$uid", now()); }
