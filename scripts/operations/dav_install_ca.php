<?php
[$cert, $pem] = json_decode(stream_get_contents(STDIN), true, 3, JSON_THROW_ON_ERROR);
if (!preg_match('/^exchange-([a-f0-9]{32})\.crt$/D', $cert, $id)
    || (openssl_x509_parse($pem)['subject']['CN'] ?? '') !== 'R50 ' . $id[1]) {
    exit(1);
}
$dir="/tmp/".bin2hex(random_bytes(12));
if(!mkdir($dir,0700))exit(1);
$path=$dir."/".$cert;
register_shutdown_function(function()use($path,$dir){unlink($path);rmdir($dir);});
file_put_contents($path,$pem);
$_SERVER["argv"]=$argv=["occ","security:certificates:import",$path];
$_SERVER["argc"]=$argc=count($argv);require "console.php";
