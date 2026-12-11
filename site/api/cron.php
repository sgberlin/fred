<?php
// Keel scheduled work. Run hourly from Hostinger's cron:  php /home/<user>/public_html/api/cron.php
// Sends rating alerts, the Monday digest and Pro briefing, trial and renewal reminders, and clears out old records.
declare(strict_types=1);
if (PHP_SAPI !== 'cli') { http_response_code(404); exit; }
require __DIR__ . '/lib.php';

$SITE_DIR = getenv('KEEL_SITE_DIR') ?: dirname(__DIR__);
function jload(string $f) { global $SITE_DIR; $p = "$SITE_DIR/$f"; return is_file($p) ? json_decode((string)file_get_contents($p), true) : null; }
function et(int $t = 0): DateTime { $d = new DateTime('@' . ($t ?: now())); $d->setTimezone(new DateTimeZone('America/New_York')); return $d; }
function log_line(string $m): void { echo gmdate('c') . " $m\n"; }
$only = $argv[1] ?? 'all';   // tests can run one part: alerts | digest | reminders | clean
$H = jload('home.json') ?: [];
$cap = fn($t) => $H['v'][$t][9] ?? 0;
$name = fn($t) => $H['v'][$t][0] ?? $t;
$stockUrl = fn($t) => site() . '/stocks/' . rawurlencode($t) . '/';

// ---------- rating alerts ----------
if ($only === 'all' || $only === 'alerts') {
    $F = jload('feeds.json') ?: ['items' => []];
    $since = (string)kv_get('alerts_at', '');
    $items = array_values(array_filter($F['items'] ?? [], fn($i) => ($i['at'] ?? '') > $since));
    if ($since === '') $items = [];                       // first run: start from now, don't replay history
    $latest = array_reduce($F['items'] ?? [], fn($m, $i) => max($m, (string)($i['at'] ?? '')), $since);
    if ($items) {
        $byT = []; foreach ($items as $i) $byT[$i['t']][] = $i;
        $sent = 0;
        foreach (q("SELECT * FROM users WHERE alerts=1 AND data IS NOT NULL")->fetchAll() as $u) {
            $d = json_decode((string)$u['data'], true) ?: [];
            $watch = array_values((array)($d['watch'] ?? []));
            if (!is_pro($u)) $watch = array_slice($watch, 0, FREE_ALERTS);
            $hits = []; foreach ($watch as $t) foreach ($byT[$t] ?? [] as $i) $hits[] = $i;
            if (!$hits) continue;
            $rows = ''; $text = '';
            foreach ($hits as $i) {
                $verb = $i['kind'] === 'up' ? 'upgraded' : 'downgraded';
                $rows .= '<tr><td style="padding:8px 0;border-bottom:1px solid #eef1f6"><a href="' . esc($stockUrl($i['t'])) . '" style="color:#121826;font-weight:600;text-decoration:none">' . esc($i['t']) . '</a> <span style="color:#5f6b82">' . esc((string)$i['n']) . '</span></td>'
                       . '<td style="padding:8px 0;border-bottom:1px solid #eef1f6;text-align:right;color:' . ($i['kind'] === 'up' ? '#12805f' : '#b8432a') . '">' . $verb . ' to <b>' . esc($i['to']) . '</b><br><span style="color:#5f6b82;font-size:13px">from ' . esc($i['from']) . '</span></td></tr>';
                $text .= "{$i['t']} ($i[n]): $verb from {$i['from']} to {$i['to']}  " . $stockUrl($i['t']) . "\n";
            }
            $subj = count($hits) === 1 ? "{$hits[0]['t']} " . ($hits[0]['kind'] === 'up' ? 'upgraded' : 'downgraded') . " to {$hits[0]['to']}" : count($hits) . ' of your stocks changed rating';
            $unsub = unsub_link((int)$u['id'], 'alerts');
            $more = is_pro($u) ? '' : '<p style="color:#5f6b82;font-size:13px">Free accounts get alerts on the first ' . FREE_ALERTS . ' stocks in their watchlist. <a href="' . esc(site()) . '/pricing" style="color:#8a5f0e">Pro</a> covers every stock you follow.</p>';
            $html = email_html($subj, '<p style="margin:0 0 6px">Rating changes in your Keel watchlist:</p><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:15px">' . $rows . '</table>' . $more, $unsub);
            if (send_mail($u['email'], $subj, $html, "Rating changes in your Keel watchlist:\n\n$text\nUnsubscribe: $unsub\n" . cfg('mail.address', ''),
                ['List-Unsubscribe' => "<$unsub>", 'List-Unsubscribe-Post' => 'List-Unsubscribe=One-Click'])) $sent++;
        }
        log_line("alerts: " . count($items) . " rating changes, $sent emails");
    }
    if ($latest !== '') kv_set('alerts_at', $latest);
}

