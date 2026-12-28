<?php
// Keel accounts API. Every route is below; .htaccess sends /api/<route> here.
declare(strict_types=1);
require __DIR__ . '/lib.php';

// signs in (creating the account if needed) from a used token row; returns true for a new account
function sign_in_row(array $row): bool {
    $meta = json_decode((string)$row['meta'], true) ?: [];
    $u = one('SELECT * FROM users WHERE email=?', [$row['email']]);
    $new = false;
    if (!$u) {
        $ref = !empty($meta['ref']) ? one('SELECT id FROM users WHERE ref_code=?', [$meta['ref']]) : null;
        q('INSERT INTO users (email, created, ref_code, referred_by) VALUES (?, ?, ?, ?)', [$row['email'], now(), new_ref_code(), $ref ? (int)$ref['id'] : null]);
        $u = one('SELECT * FROM users WHERE email=?', [$row['email']]); $new = true;
        $how = ($meta['plan'] ?? null) === 'pro' ? 'started the free Pro trial' : ((($meta['plan'] ?? null) === 'wait') ? 'asked to hear when Pro opens' : 'free account');
        notify_owner('New Keel sign-up: ' . $row['email'], ['New account: ' . $row['email'], 'How: ' . $how . ($ref ? ' (invited by a member)' : ''), 'When: ' . et(now())->format('M j, g:i a') . ' ET']);
        if ($ref && payments_open()) q('UPDATE users SET pro_until=?, trial_used=1 WHERE id=?', [now() + GIFT_DAYS * 86400, (int)$u['id']]);   // invited: a month of Pro (only while Pro is open)
    }
    if (($meta['plan'] ?? null) === 'pro' && payments_open() && !(int)$u['trial_used'] && !is_pro($u))
        q('UPDATE users SET pro_until=?, trial_used=1 WHERE id=?', [now() + TRIAL_DAYS * 86400, (int)$u['id']]);
    if (($meta['plan'] ?? null) === 'wait') pro_wait((int)$u['id']);   // "Tell me when Pro opens"
    start_session((int)$u['id']);
    q('DELETE FROM tokens WHERE email=? AND used=0', [$row['email']]);
    return $new;
}

$route = trim((string)($_GET['r'] ?? ''), '/');
if ($route === '') { $p = parse_url($_SERVER['REQUEST_URI'] ?? '', PHP_URL_PATH) ?: ''; $route = trim(preg_replace('#^.*?/api/?#', '', $p), '/'); }
$M = $_SERVER['REQUEST_METHOD'] ?? 'GET';

// the MCP server for AI assistants answers its own methods (and allows other origins, since it serves public data only)
if ($route === 'mcp') { require __DIR__ . '/mcp.php'; try { mcp_handle(); } catch (Throwable $e) { error_log('keel mcp: ' . $e->getMessage()); fail(500, 'Something went wrong on our side.', 'server'); } }

