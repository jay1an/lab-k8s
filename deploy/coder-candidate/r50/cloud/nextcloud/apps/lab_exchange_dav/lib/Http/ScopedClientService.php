<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Http;

use OCP\Http\Client\IClient;
use OCP\Http\Client\IClientService;
use OCP\IConfig;

class ScopedClientService implements IClientService {
	/**
	 * @param array<string, mixed> $scope
	 */
	public function __construct(
		private IClientService $inner,
		private array $scope,
		private IConfig $config,
	) {
	}

	public function newClient(): IClient {
		return new ScopedClient($this->inner->newClient(), $this->scope, $this->config);
	}
}
