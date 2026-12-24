<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Storage;

use OCP\Files\GenericFileException;
use OCP\Files\NotPermittedException;

final class PersonalDAV extends ExchangeDAV {
	private string $view;

	/** @param array<string, mixed> $parameters */
	public function __construct(array $parameters) {
		$view = $parameters['lab_personal_view'] ?? '';
		if (!in_array($view, ['projects', 'runs'], true)) {
			throw new \InvalidArgumentException('Unknown personal view');
		}
		$this->view = $view;
		parent::__construct($parameters);
	}

	/** Derive a fixed sibling URL only after validating the original grant. */
	#[\Override]
	protected function route(array $scope): array {
		$this->root = '/' . $scope['storage_id'] . '-' . $this->view . '/';
		$scope['root'] = $this->root;
		$scope['base_path'] = $scope['path'] . $this->root;
		return $scope;
	}

	#[\Override]
	public function needsPartFile(): bool {
		// The DAV service stages each PUT on the destination volume. It
		// deliberately does not expose MOVE, even for a .part file.
		return false;
	}

	#[\Override]
	public function writeStream(string $path, $stream, ?int $size = null): int {
		if ($this->view !== 'projects') {
			throw new NotPermittedException('Read-only results');
		}
		// Mirror DAV's temporary file, but do not send it on close after
		// a failed read, interrupted upload or out-of-space condition.
		$file = tmpfile();
		if ($file === false) {
			throw new GenericFileException('Upload storage unavailable');
		}
		try {
			$count = stream_copy_to_stream($stream, $file);
			if ($count === false || !feof($stream) || !fflush($file)
				|| ($size !== null && $size >= 0 && $count !== $size)) {
				throw new GenericFileException('Incomplete project upload');
			}
			$this->uploadFile(stream_get_meta_data($file)['uri'], $path);
			return $count;
		} finally {
			fclose($file);
			if (is_resource($stream)) {
				fclose($stream);
			}
		}
	}
}
