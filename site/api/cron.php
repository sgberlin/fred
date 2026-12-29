<?php
// Keel scheduled work. Run hourly from Hostinger's cron:  php /home/<user>/public_html/api/cron.php
// Sends rating alerts, the Monday digest and Pro briefing, trial and renewal reminders, and clears out old records.
declare(strict_types=1);
if (PHP_SAPI !== 'cli') { http_response_code(404); exit; }
require __DIR__ . '/lib.php';

$SITE_DIR = getenv('KEEL_SITE_DIR') ?: dirname(__DIR__);
function jload(string $f) { global $SITE_DIR; $p = "$SITE_DIR/$f"; return is_file($p) ? json_decode((string)file_get_contents($p), true) : null; }
function log_line(string $m): void { echo gmdate('c') . " $m\n"; }
$only = $argv[1] ?? 'all';   // tests can run one part: rebuild | alerts | digest | reminders | clean
// first, so that a problem further down can't silence it; tests pass a time: cron.php rebuild 2027-01-05T10:00:00-05:00
if ($only === 'all' || $only === 'rebuild') {
    try { log_line('rebuild: ' . rebuild_check($SITE_DIR, $only === 'rebuild' && isset($argv[2]) ? (int)strtotime($argv[2]) : 0)); }
    catch (Throwable $e) { error_log('keel rebuild check: ' . $e->getMessage()); }
}
$H = jload('home.json') ?: [];
$cap = fn($t) => $H['v'][$t][9] ?? 0;
$name = fn($t) => $H['v'][$t][0] ?? $t;
$stockUrl = fn($t) => site() . '/stocks/' . rawurlencode($t) . '/';