// ---------- Monday digest (free) and Pro briefing ----------
if ($only === 'digest' || ($only === 'all' && et()->format('N') === '1' && (int)et()->format('G') === 8)) {
    $week = et()->format('o-W');
    if ($only === 'digest' || kv_get('digest_week') !== $week) {
        kv_set('digest_week', $week);
        $F = jload('feeds.json') ?: ['items' => []];
        $from = gmdate('c', now() - 7 * 86400);
        $recent = array_filter($F['items'] ?? [], fn($i) => ($i['at'] ?? '') >= $from);
        $ups = array_values(array_filter($recent, fn($i) => $i['kind'] === 'up' && in_array($i['to'], ['Flagship', 'Steady'], true)));
        $downs = array_values(array_filter($recent, fn($i) => $i['kind'] === 'down' && in_array($i['from'], ['Flagship', 'Steady'], true)));
        usort($ups, fn($a, $b) => $cap($b['t']) <=> $cap($a['t'])); usort($downs, fn($a, $b) => $cap($b['t']) <=> $cap($a['t']));
        $list = function (array $xs, string $title) use ($stockUrl) {
            if (!$xs) return ['', ''];
            $h = '<h3 style="font-size:16px;margin:22px 0 6px">' . esc($title) . '</h3><table role="presentation" width="100%" style="font-size:15px">'; $t = "\n$title\n";
            foreach (array_slice($xs, 0, 8) as $i) {
                $h .= '<tr><td style="padding:6px 0;border-bottom:1px solid #eef1f6"><a href="' . esc($stockUrl($i['t'])) . '" style="color:#121826;font-weight:600;text-decoration:none">' . esc($i['t']) . '</a> <span style="color:#5f6b82">' . esc((string)$i['n']) . '</span></td><td style="padding:6px 0;border-bottom:1px solid #eef1f6;text-align:right">' . esc($i['from']) . ' → <b>' . esc($i['to']) . '</b></td></tr>';
                $t .= "- {$i['t']} ({$i['n']}): {$i['from']} -> {$i['to']}\n";
            }
            return [$h . '</table>', $t];
        };
        [$hu, $tu] = $list($ups, 'Upgraded to Flagship or Steady');
        [$hd, $td] = $list($downs, 'Lost a top rating');
        // Pro extras: funds piling in, and the largest insider purchases
        $FU = jload('funds.json'); $T = jload('today.json') ?: [];
        $fb = [];
        if ($FU) foreach ($FU['v'] as $t => $v) { if ($cap($t) < 2e9 || $v[0] < 100 || $v[1] < 20 || !$v[3]) continue; $c = ($v[2] / $v[3] - 1) * 100; if ($c >= 10 && $c <= 300 && $v[0] > $v[1]) $fb[] = [$t, $c, $v[0], $v[1]]; }
        usort($fb, fn($a, $b) => $cap($b[0]) <=> $cap($a[0]));
        $proH = ''; $proT = '';
        if ($fb) { $proH .= '<h3 style="font-size:16px;margin:22px 0 6px">Funds piling in</h3><table role="presentation" width="100%" style="font-size:15px">'; $proT .= "\nFunds piling in\n";
            foreach (array_slice($fb, 0, 8) as [$t, $c, $n, $n0]) { $proH .= '<tr><td style="padding:6px 0;border-bottom:1px solid #eef1f6"><a href="' . esc($stockUrl($t)) . '" style="color:#121826;font-weight:600;text-decoration:none">' . esc($t) . '</a> <span style="color:#5f6b82">' . esc($name($t)) . '</span></td><td style="padding:6px 0;border-bottom:1px solid #eef1f6;text-align:right">+' . round($c) . '% shares · ' . number_format($n) . ' funds</td></tr>'; $proT .= "- $t: +" . round($c) . "% shares held, $n funds\n"; }
            $proH .= '</table>'; }
        $ins = $T['insiders'] ?? []; usort($ins, fn($a, $b) => ($b['usd'] ?? 0) <=> ($a['usd'] ?? 0));
        if ($ins) { $proH .= '<h3 style="font-size:16px;margin:22px 0 6px">Biggest insider buys</h3><table role="presentation" width="100%" style="font-size:15px">'; $proT .= "\nBiggest insider buys\n";
            foreach (array_slice($ins, 0, 6) as $i) { $proH .= '<tr><td style="padding:6px 0;border-bottom:1px solid #eef1f6"><a href="' . esc($stockUrl($i['t'])) . '" style="color:#121826;font-weight:600;text-decoration:none">' . esc($i['t']) . '</a> <span style="color:#5f6b82">' . esc(implode(', ', array_slice($i['who'] ?? [], 0, 2))) . '</span></td><td style="padding:6px 0;border-bottom:1px solid #eef1f6;text-align:right">$' . number_format((float)$i['usd']) . '</td></tr>'; $proT .= "- {$i['t']}: $" . number_format((float)$i['usd']) . "\n"; }
            $proH .= '</table>'; }
        $sent = 0;
        foreach (q('SELECT * FROM users WHERE digest=1')->fetchAll() as $u) {
            $pro = is_pro($u);
            $subj = $pro ? 'Your Keel Pro briefing' : 'This week on Keel';
            $unsub = unsub_link((int)$u['id'], 'digest');
            $up = $pro ? '' : '<p style="margin:22px 0 0;color:#5f6b82;font-size:14px">Pro briefings add where funds are buying and the biggest insider purchases each week. <a href="' . esc(site()) . '/pricing" style="color:#8a5f0e">Try Pro free for 14 days</a>.</p>';
            $html = email_html($subj, '<p style="margin:0">The week\'s biggest rating changes among US stocks.</p>' . $hu . $hd . ($pro ? $proH : '') . $up . button(site() . '/app#today', 'Open Keel'), $unsub);
            $text = "The week's biggest rating changes among US stocks.\n$tu$td" . ($pro ? $proT : '') . "\n" . site() . "/app#today\n\nUnsubscribe: $unsub\n" . cfg('mail.address', '');
            if (send_mail($u['email'], $subj, $html, $text, ['List-Unsubscribe' => "<$unsub>", 'List-Unsubscribe-Post' => 'List-Unsubscribe=One-Click'])) $sent++;
        }
        log_line("digest: $sent emails");
    }
}

