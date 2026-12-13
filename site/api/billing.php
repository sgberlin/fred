<?php
// Stripe events: keep each account's plan in step with its subscription, and pay out invite rewards.
declare(strict_types=1);
if (!function_exists('cfg')) { http_response_code(404); exit; }

function user_for_customer(?string $cust, $uidHint = null): ?array {
    if ($cust) { $u = one('SELECT * FROM users WHERE stripe_customer=?', [$cust]); if ($u) return $u; }
    if ($uidHint !== null && ctype_digit((string)$uidHint)) {
        $u = one('SELECT * FROM users WHERE id=?', [(int)$uidHint]);
        if ($u && $cust && !$u['stripe_customer']) { q('UPDATE users SET stripe_customer=? WHERE id=?', [$cust, (int)$u['id']]); $u['stripe_customer'] = $cust; }
        return $u;
    }
    return null;
}

function apply_subscription(array $sub): void {
    $u = user_for_customer($sub['customer'] ?? null, $sub['metadata']['user'] ?? null);
    if (!$u) { error_log('keel stripe: no user for ' . ($sub['customer'] ?? '?')); return; }
    $interval = $sub['items']['data'][0]['price']['recurring']['interval'] ?? ($sub['plan']['interval'] ?? null);
    $end = (int)($sub['current_period_end'] ?? ($sub['items']['data'][0]['current_period_end'] ?? 0));
    $status = (string)($sub['status'] ?? '');
    // a newer or different subscription only replaces the stored one if it's live
    if ($u['stripe_sub'] && $u['stripe_sub'] !== $sub['id'] && in_array($u['sub_status'], ['active', 'trialing', 'past_due'], true) && !in_array($status, ['active', 'trialing', 'past_due'], true)) return;
    if (in_array($status, ['active', 'trialing', 'past_due'], true)) kv_set('subbed|' . (int)$u['id'], 1);   // has had a subscription: no founding price next time
    $amt = $sub['items']['data'][0]['price']['unit_amount'] ?? ($sub['plan']['amount'] ?? null);
    if ($amt !== null) kv_set('subamt|' . (int)$u['id'], round((int)$amt / 100, 2));
    if (in_array($status, ['active', 'trialing'], true)) {
        if (!kv_get('substart|' . (int)$u['id'])) kv_set('substart|' . (int)$u['id'], now());   // for the yearly reminder to monthly subscribers
        if (!empty($sub['id']) && !kv_get('ack|' . $sub['id'])) { kv_set('ack|' . $sub['id'], now()); send_sub_ack($u, $sub, $interval, $amt !== null ? round((int)$amt / 100, 2) : null);
            notify_owner('New Keel Pro subscriber: ' . $u['email'], ['New Pro subscription: ' . $u['email'], 'Plan: ' . ($amt !== null ? '$' . rtrim(rtrim(number_format((int)$amt / 100, 2, '.', ''), '0'), '.') . ' a ' : '') . ($amt !== null ? ($interval === 'month' ? 'month' : 'year') : ($interval === 'month' ? 'monthly' : 'yearly')) . ($status === 'trialing' ? ' (in free Pro time first)' : '')]); }
    }
    $cancelling = (!empty($sub['cancel_at_period_end']) || !empty($sub['cancel_at'])) ? 1 : 0;
    if ($u['stripe_sub'] === $sub['id']) {   // changes to a subscription Keel already knew
        if ($cancelling && !(int)$u['cancel_at_end'] && $status !== 'canceled') notify_owner('Keel Pro cancelled: ' . $u['email'], ['Cancelled (Pro runs to ' . ($end ? et($end)->format('M j, Y') : 'the end of the period') . '): ' . $u['email']]);
        if (!$cancelling && (int)$u['cancel_at_end'] && in_array($status, ['active', 'trialing'], true)) notify_owner('Keel Pro renewed again: ' . $u['email'], ['Took back the cancellation: ' . $u['email']]);
        if ($status === 'past_due' && $u['sub_status'] !== 'past_due') notify_owner('Keel Pro payment failed: ' . $u['email'], ['A renewal payment failed (Stripe retries it): ' . $u['email']]);
        if ($status === 'canceled' && $u['sub_status'] !== 'canceled') notify_owner('Keel Pro ended: ' . $u['email'], ['Subscription ended: ' . $u['email']]);
    }
    q('UPDATE users SET stripe_sub=?, sub_status=?, sub_interval=?, period_end=?, cancel_at_end=? WHERE id=?',
      [$sub['id'], $status, $interval, $end, (!empty($sub['cancel_at_period_end']) || !empty($sub['cancel_at'])) ? 1 : 0, (int)$u['id']]);
}

