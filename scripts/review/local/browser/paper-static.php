<?php
// Router for php -S in the disposable release test only. Give just the
// paper assets the same long cache lifetime seen on the lab web server.
$path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
if (PHP_SAPI !== 'cli-server'
    || !preg_match('~^/apps/lab_papers/(?:js/r46/[a-z]+\.js|css/r46/workspace\.css)$~D', $path)) {
    return false;
}
$file = getcwd() . $path;
if (!is_file($file)) {
    return false;
}
header('Cache-Control: private, max-age=15778463');
header('Content-Type: ' . (str_ends_with($file, '.js') ? 'application/javascript' : 'text/css'));
readfile($file);
