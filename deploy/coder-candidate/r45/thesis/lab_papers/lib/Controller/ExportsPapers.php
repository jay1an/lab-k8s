<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCA\LabPapers\Workflow\ExportJobs;
use OCA\LabPapers\Workflow\PaperPackage;
use OCA\LabPapers\Workflow\VersionSnapshot;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\AppFramework\Http\JSONResponse;
use OCP\AppFramework\Http\Response;
use OCP\AppFramework\Http\StreamResponse;

/** Visible-paper indexes, asynchronous archive exports and their downloads. */
trait ExportsPapers
{
    private function safeCell($value): string
    {
        $text = (string) $value;
        if ($text !== '' && in_array($text[0], ['=', '+', '-', '@', "\t", "\r"], true)) {
            return "'" . $text;
        }
        return $text;
    }

    private function temporaryDownload(string $prefix): string
    {
        $path = tempnam(sys_get_temp_dir(), $prefix);
        if ($path === false) {
            throw new \RuntimeException('cannot create download');
        }
        // StreamResponse opens the path after this action returns. Delete only
        // this request's scratch file, never the durable export job or source.
        register_shutdown_function(static function () use ($path): void {
            @unlink($path);
        });
        return $path;
    }

    private function writeZip(string $path, array $contents, array $files = []): void
    {
        $zip = new \ZipArchive();
        if ($zip->open($path, \ZipArchive::CREATE | \ZipArchive::OVERWRITE) !== true) {
            throw new \RuntimeException('cannot create ZIP');
        }
        foreach ($contents as $name => $content) {
            if (!$zip->addFromString($name, $content)) {
                throw new \RuntimeException('cannot write ZIP entry');
            }
        }
        foreach ($files as $name => $source) {
            if (isset($contents[$name]) || !$zip->addFile($source, (string) $name)) {
                throw new \RuntimeException('cannot include paper file');
            }
        }
        // libzip reads file contents at close time and may still report a failure.
        if (!$zip->close()) {
            throw new \RuntimeException('cannot finish ZIP');
        }
    }

    private function writeWorkbook(string $path, array $rows, array $columns): void
    {
        $letters = [];
        $n = count($columns);
        for ($i = 0; $i < $n; $i++) {
            $x = $i + 1;
            $col = '';
            while ($x > 0) {
                $m = ($x - 1) % 26;
                $col = chr(65 + $m) . $col;
                $x = intdiv($x - 1, 26);
            }
            $letters[] = $col;
        }
        $xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>';
        $r = 1;
        $xml .= '<row r="1">';
        foreach ($columns as $i => $c) {
            $xml .= '<c r="' . $letters[$i] . '1" t="inlineStr"><is><t>' . htmlspecialchars($this->safeCell($c), ENT_XML1 | ENT_QUOTES, 'UTF-8') . '</t></is></c>';
        }
        $xml .= '</row>';
        foreach ($rows as $row) {
            $r++;
            $xml .= '<row r="' . $r . '">';
            foreach ($columns as $i => $c) {
                $v = $row[$c] ?? '';
                if (is_array($v)) {
                    $v = implode('; ', $v);
                }
                if (is_bool($v)) {
                    $v = $v ? '1' : '0';
                }
                $xml .= '<c r="' . $letters[$i] . $r . '" t="inlineStr"><is><t>' . htmlspecialchars($this->safeCell($v), ENT_XML1 | ENT_QUOTES, 'UTF-8') . '</t></is></c>';
            }
            $xml .= '</row>';
        }
        $xml .= '</sheetData></worksheet>';
        $this->writeZip($path, [
            '[Content_Types].xml' =>
                '<?xml version="1.0" encoding="UTF-8"?>'
                . '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                . '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                . '<Default Extension="xml" ContentType="application/xml"/>'
                . '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                . '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                . '</Types>',
            '_rels/.rels' =>
                '<?xml version="1.0" encoding="UTF-8"?>'
                . '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                . '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                . '</Relationships>',
            'xl/workbook.xml' =>
                '<?xml version="1.0" encoding="UTF-8"?>'
                . '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                . '<sheets>'
                . '<sheet name="papers" sheetId="1" r:id="rId1"/>'
                . '</sheets>'
                . '</workbook>',
            'xl/_rels/workbook.xml.rels' =>
                '<?xml version="1.0" encoding="UTF-8"?>'
                . '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                . '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                . '</Relationships>',
            'xl/worksheets/sheet1.xml' => $xml,
        ]);
    }