try {
    switch ("$M $route") {

    // owner's check that Stripe is wired up (yes/no answers and Stripe's error text; owner only)
    case 'GET billingcheck': {
        $u = require_user(); if (!is_admin($u)) fail(403, 'This page is for the site owner.', 'admin');
        if (limited('bc|' . $u['id'], 20, 3600)) fail(429, 'Too many requests. Please wait a few minutes.', 'rate');
        out(['ok' => true] + billing_check(isset($_GET['fresh'])));
    }

    // public health check: database reachable, when the hourly job last ran (nothing private)
    case 'GET status': {
        $c = (int)kv_get('cron_at', 0); mark_pro_opened();
        out(['ok' => true, 'db' => true, 'cronLastRun' => $c ? gmdate('c', $c) : null, 'cronMinutesAgo' => $c ? intdiv(now() - $c, 60) : null,
             'founding' => !payments_open() ? null : ['open' => founding_open(), 'until' => founding_open() ? founding_until() : null, 'price' => PRO_FOUNDING, 'year' => PRO_YEAR, 'month' => PRO_MONTH]]);
    }

    // a fresh signed puzzle for the next form submission
    case 'GET challenge':
        if (limited('ch|' . ip_key(), 120, 3600)) fail(429, 'Too many requests. Please wait a few minutes.', 'rate');
        out(['ok' => true] + challenge());

    // email sign-in link: signs up new people and signs in existing ones, with the same answer either way
    case 'POST signup': {
        same_origin(); $b = body();
        if (($b['website'] ?? '') !== '') out(['ok' => true]);          // honeypot: bots get a polite nothing
        check_proof($b);
        $email = norm_email((string)($b['email'] ?? ''));
        if (!valid_email($email)) fail(400, 'Please check your email address; that one doesn\'t look deliverable.', 'email');
        if (limited('su|' . ip_key(), 10, 3600)) fail(429, 'Too many sign-in requests from here. Please try again in an hour.', 'rate');
        if (limited('se|' . h($email), 3, 900) || limited('sd|' . h($email), 8, 86400)) fail(429, 'We just sent a link to that address. Please check your inbox (and spam folder) or try again in 15 minutes.', 'rate');
        $meta = ['ref' => preg_match('/^[a-z0-9]{4,16}$/', (string)($b['ref'] ?? '')) ? $b['ref'] : null,
                 'plan' => in_array($b['plan'] ?? '', ['pro', 'wait'], true) ? $b['plan'] : null, 'bill' => ($b['bill'] ?? '') === 'month' ? 'month' : 'year'];
        $tok = rand_token(); $code = str_pad((string)random_int(0, 999999), 6, '0', STR_PAD_LEFT); $exp = now() + TOKEN_MINUTES * 60;
        q('INSERT INTO tokens (hash, email, exp, meta) VALUES (?, ?, ?, ?)', [h($tok), $email, $exp, json_encode($meta)]);
        // only the newest code works (an emailed link can't be guessed, so earlier links stay good until they expire)
        q("DELETE FROM tokens WHERE email=? AND used=0 AND meta LIKE '%\"code\":1%'", [$email]);
        q('INSERT INTO tokens (hash, email, exp, meta) VALUES (?, ?, ?, ?)', [h("code|$email|$code"), $email, $exp, json_encode($meta + ['code' => 1])]);
        $codeShow = substr($code, 0, 3) . ' ' . substr($code, 3);
        $link = site() . '/api/verify?t=' . $tok;
        $exists = (bool)one('SELECT id FROM users WHERE email=?', [$email]);
        $subj = ($exists ? 'Your Keel sign-in code: ' : 'Your Keel code: ') . $code;
        $lead = $exists ? 'Here is your link to sign in to Keel.' : ($meta['plan'] === 'pro' && payments_open() ? 'Confirm your email to start your 14-day Keel Pro trial. No card needed.' : ($meta['plan'] === 'wait' ? 'Confirm your email and you\'re on the list: one email the day Keel Pro opens, with the founding price. Your free account also brings the Monday email.' : 'Confirm your email to create your free Keel account.'));
        $html = email_html($subj, '<p style="margin:0">' . esc($lead) . '</p>'
              . '<p class="mut" style="margin:18px 0 6px;color:#5f6b82;font-size:14px">Type this code where you signed up:</p>'
              . '<table role="presentation" cellpadding="0" cellspacing="0"><tr><td class="sum ink" style="padding:10px 18px;border-radius:10px;background:#eef0f5;color:#121826;font:700 34px/1.2 ui-monospace,Menlo,monospace;letter-spacing:6px">' . $codeShow . '</td></tr></table>'
              . '<p class="mut" style="margin:18px 0 0;color:#5f6b82;font-size:14px">Or open Keel with this button:</p>' . button($link, $exists ? 'Sign in to Keel' : 'Confirm and continue')
              . '<p class="mut" style="color:#5f6b82;font-size:14px;margin:0">The code and button work once, for ' . TOKEN_MINUTES . ' minutes. Keel will never ask you for this code by phone or chat. If you didn\'t ask for it, ignore this email and nothing will happen.</p>', null, ['address' => false]);
        $text = "$lead\n\nYour code: $codeShow\n\nOr open: $link\n\nThe code and link work once, for " . TOKEN_MINUTES . " minutes. Keel will never ask you for this code by phone or chat. If you didn't ask for it, ignore this email.\n\nKeel · " . trim(explode(',', (string)cfg('mail.address', 'Lordan Labs LLC'))[0]);
        if (!send_mail($email, $subj, $html, $text)) fail(502, 'We couldn\'t send the email just now. Please try again in a minute.', 'mail');
        out(['ok' => true]);
    }

    // the link in the email. Opening it shows a one-button page; the sign-in itself happens on POST, so email
    // scanners that open links can't use up the one-time link
    case 'GET verify': {
        $t = (string)($_GET['t'] ?? ''); $nonce = rand_token(16);
        header("Content-Security-Policy: default-src 'none'; script-src 'nonce-$nonce'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'");
        header('Cache-Control: no-store'); header('Referrer-Policy: no-referrer'); header('X-Robots-Tag: noindex');
        header('Content-Type: text/html; charset=utf-8');
        echo '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Signing in to Keel</title>'
           . '<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b1020;color:#e8ecf4;font:16px/1.5 system-ui,sans-serif}main{text-align:center;padding:24px}button{margin-top:16px;background:#dcae4f;color:#151004;border:0;border-radius:10px;padding:12px 22px;font:600 16px system-ui;cursor:pointer}</style></head>'
           . '<body><main><p>Signing you in to Keel…</p><form method="post" action="verify" id="f"><input type="hidden" name="t" value="' . esc($t) . '"><button type="submit">Continue to Keel</button></form></main>'
           . '<script nonce="' . $nonce . '">document.getElementById("f").submit()</script></body></html>';
        exit;
    }
    case 'POST verify': {
        $t = (string)($_POST['t'] ?? '');
        $o = rtrim((string)($_SERVER['HTTP_ORIGIN'] ?? ''), '/');
        if ($o !== '' && $o !== 'null' && $o !== site()) { header('Location: ' . site() . '/app#account?err=link', true, 303); exit; }
        $row = $t !== '' ? one('SELECT * FROM tokens WHERE hash=?', [h($t)]) : null;
        if (!$row || (int)$row['used'] || (int)$row['exp'] < now()) { header('Location: ' . site() . '/app#account?err=link', true, 303); exit; }
        if (q('UPDATE tokens SET used=? WHERE hash=? AND used=0', [now(), $row['hash']])->rowCount() !== 1) { header('Location: ' . site() . '/app#account?err=link', true, 303); exit; }
        $new = sign_in_row($row);
        header('Location: ' . site() . '/app#account?' . ($new ? 'welcome=1' : 'signedin=1'), true, 303); exit;
    }

    // the 6-digit code from the email, typed into the page (works inside an installed app, where email links open elsewhere)
    case 'POST code': {
        same_origin(); $b = body();
        $email = norm_email((string)($b['email'] ?? '')); $code = preg_replace('/\D/', '', (string)($b['code'] ?? ''));
        if (strlen($code) !== 6 || $email === '') fail(400, 'Enter the 6-digit code from the email.', 'code');
        if (limited('cd|' . h($email), 6, 900) || limited('ci|' . ip_key(), 30, 3600)) fail(429, 'Too many tries. Ask for a new code in 15 minutes.', 'rate');
        $row = one('SELECT * FROM tokens WHERE hash=?', [h("code|$email|$code")]);
        if (!$row || (int)$row['used'] || (int)$row['exp'] < now()) fail(400, 'That code isn\'t right or has expired. Check the newest email from Keel.', 'badcode');
        if (q('UPDATE tokens SET used=? WHERE hash=? AND used=0', [now(), $row['hash']])->rowCount() !== 1) fail(400, 'That code was already used.', 'badcode');
        $new = sign_in_row($row);
        out(['ok' => true, 'next' => '/app#account?' . ($new ? 'welcome=1' : 'signedin=1')]);
    }

    // notifications on phones and computers
    case 'GET push-key': require __DIR__ . '/push.php'; out(['ok' => true, 'key' => vapid()['pub']]);
    case 'POST push-sub': {
        same_origin(); $u = require_user(); $b = body(); require __DIR__ . '/push.php';
        $sub = $b['sub'] ?? []; $ep = (string)($sub['endpoint'] ?? ''); $p = (string)($sub['keys']['p256dh'] ?? ''); $a = (string)($sub['keys']['auth'] ?? '');
        if (strlen($ep) > 1000 || !push_host_ok($ep) || strlen(b64u_dec($p)) !== 65 || strlen(b64u_dec($a)) !== 16) fail(400, 'This browser\'s notification service isn\'t supported.', 'pushsub');
        if ((int)(one('SELECT COUNT(*) n FROM push_subs WHERE user_id=?', [(int)$u['id']])['n'] ?? 0) >= 10) fail(400, 'Notifications are on for 10 devices already. Turn one off first.', 'pushmax');
        q('DELETE FROM push_subs WHERE hash=?', [h($ep)]);
        q('INSERT INTO push_subs (hash, user_id, endpoint, p256dh, auth, created) VALUES (?, ?, ?, ?, ?, ?)', [h($ep), (int)$u['id'], $ep, $p, $a, now()]);
        out(['ok' => true]);
    }
    case 'POST push-unsub': {
        same_origin(); $u = require_user(); $b = body();
        if (!empty($b['all'])) q('DELETE FROM push_subs WHERE user_id=?', [(int)$u['id']]);
        else q('DELETE FROM push_subs WHERE hash=? AND user_id=?', [h((string)($b['endpoint'] ?? '')), (int)$u['id']]);
        out(['ok' => true]);
    }
    case 'POST push-test': {
        same_origin(); $u = require_user(); require __DIR__ . '/push.php';
        if (limited('pt|' . $u['id'], 5, 3600)) fail(429, 'Try again in a little while.', 'rate');
        $n = push_user((int)$u['id'], 'Keel notifications are on', 'You\'ll hear from Keel here when your stocks change.', site() . '/app#watchlist', 'test');
        out(['ok' => true, 'sent' => $n]);
    }

    case 'GET me': {
        $u = current_user();
        out($u ? me($u) : ['ok' => true, 'signedIn' => false]);
    }
    case 'POST logout': same_origin(); end_session(); out(['ok' => true]);

    // the owner's dashboard: every account, free or paying (owner only; never cached)
    case 'GET admin': {
        $u = require_user(); if (!is_admin($u)) fail(403, 'This page is for the site owner.', 'admin');
        header('Cache-Control: no-store'); header('X-Robots-Tag: noindex');
        $t = now(); $rows = [];
        $seen = []; foreach (q('SELECT user_id, MAX(seen) s, COUNT(*) n FROM devices GROUP BY user_id')->fetchAll() as $r) $seen[(int)$r['user_id']] = [(int)$r['s'], (int)$r['n']];
        $inv = []; foreach (q('SELECT referred_by r, COUNT(*) n FROM users WHERE referred_by IS NOT NULL GROUP BY referred_by')->fetchAll() as $r) $inv[(int)$r['r']] = (int)$r['n'];
        $kv = []; foreach (q("SELECT k, v FROM kv WHERE k LIKE 'subamt|%' OR k LIKE 'prowait|%'")->fetchAll() as $r) $kv[$r['k']] = json_decode((string)$r['v'], true);
        $sum = ['total' => 0, 'paying' => 0, 'trial' => 0, 'free' => 0, 'waitlist' => 0, 'cancelling' => 0, 'pastDue' => 0, 'new7' => 0, 'new30' => 0, 'active7' => 0, 'mrr' => 0.0, 'monthly' => 0, 'yearly' => 0, 'founding' => 0];
        foreach (q('SELECT * FROM users ORDER BY created DESC')->fetchAll() as $x) {
            $id = (int)$x['id']; $st = (string)($x['sub_status'] ?? ''); $iv = (string)($x['sub_interval'] ?? ''); $amt = $kv["subamt|$id"] ?? ($iv === 'month' ? PRO_MONTH : null);
            $wait = !empty($kv["prowait|$id"]);
            if (in_array($st, ['active', 'past_due'], true) || ($st === 'trialing' && $x['stripe_sub'])) {
                $kind = 'paying'; $sum['paying']++;
                if ($st === 'past_due') $sum['pastDue']++;
                if ((int)$x['cancel_at_end']) $sum['cancelling']++;
                if ($iv === 'month') { $sum['monthly']++; $sum['mrr'] += (float)($amt ?? PRO_MONTH); }
                else { $sum['yearly']++; $sum['mrr'] += (float)($amt ?? PRO_YEAR) / 12; if ((int)round((float)$amt) === PRO_FOUNDING) $sum['founding']++; }
            } elseif ((int)$x['pro_until'] > $t) { $kind = 'trial'; $sum['trial']++; }
            else { $kind = 'free'; $sum['free']++; }
            if ($wait) $sum['waitlist']++;
            $last = max((int)$x['last_login'], $seen[$id][0] ?? 0);
            $sum['total']++; if ((int)$x['created'] > $t - 7 * 86400) $sum['new7']++; if ((int)$x['created'] > $t - 30 * 86400) $sum['new30']++; if ($last > $t - 7 * 86400) $sum['active7']++;
            $d = json_decode((string)($x['data'] ?? ''), true) ?: [];
            $rows[] = ['id' => $id, 'email' => $x['email'], 'kind' => $kind, 'status' => $st, 'interval' => $iv, 'amount' => $amt, 'cancelling' => (bool)(int)$x['cancel_at_end'],
                'periodEnd' => (int)$x['period_end'], 'proUntil' => (int)$x['pro_until'], 'joined' => (int)$x['created'], 'lastActive' => $last, 'devices' => $seen[$id][1] ?? 0,
                'watch' => count((array)($d['watch'] ?? [])), 'invited' => $inv[$id] ?? 0, 'referred' => $x['referred_by'] ? (int)$x['referred_by'] : null, 'waitlist' => $wait,
                'monday' => (bool)(int)$x['digest'], 'alerts' => (bool)(int)$x['alerts'], 'stripe' => $x['stripe_customer'] ?: null];
        }
        $sum['mrr'] = round($sum['mrr'], 2);
        out(['ok' => true, 'asOf' => $t, 'summary' => $sum, 'users' => $rows, 'foundingUntil' => founding_until(), 'proOpen' => payments_open(), 'announced' => pro_announced()]);
    }

    // signed-in devices: list them, sign one out, or sign out all the others
    case 'GET devices': {
        $u = require_user(); $mine = h((string)($_COOKIE[cfg('cookie_name')] ?? ''));
        out(['ok' => true, 'max' => MAX_DEVICES, 'devices' => array_map(fn($d) => ['id' => substr((string)$d['hash'], 0, 16), 'name' => (string)($d['ua'] ?? '') ?: 'A browser',
            'seen' => (int)($d['seen'] ?? $d['created']), 'current' => hash_equals((string)$d['hash'], $mine)], active_devices((int)$u['id']))]);
    }
    case 'POST devices': {
        same_origin(); $u = require_user(); $b = body(); $mine = h((string)($_COOKIE[cfg('cookie_name')] ?? ''));
        $id = (string)($b['id'] ?? ''); $n = 0;
        foreach (active_devices((int)$u['id']) as $d) {
            $hs = (string)$d['hash'];
            if (hash_equals($hs, $mine)) continue;   // this device signs out with "Sign out"
            if ($id === 'others' || ($id !== '' && hash_equals(substr($hs, 0, 16), $id))) { drop_session($hs); $n++; }
        }
        out(['ok' => true, 'signedOut' => $n]);
    }
    // from the "New sign-in" email: a page with one button, then every device is signed out
    case 'GET signout-all': case 'POST signout-all': {
        $uid = (int)($_GET['u'] ?? 0); $t = (int)($_GET['t'] ?? 0); $s = (string)($_GET['s'] ?? '');
        $ok = $uid > 0 && now() - $t < 7 * 86400 && hash_equals(substr(mac("signout|$uid|$t"), 0, 32), $s);
        header('Content-Type: text/html; charset=utf-8');
        $page = fn($msg, $form = '') => '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Keel Ratings</title>'
            . '<body style="font:16px/1.5 -apple-system,Segoe UI,Roboto,Arial,sans-serif;max-width:520px;margin:12vh auto;padding:0 20px;color:#121826">'
            . '<h1 style="font:600 24px/1.2 Georgia,serif">Keel Ratings</h1><p>' . $msg . '</p>' . $form . '</body>';
        if (!$ok) { echo $page('This link has expired or isn\'t valid. Sign in to Keel and use Signed-in devices on your account page.'); exit; }
        if ($M === 'GET') { echo $page('Sign out every device signed in to your Keel account?', '<form method="post"><button style="font:inherit;font-weight:600;padding:10px 18px;border:0;border-radius:10px;background:#dcae4f;color:#151004;cursor:pointer">Sign out everywhere</button></form>'); exit; }
        foreach (active_devices($uid) as $d) drop_session((string)$d['hash']);
        echo $page('Done: every device is signed out. The next sign-in needs a code sent to your email address.'); exit;
    }

    // the watchlist, paper portfolio, alerts and saved screens someone chose to keep in their account
    case 'POST sync': {
        same_origin(); $u = require_user(); $b = body();
        if (limited('sy|' . $u['id'], 240, 3600)) fail(429, 'Saving too often; try again shortly.', 'rate');
        $d = $b['data'] ?? null;
        if (!is_array($d)) fail(400, 'Nothing to save.', 'data');
        $clean = [
            'watch' => array_values(array_slice(array_filter((array)($d['watch'] ?? []), fn($t) => is_string($t) && preg_match('/^[A-Z0-9.\-]{1,10}$/', $t)), 0, 500)),
            'paper' => is_array($d['paper'] ?? null) ? $d['paper'] : null,
            // saved screens: name, the app's address for it, and whether to alert on new matches (Pro)
            'screens' => array_values(array_map(fn($s) => ['n' => (string)$s['n'], 'q' => (string)$s['q']] + (!empty($s['a']) ? ['a' => true] : []),
                array_slice(array_filter((array)($d['screens'] ?? []), fn($s) => is_array($s) && isset($s['n'], $s['q']) && strlen((string)$s['n']) <= 60 && strlen((string)$s['q']) <= 600), 0, 50))),
            'targets' => (object)array_slice(array_filter(array_map(fn($x) => is_array($x) ? ['a' => is_numeric($x['a'] ?? null) && $x['a'] > 0 ? (float)$x['a'] : null, 'b' => is_numeric($x['b'] ?? null) && $x['b'] > 0 ? (float)$x['b'] : null] : null, (array)($d['targets'] ?? [])),
                fn($x, $t) => $x && ($x['a'] || $x['b']) && preg_match('/^[A-Z0-9.\-]{1,10}$/', (string)$t), ARRAY_FILTER_USE_BOTH), 0, 200, true),
            'kinds' => ['insider' => !empty($d['kinds']['insider']), 'earnings' => !empty($d['kinds']['earnings']), 'flagship' => !empty($d['kinds']['flagship'])],
            'holdings' => array_values(array_slice(array_filter(array_map(fn($h) => is_array($h) && preg_match('/^[A-Z0-9.\-]{1,10}$/', (string)($h['t'] ?? '')) ? array_filter(['t' => $h['t'], 'q' => is_numeric($h['q'] ?? null) ? (float)$h['q'] : null, 'w' => is_numeric($h['w'] ?? null) ? (float)$h['w'] : null], fn($v) => $v !== null) : null, (array)($d['holdings'] ?? []))), 0, 500)),
            // Keel Hypothetical scenarios: name, start date, amount, up to 50 [ticker, weight]; 3 for a free account, 50 for Pro
            'hyp' => array_values(array_map(fn($x) => ['id' => substr((string)$x['id'], 0, 20), 'n' => mb_substr((string)$x['n'], 0, 60), 'd' => (string)$x['d'], 'a' => min(1e9, max(1, (float)$x['a'])),
                    's' => array_values(array_map(fn($p) => [(string)$p[0], max(0, (float)($p[1] ?? 1))], array_slice(array_filter((array)$x['s'], fn($p) => is_array($p) && preg_match('/^[A-Z0-9.\-]{1,10}$/', (string)($p[0] ?? ''))), 0, 50)))] + (!empty($x['k']) ? ['k' => 1] : []),
                array_slice(array_filter((array)($d['hyp'] ?? []), fn($x) => is_array($x) && isset($x['id'], $x['n'], $x['d'], $x['a'], $x['s']) && preg_match('/^\d{4}-\d{2}-\d{2}$/', (string)$x['d'])), 0, is_pro($u) ? 50 : 3))),
            // the day each favorite was starred, for "had you bought your favorites"
            'watchAt' => (object)array_slice(array_filter((array)($d['watchAt'] ?? []), fn($v, $t) => preg_match('/^[A-Z0-9.\-]{1,10}$/', (string)$t) && preg_match('/^\d{4}-\d{2}-\d{2}$/', (string)$v), ARRAY_FILTER_USE_BOTH), 0, 500, true),
        ];
        $j = json_encode($clean);
        if (strlen($j) > 200000) fail(413, 'That is more than an account can hold.', 'size');
        q('UPDATE users SET data=?, data_updated=? WHERE id=?', [$j, now(), (int)$u['id']]);
        out(['ok' => true, 'dataUpdated' => now()]);
    }
    // Pro detail for one stock: each check's next step (prox.json), the red-flag tests (redflags.json) and the
    // lens details. Pro accounts only; the public files carry the summaries.
    // Macro Fingerprint for a whole portfolio at once (Pro): up to 200 tickers, one lookup against the hourly limit
    // the alerts Keel sent this account in the last 90 days (email or phone), newest first
    case 'GET alerts': {
        $u = require_user();
        $rows = q('SELECT at, t, line FROM alert_log WHERE user_id=? ORDER BY at DESC, id DESC LIMIT 60', [(int)$u['id']])->fetchAll();
        out(['ok' => true, 'alerts' => array_map(fn($r) => ['at' => (int)$r['at'], 't' => $r['t'], 'line' => $r['line']], $rows)]);
    }
    case 'GET fingerprints': {
        $u = require_user(); if (!is_pro($u)) fail(403, 'This is part of Keel Pro.', 'pro');
        if (limited('pro|' . (int)$u['id'], (int)cfg('pro_hourly', PRO_HOURLY), 3600)) fail(429, 'That\'s a lot of Pro detail in one hour. Please try again a little later.', 'rate');
        $ts = array_slice(array_unique(array_filter(array_map(fn($x) => strtoupper(preg_replace('/[^A-Za-z0-9.\-]/', '', $x)), explode(',', (string)($_GET['t'] ?? ''))))), 0, 200);
        $f = dirname(__DIR__) . '/fingerprint.json'; $j = is_file($f) ? json_decode((string)file_get_contents($f), true) : null;
        $v = []; foreach ($ts as $t) if (isset($j['v'][$t])) $v[$t] = $j['v'][$t];
        out(['ok' => true, 'v' => (object)$v, 'avg' => $j['avg'] ?? null, 'moves' => $j['moves'] ?? null, 'from' => $j['from'] ?? null, 'to' => $j['to'] ?? null]);
    }
    // Market Risk detail (Pro): each light's history, its record, the Fed's new sentences and the AI build-out table
    case 'GET risk': {
        $u = require_user(); if (!is_pro($u)) fail(403, 'This is part of Keel Pro.', 'pro');
        $f = dirname(__DIR__) . '/risk_detail.json'; $j = is_file($f) ? json_decode((string)file_get_contents($f), true) : null;
        out(['ok' => true, 'series' => $j['series'] ?? null, 'rec' => $j['rec'] ?? null, 'asOf' => $j['asOf'] ?? null]);
    }
    // Deals screens (Pro): the buyout screen and the companies cheapest against their peers, from corpfin.json
    case 'GET dealscreens': {
        $u = require_user(); if (!is_pro($u)) fail(403, 'This is part of Keel Pro.', 'pro');
        if (limited('pro|' . (int)$u['id'], (int)cfg('pro_hourly', PRO_HOURLY), 3600)) fail(429, 'That\'s a lot of Pro detail in one hour. Please try again a little later.', 'rate');
        $f = dirname(__DIR__) . '/corpfin.json'; $j = is_file($f) ? json_decode((string)file_get_contents($f), true) : null;
        if (!$j) out(['ok' => true, 'lbo' => [], 'cheap' => [], 'assume' => null, 'pxAsOf' => null]);
        $lbo = [];
        foreach ($j['top']['lbo'] ?? [] as $t) { $b = $j['v'][$t]['lbo'] ?? null; if ($b) $lbo[] = ['t' => $t, 'irr' => $b['irr'], 'entry' => $b['entry'], 'lev' => $b['lev'], 'cov' => $b['cov'], 'x' => $b['x']]; }
        $cheap = [];
        foreach ($j['v'] as $t => $o) {
            $c = $o['comps'] ?? null;
            // EV/EBITDA only, companies worth $300 million or more, and not more than 80% below: beyond that it's usually a data slip
            if (!$c || $c['gap'] === null || $c['gap'] > -25 || $c['gap'] < -80 || ($c['key'] ?? '') !== 'eve' || ($c['cap'] ?? 0) < 300e6) continue;
            $cheap[] = ['t' => $t, 'gap' => $c['gap'], 'key' => $c['key'], 'v' => $c['m'][$c['key']] ?? null, 'med' => $c['med'][$c['key']] ?? null];
        }
        usort($cheap, fn($a, $b) => $a['gap'] <=> $b['gap']);
        $a = $j['m']['lbo'] ?? []; if (isset($a['rf'], $a['spread'])) $a['rate'] = round($a['rf'] + $a['spread'], 2);
        out(['ok' => true, 'lbo' => $lbo, 'cheap' => array_slice($cheap, 0, 150), 'assume' => $a, 'pxAsOf' => $j['pxAsOf'] ?? null]);
    }
    case 'GET pro': {
        $u = require_user(); if (!is_pro($u)) fail(403, 'This is part of Keel Pro.', 'pro');
        if (limited('pro|' . (int)$u['id'], (int)cfg('pro_hourly', PRO_HOURLY), 3600)) fail(429, 'That\'s a lot of Pro detail in one hour. Please try again a little later.', 'rate');
        $t = strtoupper(preg_replace('/[^A-Za-z0-9.\-]/', '', (string)($_GET['t'] ?? '')));
        $site = dirname(__DIR__);
        $rd = function (string $f) use ($site, $t) { $j = is_file("$site/$f") ? json_decode((string)file_get_contents("$site/$f"), true) : null; return $j['v'][$t] ?? null; };
        $p = $rd('prox.json');
        $L = is_file("$site/lenses.json") ? json_decode((string)file_get_contents("$site/lenses.json"), true) : null;
        out(['ok' => true, 't' => $t, 'checks' => $p[6] ?? [], 'flags' => $rd('redflags.json'),
             'lens' => $L['v'][$t] ?? null, 'lensMarket' => $L['m'] ?? null, 'insider' => $rd('insider_sig.json'),
             'filing' => (function () use ($site, $t) { $j = is_file("$site/parthist.json") ? json_decode((string)file_get_contents("$site/parthist.json"), true) : null; return $j['fil'][$t] ?? null; })(),
             'fingerprint' => $rd('fingerprint.json'), 'fpMarket' => (function () use ($site) { $j = is_file("$site/fingerprint.json") ? json_decode((string)file_get_contents("$site/fingerprint.json"), true) : null; return $j ? ['avg' => $j['avg'], 'moves' => $j['moves'], 'from' => $j['from'], 'to' => $j['to']] : null; })(), 'cycle' => $rd('cycle.json'), 'credit' => (function () use ($rd) { $c = $rd('credit.json'); if (is_array($c)) unset($c['vs']); return $c; })(),   // no junk-bond spread figures: ICE BofA index data may not be republished
             'creditMarket' => (function () use ($site) { $j = is_file("$site/credit.json") ? json_decode((string)file_get_contents("$site/credit.json"), true) : null; return $j ? ['n' => $j['m']['n'] ?? null, 'pxAsOf' => $j['m']['pxAsOf'] ?? null] : null; })(),
             'surprise' => $rd('surprise.json'), 'forecast' => $rd('forecast.json'), 'deal' => $rd('corpfin.json'),
             'dealModel' => (function () use ($site) { $j = is_file("$site/corpfin.json") ? json_decode((string)file_get_contents("$site/corpfin.json"), true) : null; return $j ? ($j['m']['lbo'] ?? null) : null; })(),
             'forecastModel' => (function () use ($site) { $j = is_file("$site/forecast.json") ? json_decode((string)file_get_contents("$site/forecast.json"), true) : null; return $j ? ['years' => $j['m']['years'] ?? null, 'check' => $j['m']['check'] ?? [], 'thr' => $j['m']['thr'] ?? 10] : null; })()]);
    }

    // "Tell me when Pro opens" for someone already signed in
    case 'POST prowait': {
        same_origin(); $u = require_user(); pro_wait((int)$u['id']);
        out(['ok' => true, 'waiting' => true]);
    }

    case 'POST prefs': {
        same_origin(); $u = require_user(); $b = body(); $set = []; $args = [];
        foreach (['digest', 'alerts', 'news'] as $k) if (array_key_exists($k, $b)) { $set[] = "$k=?"; $args[] = $b[$k] ? 1 : 0; }
        if ($set) { $args[] = (int)$u['id']; q('UPDATE users SET ' . implode(',', $set) . ' WHERE id=?', $args); }
        out(me(one('SELECT * FROM users WHERE id=?', [(int)$u['id']])));
    }
    case 'POST trial': {
        same_origin(); $u = require_user();
        if (!payments_open()) fail(503, 'Keel Pro is coming soon.', 'nobilling');
        if ((int)$u['trial_used'] || is_pro($u)) fail(400, 'Your free trial has already been used.', 'trial');
        q('UPDATE users SET pro_until=?, trial_used=1 WHERE id=?', [now() + TRIAL_DAYS * 86400, (int)$u['id']]);
        out(me(one('SELECT * FROM users WHERE id=?', [(int)$u['id']])));
    }

    // Stripe Checkout: card details go straight to Stripe. Any free Pro time left carries over: billing starts when it ends.
    case 'POST checkout': {
        same_origin(); $u = require_user(); $b = body();
        if (!payments_open()) fail(503, 'Keel Pro is coming soon.', 'nobilling');
        if (in_array($u['sub_status'] ?? '', ['active', 'trialing', 'past_due'], true)) fail(400, 'You already have Pro. Use Manage billing to change it.', 'dup');
        require_once __DIR__ . '/billing.php';
        // one checkout at a time per account: two tabs can't each open a page to pay on
        $lock = 'co|' . (int)$u['id'];
        if (limited($lock, 1, 60)) fail(429, 'Checkout is already opening. Please try again in a moment.', 'busy');
        register_shutdown_function(function () use ($lock) { try { q('DELETE FROM rl WHERE k=?', [$lock]); } catch (Throwable $e) {} });
        $cust = null;
        try {
            $cust = ensure_customer($u);
            close_checkouts($cust);
            foreach (customer_subscriptions($cust) as $s) if (in_array($s['status'] ?? '', SUB_LIVE, true)) { $live = $s; break; }
        } catch (RuntimeException $e) { error_log('keel checkout precheck: ' . $e->getMessage()); }   // still sell; a double is caught in billing.php
        if (!empty($live)) { apply_subscription($live); fail(400, 'You already have Pro. Use Manage billing to change it.', 'dup'); }
        mark_pro_opened();
        $price = ($b['bill'] ?? 'year') === 'month' ? cfg('stripe.price_month') : (founding_for($u) ? cfg('stripe.price_founding') : cfg('stripe.price_year'));
        if (!$price) fail(503, 'Billing is not set up yet.', 'nobilling');
        $p = ['mode' => 'subscription', 'line_items' => [['price' => $price, 'quantity' => 1]], 'client_reference_id' => (string)$u['id'],
              'success_url' => site() . '/app#account?paid=1', 'cancel_url' => site() . '/app#account?cancelled=1',
              'allow_promotion_codes' => 'true', 'billing_address_collection' => 'auto',
              'subscription_data' => ['metadata' => ['user' => (string)$u['id']]], 'metadata' => ['user' => (string)$u['id']]];
        if ((int)$u['pro_until'] > now() + 2 * 86400 + 600) $p['subscription_data']['trial_end'] = (int)$u['pro_until'];
        if ($cust) $p['customer'] = $cust; else $p['customer_email'] = $u['email'];
        if (cfg('stripe.tax')) { $p['automatic_tax'] = ['enabled' => 'true']; if ($cust) $p['customer_update'] = ['address' => 'auto']; }   // tax needs the address typed at checkout
        // Clear terms right above the pay button, and a required "I agree" box (express consent to the automatic renewal).
        $per = ($b['bill'] ?? 'year') === 'month' ? 'month' : 'year';
        $amt = $per === 'month' ? PRO_MONTH : ($price === cfg('stripe.price_founding') ? PRO_FOUNDING : PRO_YEAR);
        $start = isset($p['subscription_data']['trial_end']) ? ' Your first charge is on ' . et((int)$p['subscription_data']['trial_end'])->format('F j, Y') . ', when your free Pro time ends.' : '';
        $terms = "Keel Pro renews automatically every $per at \$$amt plus any applicable tax until you cancel.$start Cancel anytime online in your Keel account under Manage billing; Pro then runs to the end of the period you paid for.";
        $p['custom_text'] = ['submit' => ['message' => $terms]];
        if (cfg('stripe.tos', true)) {
            $p['consent_collection'] = ['terms_of_service' => 'required'];
            $p['custom_text']['terms_of_service_acceptance'] = ['message' => 'I agree to the [Terms of Service](' . site() . '/terms), including the automatic renewal and cancellation terms above.'];
        }
        try { $s = stripe('POST', '/v1/checkout/sessions', $p); }
        catch (Throwable $e) {   // if Stripe has no terms link on file, check out with the renewal text alone rather than fail
            if (!isset($p['consent_collection'])) throw $e;
            unset($p['consent_collection'], $p['custom_text']['terms_of_service_acceptance']);
            $s = stripe('POST', '/v1/checkout/sessions', $p);
        }
        out(['ok' => true, 'url' => $s['url']]);
    }
    case 'POST portal': {
        same_origin(); $u = require_user();
        if (!$u['stripe_customer']) fail(400, 'There is no billing to manage yet.', 'nocustomer');
        $s = stripe('POST', '/v1/billing_portal/sessions', ['customer' => $u['stripe_customer'], 'return_url' => site() . '/app#account']);
        out(['ok' => true, 'url' => $s['url']]);
    }

    // Stripe tells us about payments and subscription changes here; every message is checked against its signature
    case 'POST stripe': {
        $payload = file_get_contents('php://input') ?: '';
        if (!stripe_verify($payload, (string)($_SERVER['HTTP_STRIPE_SIGNATURE'] ?? ''))) fail(400, 'bad signature', 'sig');
        $ev = json_decode($payload, true) ?: [];
        $id = (string)($ev['id'] ?? '');
        if (one('SELECT id FROM events WHERE id=?', [$id])) out(['ok' => true, 'dup' => true]);
        require_once __DIR__ . '/billing.php';
        handle_stripe_event($ev);
        // noted as done only once it is: if handling fails, the answer is a 500 and Stripe sends the event again
        try { q('INSERT INTO events (id, at) VALUES (?, ?)', [$id, now()]); } catch (PDOException $e) { if (!one('SELECT id FROM events WHERE id=?', [$id])) throw $e; }
        out(['ok' => true]);
    }

    case 'POST contact': {
        same_origin(); $b = body();
        if (($b['website'] ?? '') !== '') out(['ok' => true]);
        check_proof($b);
        $email = norm_email((string)($b['email'] ?? ''));
        $msg = trim((string)($b['message'] ?? '')); $name = trim(preg_replace('/[\r\n]+/', ' ', (string)($b['name'] ?? '')));
        $topic = preg_replace('/[^a-z]/', '', (string)($b['topic'] ?? 'other'));
        if (!valid_email($email)) fail(400, 'Please check your email address so we can reply.', 'email');
        if (mb_strlen($msg) < 10 || mb_strlen($msg) > 5000) fail(400, 'Please write between a sentence and a few paragraphs.', 'len');
        if (preg_match_all('#https?://#i', $msg) > 3) fail(400, 'Please include fewer links.', 'links');
        if (limited('ct|' . ip_key(), 5, 3600) || limited('ce|' . h($email), 5, 86400)) fail(429, 'Thanks, we have your messages. Please wait a bit before sending more.', 'rate');
        $sub = "Keel contact: $topic" . ($name ? " from $name" : '');
        $text = "From: " . ($name ?: '(no name)') . " <$email>\nTopic: $topic\n\n$msg\n";
        $ok = send_mail((string)cfg('contact_to'), $sub, email_html($sub, '<pre style="white-space:pre-wrap;font:15px/1.5 inherit">' . esc($text) . '</pre>', null, ['address' => false]), $text, ['Reply-To' => $email]);
        if (!$ok) fail(502, 'We couldn\'t send that just now. Please email info@keelratings.com.', 'mail');
        out(['ok' => true]);
    }

    // a copy of everything Keel keeps about you, and deleting it
    case 'GET export': {
        $u = require_user();
        $x = $u; unset($x['id']);
        $x['data'] = $u['data'] ? json_decode((string)$u['data'], true) : null;
        header('Content-Disposition: attachment; filename="keel-account.json"');
        out(['exported' => gmdate('c'), 'account' => $x]);
    }
    case 'POST delete': {
        same_origin(); $u = require_user(); $b = body();
        if (norm_email((string)($b['confirm'] ?? '')) !== $u['email']) fail(400, 'Type your email address to confirm.', 'confirm');
        if ($u['stripe_sub'] || $u['stripe_customer']) {
            require_once __DIR__ . '/billing.php';
            try { cancel_all_billing($u); } catch (Throwable $e) { error_log('keel delete: ' . $e->getMessage()); fail(502, 'We couldn\'t cancel your subscription automatically. Please email info@keelratings.com.', 'stripe'); }
        }
        q('DELETE FROM sessions WHERE user_id=?', [(int)$u['id']]); q('DELETE FROM devices WHERE user_id=?', [(int)$u['id']]);
        q('DELETE FROM push_subs WHERE user_id=?', [(int)$u['id']]);
        q('DELETE FROM alert_log WHERE user_id=?', [(int)$u['id']]);
        q('UPDATE users SET referred_by=NULL WHERE referred_by=?', [(int)$u['id']]);
        q('DELETE FROM tokens WHERE email=?', [$u['email']]);
        q('DELETE FROM users WHERE id=?', [(int)$u['id']]);
        drop_user_kv((int)$u['id']);
        set_cookie('', 1);
        out(['ok' => true]);
    }

    // one-click unsubscribe from the link in every alert and digest (RFC 8058: mail apps POST to it)
    case 'GET unsubscribe': case 'POST unsubscribe': {
        $uid = (int)($_GET['u'] ?? 0); $k = (string)($_GET['k'] ?? ''); $s = (string)($_GET['s'] ?? '');
        $ok = in_array($k, ['digest', 'alerts', 'news'], true) && hash_equals(substr(mac("unsub|$uid|$k"), 0, 32), $s);
        if ($ok) q("UPDATE users SET $k=0 WHERE id=?", [$uid]);
        if ($M === 'POST') out(['ok' => $ok]);
        header('Content-Type: text/html; charset=utf-8'); header('Cache-Control: no-store'); header('X-Robots-Tag: noindex');
        $what = ['digest' => 'the weekly email', 'alerts' => 'rating alerts', 'news' => 'product news'][$k] ?? 'these emails';
        echo '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Unsubscribed · Keel</title>'
           . '<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b1020;color:#e8ecf4;font:16px/1.5 system-ui,sans-serif}main{max-width:460px;padding:24px;text-align:center}a{color:#e2b75c;text-decoration:none}a:hover{color:#e8ecf4}</style></head><body><main>'
           . ($ok ? '<h1 style="font-weight:600">You\'re unsubscribed</h1><p>You won\'t get ' . esc($what) . ' any more. Change this anytime in <a href="' . esc(site()) . '/app#account">your account</a>.</p>'
                  : '<h1 style="font-weight:600">That link didn\'t work</h1><p>Manage your emails in <a href="' . esc(site()) . '/app#account">your account</a>, or write to info@keelratings.com.</p>')
           . '</main></body></html>';
        exit;
    }

    default:
        fail(404, 'Not found.', 'route');
    }
} catch (Throwable $e) {
    error_log('keel api ' . $route . ': ' . $e->getMessage());
    fail(500, 'Something went wrong on our side. Please try again.', 'server');
}
