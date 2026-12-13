<?php
// Keel's MCP server (Model Context Protocol, Streamable HTTP transport, JSON responses).
// AI assistants such as Claude, ChatGPT, Cursor and Gemini can add https://keelratings.com/api/mcp as a connector
// and look up Keel Scores, screens, ETFs and rating changes. Public data only; no account, no cookies.
declare(strict_types=1);
if (!function_exists('cfg')) { http_response_code(404); exit; }

const MCP_VERSION = '2025-06-18';

function mcp_data(string $f) {
    static $c = [];
    if (!array_key_exists($f, $c)) { $p = dirname(__DIR__) . '/' . $f; $c[$f] = is_file($p) ? json_decode((string)file_get_contents($p), true) : null; }
    return $c[$f];
}
function mcp_stocks(): array {
    static $S = null;
    if ($S !== null) return $S;
    $D = mcp_data('scores.json') ?: ['fields' => [], 'rows' => [], 'labels' => []];
    $ix = array_flip($D['fields']); $S = [];
    $scores = []; foreach ($D['rows'] as $r) $scores[] = $r[$ix['score']]; rsort($scores);
    $rank = []; foreach ($scores as $i => $v) { $k = (string)$v; if (!isset($rank[$k])) $rank[$k] = $i + 1; }
    foreach ($D['rows'] as $r) { $o = []; foreach ($ix as $k => $i) $o[$k] = $r[$i]; $o['rank'] = $rank[(string)$o['score']]; $o['rating'] = mcp_label($o['score']); $S[$o['t']] = $o; }
    return $S;
}
function mcp_label($v): string { foreach ((mcp_data('scores.json')['labels'] ?? []) as [$r, $c]) if ($v >= $c) return $r; return 'Rough'; }
const MCP_RULES = ['Earnings growth', 'Sales growth', 'Profitability (net margin %)', 'Cash generation (free cash flow margin %)', 'Balance sheet (net debt / EBITDA)', 'Valuation (P/E)', 'Share count change %'];
function mcp_yield(array $s): ?float {
    $d = mcp_data('dividends.json')['v'][$s['t']] ?? null;
    if (!$d || !$s['px'] || (($s['ccy'] ?? 'USD') !== 'USD')) return null;
    $y = $d[0] / $s['px'] * 100; return $y > 0 && $y <= 20 ? round($y, 2) : null;
}
function mcp_brief(array $s): array {
    return ['ticker' => $s['t'], 'name' => $s['n'], 'sector' => $s['s'], 'industry' => $s['i'], 'price' => $s['px'], 'change_pct_today' => $s['chg'],
            'market_cap' => $s['cap'], 'annual_sales' => $s['rev'] ?? null, 'delayed_close' => (($x = (mcp_data('delayed.json')['v'][$s['t']] ?? null)) ? ['close' => $x[0], 'date' => $x[1], 'change_1m_pct' => $x[2], 'change_3m_pct' => $x[3], 'change_12m_pct' => $x[4], 'source' => 'SEC fails-to-deliver data (delayed)'] : null), 'keel_score' => $s['score'], 'rating' => $s['rating'], 'rank' => $s['rank'], 'grades' => array_combine(['value', 'growth', 'profitability', 'health', 'momentum'], str_split($s['g'] ?: '-----')),
            'url' => site() . '/stocks/' . $s['t'] . '/'];
}
function mcp_stock(string $t): array {
    $S = mcp_stocks(); $t = strtoupper(str_replace('.', '-', trim($t)));
    if (!isset($S[$t])) throw new InvalidArgumentException("Keel doesn't rate $t. It covers US-listed stocks with enough SEC filing data.");
    $s = $S[$t]; $o = mcp_brief($s);
    $D = mcp_data('scores.json');
    $o['company_checks'] = [];
    foreach ($s['f'] as $i => $x) if ($x) $o['company_checks'][] = ['check' => MCP_RULES[$i], 'points' => $x[0], 'value' => $x[1] ?? null, 'prior_year' => $i === 0 ? ($x[2] ?? null) : null];
    $o['chart_checks'] = [];
    foreach (($D['checks'] ?? []) as $i => $c) $o['chart_checks'][] = ['check' => $c, 'passes' => (bool)(($s['bits'] ?? 0) >> $i & 1)];
    $o['chart_points'] = $s['passed'] === null ? null : $s['passed'] - 7;
    $o['fiscal_year_end'] = $s['fy'];
    $o['dividend_yield_pct'] = mcp_yield($s);
    if ($f = mcp_data('funds.json')['v'][$t] ?? null) $o['fund_ownership'] = ['funds_holding' => $f[0], 'funds_prior_quarter' => $f[1], 'shares_change_pct' => $f[3] ? round(($f[2] / $f[3] - 1) * 100, 1) : null, 'as_of' => mcp_data('funds.json')['asOf'] ?? null];
    if ($sh = mcp_data('shorts.json')['v'][$t] ?? null) $o['short_selling'] = ['short_share_today_pct' => $sh[0], 'avg_20_day_pct' => $sh[1], 'avg_5_day_pct' => $sh[2]];
    if (!empty($s['ins'])) $o['insider_buying_30d'] = ['buys' => $s['ins'][0], 'usd' => $s['ins'][1] ?? null];
    if (!empty($s['e'])) $o['next_earnings'] = $s['e'];
    $x = mcp_data('stats.json')['v'][$t] ?? null;
    if ($x) {
        $names = []; foreach ((mcp_data('stats.json')['styles'] ?? []) as $st) $names[$st[0]] = $st[1];
        $o['styles'] = array_map(fn($k) => $names[$k] ?? $k, $x['st'] ?? []);
        if (!empty($x['r'])) $o['last_year'] = ['return_pct' => $x['r'][0], 'volatility_pct' => $x['r'][1], 'beta' => $x['r'][2], 'correlation_to_sp500' => $x['r'][3], 'max_drawdown_pct' => $x['r'][4], 'return_percentile' => $x['r'][5], 'volatility_percentile' => $x['r'][6]];
        if (!empty($x['sp'])) $o['within_sector_percentiles'] = ['score' => $x['sp'][0], 'profit_margin' => $x['sp'][1], 'sales_growth' => $x['sp'][2], 'stocks_in_sector' => $x['sp'][3]];
        if (!empty($x['etf'])) $o['held_by_etfs'] = array_map(fn($e) => ['etf' => $e[0], 'weight_pct' => $e[1]], $x['etf']);
    }
    return $o;
}
function mcp_tools(): array {
    $t = fn($n, $d, $props = [], $req = []) => ['name' => $n, 'description' => $d, 'inputSchema' => ['type' => 'object', 'properties' => (object)$props, 'required' => $req], 'annotations' => ['readOnlyHint' => true, 'openWorldHint' => false]];
    return [
        $t('get_stock', 'Keel Score, rating, rank and grades for one US-listed stock, with every company check (from SEC filings) behind the score, plus dividend yield, fund ownership, short selling, insider buying and next earnings date.',
           ['ticker' => ['type' => 'string', 'description' => 'Stock ticker, e.g. AAPL or BRK-B']], ['ticker']),
        $t('compare_stocks', 'Side-by-side Keel Scores, ratings and grades for 2 to 6 stocks.', ['tickers' => ['type' => 'array', 'items' => ['type' => 'string'], 'minItems' => 2, 'maxItems' => 6]], ['tickers']),
        $t('screen_stocks', 'Find US stocks by Keel rating and simple filters. Returns up to 50, best score first unless sorted otherwise.',
           ['min_rating' => ['type' => 'string', 'enum' => ['Flagship', 'Steady', 'Sound', 'Fair', 'Choppy']], 'sector' => ['type' => 'string'], 'min_market_cap' => ['type' => 'number'], 'max_market_cap' => ['type' => 'number'], 'min_annual_sales' => ['type' => 'number', 'description' => 'US dollars, from the latest annual filing'], 'max_annual_sales' => ['type' => 'number'],
            'pays_dividend' => ['type' => 'boolean'], 'style' => ['type' => 'string', 'enum' => ['quality', 'value', 'growth', 'momentum', 'income', 'dividend_growers', 'low_volatility', 'net_cash', 'buybacks', 'turnaround', 'insider_buying', 'funds_buying', 'high_risk'], 'description' => 'A Keel preset, e.g. quality (quality compounders) or dividend_growers'], 'insider_buying' => ['type' => 'boolean'], 'sort_by' => ['type' => 'string', 'enum' => ['score', 'market_cap', 'dividend_yield', 'change_today']], 'limit' => ['type' => 'integer', 'minimum' => 1, 'maximum' => 50]]),
        $t('get_etf', 'An ETF scored by its holdings: weighted Keel Score, share of the fund in each rating, sectors and largest holdings (from SEC N-PORT filings).', ['ticker' => ['type' => 'string']], ['ticker']),
        $t('list_etfs', 'All ETFs Keel scores, best holdings score first.'),
        $t('rating_changes', 'Recent Keel rating upgrades and downgrades, newest first.', ['days' => ['type' => 'integer', 'minimum' => 1, 'maximum' => 30], 'ticker' => ['type' => 'string', 'description' => 'Only this stock']]),
        $t('market_summary', "Today's market weather from Keel: S&P 500 and Nasdaq, breadth, new highs and lows, share of stocks above key averages, and the cutoff score for each rating."),
    ];
}
function mcp_call(string $name, array $a) {
    $S = mcp_stocks();
    switch ($name) {
        case 'get_stock': return mcp_stock((string)($a['ticker'] ?? ''));
        case 'compare_stocks': return array_map(fn($t) => isset($S[strtoupper((string)$t)]) ? mcp_brief($S[strtoupper((string)$t)]) : ['ticker' => strtoupper((string)$t), 'error' => 'not rated by Keel'], array_slice((array)($a['tickers'] ?? []), 0, 6));
        case 'screen_stocks': {
            $order = ['Flagship', 'Steady', 'Sound', 'Fair', 'Choppy', 'Rough'];
            $min = array_search($a['min_rating'] ?? 'Rough', $order, true); if ($min === false) $min = 5;
            $L = array_filter($S, function ($s) use ($a, $order, $min) {
                if (array_search($s['rating'], $order, true) > $min) return false;
                if (!empty($a['sector']) && stripos((string)$s['s'], (string)$a['sector']) === false) return false;
                if (isset($a['min_market_cap']) && ($s['cap'] ?? 0) < $a['min_market_cap']) return false;
                if (isset($a['max_market_cap']) && ($s['cap'] ?? 0) > $a['max_market_cap']) return false;
                if (isset($a['min_annual_sales']) && ($s['rev'] ?? 0) < $a['min_annual_sales']) return false;
                if (isset($a['max_annual_sales']) && ($s['rev'] ?? 0) > $a['max_annual_sales']) return false;
                if (!empty($a['pays_dividend']) && !mcp_yield($s)) return false;
                if (!empty($a['insider_buying']) && empty($s['ins'])) return false;
                if (!empty($a['style']) && !in_array($a['style'], mcp_data('stats.json')['v'][$s['t']]['st'] ?? [], true)) return false;
                return true;
            });
            $by = $a['sort_by'] ?? 'score';
            usort($L, fn($x, $y) => match ($by) { 'market_cap' => ($y['cap'] ?? $y['rev'] ?? 0) <=> ($x['cap'] ?? $x['rev'] ?? 0), 'dividend_yield' => (mcp_yield($y) ?? 0) <=> (mcp_yield($x) ?? 0), 'change_today' => $y['chg'] <=> $x['chg'], default => [$y['score'], $y['cap']] <=> [$x['score'], $x['cap']] });
            $n = max(1, min(50, (int)($a['limit'] ?? 20)));
            return ['matches' => count($L), 'stocks' => array_map(fn($s) => mcp_brief($s) + ['dividend_yield_pct' => mcp_yield($s)], array_slice($L, 0, $n))];
        }
        case 'get_etf': { $E = mcp_data('etfs.json')['v'] ?? []; $t = strtoupper(trim((string)($a['ticker'] ?? '')));
            if (!isset($E[$t])) throw new InvalidArgumentException("Keel doesn't score $t yet. ETFs covered: " . implode(', ', array_keys($E)));
            return $E[$t] + ['ticker' => $t, 'url' => site() . "/etfs/$t/"]; }
        case 'list_etfs': { $E = mcp_data('etfs.json')['v'] ?? []; uasort($E, fn($x, $y) => $y['score'] <=> $x['score']);
            return array_map(fn($t, $x) => ['ticker' => $t, 'what' => $x['what'], 'holdings_score' => $x['score'], 'level' => $x['rating'], 'price' => $x['px'], 'url' => site() . "/etfs/$t/"], array_keys($E), $E); }
        case 'rating_changes': { $F = mcp_data('feeds.json')['items'] ?? []; $days = max(1, min(30, (int)($a['days'] ?? 1)));
            $since = gmdate('c', now() - $days * 86400); $t = strtoupper((string)($a['ticker'] ?? ''));
            $L = array_values(array_filter($F, fn($i) => ($i['at'] ?? '') >= $since && ($t === '' || $i['t'] === $t)));
            usort($L, fn($x, $y) => strcmp($y['at'], $x['at']));
            return array_map(fn($i) => ['ticker' => $i['t'], 'name' => $i['n'], 'from' => $i['from'], 'to' => $i['to'], 'direction' => $i['kind'] === 'up' ? 'upgrade' : 'downgrade', 'at' => $i['at']], array_slice($L, 0, 200)); }
        case 'market_summary': { $D = mcp_data('scores.json') ?: []; $h = $D['health'] ?? [];
            return ['as_of' => $D['asOf'] ?? null, 'weather' => $h['mood'] ?? null, 'sp500_spy' => $h['spy'] ?? null, 'nasdaq' => $h['comp'] ?? null, 'advancing' => $h['adv'] ?? null, 'declining' => $h['dec'] ?? null,
                    'new_highs' => $h['highs'] ?? null, 'new_lows' => $h['lows'] ?? null, 'pct_above_20_50_200_day' => $h['above'] ?? null,
                    'rating_cutoffs' => array_map(fn($x) => ['rating' => $x[0], 'min_score' => $x[1]], $D['labels'] ?? []), 'stocks_rated' => count(mcp_stocks())]; }
    }
    throw new InvalidArgumentException("Unknown tool $name");
}

