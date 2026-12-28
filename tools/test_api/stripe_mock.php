<?php
@mkdir("/tmp/stripemock");
file_put_contents('/tmp/stripemock/log', $_SERVER['REQUEST_METHOD'].' '.$_SERVER['REQUEST_URI'].' '.file_get_contents('php://input')."\n", FILE_APPEND);
header('Content-Type: application/json');
$u = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
if (str_starts_with($u, '/push/')) { file_put_contents('/tmp/stripemock/push.log', json_encode(['path' => $u, 'auth' => $_SERVER['HTTP_AUTHORIZATION'] ?? '', 'enc' => $_SERVER['HTTP_CONTENT_ENCODING'] ?? '', 'ttl' => $_SERVER['HTTP_TTL'] ?? '', 'len' => strlen(file_get_contents('php://input'))]) . "\n", FILE_APPEND); http_response_code($u === '/push/gone' ? 410 : 201); exit; }
// remembers customers' checkout pages (cs_*.json) and subscriptions (sub_*.json); the file "down" makes every call fail
$D = '/tmp/stripemock'; $GET = $_SERVER['REQUEST_METHOD'] === 'GET';
if (is_file("$D/down")) { http_response_code(500); echo json_encode(['error' => ['message' => 'mock outage']]); exit; }
$rd = fn(string $glob) => array_map(fn($f) => json_decode(file_get_contents($f), true), glob("$D/$glob"));
if ($u === '/v1/customers') { echo json_encode(['id' => 'cus_' . ($_POST['metadata']['user'] ?? '0')]); exit; }
if ($u === '/v1/checkout/sessions' && $GET) { echo json_encode(['data' => array_values(array_filter($rd('cs_*.json'), fn($c) => $c['customer'] === $_GET['customer']))]); exit; }
if ($u === '/v1/checkout/sessions') {
    $c = ['id' => 'cs_' . bin2hex(random_bytes(6)), 'customer' => $_POST['customer'] ?? null, 'status' => 'open']; file_put_contents("$D/$c[id].json", json_encode($c));
    echo json_encode($c + ['url' => "https://checkout.stripe.com/c/pay/$c[id]"]); exit;
}
if (preg_match('#^/v1/checkout/sessions/(cs_\w+)/expire$#', $u, $m)) { $c = json_decode(file_get_contents("$D/$m[1].json"), true); $c['status'] = 'expired'; file_put_contents("$D/$m[1].json", json_encode($c)); echo json_encode($c); exit; }
if ($u === '/v1/subscriptions') { echo json_encode(['data' => array_values(array_filter($rd('sub_*.json'), fn($c) => $c['customer'] === $_GET['customer'] && $c['status'] !== 'canceled'))]); exit; }
if (preg_match('#^/v1/subscriptions/(\w+)$#', $u, $m) && $_SERVER['REQUEST_METHOD'] === 'DELETE' && is_file($f = "$D/sub_$m[1].json")) { $c = json_decode(file_get_contents($f), true); $c['status'] = 'canceled'; file_put_contents($f, json_encode($c)); echo json_encode($c); exit; }
if ($u === '/v1/billing_portal/sessions') { echo json_encode(['id'=>'bps_1','url'=>'https://billing.stripe.com/p/session/1']); exit; }
if (preg_match('#^/v1/subscriptions/(.+)$#', $u, $m) && $_SERVER['REQUEST_METHOD'] === 'GET' && is_file($f = '/tmp/stripemock/sub_' . basename($m[1]) . '.json')) { echo file_get_contents($f); exit; }
if (preg_match('#^/v1/subscriptions/(.+)$#', $u, $m)) { echo json_encode(['id'=>$m[1],'customer'=>'cus_1','status'=>$_SERVER['REQUEST_METHOD']==='DELETE'?'canceled':'active','current_period_end'=>time()+365*86400,'cancel_at_period_end'=>false,'items'=>['data'=>[['price'=>['unit_amount'=>7900,'recurring'=>['interval'=>'year']]]]],'metadata'=>['user'=>'1']]); exit; }
if (preg_match('#^/v1/customers/.+/balance_transactions$#', $u)) { echo json_encode(['id'=>'cbtxn_1']); exit; }
http_response_code(404); echo json_encode(['error'=>['message'=>'nope']]);
