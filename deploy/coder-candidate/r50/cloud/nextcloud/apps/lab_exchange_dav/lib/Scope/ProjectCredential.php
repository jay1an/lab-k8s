<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Scope;

use OCP\IAppConfig;

/** Credentials for Home-only views have no parent Files External mount. */
final class ProjectCredential {
	private const APP = 'lab_exchange_dav';

	public function __construct(private IAppConfig $config) {
	}

	private function key(array $scope): string {
		$id = $scope['storage_id'] ?? '';
		if (!is_string($id) || !preg_match('/^[a-f0-9]{32}$/D', $id)) {
			throw new \InvalidArgumentException('Invalid project scope');
		}
		return 'projects-' . $id;
	}

	private function validCA(string $ca): bool {
		return defined('CURLOPT_CAINFO_BLOB') && strlen($ca) <= 8192
			&& substr_count($ca, '-----BEGIN CERTIFICATE-----') === 1 && openssl_x509_read($ca) !== false;
	}

	/** Bind the secret to the whole normalized scope, including the owner
	 * and the namespace. Do not accept a copied record or an old endpoint.
	 */
	public function read(array $scope): ?array {
		$raw = $this->config->getValueString(self::APP, $this->key($scope), '', true);
		if ($raw === '') {
			return null;
		}
		$record = json_decode($raw, true, 16, JSON_THROW_ON_ERROR);
		$password = $record['password'] ?? null;
		if (($record['scope'] ?? null) !== $scope || !is_string($password)
			|| !preg_match('/^[a-f0-9]{64}$/D', $password)) {
			throw new \RuntimeException('Project credential does not match its scope');
		}
		$ca = $record['ca'] ?? null;
		if (!is_string($ca) || !$this->validCA($ca)) {
			throw new \RuntimeException('Project certificate unavailable');
		}
		return ['password' => $password, 'ca' => $ca];
	}

	public function install(array $scope, #[\SensitiveParameter] string $password, string $ca): void {
		if (!preg_match('/^[a-f0-9]{64}$/D', $password) || !$this->validCA($ca)) {
			throw new \InvalidArgumentException('Invalid project credential');
		}
		$current = $this->read($scope);
		if ($current === null) {
			$this->store($scope, $password, $ca);
			$current = $this->read($scope);
		}
		if ($current === null || $current['ca'] !== $ca || !hash_equals($current['password'], $password)) {
			throw new \RuntimeException('Project credential changed');
		}
	}

	/** The operator serializes renewal with mount changes. Keep the same credential. */
	public function renew(array $scope, string $previous, string $next): void {
		$current = $this->read($scope);
		if ($current === null || !in_array($current['ca'], [$previous, $next], true) || !$this->validCA($next)) {
			throw new \RuntimeException('Unexpected project certificate');
		}
		if ($current['ca'] !== $next) {
			$this->store($scope, $current['password'], $next);
			$verified = $this->read($scope);
			if ($verified === null || $verified['ca'] !== $next || !hash_equals($verified['password'], $current['password'])) {
				throw new \RuntimeException('Project certificate was not renewed');
			}
		}
	}

	private function store(array $scope, #[\SensitiveParameter] string $password, string $ca): void {
		$this->config->setValueString(self::APP, $this->key($scope),
			json_encode(['scope' => $scope, 'password' => $password, 'ca' => $ca], JSON_THROW_ON_ERROR),
			lazy: true, sensitive: true);
	}

	public function remove(array $scope): void {
		if ($this->read($scope) !== null) {
			$this->config->deleteKey(self::APP, $this->key($scope));
		}
	}
}
