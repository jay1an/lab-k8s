<?php
declare(strict_types=1);

namespace OCA\PortalLink\Service;

use OCP\Files\Folder;
use OCP\Files\IRootFolder;
use OCP\Files\NotFoundException;
use OCP\IConfig;

/**
 * Only the signed-in user's provisioned drives qualify as training sources.
 * An ordinary folder or a share with the same name does not qualify.
 * Never open file bodies, other users' directories or the mount credentials.
 */
final class ExperimentFolders {
    private const PAGE_SIZE = 80;
    private const MOUNTS = ['exchange' => '我的实验文件', 'projects' => '我的项目'];

    public function __construct(private IRootFolder $root, private IConfig $config) {}

    private function owner(string $uid): string {
        $scopes = json_decode($this->config->getAppValue('lab_exchange_dav', 'scopes', '[]'), true);
        $result = null;
        if (!is_array($scopes)) {
            throw new NotFoundException();
        }
        foreach ($scopes as $scope) {
            if (($scope['owner'] ?? null) !== $uid || ($scope['user'] ?? null) !== $uid) {
                continue;
            }
            if ($result !== null || !preg_match('/^coder-u-([a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})$/D',
                (string)($scope['namespace'] ?? ''), $match)) {
                throw new NotFoundException();
            }
            $result = $match[1];
        }
        return $result ?? throw new NotFoundException();
    }

    private static function validName(string $name): bool {
        return $name !== '' && strlen($name) <= 160 && trim($name) === $name
            && !str_contains($name, '\\') && !str_contains($name, '/') && !str_contains($name, ':')
            && preg_match('/^(?![.~-]|\s)[^\p{C}]+(?<!\s)$/uD', $name) === 1;
    }

    private static function pathParts(string $path): array {
        if ($path === '') {
            return [];
        }
        $parts = explode('/', $path);
        if (strlen($path) > 384 || count($parts) > 12 || strcasecmp($parts[0], 'LabRuns') === 0) {
            throw new \InvalidArgumentException();
        }
        foreach ($parts as $name) {
            if (!self::validName($name)) {
                throw new \InvalidArgumentException();
            }
        }
        return $parts;
    }

    private function mount(string $uid, string $drive): Folder {
        $label = self::MOUNTS[$drive] ?? throw new \InvalidArgumentException();
        $dir = $this->root->getUserFolder($uid)->get($label);
        if (!$dir instanceof Folder || !$dir->isReadable()) {
            throw new NotFoundException();
        }
        $storage = $dir->getStorage();
        $personal = $storage->instanceOfStorage(\OCA\LabExchangeDav\Storage\PersonalDAV::class);
        if ($drive === 'projects') {
            $mount = $dir->getMountPoint();
            if (!$personal || $mount->getMountProvider() !== \OCA\LabExchangeDav\Mount\PersonalProvider::class
                || $mount->getMountPoint() !== '/' . $uid . '/files/' . $label . '/') {
                throw new NotFoundException();
            }
        } elseif ($personal || !$storage->instanceOfStorage(\OCA\LabExchangeDav\Storage\ExchangeDAV::class)) {
            throw new NotFoundException();
        }
        return $dir;
    }

    public function hasDrive(string $uid, string $drive): bool {
        try {
            $this->owner($uid);
            $this->mount($uid, $drive);
            return true;
        } catch (\Throwable) {
            return false;
        }
    }

    public function browse(string $uid, string $purpose, string $path, string $query,
                           int $offset, string $drive = 'exchange'): array {
        if (!in_array($purpose, ['input', 'project'], true) || $offset < 0 || strlen($query) > 320) {
            throw new \InvalidArgumentException();
        }
        $parts = self::pathParts($path);
        // The portal translates a project selection to projects/<path> on Home.
        // Account for that component in the same API limits as a typed path.
        $prefix = $drive === 'projects' ? 'projects/' : '';
        if ($path !== '' && $prefix !== '') {
            self::pathParts($prefix . $path);
        }
        $owner = $this->owner($uid);
        $dir = $this->mount($uid, $drive);
        $storage = $dir->getStorage()->getId();
        foreach ($parts as $part) {
            $dir = $dir->get($part);
            if (!$dir instanceof Folder || !$dir->isReadable() || $dir->getStorage()->getId() !== $storage) {
                throw new NotFoundException();
            }
        }

        $items = [];
        $scripts = [];
        $requirements = false;
        foreach ($dir->getDirectoryListing() as $child) {
            $name = $child->getName();
            if (!self::validName($name) || !$child->isReadable() || $child->getStorage()->getId() !== $storage) {
                continue;
            }
            if ($child instanceof Folder) {
                if (count($parts) >= ($prefix === '' ? 12 : 11)
                    || ($path === '' && strcasecmp($name, 'LabRuns') === 0)
                    || strlen($prefix . ltrim($path . '/' . $name, '/')) > 384) {
                    continue;
                }
                $type = 'folder';
            } elseif ($path !== '' && $purpose === 'project' && str_ends_with($name, '.py')) {
                $type = 'script';
                $scripts[] = $name;
            } else {
                $requirements = $requirements || $name === 'requirements.txt';
                continue;
            }
            if ($query === '' || mb_stripos($name, $query) !== false) {
                $items[] = ['name' => $name, 'type' => $type];
            }
        }
        usort($items, static fn(array $a, array $b): int =>
            ($b['type'] <=> $a['type']) ?: strnatcasecmp($a['name'], $b['name']) ?: strcmp($a['name'], $b['name']));
        $suggested = in_array('train.py', $scripts, true) ? 'train.py' : (count($scripts) === 1 ? $scripts[0] : '');
        return [
            'owner' => $owner,
            'drive' => $drive,
            'items' => array_slice($items, $offset, self::PAGE_SIZE),
            'more' => count($items) > $offset + self::PAGE_SIZE,
            'script' => $suggested,
            'requirements' => $path !== '' && $purpose === 'project' && $requirements,
        ];
    }
}
