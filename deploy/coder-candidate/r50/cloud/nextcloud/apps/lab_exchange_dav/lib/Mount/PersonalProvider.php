<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Mount;

use OC\Files\Storage\Wrapper\PermissionsMask;
use OCA\Files_External\Lib\StorageConfig;
use OCA\Files_External\Service\GlobalStoragesService;
use OCA\LabExchangeDav\Scope\ScopeStore;
use OCA\LabExchangeDav\Scope\ProjectCredential;
use OCA\LabExchangeDav\Storage\PersonalDAV;
use OCP\Constants;
use OCP\Files\Config\IMountProvider;
use OCP\Files\Storage\IStorageFactory;
use OCP\IConfig;
use OCP\IUser;
use OCP\Server;
use Psr\Log\LoggerInterface;

/**
 * Each owner has either a Home-only grant or an explicit opt-in tied to
 * one external storage mount. Ambiguous or stale grants expose nothing.
 */
final class PersonalProvider implements IMountProvider {
	public const FOLDERS = ['projects' => '我的项目', 'runs' => '训练结果'];

	public function __construct(
		private ScopeStore $scopes,
		private IConfig $config,
		private LoggerInterface $logger,
	) {
	}

	public function getMountsForUser(IUser $user, IStorageFactory $loader): array {
		if (!$user->isEnabled()) {
			return [];
		}
		try {
			$grant = $this->grant($user);
			if ($grant === null) {
				return [];
			}
			$mounts = [];
			foreach (self::FOLDERS as $view => $name) {
				$storage = new PersonalDAV(['lab_personal_view' => $view] + $grant);
				$storage->setOwner($user->getUID());
				$mask = Constants::PERMISSION_READ;
				if ($view === 'projects') {
					$mask |= Constants::PERMISSION_CREATE | Constants::PERMISSION_UPDATE;
				}
				$mounts[] = new PersonalMount(
					new PermissionsMask(['storage' => $storage, 'mask' => $mask]),
					'/' . $user->getUID() . '/files/' . $name,
					null, $loader,
					['enable_sharing' => false, 'readonly' => $view === 'runs',
						'filesystem_check_changes' => 1, 'previews' => false],
					null, self::class
				);
			}
			return $mounts;
		} catch (\Throwable $e) {
			// Never include the endpoint, user, or credentials in a diagnostic.
			$this->logger->warning('Personal mounts unavailable (' . get_class($e) . ')');
			return [];
		}
	}

	private function grant(IUser $user): ?array {
		$uid = $user->getUID();
		$owners = array_values(array_filter($this->scopes->all(),
			static fn ($entry) => is_array($entry) && ($entry['owner'] ?? null) === $uid));
		if (count($owners) !== 1) {
			return null;
		}
		$scope = $owners[0];
		if ($scope !== $this->scopes->normalize($uid, $scope['host'], $scope['root'])) {
			return null;
		}
		$id = $this->config->getAppValue('lab_exchange_dav', 'views-' . $scope['storage_id'], '');
		$secret = Server::get(ProjectCredential::class)->read($scope);
		if ($secret !== null) {
			if ($id !== '') {
				return null;
			}
			return ['lab_exchange_owner' => $uid, 'user' => $uid, 'host' => $scope['host'],
				'root' => $scope['root'], 'password' => $secret['password'], 'lab_project_ca' => $secret['ca'], 'secure' => true, 'verify' => true];
		}
		if (!preg_match('/^[1-9][0-9]*$/D', $id)) {
			return null;
		}
		$mount = Server::get(GlobalStoragesService::class)->getStorage((int)$id);
		if ((string)$mount->getId() !== $id
			|| $mount->getType() !== StorageConfig::MOUNT_TYPE_ADMIN
			|| trim($mount->getMountPoint(), '/') !== '我的实验文件'
			|| $mount->getBackend()->getIdentifier() !== 'lab-exchange-dav'
			|| $mount->getAuthMechanism()->getIdentifier() !== 'password::password'
			|| $mount->getApplicableUsers() !== [$uid] || $mount->getApplicableGroups()
			|| !in_array($mount->getMountOption('enable_sharing'), [false, 0, '0', 'false'], true)
			|| !in_array($mount->getMountOption('readonly'), [false, 0, '0', 'false'], true)) {
			return null;
		}
		// ExchangeDAV rechecks the actual username, host, TLS and root on use.
		$mount->getAuthMechanism()->manipulateStorageConfig($mount, $user);
		$mount->getBackend()->manipulateStorageConfig($mount, $user);
		return $mount->getBackendOptions();
	}
}
