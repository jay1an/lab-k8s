<?php

declare(strict_types=1);

namespace OCA\LabPapers;

use OCP\IURLGenerator;
use OCP\Util;

/** In-place releases keep the installed app version, but not the asset bytes. */
final class WorkspaceAssets
{
    private const SCRIPT = 'js/r46/workspace.js';
    private const STYLE = 'css/r46/workspace.css';

    private static function version(): string
    {
        $root = dirname(__DIR__);
        $scripts = glob($root . '/js/r46/*.js', GLOB_ERR);
        if (!$scripts || !in_array($root . '/' . self::SCRIPT, $scripts, true)) {
            throw new \RuntimeException('missing paper scripts');
        }
        $hash = hash_init('sha256');
        foreach ([$root . '/' . self::STYLE, ...$scripts] as $path) {
            $digest = hash_file('sha256', $path, true);
            if ($digest === false) {
                throw new \RuntimeException('cannot read paper assets');
            }
            hash_update($hash, basename($path) . "\0" . $digest);
        }
        return substr(hash_final($hash), 0, 20);
    }

    public static function register(IURLGenerator $urls, string $nonce): void
    {
        $params = ['v' => self::version()];
        Util::addHeader('link', [
            'rel' => 'stylesheet',
            'href' => $urls->linkTo('lab_papers', self::STYLE, $params),
        ]);
        // Nextcloud adds defer to an external script registered via addHeader.
        // Keep the framework-supplied nonce and the application's own web root.
        Util::addHeader('script', [
            'nonce' => $nonce,
            'src' => $urls->linkTo('lab_papers', self::SCRIPT, $params),
        ], '');
    }
}
