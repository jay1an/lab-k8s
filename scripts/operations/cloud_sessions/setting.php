<?php

declare(strict_types=1);

// Run only via the PHP CLI in the existing Nextcloud app container. No access
// to user data, no config.php rewrites, no broad replacement of config files.
if (PHP_SAPI !== 'cli' || !in_array($argv[1] ?? '', ['inspect', 'install', 'remove'], true)) {
    exit(1);
}
$dir = getcwd() . '/config';
if ($dir !== $argv[3] . '/config' || (string)posix_geteuid() !== $argv[4]) {
    exit(2);
}
$path = $dir . '/lab-cloud-session.config.php';
$body = base64_decode($argv[2], true);
if ($body === false || realpath($dir) !== $dir || !is_writable($dir) || !str_starts_with($body, '<?php')) {
    exit(2);
}
token_get_all($body, TOKEN_PARSE);

function installed(string $path, string $body): bool {
    clearstatcache(true, $path);
    if (is_link($path)) {
        exit(3);
    }
    if (!file_exists($path)) {
        return false;
    }
    if (!is_file($path) || (fileperms($path) & 0777) !== 0600 || fileowner($path) !== posix_geteuid()
        || stat($path)['nlink'] !== 1 || file_get_contents($path) !== $body) {
        exit(4);
    }
    return true;
}

$present = installed($path, $body);
if ($argv[1] === 'install' && !$present) {
    $tmp = $dir . '/.lab-cloud-session-' . bin2hex(random_bytes(16));
    umask(0077);
    $handle = fopen($tmp, 'xb');
    if (!$handle) {
        exit(5);
    }
    try {
        if (fwrite($handle, $body) !== strlen($body) || !fflush($handle) || !fsync($handle)
            || file_get_contents($tmp) !== $body || !link($tmp, $path)) {
            throw new RuntimeException('configuration installation failed');
        }
    } finally {
        fclose($handle);
        unlink($tmp);
    }
} elseif ($argv[1] === 'remove' && $present && !unlink($path)) {
    exit(6);
}
echo installed($path, $body) ? 'installed' : 'absent';