    private function exportRows(string $type, array $items): array
    {
        if ($type === 'audit') {
            $rows = [];
            foreach ($items as $p) {
                foreach ($p['history'] ?? [] as $h) {
                    $rows[] = [
                        'paperId' => $p['id'],
                        'title' => $p['title'] ?? '',
                        'year' => $p['year'] ?? '',
                        'actor' => is_array($h['actor'] ?? null) ? $h['actor']['name'] ?? $h['actor']['uid'] ?? '' : (string) ($h['actor'] ?? ''),
                        'action' => $h['action'] ?? '',
                        'reason' => $h['reason'] ?? '',
                        'at' => $h['at'] ?? '',
                        'version' => $h['version'] ?? '',
                    ];
                }
            }
            return [
                $rows,
                [
                    'paperId',
                    'title',
                    'year',
                    'actor',
                    'action',
                    'reason',
                    'at',
                    'version',
                ],
            ];
        }
        if ($type === 'files') {
            $rows = [];
            foreach ($items as $p) {
                foreach ($p['files'] ?? [] as $f) {
                    $rows[] = [
                        'paperId' => $p['id'],
                        'title' => $p['title'] ?? '',
                        'year' => $p['year'] ?? '',
                        'path' => $f['path'] ?? '',
                        'size' => $f['size'] ?? 0,
                        'sha256' => $f['sha256'] ?? '',
                        'isDir' => ($f['isDir'] ?? false) ? '1' : '0',
                    ];
                }
            }
            return [
                $rows,
                [
                    'paperId',
                    'title',
                    'year',
                    'path',
                    'size',
                    'sha256',
                    'isDir',
                ],
            ];
        }
        $rows = [];
        foreach ($items as $p) {
            $rows[] = [
                'id' => $p['id'],
                'number' => $p['number'] ?? '',
                'title' => $p['title'] ?? '',
                'year' => $p['year'] ?? '',
                'owner' => $p['owner']['name'] ?? '',
                'advisor' => $p['advisor']['name'] ?? '',
                'status' => $p['state'] ?? '',
                'publicationStatus' => $p['publicationStatus'] ?? '',
                'doi' => $p['doi'] ?? '',
                'version' => $p['version'] ?? '',
            ];
        }
        return [
            $rows,
            [
                'id',
                'number',
                'title',
                'year',
                'owner',
                'advisor',
                'status',
                'publicationStatus',
                'doi',
                'version',
            ],
        ];
    }

    /** Resolve the metadata and its file location together, for ZIPs and bundles. */
    private function exportVersion(array $paper, int $version, array $profile): ?array
    {
        if ($version === $paper['version']) {
            return ['metadata' => $this->dto($paper, $profile), 'snapshot' => null];
        }
        if ($version <= 0 || $version > $paper['version']) {
            return null;
        }
        $copy = new VersionSnapshot($this->archive, $paper['id'], $version);
        $meta = $copy->read($paper['owner']['uid']);
        if ($meta === null) {
            return null;
        }
        // A snapshot written during rollback may still carry internal keys.
        unset($meta['lastDecision'], $meta['reviewBaseline']);
        $meta['state'] = $this->archive->effectiveState($meta);
        return ['metadata' => $meta, 'snapshot' => $copy->directory];
    }

