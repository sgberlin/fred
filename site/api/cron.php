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

// ---------- alerts: rating changes (everyone), and for Pro: price targets, insider buying, earnings tomorrow, new Flagships ----------
require __DIR__ . '/push.php';
$S = jload('scores.json') ?: [];
$SX = []; if ($S) { $ix = array_flip($S['fields']); foreach ($S['rows'] as $r) $SX[$r[$ix['t']]] = ['px' => $r[$ix['px']], 'n' => $r[$ix['n']], 'e' => $r[$ix['e']] ?? null, 'sc' => $r[$ix['score']]]; }
function rating_of($sc): string { global $S; foreach ($S['labels'] ?? [] as [$r, $c]) if ($sc >= $c) return $r; return 'Rough'; }
// the Monday section on someone's own holdings (saved from the portfolio check-up)
function holdings_section(array $d, array $recent): array {
    global $SX, $stockUrl;
    $rows = []; $tot = 0;
    foreach ((array)($d['holdings'] ?? []) as $h) { $t = $h['t'] ?? ''; if (!isset($SX[$t])) continue;
        $v = isset($h['q']) ? $h['q'] * $SX[$t]['px'] : ($h['w'] ?? 1); if ($v <= 0) continue; $rows[] = [$t, $v]; $tot += $v; }
    if (!$rows || $tot <= 0) return ['', ''];
    usort($rows, fn($a, $b) => $b[1] <=> $a[1]);
    $avg = 0; $good = 0; $weak = 0;
    foreach ($rows as [$t, $v]) { $sc = $SX[$t]['sc']; $r = rating_of($sc); $avg += $sc * $v / $tot;
        if (in_array($r, ['Flagship', 'Steady', 'Sound'], true)) $good += $v / $tot; if (in_array($r, ['Choppy', 'Rough'], true)) $weak += $v / $tot; }
    $chg = []; foreach ($recent as $i) foreach ($rows as [$t]) if ($i['t'] === $t) $chg[] = $i;
    $html = '<h3 style="font-size:16px;margin:22px 0 6px">Your portfolio</h3><p style="margin:0;color:#3a4356">Weighted Keel Score <b>' . round($avg, 1) . '</b> · <b>' . round($good * 100) . '%</b> in Sound or better · <b>' . round($weak * 100) . '%</b> in Choppy or Rough.</p>';
    $text = "
Your portfolio
Weighted Keel Score " . round($avg, 1) . ", " . round($good * 100) . "% in Sound or better, " . round($weak * 100) . "% in Choppy or Rough.
";
    if ($chg) { $html .= '<ul style="margin:8px 0 0;padding-left:18px;color:#3a4356">'; foreach ($chg as $i) { $html .= '<li><a href="' . esc($stockUrl($i['t'])) . '" style="color:#121826;font-weight:600">' . esc($i['t']) . '</a> ' . esc($i['from']) . ' → <b>' . esc($i['to']) . '</b></li>'; $text .= "- {$i['t']}: {$i['from']} -> {$i['to']}
"; } $html .= '</ul>'; }
    else { $html .= '<p style="margin:6px 0 0;color:#5f6b82;font-size:14px">No rating changes in your holdings this week.</p>'; $text .= "No rating changes in your holdings this week.
"; }
    return [$html, $text];
}
function notify_user(array $u, array $hits): bool {
    // $hits: [ticker, name, line, color] ; one email and one push per person per run
    global $stockUrl;
    if (!$hits) return false;
    $rows = ''; $text = '';
    foreach ($hits as [$t, $n, $line, $col]) {
        $rows .= '<tr><td style="padding:8px 0;border-bottom:1px solid #eef1f6"><a href="' . esc($stockUrl($t)) . '" style="color:#121826;font-weight:600;text-decoration:none">' . esc($t) . '</a> <span style="color:#5f6b82">' . esc((string)$n) . '</span></td>'
               . '<td style="padding:8px 0;border-bottom:1px solid #eef1f6;text-align:right;color:' . $col . '">' . $line . '</td></tr>';
        $text .= "$t ($n): " . strip_tags($line) . "  " . $stockUrl($t) . "\n";
    }
    $first = strip_tags($hits[0][2]);
    $subj = count($hits) === 1 ? "{$hits[0][0]}: $first" : count($hits) . ' updates on stocks you follow';
    $sent = false;
    if ((int)$u['alerts']) {
        $unsub = unsub_link((int)$u['id'], 'alerts');
        $more = is_pro($u) ? '' : '<p style="color:#5f6b82;font-size:13px">Free accounts get rating alerts on the first ' . FREE_ALERTS . ' stocks in their watchlist. <a href="' . esc(site()) . '/pricing" style="color:#8a5f0e">Pro</a> adds every stock, price targets, insider buying and earnings reminders.</p>';
        $html = email_html($subj, '<p style="margin:0 0 6px">News on stocks you follow:</p><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:15px">' . $rows . '</table>' . $more, $unsub);
        $sent = send_mail($u['email'], $subj, $html, "News on stocks you follow:\n\n$text\nUnsubscribe: $unsub\n" . cfg('mail.address', ''),
            ['List-Unsubscribe' => "<$unsub>", 'List-Unsubscribe-Post' => 'List-Unsubscribe=One-Click']);
    }
    $body = count($hits) === 1 ? $first : implode(' · ', array_map(fn($h) => $h[0] . ' ' . strip_tags($h[2]), array_slice($hits, 0, 4)));
    $url = count($hits) === 1 ? site() . '/app?s=' . rawurlencode($hits[0][0]) : site() . '/app#watchlist';
    return push_user((int)$u['id'], count($hits) === 1 ? $hits[0][0] . ' · Keel' : 'Keel: ' . count($hits) . ' updates', mb_substr($body, 0, 180), $url, 'alerts') > 0 || $sent;
}
if ($only === 'all' || $only === 'alerts') {
    $F = jload('feeds.json') ?: ['items' => []];
    $since = (string)kv_get('alerts_at', '');
    $items = $since === '' ? [] : array_values(array_filter($F['items'] ?? [], fn($i) => ($i['at'] ?? '') > $since));   // first run: start from now
    $latest = array_reduce($F['items'] ?? [], fn($m, $i) => max($m, (string)($i['at'] ?? '')), $since);
    $byT = []; foreach ($items as $i) $byT[$i['t']][] = $i;
    $newFlag = array_values(array_filter($items, fn($i) => $i['kind'] === 'up' && $i['to'] === 'Flagship'));
    usort($newFlag, fn($a, $b) => $cap($b['t']) <=> $cap($a['t']));
    // insider purchases not seen before
    $T = jload('today.json') ?: [];
    $seen = kv_get('ins_seen', null); $firstIns = $seen === null; $seen = $seen ?: [];
    $newIns = [];
    foreach ($T['insiders'] ?? [] as $x) { $k = $x['t'] . '|' . ($x['last'] ?? '') . '|' . round((float)($x['usd'] ?? 0)); if (!in_array($k, $seen, true)) { $seen[] = $k; if (!$firstIns) $newIns[$x['t']] = $x; } }
    kv_set('ins_seen', array_slice($seen, -3000));
    // earnings reminders once a day, after 5pm New York, for the next trading day
    $earnDay = null; $nowEt = et();
    if ((int)$nowEt->format('G') >= 17 && kv_get('earn_day') !== $nowEt->format('Y-m-d')) {
        kv_set('earn_day', $nowEt->format('Y-m-d'));
        $earnDay = $S['market']['next'] ?? null;
        if ($earnDay && $earnDay <= $nowEt->format('Y-m-d')) $earnDay = null;
    }
    $sent = 0;
    foreach (q('SELECT * FROM users WHERE data IS NOT NULL OR alerts=1')->fetchAll() as $u) {
        $d = json_decode((string)$u['data'], true) ?: [];
        $pro = is_pro($u); $kinds = (array)($d['kinds'] ?? []);
        $watchAll = array_values((array)($d['watch'] ?? []));
        $watch = $pro ? $watchAll : array_slice($watchAll, 0, FREE_ALERTS);
        $hits = [];
        foreach ($watch as $t) foreach ($byT[$t] ?? [] as $i)
            $hits[] = [$t, $i['n'], ($i['kind'] === 'up' ? 'upgraded' : 'downgraded') . ' to <b>' . esc($i['to']) . '</b> from ' . esc($i['from']), $i['kind'] === 'up' ? '#12805f' : '#b8432a'];
        if ($pro) {
            $targets = (array)($d['targets'] ?? []); $changed = false;
            foreach ($targets as $t => $tg) {
                $px = $SX[$t]['px'] ?? null; if (!$px) continue;
                if (!empty($tg['a']) && $px >= $tg['a']) { $hits[] = [$t, $SX[$t]['n'], 'rose to <b>$' . number_format((float)$px, 2) . '</b>, above your $' . number_format((float)$tg['a'], 2), '#12805f']; $targets[$t]['a'] = null; $changed = true; }
                if (!empty($tg['b']) && $px <= $tg['b']) { $hits[] = [$t, $SX[$t]['n'], 'fell to <b>$' . number_format((float)$px, 2) . '</b>, below your $' . number_format((float)$tg['b'], 2), '#b8432a']; $targets[$t]['b'] = null; $changed = true; }
                if (empty($targets[$t]['a']) && empty($targets[$t]['b'])) unset($targets[$t]);
            }
            if ($changed) { $d['targets'] = (object)$targets; q('UPDATE users SET data=?, data_updated=? WHERE id=?', [json_encode($d), now(), (int)$u['id']]); }
            if (!empty($kinds['insider'])) foreach ($watchAll as $t) if (isset($newIns[$t])) { $x = $newIns[$t];
                $hits[] = [$t, $SX[$t]['n'] ?? $t, 'insider bought <b>$' . number_format((float)$x['usd']) . '</b>' . (!empty($x['who'][0]) ? ' · ' . esc((string)$x['who'][0]) : ''), '#12805f']; }
            if (!empty($kinds['earnings']) && $earnDay) foreach ($watchAll as $t) { $e = $SX[$t]['e'] ?? null;
                if ($e && ($e[0] ?? '') === $earnDay) $hits[] = [$t, $SX[$t]['n'], 'reports earnings ' . (et(strtotime($earnDay . 'T12:00:00Z'))->format('l')) . (!empty($e[1]) ? ' ' . esc((string)$e[1]) : ''), '#5f6b82']; }
            if (!empty($kinds['flagship'])) foreach (array_slice($newFlag, 0, 5) as $i) if (!in_array($i['t'], $watchAll, true))
                $hits[] = [$i['t'], $i['n'], 'became <b>Flagship</b> (top 2%) from ' . esc($i['from']), '#8a5f0e'];
        }
        if ($hits && notify_user($u, $hits)) $sent++;
    }
    if ($items || $newIns || $earnDay) log_line('alerts: ' . count($items) . ' rating changes, ' . count($newIns) . " insider buys, $sent people notified");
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
            [$ph, $pt] = holdings_section(json_decode((string)$u['data'], true) ?: [], array_values($recent));
            $html = email_html($subj, '<p style="margin:0">The week\'s biggest rating changes among US stocks.</p>' . $ph . $hu . $hd . ($pro ? $proH : '') . $up . button(site() . '/app#today', 'Open Keel'), $unsub);
            $text = "The week's biggest rating changes among US stocks.\n$pt$tu$td" . ($pro ? $proT : '') . "\n" . site() . "/app#today\n\nUnsubscribe: $unsub\n" . cfg('mail.address', '');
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
