<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Storage;

use OC\Files\Storage\DAV;
use OCA\LabExchangeDav\Http\ScopedClientService;
use OCA\LabExchangeDav\Scope\ScopeStore;
use OCP\IConfig;
use OCP\Server;

class ExchangeDAV extends DAV {
	/** @var array<string, mixed> */
	private array $scope;

	/** @param array<string, mixed> $parameters */
	public function __construct(array $parameters) {
		parent::__construct($parameters);
		if ($this->secure !== true || $this->verify !== true) {
			throw new \Exception('exchange DAV requires HTTPS with certificate verification');
		}
		$owner = $parameters['lab_exchange_owner'] ?? null;
		if (!is_string($owner) || $owner === '') {
			throw new \Exception('exchange DAV requires a bound Nextcloud owner');
		}
		$scope = Server::get(ScopeStore::class)->find($owner, (string)$this->user, (string)$this->host, (string)$this->root);
		if ($scope === null) {
			throw new \Exception('exchange DAV scope is not allowed');
		}
		$this->scope = $scope;
		$this->httpClientService = new ScopedClientService(
			$this->httpClientService,
			$scope,
			Server::get(IConfig::class),
		);
	}

	protected function init(): void {
		parent::init();
		if ($this->client === null) {
			return;
		}
		// The Sabre client is used by Files External for PROPFIND/stat/move and
		// does not apply Nextcloud's global local-address policy. The scope was
		// already checked at construction; still forbid redirects and force the
		// exact host to bypass a configured proxy.
		$this->client->addCurlSetting(CURLOPT_FOLLOWLOCATION, false);
		$config = Server::get(IConfig::class);
		$exclude = $config->getSystemValue('proxyexclude', []);
		if (is_string($exclude) && $exclude !== '') {
			$exclude = array_map('trim', explode(',', $exclude));
		}
		if (!is_array($exclude)) {
			$exclude = [];
		}
		$exclude[] = $this->scope['dns'];
		$this->client->addCurlSetting(CURLOPT_NOPROXY, implode(',', array_values(array_unique($exclude))));
		$resolve = ScopeStore::testResolve($this->scope);
		if ($resolve !== null) {
			$this->client->addCurlSetting(CURLOPT_RESOLVE, [$resolve]);
		}
	}
}
