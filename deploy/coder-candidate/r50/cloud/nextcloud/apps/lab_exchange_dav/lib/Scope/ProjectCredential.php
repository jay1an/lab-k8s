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
			$this->config->setValueString(self::APP, $this->key($scope),
				json_encode(['scope' => $scope, 'password' => $password, 'ca' => $ca], JSON_THROW_ON_ERROR),
				lazy: true, sensitive: true);
			$current = $this->read($scope);
		}
		if ($current === null || $current['ca'] !== $ca || !hash_equals($current['password'], $password)) {
			throw new \RuntimeException('Project credential changed');
		}
	}

	public function remove(array $scope): void {
		if ($this->read($scope) !== null) {
			$this->config->deleteKey(self::APP, $this->key($scope));
		}
	}
}