// ---------- alerts: rating changes (everyone), and for Pro: price targets, insider buying, earnings tomorrow, new Flagships ----------
require __DIR__ . '/push.php';
$S = jload('scores.json') ?: [];
// for sizing holdings only: the previous session's price, else the SEC's older close
$PXR = jload('recent.json')['v'] ?? []; $PXD = jload('delayed.json')['v'] ?? [];
$SX = []; if ($S) { $ix = array_flip($S['fields']); foreach ($S['rows'] as $r) $SX[$r[$ix['t']]] = ['px' => $r[$ix['px']], 'n' => $r[$ix['n']], 'e' => $r[$ix['e']] ?? null, 'sc' => $r[$ix['score']]]; }
// saved screens (Pro): run a screen the way the app does, from screenfacts.json (stats.py)
$SF = jload('screenfacts.json') ?: [];
function screen_matches(string $q): ?array {
    global $SF;
    if (empty($SF['v'])) return null;
    parse_str((string)parse_url($q, PHP_URL_QUERY), $p);
    $sizes = ['mega' => [2e11, INF], 'large' => [1e10, 2e11], 'mid' => [2e9, 1e10], 'small' => [3e8, 2e9], 'micro' => [0, 3e8]];
    $ratings = ['Flagship', 'Steady', 'Sound', 'Fair', 'Choppy', 'Rough'];
    $gq = ['v' => 0, 'g' => 1, 'p' => 2, 'h' => 3, 'm' => 4];
    $flagBit = array_flip($SF['flags'] ?? []);
    $need = 0; foreach (array_filter(explode(',', (string)($p['only'] ?? ''))) as $f) { if (!isset($flagBit[$f])) return null; $need |= 1 << $flagBit[$f]; }
    $minR = isset($p['r']) ? array_search($p['r'], $ratings, true) : false;
    $out = [];
    foreach ($SF['v'] as $t => [$sec, $cap, $rating, $trend, $grades, $bits, $styles]) {
        if (!empty($p['sec']) && $sec !== $p['sec']) continue;
        if (!empty($p['size']) && isset($sizes[$p['size']]) && !($cap >= $sizes[$p['size']][0] && $cap < $sizes[$p['size']][1])) continue;
        if ($minR !== false && array_search($rating, $ratings, true) > $minR) continue;
        if (!empty($p['trend']) && $trend !== $p['trend']) continue;
        if (!empty($p['style']) && !in_array($p['style'], (array)$styles, true)) continue;
        if (($bits & $need) !== $need) continue;
        $okG = true; foreach (str_split((string)($p['g'] ?? '')) as $k) if ($k !== '' && (!isset($gq[$k]) || strpos('AB', $grades[$gq[$k]] ?? '-') === false)) { $okG = false; break; }
        if ($okG) $out[] = $t;
    }
    return $out;
}
// new matches for one saved screen since the last run; the first run only notes who is in it
function screen_new(int $uid, string $q): array {
    $now = screen_matches($q); if ($now === null) return [];
    $k = 'scr|' . $uid . '|' . substr(hash('sha256', $q), 0, 16);
    $prev = kv_get($k, null);
    kv_set($k, $now);
    if ($prev === null) return [];
    return array_values(array_diff($now, (array)$prev));
}
function rating_of($sc): string { global $S; foreach ($S['labels'] ?? [] as [$r, $c]) if ($sc >= $c) return $r; return 'Rough'; }
// the Monday section on someone's own holdings (saved from the portfolio check-up):
// weighted Keel Score now, a week ago and next to the S&P 500's, the rating mix, and changes in the holdings
function holdings_section(array $d, array $recent, array $ctx): array {
    global $SX, $stockUrl, $PXR, $PXD;
    $rows = []; $tot = 0;
    foreach ((array)($d['holdings'] ?? []) as $h) { $t = $h['t'] ?? ''; if (!isset($SX[$t])) continue;
        $v = isset($h['q']) ? $h['q'] * (float)($SX[$t]['px'] ?? $PXR[$t][0] ?? $PXD[$t][0] ?? 0) : ($h['w'] ?? 1); if ($v <= 0) continue; $rows[] = [$t, $v]; $tot += $v; }
    if (!$rows || $tot <= 0) return ['', '', null];
    usort($rows, fn($a, $b) => $b[1] <=> $a[1]);
    $avg = 0; $good = 0; $weak = 0; $prev = 0; $prevW = 0;
    foreach ($rows as [$t, $v]) { $sc = $SX[$t]['sc']; $r = rating_of($sc); $avg += $sc * $v / $tot;
        if (in_array($r, ['Flagship', 'Steady', 'Sound'], true)) $good += $v / $tot; if (in_array($r, ['Choppy', 'Rough'], true)) $weak += $v / $tot;
        $old = $ctx['scoreAgo']($t); if ($old !== null) { $prev += $old * $v; $prevW += $v; } }
    $avg = round($avg, 1); $before = $prevW > 0 && $prevW >= 0.8 * $tot ? round($prev / $prevW, 1) : null;
    $spy = $ctx['spyScore'];
    $chg = []; foreach ($recent as $i) foreach ($rows as [$t]) if ($i['t'] === $t) $chg[] = $i;
    $cells = [['' . $avg, 'Your weighted Keel Score']];
    if ($before !== null) { $dd = round($avg - $before, 1); $cells[] = [($dd > 0 ? '+' : ($dd < 0 ? '−' : '')) . abs($dd), 'Change since ' . $ctx['agoDate'] . ' (was ' . $before . ')']; }
    if ($spy !== null) $cells[] = ['' . $spy, 'S&P 500 for comparison'];
    $html = email_h2('Your portfolio', count($rows) . ' holdings saved in your portfolio check-up') . email_summary($cells)
        . '<p class="soft" style="margin:10px 0 0;color:#3a4356"><b class="num">' . round($good * 100) . '%</b> of it is rated Sound or better and <b class="num">' . round($weak * 100) . '%</b> Choppy or Rough.</p>';
    $text = "\nYOUR PORTFOLIO\nWeighted Keel Score $avg" . ($before !== null ? " (" . $ctx['agoDate'] . ": $before)" : '') . ($spy !== null ? "; S&P 500: $spy" : '')
        . "\n" . round($good * 100) . "% rated Sound or better, " . round($weak * 100) . "% Choppy or Rough.\n";
    if ($chg) {
        $html .= email_rows(array_map(fn($i) => [email_stock($i['t'], (string)$SX[$i['t']]['n'], $stockUrl($i['t'])), esc($i['from']) . ' → <b class="' . ($i['kind'] === 'up' ? 'up' : 'down') . '" style="color:' . ($i['kind'] === 'up' ? '#12805f' : '#b8432a') . '">' . esc($i['to']) . '</b>'], $chg));
        foreach ($chg as $i) $text .= "- {$i['t']}: {$i['from']} -> {$i['to']}\n";
    } else { $html .= '<p class="mut" style="margin:8px 0 0;font-size:14px;color:#5f6b82">No rating changes in your holdings this week.</p>'; $text .= "No rating changes in your holdings this week.\n"; }
    return [$html, $text, $avg];
}
function notify_user(array $u, array $hits): bool {
    // $hits: [ticker, name, line, color] ; one email and one push per person per run
    global $stockUrl;
    if (!$hits) return false;
    $rows = []; $text = '';
    foreach ($hits as [$t, $n, $line, $col]) {
        $cls = $col === '#12805f' ? 'up' : ($col === '#b8432a' ? 'down' : ($col === '#8a5f0e' ? 'brand' : 'soft'));
        $rows[] = [email_stock($t, (string)$n, $stockUrl($t)), '<span class="' . $cls . '" style="color:' . $col . '">' . $line . '</span>'];
        $text .= "$t ($n): " . strip_tags($line) . "\n  " . $stockUrl($t) . "\n";
    }
    $first = strip_tags($hits[0][2]);
    $subj = count($hits) === 1 ? "{$hits[0][0]}: $first" : count($hits) . ' updates on stocks you follow';
    $sent = false;
    if ((int)$u['alerts']) {
        $unsub = unsub_link((int)$u['id'], 'alerts');
        $more = is_pro($u) ? '' : email_note('Free accounts get rating alerts on the first ' . FREE_ALERTS . ' stocks in their watchlist. <a href="' . esc(site()) . '/pricing" class="brand" style="color:#8a5f0e;text-decoration:none">Keel Pro</a> covers every stock and adds price targets, insider buying and earnings reminders.');
        $when = et()->format('D, M j, g:i A') . ' ET';
        $html = email_html($subj, email_rows($rows) . button(site() . '/app#watchlist', 'Open your watchlist') . $more, $unsub,
            ['pre' => count($hits) === 1 ? $hits[0][0] . ' ' . $first : implode(' · ', array_map(fn($h) => $h[0] . ' ' . strip_tags($h[2]), array_slice($hits, 0, 4))),
             'kicker' => $when, 'h1' => count($hits) === 1 ? 'An update on ' . $hits[0][0] : count($hits) . ' updates on stocks you follow',
             'why' => 'You get these because you follow these stocks on Keel and rating alerts are on.', 'settings' => true]);
        $sent = send_mail($u['email'], $subj, $html, "KEEL · $when\n\n$text\nYour watchlist: " . site() . "/app#watchlist\nEmail settings: " . site() . "/app#account\nUnsubscribe: $unsub\n\n" . cfg('mail.address', ''),
            ['List-Unsubscribe' => "<$unsub>", 'List-Unsubscribe-Post' => 'List-Unsubscribe=One-Click']);
    }
    $pushed = push_user((int)$u['id'], count($hits) === 1 ? $hits[0][0] . ' · Keel' : 'Keel: ' . count($hits) . ' updates',
        mb_substr(count($hits) === 1 ? $first : implode(' · ', array_map(fn($h) => $h[0] . ' ' . strip_tags($h[2]), array_slice($hits, 0, 4))), 0, 180),
        count($hits) === 1 ? site() . '/app?s=' . rawurlencode($hits[0][0]) : site() . '/app#watchlist', 'alerts') > 0;
    // the account's alert history (Account > Recent alerts): what was sent, kept 90 days
    if ($sent || $pushed) foreach ($hits as [$t, $n, $line]) q('INSERT INTO alert_log (user_id, at, t, line) VALUES (?, ?, ?, ?)', [(int)$u['id'], now(), substr((string)$t, 0, 12), mb_substr(html_entity_decode(strip_tags((string)$line), ENT_QUOTES), 0, 300)]);
    return $pushed || $sent;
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
    $PX = (jload('prox.json') ?: [])['v'] ?? [];
    foreach (q('SELECT * FROM users WHERE data IS NOT NULL OR alerts=1')->fetchAll() as $u) {
        $d = json_decode((string)$u['data'], true) ?: [];
        $pro = is_pro($u); $kinds = (array)($d['kinds'] ?? []);
        $watchAll = array_values((array)($d['watch'] ?? []));
        $watch = $pro ? $watchAll : array_slice($watchAll, 0, FREE_ALERTS);
        $hits = [];
        foreach ($watch as $t) foreach ($byT[$t] ?? [] as $i)
            $hits[] = [$t, $i['n'], ($i['kind'] === 'up' ? 'upgraded' : 'downgraded') . ' to <b>' . esc($i['to']) . '</b> from ' . esc($i['from']) . (!empty($i['why']) ? '<br><span style="font-size:13px;color:#5f6b82" class="mut">Why: ' . esc(implode('; ', (array)$i['why'])) . '</span>' : ''), $i['kind'] === 'up' ? '#12805f' : '#b8432a'];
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
                if ($e && ($e[0] ?? '') === $earnDay) $hits[] = [$t, $SX[$t]['n'], (!empty($e[2]) ? 'is expected to report earnings ' : 'reports earnings ') . (et(strtotime($earnDay . 'T12:00:00Z'))->format('l')) . (!empty($e[1]) ? ' ' . esc((string)$e[1]) : '') . (!empty($e[2]) ? ' (estimated from last year\'s date)' : ''), '#5f6b82']; }
            if (!empty($kinds['flagship'])) foreach (array_slice($newFlag, 0, 5) as $i) if (!in_array($i['t'], $watchAll, true))
                $hits[] = [$i['t'], $i['n'], 'became <b>Flagship</b> (top 2%) from ' . esc($i['from']), '#8a5f0e'];
            // about to change rating (prox.py): newly within 1 point or a 2% price move of a new rating; on unless turned off
            if (($kinds['near'] ?? true) && $PX) {
                $key = 'near|' . (int)$u['id']; $base = kv_get($key, null) === null; $was = kv_get($key, []) ?: []; $now = [];
                foreach ($watchAll as $t) { $p = $PX[$t] ?? null; if (!$p) continue;
                    [$need, $nxt, $spare, $lower, $upp, $dnp] = $p;
                    if ($nxt && ($need === 1 || ($upp !== null && $upp <= 2))) { $k = "$t|up|$nxt"; $now[] = $k;
                        if (!$base && !in_array($k, $was, true)) $hits[] = [$t, $SX[$t]['n'] ?? $t, 'is close to <b>' . esc($nxt) . '</b>: ' . ($need === 1 ? '1 point away' : "$need points away") . ($upp !== null ? ', or a ' . $upp . '% rise' : ''), '#12805f']; }
                    if ($lower && ($spare === 0 || ($dnp !== null && $dnp <= 2))) { $k = "$t|down|$lower"; $now[] = $k;
                        if (!$base && !in_array($k, $was, true)) $hits[] = [$t, $SX[$t]['n'] ?? $t, 'is close to dropping to <b>' . esc($lower) . '</b>' . ($dnp !== null ? ': a ' . $dnp . '% fall would do it' : ': losing 1 point would do it'), '#b8432a']; }
                }
                if ($base || $now !== $was) kv_set($key, $now);   // the first run only records where things stand
            }
            foreach ((array)($d['screens'] ?? []) as $scr) if (!empty($scr['a'])) {
                $new = screen_new((int)$u['id'], (string)$scr['q']);
                usort($new, fn($a, $b) => $cap($b) <=> $cap($a));
                foreach (array_slice($new, 0, 8) as $t) $hits[] = [$t, $SX[$t]['n'] ?? $t, 'now matches your screen <b>' . esc((string)$scr['n']) . '</b>', '#8a5f0e'];
            }
        }
        if ($hits && notify_user($u, $hits)) $sent++;
    }
    if ($items || $newIns || $earnDay) log_line('alerts: ' . count($items) . ' rating changes, ' . count($newIns) . " insider buys, $sent people notified");
    if ($latest !== '') kv_set('alerts_at', $latest);
}