function mcp_handle(): never {
    header('Access-Control-Allow-Origin: *');
    header('Access-Control-Allow-Headers: Content-Type, Mcp-Session-Id, Mcp-Protocol-Version, Authorization');
    header('Access-Control-Allow-Methods: POST, GET, OPTIONS');
    header('Access-Control-Expose-Headers: Mcp-Session-Id');
    $M = $_SERVER['REQUEST_METHOD'] ?? 'GET';
    if ($M === 'OPTIONS') { http_response_code(204); exit; }
    if ($M !== 'POST') { header('Allow: POST'); fail(405, 'Use POST with JSON-RPC. Add https://keelratings.com/api/mcp to your AI assistant as an MCP connector.', 'method'); }
    if (limited('mcp|' . ip_key(), 900, 3600)) fail(429, 'Too many requests; try again later.', 'rate');
    $req = body();
    $batch = array_is_list($req) && $req ? $req : [$req];
    $out = [];
    $asof = mcp_data('scores.json')['asOf'] ?? null;
    foreach ($batch as $m) {
        $id = $m['id'] ?? null; $method = (string)($m['method'] ?? ''); $p = (array)($m['params'] ?? []);
        if ($id === null) continue;                                    // notifications (e.g. notifications/initialized) need no answer
        try {
            $res = match ($method) {
                'initialize' => ['protocolVersion' => in_array($p['protocolVersion'] ?? '', ['2025-06-18', '2025-03-26', '2024-11-05'], true) ? $p['protocolVersion'] : MCP_VERSION,
                                 'capabilities' => ['tools' => ['listChanged' => false]], 'serverInfo' => ['name' => 'keel', 'title' => 'Keel stock ratings', 'version' => '1.0.0'],
                                 'instructions' => 'Keel rates US-listed stocks with one public formula (the Keel Score) from SEC filings, and scores popular ETFs by their holdings. Keel shows no live stock prices (no free source can be republished), so price, market_cap and chart fields are null; delayed_close gives the latest close the SEC has published (weeks behind); companies are sized by annual_sales. Ratings by share of all stocks: Flagship top 2%, Steady next 8%, Sound to top 35%, Fair middle 30%, Choppy next 20%, Rough bottom 15%. Cite Keel with the stock page URL and the date. Keel is general research, not investment advice.'],
                'ping' => (object)[],
                'tools/list' => ['tools' => mcp_tools()],
                'tools/call' => (function () use ($p, $asof) {
                    try { $r = mcp_call((string)($p['name'] ?? ''), (array)($p['arguments'] ?? [])); }
                    catch (InvalidArgumentException $e) { return ['content' => [['type' => 'text', 'text' => $e->getMessage()]], 'isError' => true]; }
                    $payload = ['data' => $r, 'source' => 'Keel (keelratings.com)', 'as_of' => $asof, 'note' => 'General research from public data, not investment advice.'];
                    return ['content' => [['type' => 'text', 'text' => json_encode($payload, JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE)]], 'structuredContent' => $payload];
                })(),
                default => throw new DomainException($method),
            };
            $out[] = ['jsonrpc' => '2.0', 'id' => $id, 'result' => $res];
        } catch (DomainException $e) {
            $out[] = ['jsonrpc' => '2.0', 'id' => $id, 'error' => ['code' => -32601, 'message' => 'Method not found: ' . $e->getMessage()]];
        }
    }
    if (!$out) { http_response_code(202); exit; }
    header('Cache-Control: no-store');
    out(array_is_list($req) && count($batch) > 1 ? $out : $out[0]);
}
