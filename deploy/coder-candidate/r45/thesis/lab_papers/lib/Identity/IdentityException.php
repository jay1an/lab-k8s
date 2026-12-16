<?php
declare(strict_types=1);

namespace OCA\LabPapers\Identity;

/** Stable, non-sensitive error for W2 HTTP mapping. */
final class IdentityException extends \RuntimeException {
    public function __construct(public readonly string $errorCode, string $message, int $status = 400) {
        parent::__construct($message, $status);
    }
}
