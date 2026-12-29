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
            if (str_starts_with($this->disk, 'local::')) {
                return $type === \OC\Files\Storage\Local::class;
            }
            return (in_array($this->disk, ['mine', 'projects', 'invalid'], true)
                    && $type === \OCA\LabExchangeDav\Storage\ExchangeDAV::class)
                || (in_array($this->disk, ['projects', 'invalid'], true)
                    && $type === \OCA\LabExchangeDav\Storage\PersonalDAV::class);
        }
        public function getId(): string { return $this->disk; }
    }

    class Folder extends File implements OCP\Files\Folder {
        public array $items = [];
        public bool $writable = false;
        public function isUpdateable(): bool { return $this->writable; }
        public function isCreatable(): bool { return $this->writable; }
        public function getMountPoint(): object {
            return new class($this->disk === 'projects', $this->getName()) {
                public function __construct(private bool $managed, private string $name) {}
                public function getMountProvider(): string {
                    return $this->managed ? \OCA\LabExchangeDav\Mount\PersonalProvider::class : 'unrelated';
                }
                public function getMountPoint(): string { return '/alice/files/'.$this->name.'/'; }
            };
        }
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
    check(!$api->hasDrive('alice', 'projects') && !$api->hasDrive('bob', 'projects'));
    $root->home->add($projects = new Folder('我的项目', 'invalid'));
    check(!$api->hasDrive('alice', 'projects'));
    $projects->disk = 'projects';
    check($api->hasDrive('alice', 'projects'));
    $projects->add($sample = new Folder('回归 模型', 'projects'));
    $projects->add(new Folder('nested-share', 'other'));
    $sample->add(new File('train.py','projects'));
    $sample->add(new File('other.py','mine'));
    $sample->add(new File('requirements.txt','projects'));
    $sample->add(new Folder('训练集','projects'));
    $home = fn($path) => $api->browse('alice', 'project', $path, '', 0, 'projects');
    check($home('')['items'] === [['name'=>'回归 模型','type'=>'folder']]);
    $result = $home('回归 模型');
    check($result['owner'] === OWNER && $result['drive'] === 'projects'
        && $result['requirements'] && $result['script'] === 'train.py' && count($result['items']) === 2);
    check($top['drive'] === 'exchange');
    foreach (['other', 'runs', '../projects', ''] as $source) {
        try { $api->browse('alice', 'input', '', '', 0, $source); check(false); } catch (InvalidArgumentException) {}
    }
    foreach ([str_repeat('a/', 11).'b', str_repeat('a', 158).'/'.str_repeat('b', 158).'/'.str_repeat('c', 64)] as $path) {
        try { $home($path); check(false); } catch (InvalidArgumentException) {}
    }
    $modern = fn($path, $drive, $purpose = 'project') =>
        $api->browse('alice', $purpose, $path, '', 0, $drive, true);
    $files->add(new File('独立.py'));
    check($modern('', 'exchange')['items'][0]['name'] === '独立.py');
    check(count($view('project', '')['items']) === 1);
    $projects->add($deep = new Folder('demo', 'projects'));
    $deep->add($src = new Folder('src', 'projects'));
    $deep->add(new Folder('data', 'projects'));
    $deep->add(new File('requirements.txt', 'projects'));
    $src->add(new File('__init__.py', 'projects'));
    $src->add(new File('fit.py', 'projects'));
    $src->add(new File('other.py', 'other'));
    $plan = $modern('demo', 'projects');
    check($plan['projectRoot'] && $plan['data'] && $plan['requirements'] && $plan['script'] === 'src/fit.py');
    $src->add(new File('run.py', 'projects'));
    check($modern('demo', 'projects')['script'] === '');
    foreach (['datasets', 'models'] as $library) {
        $root->home->add($shared = new Folder($library));
        check(!$api->hasDrive('alice', $library));
        $shared->disk = 'local::/'.$library.'/';
        $shared->add(new Folder('图像', $shared->disk));
        $shared->add(new Folder('foreign', 'other'));
        $shared->add(new File('ignore.py', $shared->disk));
        $items = $modern('', $library, 'input')['items'];
        check($items === [['name'=>'图像', 'type'=>'folder']]);
        try { $modern('', $library); check(false); } catch (InvalidArgumentException) {}
        try { $modern('foreign', $library, 'input'); check(false); } catch (NotFoundException) {}
        $shared->writable = true;
        check(!$api->hasDrive('alice', $library));
        $shared->writable = false;
        $shared->disk = 'local::/unrelated/';
        check(!$api->hasDrive('alice', $library));
    }
    $files->disk = 'projects';
    try { $view('input',''); check(false); } catch (NotFoundException) {}
    $files->disk = 'not a DAV mount';
    try { $view('input',''); check(false); } catch (NotFoundException) {}
    echo "PASS per-user mount, child folders, script hints, pagination and path validation\n";
}
