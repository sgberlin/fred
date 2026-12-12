<?php
@mkdir("/tmp/stripemock");
file_put_contents('/tmp/stripemock/log', $_SERVER['REQUEST_METHOD'].' '.$_SERVER['REQUEST_URI'].' '.file_get_contents('php://input')."\n", FILE_APPEND);
header('Content-Type: application/json');
$u = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
if (str_starts_with($u, '/push/')) { file_put_contents('/tmp/stripemock/push.log', json_encode(['path' => $u, 'auth' => $_SERVER['HTTP_AUTHORIZATION'] ?? '', 'enc' => $_SERVER['HTTP_CONTENT_ENCODING'] ?? '', 'ttl' => $_SERVER['HTTP_TTL'] ?? '', 'len' => strlen(file_get_contents('php://input'))]) . "\n", FILE_APPEND); http_response_code($u === '/push/gone' ? 410 : 201); exit; }
if ($u === '/v1/checkout/sessions') { echo json_encode(['id'=>'cs_1','url'=>'https://checkout.stripe.com/c/pay/cs_1']); exit; }
if ($u === '/v1/billing_portal/sessions') { echo json_encode(['id'=>'bps_1','url'=>'https://billing.stripe.com/p/session/1']); exit; }
if (preg_match('#^/v1/subscriptions/(.+)$#', $u, $m) && $_SERVER['REQUEST_METHOD'] === 'GET' && is_file($f = '/tmp/stripemock/sub_' . basename($m[1]) . '.json')) { echo file_get_contents($f); exit; }
if (preg_match('#^/v1/subscriptions/(.+)$#', $u, $m)) { echo json_encode(['id'=>$m[1],'customer'=>'cus_1','status'=>$_SERVER['REQUEST_METHOD']==='DELETE'?'canceled':'active','current_period_end'=>time()+365*86400,'cancel_at_period_end'=>false,'items'=>['data'=>[['price'=>['unit_amount'=>7900,'recurring'=>['interval'=>'year']]]]],'metadata'=>['user'=>'1']]); exit; }
if (preg_match('#^/v1/customers/.+/balance_transactions$#', $u)) { echo json_encode(['id'=>'cbtxn_1']); exit; }
http_response_code(404); echo json_encode(['error'=>['message'=>'nope']]);
