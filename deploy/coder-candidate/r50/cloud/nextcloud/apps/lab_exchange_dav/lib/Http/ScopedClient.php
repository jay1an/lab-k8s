<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Http;

use OCA\LabExchangeDav\Scope\ScopeStore;
use OCP\Http\Client\IClient;
use OCP\Http\Client\IPromise;
use OCP\Http\Client\IResponse;
use OCP\Http\Client\LocalServerException;
use OCP\ICertificateManager;
use OCP\IConfig;
use Psr\Http\Message\RequestInterface;
use Psr\Http\Message\ResponseInterface;

class ScopedClient implements IClient {
	/** @param array<string, mixed> $scope */
	public function __construct(
		private IClient $inner,
		private array $scope,
		private IConfig $config,
	) {
	}

	/** @return array{0: string, 1: array<string, mixed>} */
	private function guarded(string $uri, array $options): array {
		$parts = parse_url($uri);
		if (!is_array($parts)
			|| ($parts['scheme'] ?? '') !== 'https'
			|| ($parts['host'] ?? '') !== $this->scope['dns']
			|| ($parts['port'] ?? null) !== 8443
			|| isset($parts['user']) || isset($parts['pass'])
			|| isset($parts['fragment'])) {
			throw new LocalServerException('exchange DAV request is outside the pinned account/service/root scope');
		}
		$path = rawurldecode((string)($parts['path'] ?? ''));
		if (str_contains($path, "\0")
			|| preg_match('#(^|/)\.\.?(/|$)#', $path)
			|| !str_starts_with($path, $this->scope['base_path'])) {
			throw new LocalServerException('exchange DAV request is outside the pinned account/service/root scope');
		}
		if (array_key_exists('verify', $options) && $options['verify'] === false) {
			throw new LocalServerException('exchange DAV TLS verification cannot be disabled');
		}
		// Storage DAV passes boolean true, which would override the Nextcloud
		// client's own bundle default. Pin the instance certificate bundle
		// explicitly so imported test/pilot CAs and hostname verification are
		// both retained.
		$options['verify'] = \OCP\Server::get(ICertificateManager::class)->getAbsoluteBundlePath();
		// Home-only certificates are local to one owner and one service.
		// Do not add a private CA to the Nextcloud-wide trust store.
		if (isset($this->scope['project_ca'])) {
			$options['curl'][CURLOPT_CAINFO_BLOB] = $this->scope['project_ca'];
		}
		$options['nextcloud']['allow_local_address'] = true;
		$options['allow_redirects'] = false;
		$proxy = $this->proxyOptions();
		if ($proxy !== null) {
			$options['proxy'] = $proxy;
		}
		$resolve = ScopeStore::testResolve($this->scope);
		if ($resolve !== null) {
			$options['curl'][CURLOPT_RESOLVE] = [$resolve];
			$options['curl'][CURLOPT_HTTP_VERSION] = CURL_HTTP_VERSION_2TLS;
		}
		return [$uri, $options];
	}

	/** @return array<string, mixed>|null */
	private function proxyOptions(): ?array {
		$proxyHost = $this->config->getSystemValueString('proxy', '');
		if ($proxyHost === '') {
			return null;
		}
		$proxyUserPwd = $this->config->getSystemValueString('proxyuserpwd', '');
		if ($proxyUserPwd !== '') {
			$proxyHost = $proxyUserPwd . '@' . $proxyHost;
		}
		$exclude = $this->config->getSystemValue('proxyexclude', []);
		if (is_string($exclude) && $exclude !== '') {
			$exclude = array_map('trim', explode(',', $exclude));
		}
		if (!is_array($exclude)) {
			$exclude = [];
		}
		$exclude[] = $this->scope['dns'];
		return [
			'http' => $proxyHost,
			'https' => $proxyHost,
			'no' => array_values(array_unique($exclude)),
		];
	}

	public function get(string $uri, array $options = []): IResponse {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->get($uri, $options);
	}

	public function head(string $uri, array $options = []): IResponse {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->head($uri, $options);
	}

	public function post(string $uri, array $options = []): IResponse {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->post($uri, $options);
	}

	public function put(string $uri, array $options = []): IResponse {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->put($uri, $options);
	}

	public function patch(string $uri, array $options = []): IResponse {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->patch($uri, $options);
	}

	public function delete(string $uri, array $options = []): IResponse {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->delete($uri, $options);
	}

	public function options(string $uri, array $options = []): IResponse {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->options($uri, $options);
	}

	public function getResponseFromThrowable(\Throwable $e): IResponse {
		return $this->inner->getResponseFromThrowable($e);
	}

	public function request(string $method, string $uri, array $options = []): IResponse {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->request($method, $uri, $options);
	}

	public function sendRequest(RequestInterface $request): ResponseInterface {
		throw new LocalServerException('exchange DAV PSR sendRequest is disabled; use the scoped get/put path');
	}

	public function getAsync(string $uri, array $options = []): IPromise {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->getAsync($uri, $options);
	}

	public function headAsync(string $uri, array $options = []): IPromise {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->headAsync($uri, $options);
	}

	public function postAsync(string $uri, array $options = []): IPromise {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->postAsync($uri, $options);
	}

	public function putAsync(string $uri, array $options = []): IPromise {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->putAsync($uri, $options);
	}

	public function deleteAsync(string $uri, array $options = []): IPromise {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->deleteAsync($uri, $options);
	}

	public function optionsAsync(string $uri, array $options = []): IPromise {
		[$uri, $options] = $this->guarded($uri, $options);
		return $this->inner->optionsAsync($uri, $options);
	}
}