// ---------- the day Pro opens: one email to everyone who asked to hear (kv prowait|<id>) ----------
if (($only === 'all' || $only === 'opening') && pro_announced() && !kv_get('pro_open_mailed')) {
    kv_set('pro_open_mailed', now());   // first, so a slow run can never send it twice
    $pic = jload('og/email-pro.json') ?: []; $n = 0;
    foreach (q("SELECT k FROM kv WHERE k LIKE 'prowait|%'")->fetchAll() as $row) {
        $u = one('SELECT * FROM users WHERE id=?', [(int)substr((string)$row['k'], 8)]);
        if (!$u || in_array($u['sub_status'] ?? '', ['active', 'trialing', 'past_due'], true)) continue;
        [$h, $t] = pro_pitch($u, $pic, true);
        $until = founding_for($u) && founding_until() ? ' · founding price until ' . (new DateTime(founding_until()))->format('F j') : '';
        $subj = 'Keel Pro is open' . $until;
        $html = email_html($subj, '<p class="soft" style="margin:0;color:#3a4356">You asked to hear the day Keel Pro opened. It\'s open.</p>' . $h, null,
            ['pre' => 'Keel Pro is open' . $until, 'h1' => 'Keel Pro is open', 'why' => 'You get this one email because you asked to hear when Keel Pro opened.']);
        if (send_mail($u['email'], $subj, $html, "You asked to hear the day Keel Pro opened. It's open.\n$t\n" . cfg('mail.address', ''))) $n++;
    }
    log_line("opening: $n emails");
}