    private function filteredIndex(array $params, array $profile): array
    {
        $scope = (string) ($params['scope'] ?? 'all');
        return $this->filterItems($this->scopedPapers($scope, $profile), $params);
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function export(): Response
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        if (!$prof || !$this->active($prof)) {
            return $this->fail('forbidden', '账号不可用', 403);
        }
        $params = $this->request->getParams();
        $type = (string) ($params['type'] ?? 'ledger');
        $paperId = (string) ($params['paperId'] ?? '');
        if ($paperId !== '') {
            $p = $this->load($paperId);
            if (!$p) {
                return $this->fail('not_found', '论文不存在', 404);
            }
            if (!$this->hasAccess($p, (string) $this->uid(), $prof)) {
                return $this->fail('forbidden', '无权导出', 403);
            }
            $verReq = filter_var($params['version'] ?? $p['version'], FILTER_VALIDATE_INT);
            if (!$verReq || $verReq < 0) {
                return $this->fail('validation_failed', '版本号无效', 400);
            }
            $selected = $this->exportVersion($p, $verReq, $prof);
            if ($selected === null) {
                return $this->fail('not_found', '历史版本不可读', 404);
            }
            ['metadata' => $meta, 'snapshot' => $snapshot] = $selected;
            $files = [];
            foreach ($meta['files'] ?? [] as $entry) {
                if ($entry['isDir'] ?? false) {
                    continue;
                }
                $name = (string) $entry['path'];
                $source = $snapshot === null
                    ? $this->filesDir($p['id']) . '/' . $entry['fileId']
                    : $snapshot . '/' . $name;
                if (
                    !is_file($source) || !is_readable($source) || isset($files[$name])
                    || (isset($entry['size']) && filesize($source) !== (int) $entry['size'])
                ) {
                    return $this->fail('material_unavailable', '部分材料暂时无法读取，未生成压缩包', 503);
                }
                $files[$name] = $source;
            }
            try {
                $tmp = $this->temporaryDownload('labzip');
                $json = json_encode($meta, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
                $this->writeZip($tmp, ['paper.json' => $json], $files);
                PaperPackage::verify($tmp, $json, $meta['files']);
            } catch (\Throwable) {
                return $this->fail('export_failed', '未能完整打包材料，请重试', 503);
            }

            return new StreamResponse(
                $tmp,
                200,
                [
                    'Content-Type' => 'application/zip',
                    'Content-Disposition' => 'attachment; filename="paper-' . $p['id'] . '-v' . $verReq . '.zip"',
                    'Content-Length' => (string) filesize($tmp),
                ]
            );
        }
        if (empty($prof['admin'])) {
            return $this->fail('forbidden', '只有管理员可以导出台账', 403);
        }
        if (!in_array($type, ['ledger', 'files', 'audit'], true)) {
            return $this->fail('validation_failed', '表格类型无效', 400);
        }
        try {
            $items = $this->filteredIndex($params, $prof);
        } catch (\Throwable) {
            return $this->fail('read_failed', '论文列表暂时无法完整读取，请稍后重试。', 503);
        }
        [$rows, $cols] = $this->exportRows($type, $items);
        try {
            $tmp = $this->temporaryDownload('labxlsx');
            $this->writeWorkbook($tmp, $rows, $cols);
        } catch (\Throwable) {
            return $this->fail('export_failed', '未能生成表格，请重试', 503);
        }

        return new StreamResponse(
            $tmp,
            200,
            [
                'Content-Type' => 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                'Content-Disposition' => 'attachment; filename="lab-papers-' . $type . '.xlsx"',
                'Content-Length' => (string) filesize($tmp),
            ]
        );
    }

    private function exportAdmin(): array|JSONResponse
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $profile = $this->profile((string) $this->uid());
        if (!$profile || empty($profile['admin']) || !$this->active($profile)) {
            return $this->fail('forbidden', '只有管理员可以批量导出', 403);
        }
        return $profile;
    }