// The confirmation after subscribing (California's automatic renewal law asks for one, and it's simply good practice):
// what was bought, the price, that it renews until cancelled, when the first or next charge is, and how to cancel.
function send_sub_ack(array $u, array $sub, ?string $interval, ?float $amt): void {
    $per = $interval === 'month' ? 'month' : 'year';
    $price = $amt !== null ? '$' . rtrim(rtrim(number_format($amt, 2, '.', ''), '0'), '.') . ' a ' . $per : ($per === 'month' ? 'monthly' : 'yearly');
    $trialEnd = (int)($sub['trial_end'] ?? 0); $periodEnd = (int)($sub['current_period_end'] ?? ($sub['items']['data'][0]['current_period_end'] ?? 0));
    $first = ($sub['status'] ?? '') === 'trialing' && $trialEnd > now() ? $trialEnd : 0;
    $when = $first ? 'Your free Pro time runs until <b>' . et($first)->format('F j, Y') . '</b>; the first charge is on that day.'
                   : ($periodEnd ? 'Your next charge is on <b>' . et($periodEnd)->format('F j, Y') . '</b>.' : '');
    $whenT = strip_tags($when);
    $founding = $per === 'year' && $amt !== null && (int)round($amt) === PRO_FOUNDING ? ' This is the founding price: it stays the same for as long as this subscription stays active.' : '';
    $body = '<p style="margin:0">Thank you for subscribing to Keel Pro. Here are the details to keep.</p>'
        . '<p><b>Plan:</b> Keel Pro, ' . esc($price) . ', plus any applicable tax.' . $founding . '</p>'
        . '<p><b>Renewal:</b> it renews automatically every ' . $per . ' at this price until you cancel. ' . $when
        . ($per === 'year' ? ' We email a reminder about 30 days before each yearly renewal.' : '') . '</p>'
        . '<p><b>Cancel anytime, online:</b> open your account and choose Manage billing, then Cancel. Pro then runs to the end of the period you paid for, and you aren\'t charged again. You can also reply to this email from this address and we\'ll cancel for you.</p>'
        . '<p>Charges show on your statement as KEELRATINGS.COM. Full terms: ' . esc(site()) . '/terms</p>'
        . button(site() . '/app#account', 'Your account');
    $text = "Thank you for subscribing to Keel Pro.\n\nPlan: Keel Pro, $price, plus any applicable tax.$founding\nRenewal: it renews automatically every $per at this price until you cancel. $whenT\n"
        . "Cancel anytime, online: your account > Manage billing > Cancel. Pro runs to the end of the paid period. Or reply to this email.\n"
        . "Charges show as KEELRATINGS.COM. Terms: " . site() . "/terms\n" . site() . "/app#account";
    send_mail($u['email'], 'Your Keel Pro subscription', email_html('Your Keel Pro subscription', $body, null, ['address' => false]), $text);
}

// Stripe can deliver a subscription's events out of order (all within the same second at checkout), so an event's copy
// may be older than what Keel already recorded: "created" says incomplete after "updated" said active. Ask Stripe for the
// subscription as it is now, and fall back to the event's copy only if Stripe can't be reached.
function current_subscription(array $sub): array {
    if (empty($sub['id'])) return $sub;
    try { $cur = stripe('GET', '/v1/subscriptions/' . rawurlencode((string)$sub['id'])); if (!empty($cur['id'])) return $cur; } catch (Throwable $e) {}
    return $sub;
}

function reward_inviter(array $u): void {
    if (!$u['referred_by'] || (int)$u['ref_rewarded']) return;
    if (q('UPDATE users SET ref_rewarded=1 WHERE id=? AND ref_rewarded=0', [(int)$u['id']])->rowCount() !== 1) return;
    $r = one('SELECT * FROM users WHERE id=?', [(int)$u['referred_by']]);
    if (!$r) return;
    $how = '';
    if ($r['stripe_customer'] && in_array($r['sub_status'], ['active', 'trialing', 'past_due'], true)) {
        try {
            stripe('POST', '/v1/customers/' . rawurlencode($r['stripe_customer']) . '/balance_transactions',
                   ['amount' => -(int)cfg('stripe.reward_cents', 900), 'currency' => 'usd', 'description' => 'Keel invite reward: one month of Pro']);
            $how = 'We\'ve added a credit of one month of Pro to your subscription; it comes off your next bill automatically.';
        } catch (Throwable $e) { $how = ''; }
    }
    if ($how === '') {
        q('UPDATE users SET pro_until=? WHERE id=?', [max(now(), (int)$r['pro_until']) + GIFT_DAYS * 86400, (int)$r['id']]);
        $how = 'We\'ve added a month of free Pro to your account.';
    }
    $html = email_html('You earned a month of Keel Pro', '<p style="margin:0">Someone you invited just subscribed to Keel Pro. Thank you for spreading the word!</p><p>' . esc($how) . '</p>'
        . button(site() . '/app#account', 'See your invites'), null, ['address' => false]);
    send_mail($r['email'], 'You earned a month of Keel Pro', $html, "Someone you invited just subscribed to Keel Pro. $how\n\n" . site() . "/app#account");
}

function handle_stripe_event(array $ev): void {
    $o = $ev['data']['object'] ?? [];
    switch ($ev['type'] ?? '') {
        case 'checkout.session.completed':
            $u = user_for_customer($o['customer'] ?? null, $o['client_reference_id'] ?? ($o['metadata']['user'] ?? null));
            if ($u && !empty($o['subscription'])) {
                q('UPDATE users SET stripe_sub=? WHERE id=?', [$o['subscription'], (int)$u['id']]);
                try { apply_subscription(stripe('GET', '/v1/subscriptions/' . rawurlencode($o['subscription']))); } catch (Throwable $e) {}
            }
            break;
        case 'customer.subscription.created':
        case 'customer.subscription.updated':
        case 'customer.subscription.deleted':
        case 'customer.subscription.paused':
        case 'customer.subscription.resumed':
            apply_subscription(current_subscription($o));
            break;
        case 'invoice.paid':
            if ((int)($o['amount_paid'] ?? 0) > 0) { $u = user_for_customer($o['customer'] ?? null); if ($u) reward_inviter($u); }
            break;
        case 'customer.deleted':
            q('UPDATE users SET stripe_customer=NULL, stripe_sub=NULL, sub_status=NULL WHERE stripe_customer=?', [(string)($o['id'] ?? '')]);
            break;
    }
}