// ---------- Monday digest (free) and Pro briefing ----------
// 9am New York on Mondays, after the 8:07 rebuild has added Friday's close. Every number says which dates it covers.
if ($only === 'digest' || ($only === 'all' && et()->format('N') === '1' && (int)et()->format('G') === 9)) {
    $week = et()->format('o-W');
    if ($only === 'digest' || kv_get('digest_week') !== $week) {
        kv_set('digest_week', $week);
        $pct = fn(?float $x, int $dp = 1) => $x === null ? '–' : ($x > 0 ? '+' : ($x < 0 ? '−' : '')) . number_format(abs($x), $dp) . '%';
        $fmtD = fn(string $d, string $f) => (new DateTime($d . 'T12:00:00Z'))->format($f);
        // the trading week that just ended, from the public results (results.json): the S&P 500 (SPY) and Keel's top 10%,
        // from the last close before that week to its last close. Left out if there are no results for the past week.
        $R = jload('results.json') ?: []; $ser = array_values($R['series'] ?? []); $n = count($ser); $gi = array_flip($R['groups'] ?? []);
        $wkFrom = $wkTo = $spyWeek = $topWeek = $trWeek = null; $weekLabel = et(now() - 7 * 86400)->format('M j') . '–' . et(now() - 86400)->format('M j, Y');
        if ($n > 1 && isset($gi['spy'], $gi['top']) && $ser[$n - 1][0] >= et(now() - 8 * 86400)->format('Y-m-d')) {
            $end = $ser[$n - 1]; $monday = (new DateTime($end[0] . 'T12:00:00Z'))->modify('monday this week')->format('Y-m-d');
            $start = $ser[0]; foreach ($ser as $row) if ($row[0] < $monday) $start = $row;
            if ($start[0] < $end[0]) {
                $grow = fn(string $g) => ((1 + $end[$gi[$g] + 1] / 100) / (1 + $start[$gi[$g] + 1] / 100) - 1) * 100;
                $spyWeek = $grow('spy'); $topWeek = $grow('top'); $trWeek = $topWeek - $spyWeek; $wkFrom = $start[0]; $wkTo = $end[0];
                $a = max($monday, $ser[0][0]);
                $weekLabel = $a === $wkTo ? $fmtD($wkTo, 'M j, Y') : ($fmtD($a, 'M') === $fmtD($wkTo, 'M') ? $fmtD($a, 'M j') . '–' . $fmtD($wkTo, 'j, Y') : $fmtD($a, 'M j') . ' – ' . $fmtD($wkTo, 'M j, Y'));
            }
        }
        // score a week ago, for the portfolio comparison; the S&P 500's score from its holdings
        $SHs = jload('scorehist.json') ?: []; $shD = $SHs['dates'] ?? []; $j0 = max(0, count($shD) - 6);
        $ctx = ['scoreAgo' => fn($t) => count($shD) > 1 ? ($SHs['s'][$t][$j0] ?? null) : null, 'agoDate' => count($shD) > 1 ? $fmtD($shD[$j0], 'M j') : null,
                'spyScore' => (jload('etfs.json')['v']['SPY']['score'] ?? null)];
        // rating changes over the last 7 days
        $F = jload('feeds.json') ?: ['items' => []];
        $from = gmdate('c', now() - 7 * 86400);
        $recent = array_values(array_filter($F['items'] ?? [], fn($i) => ($i['at'] ?? '') >= $from));
        $nUp = count(array_filter($recent, fn($i) => $i['kind'] === 'up')); $nDown = count($recent) - $nUp;
        $moves = $nUp . ' upgrade' . ($nUp === 1 ? '' : 's') . ', ' . $nDown . ' downgrade' . ($nDown === 1 ? '' : 's');
        $ups = array_values(array_filter($recent, fn($i) => $i['kind'] === 'up' && in_array($i['to'], ['Flagship', 'Steady'], true)));
        $downs = array_values(array_filter($recent, fn($i) => $i['kind'] === 'down' && in_array($i['from'], ['Flagship', 'Steady'], true)));
        usort($ups, fn($a, $b) => (($b['to'] === 'Flagship') <=> ($a['to'] === 'Flagship')) ?: ($cap($b['t']) <=> $cap($a['t'])));
        usort($downs, fn($a, $b) => (($b['from'] === 'Flagship') <=> ($a['from'] === 'Flagship')) ?: ($cap($b['t']) <=> $cap($a['t'])));
        $list = function (array $xs, string $title, string $sub) use ($stockUrl, $name) {
            if (!$xs) return ['', ''];
            $xs = array_slice($xs, 0, 8); $t = "\n" . strtoupper($title) . "\n";
            $rows = array_map(function ($i) use ($stockUrl, $name) {
                $up = $i['kind'] === 'up';
                return [email_stock($i['t'], (string)($i['n'] ?? $name($i['t'])), $stockUrl($i['t'])), esc($i['from']) . ' → <b class="' . ($up ? 'up' : 'down') . '" style="color:' . ($up ? '#12805f' : '#b8432a') . '">' . esc($i['to']) . '</b>'];
            }, $xs);
            foreach ($xs as $i) $t .= "- {$i['t']} (" . trim(preg_replace('/\s+/', ' ', (string)$i['n'])) . "): {$i['from']} -> {$i['to']}\n";
            return [email_h2($title, $sub) . email_rows($rows), $t];
        };
        [$hu, $tu] = $list($ups, 'Upgraded to Flagship or Steady', 'Flagship is the top 2% of US stocks by Keel Score, Steady the next 8%. Largest companies first.');
        [$hd, $td] = $list($downs, 'Lost a top rating', 'Stocks that fell out of Flagship or Steady.');
        // Pro: funds piling in (quarterly SEC 13F filings) and the largest insider purchases of the last two weeks
        $FU = jload('funds.json'); $proH = ''; $proT = '';
        $fb = [];
        if ($FU) foreach ($FU['v'] as $t => $v) { if ($cap($t) < 2e9 || $v[0] < 100 || $v[1] < 20 || !$v[3]) continue; $c = ($v[2] / $v[3] - 1) * 100; if ($c >= 10 && $c <= 300 && $v[0] > $v[1]) $fb[] = [$t, $c, $v[0]]; }
        usort($fb, fn($a, $b) => $cap($b[0]) <=> $cap($a[0]));
        if ($fb) { $q = !empty($FU['asOf']) ? $fmtD($FU['asOf'], 'F j, Y') : '';
            $proH .= email_h2('Funds piling in', 'Large companies whose shares held by funds rose at least 10% in the quarter ended ' . $q . ' (SEC 13F filings).')
                . email_rows(array_map(fn($x) => [email_stock($x[0], $name($x[0]), $stockUrl($x[0])), '<span class="up" style="color:#12805f">' . $pct($x[1], 0) . '</span> <span class="mut" style="color:#5f6b82">· ' . number_format($x[2]) . ' funds</span>'], array_slice($fb, 0, 6)));
            $proT .= "\nFUNDS PILING IN (quarter ended $q)\n"; foreach (array_slice($fb, 0, 6) as $x) $proT .= "- {$x[0]}: " . $pct($x[1], 0) . " shares held by funds, {$x[2]} funds\n"; }
        $IN = jload('insiders.json') ?: []; $today = et()->format('Y-m-d'); $cut = et(now() - 14 * 86400)->format('Y-m-d'); $agg = [];
        foreach ($IN['buys'] ?? [] as $x) { [$t, $d, , $role, $sh, $px] = $x + [null, null, null, '', 0, 0];
            if (!$t || !isset($SX[$t]) || $d < $cut || $d > $today) continue;   // only stocks Keel rates; a date in the future is a filing typo
            $agg[$t]['usd'] = ($agg[$t]['usd'] ?? 0) + $sh * $px; $agg[$t]['n'] = ($agg[$t]['n'] ?? 0) + 1;
            $role = trim(preg_replace('/\bSEE REMARKS\b/i', '', (string)$role)); if ($role !== '') $agg[$t]['roles'][$role] = true; }
        $agg = array_filter($agg, fn($a) => $a['usd'] >= 100000); uasort($agg, fn($a, $b) => $b['usd'] <=> $a['usd']);
        if ($agg) { $span = $fmtD($cut, 'M j') . ' – ' . et()->format('M j');
            $proH .= email_h2('Largest insider purchases', "Officers, directors and major owners buying their company's shares on the open market, $span. Purchases of \$100,000 or more.")
                . email_rows(array_map(fn($t, $a) => [email_stock($t, (string)($SX[$t]['n'] ?? $name($t)), $stockUrl($t)) . '<br><span class="mut" style="font-size:13px;color:#5f6b82">' . esc(implode(', ', array_slice(array_keys($a['roles'] ?? []), 0, 2)) ?: 'Insider') . ($a['n'] > 1 ? ' · ' . $a['n'] . ' purchases' : '') . '</span>', '$' . number_format($a['usd'])], array_keys(array_slice($agg, 0, 6, true)), array_slice($agg, 0, 6, true)));
            $proT .= "\nLARGEST INSIDER PURCHASES ($span)\n"; foreach (array_slice($agg, 0, 6, true) as $t => $a) $proT .= "- $t: $" . number_format($a['usd']) . "\n"; }
        // headline numbers, the same for everyone
        $cells = $spyWeek === null ? [] : [[$pct($spyWeek), 'S&P 500 over the week']];
        $cells[] = [$nUp . ' / ' . $nDown, 'Rating upgrades / downgrades'];
        $pts = $trWeek === null ? '' : ($trWeek >= 0 ? '+' : '−') . number_format(abs($trWeek), 1) . ' pts';
        if ($pts !== '') $cells[] = [$pts, 'Keel top 10% vs the S&P 500'];
        $sources = email_note('Ratings are as of ' . esc(et()->format('l, F j, Y')) . ', from companies\' SEC filings, as are the insider purchases and fund holdings.'
            . ($trWeek !== null ? ' The S&amp;P 500 figure is the SPY fund and the top 10% is an equal-weighted basket of the highest-rated tenth of stocks, both from the close on ' . esc($fmtD($wkFrom, 'F j')) . ' to the close on ' . esc($fmtD($wkTo, 'F j')) . ', without dividends or costs. One week is mostly luck: <a href="' . esc(site()) . '/app#record" class="mut" style="color:#5f6b82">see the full record</a>.' : '')
            . ' Past results don\'t predict future returns. <a href="' . esc(site()) . '/methodology" class="mut" style="color:#5f6b82;text-decoration:none">How the Keel Score works</a>.'
            . ($trWeek !== null && !empty($R['credit']) ? '<br><a href="' . esc((string)($R['terms'] ?? '')) . '" class="mut" style="color:#5f6b82;text-decoration:none;font-size:12px">' . esc((string)$R['credit']) . '</a>' : ''));
        $flag = array_values(array_filter($ups, fn($i) => $i['to'] === 'Flagship'));
        $names = array_map(fn($i) => $i['t'], array_slice($flag ?: $ups, 0, 2));
        $headline = $names ? implode(' and ', $names) . ' ' . ($flag ? (count($names) > 1 ? 'reach' : 'reaches') . ' Flagship' : (count($names) > 1 ? 'move' : 'moves') . ' up to Steady') : $moves;
        $PROPIC = jload('og/email-pro.json') ?: [];
        $sent = 0;
        foreach (q('SELECT * FROM users WHERE digest=1')->fetchAll() as $u) {
            $pro = is_pro($u);
            $unsub = unsub_link((int)$u['id'], 'digest');
            [$ph, $pt, $myScore] = holdings_section(json_decode((string)$u['data'], true) ?: [], $recent, $ctx);
            $subj = ($pro ? 'Keel Pro briefing: ' : 'This week on Keel: ') . $headline;
            $pre = ($spyWeek !== null ? 'S&P 500 ' . $pct($spyWeek) . ' over the week · ' : '') . $moves . ($myScore !== null ? ' · your portfolio scores ' . $myScore . ($ctx['spyScore'] !== null ? ' (S&P 500: ' . $ctx['spyScore'] . ')' : '') : '');
            [$up, $upT] = $pro ? ['', ''] : pro_pitch($u, $PROPIC);
            $intro = '<p class="soft" style="margin:0;color:#3a4356">The week\'s biggest rating changes among US stocks' . ($ph !== '' ? ', and how your portfolio stands' : '') . '.</p>';
            $html = email_html($subj, $intro . email_summary($cells) . $ph . $hu . $hd . ($pro ? $proH : '') . button(site() . '/app#today', 'See all of this week\'s changes') . $up . $sources, $unsub,
                ['pre' => $pre, 'kicker' => 'Week of ' . $weekLabel, 'h1' => $pro ? 'Your Keel Pro briefing' : 'This week on Keel',
                 'why' => 'You get this because the Monday email is on in your Keel account.', 'settings' => true]);
            $text = "KEEL · " . ($pro ? 'Pro briefing' : 'This week on Keel') . " · Week of $weekLabel\n\n"
                . ($spyWeek !== null ? 'S&P 500 over the week: ' . $pct($spyWeek) . "\n" : '') . "Rating upgrades / downgrades: $nUp / $nDown\n" . ($pts !== '' ? "Keel top 10% vs the S&P 500: $pts\n" : '')
                . "$pt$tu$td" . ($pro ? $proT : '') . "\nAll of this week's changes: " . site() . "/app#today\n" . $upT . "\n"
                . strip_tags(str_replace(['&#39;', '&amp;', '<br>'], ["'", '&', "\n"], $sources)) . "\n\nEmail settings: " . site() . "/app#account\nUnsubscribe: $unsub\n" . cfg('mail.address', '');
            if (send_mail($u['email'], $subj, $html, $text, ['List-Unsubscribe' => "<$unsub>", 'List-Unsubscribe-Post' => 'List-Unsubscribe=One-Click'])) $sent++;
        }
        log_line("digest: $sent emails");
    }
}

