<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\AppInfo;

use OCA\Files_External\Event\StorageDeletedEvent;
use OCA\Files_External\Lib\Config\IBackendProvider;
use OCA\Files_External\Service\BackendService;
use OCA\LabExchangeDav\Backend\ExchangeDAV;
use OCA\LabExchangeDav\Event\RevokeScopeOnDelete;
use OCP\AppFramework\App;
use OCP\AppFramework\Bootstrap\IBootContext;
use OCP\AppFramework\Bootstrap\IBootstrap;
use OCP\AppFramework\Bootstrap\IRegistrationContext;

class Application extends App implements IBootstrap, IBackendProvider {
	public function __construct(array $urlParams = []) {
		parent::__construct('lab_exchange_dav', $urlParams);
	}

	public function register(IRegistrationContext $context): void {
		$context->registerEventListener(StorageDeletedEvent::class, RevokeScopeOnDelete::class);
	}

	public function boot(IBootContext $context): void {
		$context->injectFn(function (BackendService $backendService): void {
			$backendService->registerBackendProvider($this);
		});
	}

	public function getBackends() {
		return [$this->getContainer()->get(ExchangeDAV::class)];
	}
}
