<?php

declare(strict_types=1);

namespace OCA\LabExchangeDav\Mount;

use OC\Files\Mount\MountPoint;

final class PersonalMount extends MountPoint {
	#[\Override]
	public function getMountType(): string {
		return 'external';
	}
}