// ---------- trial-ending and yearly-renewal reminders ----------
if ($only === 'all' || $only === 'reminders') {
    $n = 0;
    if (payments_open()) foreach (q("SELECT * FROM users WHERE pro_until BETWEEN ? AND ? AND reminded <> pro_until AND (sub_status IS NULL OR sub_status NOT IN ('active','trialing','past_due'))", [now() + 2 * 86400, now() + 3 * 86400])->fetchAll() as $u) {
        $d = et((int)$u['pro_until'])->format('F j');
        $html = email_html('Your Keel Pro trial ends soon', "<p style=\"margin:0\">Your free Keel Pro ends on <b>$d</b>. To keep Pro, subscribe for \$" . PRO_MONTH . " a month or \$" . PRO_YEAR . " a year" . (founding_for($u) ? " (founding members: \$" . PRO_FOUNDING . " a year, kept while you stay subscribed)" : "") . "; billing starts only when your free time ends. If you do nothing, your account simply goes back to free and keeps your watchlist.</p>" . button(site() . '/app#account', 'Keep Pro'));
        if (send_mail($u['email'], 'Your Keel Pro trial ends ' . $d, $html, "Your free Keel Pro ends on $d. Keep Pro: " . site() . "/app#account\nIf you do nothing, your account goes back to free.\n\n" . cfg('mail.address', ''))) { q('UPDATE users SET reminded=? WHERE id=?', [(int)$u['pro_until'], (int)$u['id']]); $n++; }
    }
    // Yearly renewals: one reminder about 30 days ahead (California asks for 15 to 45 days before a yearly renewal).
    foreach (q("SELECT * FROM users WHERE sub_interval='year' AND sub_status='active' AND cancel_at_end=0 AND period_end BETWEEN ? AND ? AND reminded <> period_end", [now() + 29 * 86400, now() + 31 * 86400])->fetchAll() as $u) {
        $d = et((int)$u['period_end'])->format('F j, Y'); $amt = kv_get('subamt|' . (int)$u['id']);
        $at = $amt !== null ? ' at $' . rtrim(rtrim(number_format((float)$amt, 2, '.', ''), '0'), '.') . ' plus any applicable tax' : ' at your current price';
        $html = email_html('Your Keel Pro renews soon', "<p style=\"margin:0\">Your yearly Keel Pro subscription renews automatically on <b>$d</b>$at. Nothing to do if you'd like to keep it.</p><p>To cancel or switch to monthly, open your account and choose Manage billing before then. If you cancel, Pro runs to $d and you aren't charged again.</p>" . button(site() . '/app#account', 'Manage billing'), null, ['address' => false]);
        if (send_mail($u['email'], 'Keel Pro renews on ' . $d, $html, "Your yearly Keel Pro subscription renews automatically on $d$at. To cancel or switch, use Manage billing before then: " . site() . "/app#account")) { q('UPDATE users SET reminded=? WHERE id=?', [(int)$u['period_end'], (int)$u['id']]); $n++; }
    }
    // Monthly subscribers: a yearly reminder of what they pay and how to cancel, on each anniversary (California's annual reminder).
    foreach (q("SELECT * FROM users WHERE sub_interval='month' AND sub_status='active' AND cancel_at_end=0")->fetchAll() as $u) {
        $st = (int)kv_get('substart|' . (int)$u['id'], 0); if (!$st) continue;
        $yrs = intdiv(now() - $st, 365 * 86400); if ($yrs < 1 || kv_get('annual|' . (int)$u['id'] . '|' . $yrs)) continue;
        kv_set('annual|' . (int)$u['id'] . '|' . $yrs, now());
        $amt = kv_get('subamt|' . (int)$u['id']); $at = $amt !== null ? '$' . rtrim(rtrim(number_format((float)$amt, 2, '.', ''), '0'), '.') . ' a month plus any applicable tax' : 'your monthly price';
        $html = email_html('Your Keel Pro subscription', "<p style=\"margin:0\">A yearly note about your subscription: Keel Pro renews automatically each month at $at until you cancel.</p><p>To cancel or switch to yearly billing, open your account and choose Manage billing. If you cancel, Pro runs to the end of the month you paid for.</p>" . button(site() . '/app#account', 'Manage billing'), null, ['address' => false]);
        if (send_mail($u['email'], 'Your Keel Pro subscription: a yearly reminder', $html, "Keel Pro renews automatically each month at $at until you cancel. Manage or cancel: " . site() . "/app#account")) $n++;
    }
    if ($n) log_line("reminders: $n emails");
}