// ---------- trial-ending and yearly-renewal reminders ----------
if ($only === 'all' || $only === 'reminders') {
    $n = 0;
    foreach (q("SELECT * FROM users WHERE pro_until BETWEEN ? AND ? AND reminded <> pro_until AND (sub_status IS NULL OR sub_status NOT IN ('active','trialing','past_due'))", [now() + 2 * 86400, now() + 3 * 86400])->fetchAll() as $u) {
        $d = et((int)$u['pro_until'])->format('F j');
        $html = email_html('Your Keel Pro trial ends soon', "<p style=\"margin:0\">Your free Keel Pro ends on <b>$d</b>. To keep Pro, subscribe for \$9 a month or \$79 a year; billing starts only when your free time ends. If you do nothing, your account simply goes back to free and keeps your watchlist.</p>" . button(site() . '/app#account', 'Keep Pro'));
        if (send_mail($u['email'], 'Your Keel Pro trial ends ' . $d, $html, "Your free Keel Pro ends on $d. Keep Pro: " . site() . "/app#account\nIf you do nothing, your account goes back to free.\n\n" . cfg('mail.address', ''))) { q('UPDATE users SET reminded=? WHERE id=?', [(int)$u['pro_until'], (int)$u['id']]); $n++; }
    }
    foreach (q("SELECT * FROM users WHERE sub_interval='year' AND sub_status='active' AND cancel_at_end=0 AND period_end BETWEEN ? AND ? AND reminded <> period_end", [now() + 6 * 86400, now() + 7 * 86400])->fetchAll() as $u) {
        $d = et((int)$u['period_end'])->format('F j, Y');
        $html = email_html('Your Keel Pro renews soon', "<p style=\"margin:0\">Your yearly Keel Pro subscription renews on <b>$d</b> at your current price. Nothing to do if you'd like to keep it. To cancel or switch to monthly, use Manage billing in your account before then.</p>" . button(site() . '/app#account', 'Manage billing'));
        if (send_mail($u['email'], 'Keel Pro renews on ' . $d, $html, "Your yearly Keel Pro subscription renews on $d. Manage or cancel: " . site() . "/app#account\n\n" . cfg('mail.address', ''))) { q('UPDATE users SET reminded=? WHERE id=?', [(int)$u['period_end'], (int)$u['id']]); $n++; }
    }
    if ($n) log_line("reminders: $n emails");
}

// ---------- clean-up ----------
if ($only === 'all' || $only === 'clean') {
    $t = now();
    q('DELETE FROM tokens WHERE exp < ? OR (used > 0 AND used < ?)', [$t - 48 * 3600, $t - 86400]);
    q('DELETE FROM sessions WHERE exp < ?', [$t]);
    q('DELETE FROM rl WHERE exp < ?', [$t]);
    q('DELETE FROM used_ch WHERE exp < ?', [$t]);
    q('DELETE FROM events WHERE at < ?', [$t - 90 * 86400]);
}