    /** A selection is an exact set of versions. Never silently drop an item or widen the query. */
    private function selectedItems(mixed $selection, bool $bundle, array $profile): array|JSONResponse
    {
        if (is_string($selection)) {
            $selection = json_decode($selection, true);
        }
        if (!is_array($selection) || !array_is_list($selection) || !$selection) {
            return $this->fail('items_required', '请选择要导出的论文。', 400);
        }
        $items = [];
        foreach ($selection as $ref) {
            $id = $ref['paperId'] ?? '';
            $version = $ref['version'] ?? null;
            if (
                !is_array($ref) || !is_string($id) || !preg_match('/^[0-9a-f]{32}$/D', $id)
                || !is_int($version) || $version < 1 || isset($items[$id . '/' . $version])
            ) {
                return $this->fail('validation_failed', '导出列表无效，请重新选择。', 400);
            }
            $paper = $this->load($id);
            if (!$paper || !$this->hasAccess($paper, (string) $this->uid(), $profile)) {
                return $this->fail('conflict', '论文列表已更新，请刷新后重新选择。', 409);
            }
            $current = $version === $paper['version'];
            $meta = $this->exportVersion($paper, $version, $profile)['metadata'] ?? null;
            if (
                !$meta || (!$bundle && !$current)
                || (array_key_exists('revision', $ref) && $ref['revision'] !== $meta['revision'])
            ) {
                return $this->fail('conflict', '论文版本已变化，请刷新后重新选择。', 409);
            }
            if ($bundle && $meta['state'] !== 'archived') {
                return $this->fail('not_archived', '资料包只能包含已归档的论文版本。', 409);
            }
            $items[$id . '/' . $version] = $bundle ? ['paperId' => $id, 'version' => $version] : $meta;
        }
        return array_values($items);
    }

    #[NoAdminRequired]
    public function createExport(): JSONResponse
    {
        $profile = $this->exportAdmin();
        if ($profile instanceof JSONResponse) {
            return $profile;
        }
        $params = $this->request->getParams();
        $type = $params['type'] ?? 'ledger';
        if (!in_array($type, ExportJobs::TYPES, true)) {
            return $this->fail('validation_failed', '导出类型无效', 400);
        }
        $jobs = new ExportJobs($this->archive->root());
        $bundle = $type === 'bundle';
        // Older clients send filters alone for spreadsheets (including an
        // empty items array). A ZIP always requires a nonempty selection.
        $filtered = !$bundle && (!array_key_exists('items', $params)
            || ($params['items'] === [] && isset($params['scope'])));
        try {
            $items = $filtered
                ? $this->filteredIndex($params, $profile)
                : $this->selectedItems($params['items'] ?? null, $bundle, $profile);
            if ($items instanceof JSONResponse) {
                return $items;
            }
            if ($bundle) {
                $setting = fn(string $key) => trim((string) $this->config->getAppValue('lab_papers', $key, ''));
                $command = $setting('v2_bundle_command');
                $root = $setting('v2_archive_root');
                if ($command === '' || $root === '') {
                    return $this->fail('bundle_unavailable', '批量资料导出作业未配置', 503);
                }
                $job = $jobs->bundle($items, $command, $root, $setting('v2_bundle_w1_source'));
            } else {
                [$rows, $cols] = $this->exportRows($type, $items);
                $job = $jobs->workbook($type, count($items), fn($file) => $this->writeWorkbook($file, $rows, $cols));
            }
        } catch (\Throwable) {
            return $this->fail('export_failed', '导出文件生成失败，请重试', 503);
        }
        return $this->ok($job, 202);
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function exportStatus(string $id): JSONResponse
    {
        $profile = $this->exportAdmin();
        if ($profile instanceof JSONResponse) {
            return $profile;
        }
        $job = (new ExportJobs($this->archive->root()))->status($id);
        return $job ? $this->ok($job) : $this->fail('not_found', '导出不存在或已过期', 404);
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function exportDownload(string $id): Response
    {
        $profile = $this->exportAdmin();
        if ($profile instanceof JSONResponse) {
            return $profile;
        }
        $jobs = new ExportJobs($this->archive->root());
        $job = $jobs->status($id);
        if (!$job) {
            return $this->fail('not_found', '导出不存在或已过期', 404);
        }
        if ($job['state'] !== 'done') {
            return $this->fail('not_ready', $job['message'] ?: '导出尚未完成', 409);
        }
        $file = $jobs->output($id, $job['type']);
        $type = $job['type'] === 'bundle'
            ? 'application/zip'
            : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
        return new StreamResponse(
            $file,
            200,
            [
                'Content-Type' => $type,
                'Content-Disposition' => 'attachment; filename="lab-papers-export-' . basename($file) . '"',
                'Content-Length' => (string) filesize($file),
            ]
        );
    }
}