// ---------- clean-up ----------
if ($only === 'all' || $only === 'clean') {
    $t = now();
    q('DELETE FROM tokens WHERE exp < ? OR (used > 0 AND used < ?)', [$t - 48 * 3600, $t - 86400]);
    q('DELETE FROM sessions WHERE exp < ?', [$t]);
    q('DELETE FROM devices WHERE hash NOT IN (SELECT hash FROM sessions)');
    q('DELETE FROM rl WHERE exp < ?', [$t]);
    q('DELETE FROM used_ch WHERE exp < ?', [$t]);
    q('DELETE FROM events WHERE at < ?', [$t - 90 * 86400]);
    q('DELETE FROM alert_log WHERE at < ?', [$t - 90 * 86400]);
    // notes left by accounts deleted before the deletion itself cleared them
    $gone = [];
    foreach (USER_KV as $p) foreach (q('SELECT k FROM kv WHERE k LIKE ?', ["$p|%"])->fetchAll() as $r) $gone[(int)explode('|', $r['k'])[1]] = 1;
    foreach (array_keys($gone) as $uid) if (!one('SELECT id FROM users WHERE id=?', [$uid])) drop_user_kv($uid);
}

// heartbeat for /api/status: when the last full hourly run finished
mark_pro_opened();
if ($only === 'all') { kv_set('cron_at', now()); log_line('github: ' . gh_tick()); }   // hourly at least, even without the 15-minute tick

