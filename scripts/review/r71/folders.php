<?php
/** Standalone, no Nextcloud installation or filesystem reads required. */
declare(strict_types=1);

namespace OCP {
    interface IConfig {}
}
namespace OCP\Files {
    interface Folder {}
    interface IRootFolder {}
    class NotFoundException extends \Exception {}
}
namespace {
    use OCA\PortalLink\Service\ExperimentFolders;
    use OCP\Files\NotFoundException;

    require __DIR__ . '/../../../deploy/platform/nextcloud/portal_link/lib/Service/ExperimentFolders.php';
    const OWNER = '11111111-2222-3333-4444-555555555555';

    class File {
        public function __construct(private string $name, public string $disk = 'mine') {}
        public function getName(): string { return $this->name; }
        public function isReadable(): bool { return true; }
        public function getStorage(): self { return $this; }
        public function instanceOfStorage(string $type): bool {
            return $this->disk === 'mine' && $type === \OCA\LabExchangeDav\Storage\ExchangeDAV::class;
        }
        public function getId(): string { return $this->disk; }
    }

    class Folder extends File implements OCP\Files\Folder {
        public array $items = [];
        public function add(File $child): void { $this->items[$child->getName()] = $child; }
        public function get(string $name): File { return $this->items[$name] ?? throw new NotFoundException(); }
        public function getDirectoryListing(): array { return $this->items; }
    }

    $config = new class implements OCP\IConfig {
        public function getAppValue(string $app, string $key, string $default): string {
            return json_encode([['owner'=>'alice', 'user'=>'alice', 'namespace'=>'coder-u-' . OWNER]]);
        }
    };
    $root = new class implements OCP\Files\IRootFolder {
        public Folder $home;
        public function getUserFolder(string $uid): Folder {
            if ($uid !== 'alice') throw new \RuntimeException('foreign user');
            return $this->home;
        }
    };
    $root->home = new Folder('home');
    $root->home->add($files = new Folder('我的实验文件'));
    $files->add($project = new Folder('中文 模型'));
    $files->add(new Folder('foreign', 'other'));
    $files->add(new Folder('LabRuns'));
    $files->add(new Folder('.private'));
    $files->add(new File('private.txt'));
    $project->add(new File('requirements.txt'));
    $project->add(new File('train.py'));
    $project->add(new File('other.py'));
    $project->add(new File('data.csv'));
    for ($i=0; $i<100; $i++) $project->add(new Folder("set$i"));

    function check(bool $ok): void { if (!$ok) throw new \RuntimeException('folder contract'); }
    $api = new ExperimentFolders($root, $config);
    $view = fn($purpose, $path, $query='', $offset=0) => $api->browse('alice', $purpose, $path, $query, $offset);
    $top = $view('input', '');
    check($top['owner'] === OWNER && $top['items'] === [['name'=>'中文 模型', 'type'=>'folder']]);
    $code = $view('project', '中文 模型');
    check($code['requirements'] && $code['script'] === 'train.py' && count($code['items']) === 80 && $code['more']);
    check(count($view('project', '中文 模型', '', 80)['items']) === 22);
    check(count($view('project', '中文 模型', '.py')['items']) === 2);
    check(count($view('input', '中文 模型', '.py')['items']) === 0);
    foreach (['/etc', '.ssh', 'a//b', 'a/..', 'LabRuns', "a\n", "a\\b", 'x:y', str_repeat('d/',13).'x'] as $path) {
        try { $view('input',$path); check(false); } catch (InvalidArgumentException) {}
    }
    foreach ([fn() => $view('project','foreign'), fn() => $api->browse('bob','project','','',0)] as $read) {
        try { $read(); check(false); } catch (NotFoundException) {}
    }
    $files->disk = 'not a DAV mount';
    try { $view('input',''); check(false); } catch (NotFoundException) {}
    echo "PASS per-user mount, child folders, script hints, pagination and path validation\n";
}
