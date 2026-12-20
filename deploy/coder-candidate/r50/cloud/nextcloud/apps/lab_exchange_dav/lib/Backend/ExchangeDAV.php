<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Backend;

use OCA\Files_External\Lib\Auth\Password\Password;
use OCA\Files_External\Lib\Backend\DAV;
use OCA\Files_External\Lib\StorageConfig;
use OCA\Files_External\Service\BackendService;
use OCA\LabExchangeDav\Storage\ExchangeDAV as ExchangeDAVStorage;
use OCP\IL10N;
use OCP\IUser;

class ExchangeDAV extends DAV {
	public function __construct(IL10N $l, Password $legacyAuth) {
		parent::__construct($l, $legacyAuth);
		$this
			->setIdentifier('lab-exchange-dav')
			->setStorageClass(ExchangeDAVStorage::class)
			->setText($l->t('Lab exchange WebDAV (targeted local access)'))
			->setAllowedVisibility(BackendService::VISIBILITY_ADMIN)
			->setVisibility(BackendService::VISIBILITY_ADMIN);
	}

	public function manipulateStorageConfig(StorageConfig &$storage, ?IUser $user = null): void {
		$storage->setBackendOption('lab_exchange_owner', $user?->getUID());
	}
}