// The Keel Pro section of the Monday email, for free accounts: a "coming soon" teaser while Pro is closed, the offer once
// it opens. Pictures come from this week's build (og/email-pro.json, real data); every claim matches the pricing page.
function pro_pitch(array $u, array $pic, bool $alone = false): array {
    if (keel_free()) return ['', ''];   // Keel is free for now: no Pro offer in emails
    $site = esc(site()); $open = pro_announced(); $until = $open && founding_open() ? founding_until() : null;
    $img = function (string $k, string $href) use ($pic): string {
        if (empty($pic[$k]['url'])) return '';
        return '<a href="' . esc($href) . '" style="text-decoration:none"><img src="' . esc((string)$pic[$k]['url']) . '" width="544" alt="' . esc((string)$pic[$k]['alt'])
            . '" style="display:block;width:100%;max-width:544px;height:auto;border:0;border-radius:12px;margin:14px 0 6px"></a>';
    };
    $href = $open ? site() . '/app#account?upgrade=1' : site() . '/pricing';
    $li = fn(string $b, string $t) => '<tr><td valign="top" class="brand" style="padding:6px 10px 6px 0;color:#8a5f0e;font-weight:700;width:14px">✓</td><td class="soft" style="padding:6px 0;color:#3a4356"><b class="ink" style="color:#121826">' . esc($b) . '</b> ' . esc($t) . '</td></tr>';
    $h = ($alone ? '' : '<table role="presentation" class="line" width="100%" cellpadding="0" cellspacing="0" style="margin:36px 0 0"><tr><td style="border-top:1px solid #eef1f6;font-size:1px;line-height:1px">&nbsp;</td></tr></table>'
        . email_h2($open ? 'Keel Pro is open' : 'Coming soon: Keel Pro'))
        . '<p class="soft" style="margin:' . ($alone ? '14px' : '4px') . ' 0 0;color:#3a4356">Free Keel shows you every score. Pro shows what would change each stock\'s rating, and tells you when one you follow is a point away or has changed.</p>'
        . $img('xray', $href)
        . '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:15px;margin:6px 0 0">'
        . $li('Alerts on every stock you follow.', 'When its rating changes, and when it comes within one point of a new one.')
        . $li('Tipping Point: what would change each rating.', 'Check by check, the values that add or take away a point at the next filing.')
        . $li('Price Promise: what each price assumes.', 'The growth built into the price, and how much interest rates move its value.')
        . $li('Insider Conviction.', 'Cluster buying, and which purchases break the buyer\'s own pattern.')
        . $li('Credit Mirror.', 'Each company\'s default risk read from its stock, and where it ranks among all companies.')
        . $li('Earnings Surprise.', 'How far the last quarter broke from the company\'s own trend, and the drift window after it.')
        . $li('Earnings Outlook.', 'Next year\'s earnings from a model fitted on 10 years of SEC filings, with the model\'s own record.')
        . $li('Keel Hypothetical in full.', 'Up to 50 saved scenarios, the stock-by-stock breakdown, Keel\'s top 20 as a starting point and CSV export.')
        . $li('Market Risk in full.', 'Each warning light\'s own record since the 1950s and 60s, its history, what the Fed changed and the AI build-out company by company.')
        . $li('Deal Lens.', 'Each company against its closest peers, the debt coming due, and a buyout model, plus the buyout and cheap-vs-peers screens.')
        . $li('Fault Lines: red flags from the filings.', 'Six classic warning tests, from earnings quality to bankruptcy risk, each with its numbers and the filing.')
        . $li('More alerts.', 'Insider buying, earnings dates and stocks that newly match your saved screens.')
        . $li('The full Monday briefing.', 'Where funds are buying and the largest insider purchases each week.')
        . '</table>';
    if ($open) {
        $deal = founding_for($u)
            ? 'Founding price' . ($until ? ' until ' . (new DateTime($until))->format('F j') : '') . ': <b>$' . PRO_FOUNDING . ' a year</b> instead of $' . PRO_YEAR . ', kept for as long as you stay subscribed. Or $' . PRO_MONTH . ' a month.'
            : '$' . PRO_YEAR . ' a year or $' . PRO_MONTH . ' a month.';
        $cta = empty($u['trial_used']) ? 'Start your 14-day free trial' : 'Get Keel Pro';
        $note = empty($u['trial_used']) ? 'No card needed for the trial. Cancel anytime.' : 'Cancel anytime.';
    } else {
        $deal = 'Founding members pay <b>$' . PRO_FOUNDING . ' a year</b> instead of $' . PRO_YEAR . ', and keep that price for as long as they stay subscribed. You\'ll hear about it here first.';
        $cta = 'See what\'s in Pro'; $note = '';
    }
    $h .= '<table role="presentation" class="sum" width="100%" cellpadding="0" cellspacing="0" style="margin:18px 0 0;background:#f6f1e6;border-radius:12px"><tr><td class="soft" style="padding:14px 16px;font-size:15px;color:#3a4356">' . $deal . '</td></tr></table>'
        . button($href, $cta) . ($note ? email_note($note) : '');
    $t = "\n" . ($open ? 'KEEL PRO IS OPEN' : 'COMING SOON: KEEL PRO') . "\nFree Keel shows you every score. Pro shows what would change each stock's rating, and tells you when one you follow is a point away or has changed.\n"
        . "- Alerts on every stock you follow: when its rating changes, and when it is one point from a new one\n- Tipping Point: what would change each rating, check by check\n"
        . "- More alerts: insider buying, earnings dates, saved-screen matches\n- The full Monday briefing\n"
        . strip_tags(html_entity_decode($deal, ENT_QUOTES)) . "\n$cta: $href\n";
    return [$h, $t];
}
