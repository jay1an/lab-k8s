<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Event;

use OCA\Files_External\Event\StorageDeletedEvent;
use OCA\LabExchangeDav\Scope\ScopeStore;
use OCP\EventDispatcher\Event;
use OCP\EventDispatcher\IEventListener;
use Psr\Log\LoggerInterface;

/** @implements IEventListener<StorageDeletedEvent> */
class RevokeScopeOnDelete implements IEventListener {
	public function __construct(private ScopeStore $scopes, private LoggerInterface $logger) {
	}

	public function handle(Event $event): void {
		if (!$event instanceof StorageDeletedEvent) {
			return;
		}
		$config = $event->getOldConfig();
		if ($config->getBackend()->getIdentifier() !== 'lab-exchange-dav') {
			return;
		}
		$options = $config->getBackendOptions();
		$host = (string)($options['host'] ?? '');
		$root = (string)($options['root'] ?? '');
		if ($host === '' || $root === '') {
			return;
		}
		foreach ($config->getApplicableUsers() as $user) {
			try {
				$this->scopes->revoke((string)$user, $host, $root);
			} catch (\Throwable $e) {
				$this->logger->warning('Could not revoke exchange DAV scope for ' . $user . ': ' . $e->getMessage());
			}
		}
	}
}
