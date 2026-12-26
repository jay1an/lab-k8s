<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Scope;

use OCP\IConfig;

class ScopeStore {
	private const APP = 'lab_exchange_dav';
	private const KEY = 'scopes';
	private const USER_RE = '/^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/D';
	private const HOST_RE = '/^exchange-dav-([0-9a-f]{32})\.coder-u-([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.svc$/D';

	public function __construct(private IConfig $config) {
	}

	/** @param array<string, mixed> $scope */
	public static function testResolve(array $scope): ?string {
		$value = getenv('W4_EXCHANGE_TEST_RESOLVE');
		if (!is_string($value) || $value === '') {
			return null;
		}
		$parts = explode(':', $value);
		if (count($parts) !== 3
			|| $parts[0] !== ($scope['dns'] ?? null)
			|| $parts[1] !== '8443'
			|| $parts[2] !== '127.0.0.1') {
			return null;
		}
		return $value;
	}

	/** @return list<array<string, mixed>> */
	public function all(): array {
		$raw = $this->config->getAppValue(self::APP, self::KEY, '[]');
		$values = json_decode($raw, true);
		if (!is_array($values)) {
			throw new \RuntimeException('exchange DAV scope configuration is invalid');
		}
		return array_values($values);
	}

	/** @param list<array<string, mixed>> $scopes */
	private function save(array $scopes): void {
		$json = json_encode(array_values($scopes), JSON_UNESCAPED_SLASHES);
		if ($json === false) {
			throw new \RuntimeException('unable to encode exchange DAV scopes');
		}
		$this->config->setAppValue(self::APP, self::KEY, $json);
	}

	/** @return array<string, mixed> */
	public function normalize(string $user, string $hostUrl, string $root): array {
		if (!preg_match(self::USER_RE, $user) || str_contains($user, '..')) {
			throw new \InvalidArgumentException('invalid exchange Nextcloud user');
		}
		if (!str_starts_with($hostUrl, 'https://')) {
			if (str_starts_with($hostUrl, 'http://')) {
				throw new \InvalidArgumentException('exchange DAV scope requires HTTPS');
			}
			$hostUrl = 'https://' . $hostUrl;
		}
		$parts = parse_url($hostUrl);
		if (!is_array($parts)
			|| ($parts['scheme'] ?? '') !== 'https'
			|| !isset($parts['host'], $parts['port'], $parts['path'])
			|| $parts['port'] !== 8443
			|| isset($parts['user']) || isset($parts['pass'])
			|| isset($parts['query']) || isset($parts['fragment'])) {
			throw new \InvalidArgumentException('exchange DAV host must be exact HTTPS host:8443/<user>');
		}
		$dns = (string)$parts['host'];
		if (!preg_match(self::HOST_RE, $dns, $match)) {
			throw new \InvalidArgumentException('exchange DAV service DNS is not a bound exchange service');
		}
		$path = (string)$parts['path'];
		if ($path !== '/' . $user) {
			throw new \InvalidArgumentException('exchange DAV host path must be exactly the bound user');
		}
		$rootNormalized = '/' . trim($root, '/') . '/';
		if ($rootNormalized !== '/' . $match[1] . '/') {
			throw new \InvalidArgumentException('exchange DAV root must be the bound storage_id');
		}
		$authority = $dns . ':8443';
		return [
			'owner' => $user,
			'user' => $user,
			'dns' => $dns,
			'port' => 8443,
			'host' => $authority . $path,
			'path' => $path,
			'root' => $rootNormalized,
			'base_path' => $path . '/' . $match[1] . '/',
			'storage_id' => $match[1],
			'namespace' => 'coder-u-' . $match[2],
		];
	}

	/** @return array<string, mixed>|null */
	public function find(string $owner, string $davUser, string $host, string $root): ?array {
		if ($owner === '' || $owner !== $davUser) {
			return null;
		}
		$expectedRoot = '/' . trim($root, '/') . '/';
		foreach ($this->all() as $scope) {
			if (is_array($scope)
				&& ($scope['owner'] ?? null) === $owner
				&& ($scope['user'] ?? null) === $davUser
				&& ($scope['host'] ?? null) === $host
				&& ($scope['root'] ?? null) === $expectedRoot
				&& ($scope['port'] ?? null) === 8443) {
				return $scope;
			}
		}
		return null;
	}

	/** @return array<string, mixed> */
	public function add(string $user, string $hostUrl, string $root): array {
		$entry = $this->normalize($user, $hostUrl, $root);
		$scopes = $this->all();
		foreach ($scopes as $scope) {
			if (is_array($scope) && ($scope['owner'] ?? null) === $user) {
				if ($scope === $entry) {
					return $entry;
				}
				throw new \InvalidArgumentException('a different exchange DAV scope already exists for this user');
			}
		}
		$scopes[] = $entry;
		$this->save($scopes);
		return $entry;
	}

	public function revoke(string $user, string $hostUrl, string $root): bool {
		$entry = $this->normalize($user, $hostUrl, $root);
		$scopes = $this->all();
		$kept = [];
		$removed = false;
		$hadUser = false;
		foreach ($scopes as $scope) {
			if (is_array($scope) && ($scope['owner'] ?? null) === $user) {
				$hadUser = true;
				if ($scope === $entry) {
					$removed = true;
					continue;
				}
			}
			$kept[] = $scope;
		}
		if ($hadUser && !$removed) {
			throw new \InvalidArgumentException('exchange DAV scope does not match the pinned user/host/root');
		}
		if ($removed) {
			\OCP\Server::get(ProjectCredential::class)->remove($entry);
			$this->save($kept);
			$this->config->deleteAppValue(self::APP, 'views-' . $entry['storage_id']);
		}
		return $removed;
	}
}
