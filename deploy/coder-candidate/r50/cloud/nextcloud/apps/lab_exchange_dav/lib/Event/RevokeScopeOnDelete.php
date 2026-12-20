<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Event;

use OCA\Files_External\Event\StorageDeletedEvent;
use OCA\Files_External\Service\GlobalStoragesService;
use OCA\LabExchangeDav\Scope\ScopeStore;
use OCP\EventDispatcher\Event;
use OCP\EventDispatcher\IEventListener;
use Psr\Log\LoggerInterface;

/** @implements IEventListener<StorageDeletedEvent> */
class RevokeScopeOnDelete implements IEventListener {
	public function __construct(
		private ScopeStore $scopes,
		private GlobalStoragesService $storages,
		private LoggerInterface $logger,
	) {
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
			$user = (string)$user;
			if ($this->hasRemainingMountFor($user)) {
				continue;
			}
			try {
				$this->scopes->revoke($user, $host, $root);
			} catch (\Throwable $e) {
				$this->logger->warning('Could not revoke exchange DAV scope for ' . $user . ': ' . $e->getMessage());
			}
		}
	}

	/** Do not revoke a scope that a remaining or new authorization still uses. */
	private function hasRemainingMountFor(string $user): bool {
		foreach ($this->storages->getStorageForAllUsers() as $remaining) {
			if ($remaining->getBackend()->getIdentifier() !== 'lab-exchange-dav') {
				continue;
			}
			$groups = $remaining->getApplicableGroups();
			$users = $remaining->getApplicableUsers();
			if ($groups || !$users || in_array($user, $users, true)) {
				return true;
			}
		}
		return false;
	}
}
