<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Mount;

use OC\Files\Storage\Wrapper\PermissionsMask;
use OCA\Files_External\Lib\StorageConfig;
use OCA\Files_External\Service\GlobalStoragesService;
use OCA\LabExchangeDav\Scope\ScopeStore;
use OCA\LabExchangeDav\Storage\PersonalDAV;
use OCP\Constants;
use OCP\Files\Config\IMountProvider;
use OCP\Files\Storage\IStorageFactory;
use OCP\IConfig;
use OCP\IUser;
use OCP\Server;
use Psr\Log\LoggerInterface;

/**
 * The existing single-user exchange grant is the sole source of credentials.
 * The opt-in is tied to its mount ID, so recreating a mount requires a fresh
 * decision. No persistent external mount or second password is created.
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
			$grant->getAuthMechanism()->manipulateStorageConfig($grant, $user);
			$grant->getBackend()->manipulateStorageConfig($grant, $user);
			$mounts = [];
			foreach (self::FOLDERS as $view => $name) {
				$storage = new PersonalDAV(['lab_personal_view' => $view] + $grant->getBackendOptions());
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

	private function grant(IUser $user): ?StorageConfig {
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
		return $mount;
	}
}
