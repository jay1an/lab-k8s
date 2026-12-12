<?php
// Execute the pinned user_oidc group filter without booting Nextcloud.
// Only the settings reader, event infrastructure and logger are test doubles.
namespace OCP\EventDispatcher {
    class Event {
        public function __construct() {}
    }
    class IEventDispatcher {
        public function dispatchTyped($event): void {}
    }
}
namespace Psr\Log {
    class LoggerInterface {
        public function debug($message): void {}
    }
}
namespace OCA\UserOIDC\Service {
    if (PHP_SAPI !== 'cli' || $argc !== 3) {
        exit("Usage: php groups.php USER_OIDC_DIR NEXTCLOUD_USER_OIDC_ENV\n");
    }
    $lib = $argv[1] . '/lib/';
    require $lib . 'Service/ProviderService.php';
    require $lib . 'Service/LocalIdService.php';
    require $lib . 'Event/AttributeMappedEvent.php';
    require $lib . 'Service/ProvisioningService.php';

    class TestSettings extends ProviderService {
        public function __construct(private string $rule) {}
        public function getSetting(int $providerId, string $key, string $default = ''): string {
            return match ($key) {
                self::SETTING_GROUP_WHITELIST_REGEX => $this->rule,
                self::SETTING_UNIQUE_UID => '1',
                default => $default
            };
        }
    }

    function fixture(string $name, array $fields): object {
        $class = new \ReflectionClass($name);
        $object = $class->newInstanceWithoutConstructor();
        foreach ($fields as $key => $value) {
            $class->getProperty($key)->setValue($object, $value);
        }
        return $object;
    }

    $env = file_get_contents($argv[2]);
    if (preg_match_all("/--group-whitelist-regex='([^']+)'/", $env, $matches) !== 1) {
        fwrite(STDERR, "Expected one quoted group-whitelist-regex in the candidate\n");
        exit(2);
    }
    $settings = new TestSettings($matches[1][0]);
    $local = fixture(LocalIdService::class, ['providerService' => $settings]);
    $service = fixture(ProvisioningService::class, [
        'idService' => $local, 'providerService' => $settings,
        'eventDispatcher' => new \OCP\EventDispatcher\IEventDispatcher(),
        'logger' => new \Psr\Log\LoggerInterface(),
    ]);
    $student = '/lab-students';
    $teacher = '/lab-teachers';
    $library = '/lab-library-admins';
    $cases = [
        [[$student], [$student]], [[$teacher], [$teacher]],
        [[$student, $library], [$student]], [[$teacher, '/lab-nextcloud-admins'], [$teacher]],
        [[$student, '/other/lab-library-admins'], [$student]],
        [[$library], []], [['/lab-nextcloud-admins'], []], [['/lab-platform-admins'], []],
        [['/other/lab-students'], []], [['lab-teachers'], []], [[], []],
    ];
    $failed = false;
    foreach ($cases as [$groups, $expected]) {
        $warnings = [];
        set_error_handler(function ($errno, $message) use (&$warnings) { $warnings[] = $message; });
        try {
            $sync = $service->getSyncGroupsOfToken(1, (object)['groups' => $groups]);
        } finally {
            restore_error_handler();
        }
        $ids = array_column($sync ?? [], 'gid');
        $want = array_map(fn($path) => $local->getId(1, $path), $expected);
        $ok = !$warnings && $ids === $want;
        $failed = $failed || !$ok;
        echo json_encode(['groups' => $groups, 'ids' => $ids, 'warnings' => array_unique($warnings),
                          'ok' => $ok], JSON_UNESCAPED_SLASHES), "\n";
    }
    exit((int)$failed);
}
