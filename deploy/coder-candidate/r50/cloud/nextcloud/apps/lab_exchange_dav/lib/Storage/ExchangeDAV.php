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
		if (isset($parameters['lab_project_ca'])) {
			$scope['project_ca'] = $parameters['lab_project_ca'];
		}
		$scope = $this->route($scope);
		$this->scope = $scope;
		$this->httpClientService = new ScopedClientService(
			$this->httpClientService,
			$scope,
			Server::get(IConfig::class),
		);
	}

	/** @param array<string, mixed> $scope @return array<string, mixed> */
	protected function route(array $scope): array {
		return $scope;
	}

	/**
	 * Exchange uses the storage server's write time. It does not implement
	 * DAV:lastmodified. Decline the optional timestamp update just as the
	 * native DAV adapter does on HTTP 501. Nextcloud's View::touch() checks
	 * existence and stores the client's timestamp in its own metadata.
	 *
	 * Never send PROPPATCH or create an empty file here, including when the
	 * destination has moved since the upload.
	 */
	#[\Override]
	public function touch(string $path, ?int $mtime = null): bool {
		return false;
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
		if (isset($this->scope['project_ca'])) {
			$this->client->addCurlSetting(CURLOPT_CAINFO_BLOB, $this->scope['project_ca']);
		}
		$resolve = ScopeStore::testResolve($this->scope);
		if ($resolve !== null) {
			$this->client->addCurlSetting(CURLOPT_RESOLVE, [$resolve]);
		}
	}
}
