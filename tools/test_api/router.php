<?php
// local stand-in for the Hostinger .htaccess rules
$root = getenv('DOCROOT'); $p = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
if (preg_match('#^/api/?(.*)$#', $p, $m)) { $_GET['r'] = $m[1]; chdir("$root/api"); require "$root/api/index.php"; return true; }
if ($p !== '/' && !is_file($root.$p) && is_file($root.rtrim($p,'/').'.html')) { header('Content-Type: text/html'); readfile($root.rtrim($p,'/').'.html'); return true; }
return false;
