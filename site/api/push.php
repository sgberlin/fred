<?php
// Web push for Keel (phone and desktop notifications), with no library: VAPID (RFC 8292) and aes128gcm
// payload encryption (RFC 8291) using PHP's OpenSSL. Keys are made once and kept in keel-private/vapid.json.
declare(strict_types=1);
if (!function_exists('cfg')) { http_response_code(404); exit; }

// push services browsers use; anything else is refused so the server can't be pointed at other addresses
const PUSH_HOSTS = ['fcm.googleapis.com', 'updates.push.services.mozilla.com', 'push.services.mozilla.com', 'web.push.apple.com', 'api.push.apple.com'];

function b64u(string $s): string { return rtrim(strtr(base64_encode($s), '+/', '-_'), '='); }
function b64u_dec(string $s): string { return (string)base64_decode(strtr($s, '-_', '+/') . str_repeat('=', (4 - strlen($s) % 4) % 4)); }

function vapid(): array {
    static $v = null;
    if ($v) return $v;
    $f = dirname((string)(getenv('KEEL_CONFIG') ?: dirname(__DIR__, 2) . '/keel-private/config.php')) . '/vapid.json';
    if (is_file($f)) { $v = json_decode((string)file_get_contents($f), true); if (!empty($v['pem'])) return $v; }
    $k = openssl_pkey_new(['curve_name' => 'prime256v1', 'private_key_type' => OPENSSL_KEYTYPE_EC]);
    openssl_pkey_export($k, $pem);
    $d = openssl_pkey_get_details($k)['ec'];
    $v = ['pub' => b64u("\x04" . str_pad($d['x'], 32, "\0", STR_PAD_LEFT) . str_pad($d['y'], 32, "\0", STR_PAD_LEFT)), 'pem' => $pem];
    $old = umask(077); file_put_contents($f, json_encode($v)); umask($old);
    return $v;
}

function push_host_ok(string $endpoint): bool {
    $p = parse_url($endpoint);
    if (($p['scheme'] ?? '') !== 'https' || empty($p['host'])) return (bool)cfg('push_test_any', false);
    $h = strtolower($p['host']);
    foreach (array_merge(PUSH_HOSTS, (array)cfg('push_hosts', [])) as $ok) if ($h === $ok || str_ends_with($h, '.' . $ok)) return true;
    return str_ends_with($h, '.notify.windows.com') || (bool)cfg('push_test_any', false);
}

// a raw P-256 public point as an OpenSSL key
function ec_pub(string $raw) {
    $der = hex2bin('3059301306072a8648ce3d020106082a8648ce3d030107034200') . $raw;
    return openssl_pkey_get_public("-----BEGIN PUBLIC KEY-----\n" . chunk_split(base64_encode($der), 64, "\n") . "-----END PUBLIC KEY-----\n");
}

// DER ECDSA signature -> the 64-byte r||s form JWTs use
function der_to_raw(string $der): string {
    $o = 3; $rl = ord($der[$o]); $r = substr($der, $o + 1, $rl); $o += 1 + $rl + 1; $sl = ord($der[$o]); $s = substr($der, $o + 1, $sl);
    return str_pad(ltrim($r, "\0"), 32, "\0", STR_PAD_LEFT) . str_pad(ltrim($s, "\0"), 32, "\0", STR_PAD_LEFT);
}

function vapid_header(string $endpoint): string {
    $p = parse_url($endpoint); $aud = $p['scheme'] . '://' . $p['host'] . (isset($p['port']) ? ':' . $p['port'] : '');
    $h = b64u(json_encode(['typ' => 'JWT', 'alg' => 'ES256']));
    $c = b64u(json_encode(['aud' => $aud, 'exp' => now() + 12 * 3600, 'sub' => 'mailto:' . cfg('contact_to', 'info@keelratings.com')]));
    openssl_sign("$h.$c", $sig, vapid()['pem'], OPENSSL_ALGO_SHA256);
    return 'vapid t=' . "$h.$c." . b64u(der_to_raw($sig)) . ', k=' . vapid()['pub'];
}

// RFC 8291: encrypt a payload for one subscription
function push_encrypt(string $payload, string $p256dh, string $auth): string {
    $ua = b64u_dec($p256dh); $secret = b64u_dec($auth);
    if (strlen($ua) !== 65 || strlen($secret) !== 16) throw new RuntimeException('bad subscription keys');
    $eph = openssl_pkey_new(['curve_name' => 'prime256v1', 'private_key_type' => OPENSSL_KEYTYPE_EC]);
    $d = openssl_pkey_get_details($eph)['ec'];
    $as = "\x04" . str_pad($d['x'], 32, "\0", STR_PAD_LEFT) . str_pad($d['y'], 32, "\0", STR_PAD_LEFT);
    $ecdh = openssl_pkey_derive(ec_pub($ua), $eph, 32);
    if ($ecdh === false) throw new RuntimeException('key agreement failed');
    $ikm = hash_hkdf('sha256', $ecdh, 32, "WebPush: info\0" . $ua . $as, $secret);
    $salt = random_bytes(16);
    $cek = hash_hkdf('sha256', $ikm, 16, "Content-Encoding: aes128gcm\0", $salt);
    $nonce = hash_hkdf('sha256', $ikm, 12, "Content-Encoding: nonce\0", $salt);
    $ct = openssl_encrypt($payload . "\x02", 'aes-128-gcm', $cek, OPENSSL_RAW_DATA, $nonce, $tag, '', 16);
    return $salt . pack('N', 4096) . chr(65) . $as . $ct . $tag;
}

// send to every device a person turned notifications on for; drops devices the push service says are gone
function push_user(int $uid, string $title, string $body, string $url, string $tag = 'keel'): int {
    $sent = 0;
    $payload = json_encode(['title' => $title, 'body' => $body, 'url' => $url, 'tag' => $tag], JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
    foreach (q('SELECT * FROM push_subs WHERE user_id=?', [$uid])->fetchAll() as $s) {
        if (!push_host_ok($s['endpoint'])) continue;
        try {
            $ch = curl_init($s['endpoint']);
            curl_setopt_array($ch, [CURLOPT_POST => true, CURLOPT_RETURNTRANSFER => true, CURLOPT_TIMEOUT => 15,
                CURLOPT_POSTFIELDS => push_encrypt($payload, $s['p256dh'], $s['auth']),
                CURLOPT_HTTPHEADER => ['Content-Type: application/octet-stream', 'Content-Encoding: aes128gcm', 'TTL: 86400', 'Urgency: normal', 'Topic: ' . substr(preg_replace('/[^A-Za-z0-9_-]/', '', $tag), 0, 32),
                                       'Authorization: ' . vapid_header($s['endpoint'])]]);
            curl_exec($ch); $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE); curl_close($ch);
            if ($code === 404 || $code === 410) q('DELETE FROM push_subs WHERE hash=?', [$s['hash']]);
            elseif ($code >= 200 && $code < 300) $sent++;
            else error_log("keel push $code for user $uid");
        } catch (Throwable $e) { error_log('keel push: ' . $e->getMessage()); }
    }
    return $sent;
}
