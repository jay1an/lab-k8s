<?php

declare(strict_types=1);

namespace OCA\LabPapers\Controller;

use OCA\LabPapers\Workflow\PaperPackage;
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

    private function accessibleAll(string $uid, array $prof): array
    {
        $out = [];
        foreach ($this->all() as $p) {
            if ($this->hasAccess($p, $uid, $prof)) {
                $out[] = $this->dto($p, $prof);
            }
        }
        return $out;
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

    private function cleanupExports(): void
    {
        $dir = $this->archive->root() . '/exports';
        $files = $this->archive->root() . '/export-files';
        foreach (glob($dir . '/*.json') ?: [] as $f) {
            $j = json_decode((string) @file_get_contents($f), true);
            if (is_array($j) && strtotime((string) ($j['createdAt'] ?? '')) < time() - 7 * 86400) {
                @unlink($f);
                $id = basename($f, '.json');
                @unlink($files . '/' . $id . '.xlsx');
                @unlink($files . '/' . $id . '.zip');
                @unlink($dir . '/' . $id . '.job.json');
                @unlink($dir . '/' . $id . '.log');
            }
        }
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
        if (!$prof) {
            return $this->fail('profile_unavailable', '账号目录不可用', 503);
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
            $verReq = (int) ($params['version'] ?? 0);
            $meta = $this->dto($p, $prof);
            $snapshot = null;
            if ($verReq > 0 && $verReq !== (int) $p['version']) {
                $snapshot = $this->archive->root() . '/versions/' . $p['id'] . '/v' . $verReq;
                $meta = json_decode((string) @file_get_contents($snapshot . '/snapshot.json'), true);
                if (
                    !is_array($meta) || ($meta['version'] ?? null) !== $verReq
                    || ($meta['id'] ?? null) !== $paperId || ($meta['owner']['uid'] ?? null) !== $p['owner']['uid']
                ) {
                    return $this->fail('not_found', '历史版本不可读', 404);
                }
                $meta['state'] = $this->archive->effectiveState($meta);
            }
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
                    'Content-Disposition' => 'attachment; filename="paper-' . $p['id'] . '-v' . ($verReq ?: $p['version']) . '.zip"',
                    'Content-Length' => (string) filesize($tmp),
                ]
            );
        }
        if (empty($prof['admin'])) {
            return $this->fail('forbidden', '只有管理员可以导出台账', 403);
        }
        $items = $this->filterItems($this->accessibleAll((string) $this->uid(), $prof), $params);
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

    private function bundleItems(array $params, array $prof): array
    {
        $raw = $params['items'] ?? null;
        $items = [];
        if (is_string($raw)) {
            $dec = json_decode($raw, true);
            if (is_array($dec)) {
                $raw = $dec;
            }
        }
        if (is_array($raw)) {
            foreach ($raw as $it) {
                if (is_array($it) && isset($it['paperId'], $it['version'])) {
                    $items[] = ['paperId' => (string) $it['paperId'], 'version' => (int) $it['version']];
                }
            }
        }
        if (!$items) {
            foreach ($this->filterItems($this->accessibleAll((string) $this->uid(), $prof), $params) as $p) {
                if (($p['state'] ?? '') === 'archived') {
                    $items[] = ['paperId' => $p['id'], 'version' => (int) $p['version']];
                }
            }
        }
        return $items;
    }

    private function refreshExport(array $job): array
    {
        if (($job['state'] ?? '') === 'running' && !empty($job['output']) && is_file($job['output'])) {
            $job['state'] = 'done';
            $job['processed'] = (int) ($job['count'] ?? 0);
            $job['message'] = '';
        } elseif (($job['state'] ?? '') === 'running' && !empty($job['pid'])) {
            $alive = @file_exists('/proc/' . $job['pid']);
            if (!$alive) {
                $job['state'] = 'failed';
                $job['message'] = trim((string) @file_get_contents((string) ($job['log'] ?? ''))) ?: '批量资料导出失败';
            }
        }
        $job['status'] = $job['state'] ?? 'failed';
        return $job;
    }

    #[NoAdminRequired]
    public function createExport(): JSONResponse
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        if (!$prof || empty($prof['admin']) || empty($prof['active'])) {
            return $this->fail('forbidden', '只有管理员可以批量导出', 403);
        }
        $this->cleanupExports();
        $id = bin2hex(random_bytes(16));
        $dir = $this->archive->root() . '/exports';
        $files = $this->archive->root() . '/export-files';
        @mkdir($dir, 0770, true);
        @mkdir($files, 0770, true);
        $type = (string) $this->request->getParam('type', 'ledger');
        $params = $this->request->getParams();
        if ($type === 'bundle') {
            $items = $this->bundleItems($params, $prof);
            if (!$items) {
                return $this->fail('items_required', '没有可导出的已归档档案', 400);
            }
            $cmd = trim((string) $this->config->getAppValue('lab_papers', 'v2_bundle_command', ''));
            if ($cmd === '') {
                return $this->fail('bundle_unavailable', '批量资料导出作业未配置', 503);
            }
            $archive = trim((string) $this->config->getAppValue('lab_papers', 'v2_archive_root', ''));
            $w1 = trim((string) $this->config->getAppValue('lab_papers', 'v2_bundle_w1_source', ''));
            $output = $files . '/' . $id . '.zip';
            $jobFile = $dir . '/' . $id . '.job.json';
            $log = $dir . '/' . $id . '.log';
            $payload = [
                'items' => $items,
                'archiveRoot' => $archive,
                'output' => $output,
                'w1Source' => $w1,
                'jobId' => $id,
            ];
            if (file_put_contents($jobFile, json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES)) === false) {
                return $this->fail('export_failed', '导出作业写入失败', 503);
            }
            $full = $cmd . ' ' . escapeshellarg($jobFile) . ' >' . escapeshellarg($log) . ' 2>&1 & echo $!';
            $out = [];
            $rc = 0;
            @exec($full, $out, $rc);
            $pid = trim((string) ($out[0] ?? ''));
            if ($rc !== 0 || $pid === '') {
                return $this->fail('export_failed', '导出作业启动失败', 503);
            }
            $job = [
                'id' => $id,
                'type' => 'bundle',
                'state' => 'running',
                'status' => 'running',
                'createdAt' => gmdate('c'),
                'count' => count($items),
                'processed' => 0,
                'processedItems' => [],
                'downloadUrl' => '/index.php/apps/lab_papers/api/v2/exports/' . $id . '/download',
                'message' => '',
                'pid' => $pid,
                'output' => $output,
                'log' => $log,
            ];
            file_put_contents(
                $dir . '/' . $id . '.json',
                json_encode($job, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES)
            );
            return $this->ok($job, 202);
        }
        $items = $this->filterItems($this->accessibleAll((string) $this->uid(), $prof), $params);
        [$rows, $cols] = $this->exportRows($type, $items);
        try {
            $this->writeWorkbook($files . '/' . $id . '.xlsx', $rows, $cols);

            $job = [
                'id' => $id,
                'type' => $type,
                'state' => 'done',
                'status' => 'done',
                'createdAt' => gmdate('c'),
                'count' => count($items),
                'processed' => count($items),
                'downloadUrl' => '/index.php/apps/lab_papers/api/v2/exports/' . $id . '/download',
                'message' => '',
            ];
            if (
                file_put_contents(
                    $dir . '/' . $id . '.json',
                    json_encode($job, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES)
                ) === false
            ) {
                throw new \RuntimeException('job');
            }
        } catch (\Throwable) {
            @unlink($files . '/' . $id . '.xlsx');
            @unlink($dir . '/' . $id . '.json');
            return $this->fail('export_failed', '导出文件生成失败，请重试', 503);
        }
        return $this->ok($job, 202);
    }

    private function exportJob(string $id): ?array
    {
        if (!preg_match('/^[a-f0-9]{32}$/', $id)) {
            return null;
        }
        $j = json_decode((string) @file_get_contents($this->archive->root() . '/exports/' . $id . '.json'), true);
        return is_array($j) ? $j : null;
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function exportStatus(string $id): JSONResponse
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        if (!$prof || empty($prof['admin'])) {
            return $this->fail('forbidden', '只有管理员可以查看导出', 403);
        }
        $this->cleanupExports();
        $j = $this->exportJob($id);
        if (!$j) {
            return $this->fail('not_found', '导出不存在', 404);
        }
        $j = $this->refreshExport($j);
        file_put_contents(
            $this->archive->root() . '/exports/' . $id . '.json',
            json_encode($j, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES)
        );
        return $this->ok($j);
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function exportDownload(string $id): Response
    {
        if (!$this->uid()) {
            return $this->fail('unauthenticated', '请先登录', 401);
        }
        if (!$this->directory()) {
            return $this->fail('v2_unavailable', '论文工作流依赖未启用', 503);
        }
        $prof = $this->profile((string) $this->uid());
        if (!$prof || empty($prof['admin'])) {
            return $this->fail('forbidden', '只有管理员可以下载导出', 403);
        }
        $this->cleanupExports();
        $j = $this->exportJob($id);
        if (!$j) {
            return $this->fail('not_found', '导出不存在', 404);
        }
        $j = $this->refreshExport($j);
        if (($j['state'] ?? '') !== 'done') {
            return $this->fail('not_ready', '导出尚未完成', 409);
        }
        $file = $this->archive->root() . '/export-files/' . $id . ((($j['type'] ?? '') === 'bundle') ? '.zip' : '.xlsx');
        if (!is_file($file)) {
            return $this->fail('not_found', '导出文件已过期或不存在', 404);
        }
        $ct = (($j['type'] ?? '') === 'bundle') ? 'application/zip' : 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
        $name = $id . ((($j['type'] ?? '') === 'bundle') ? '.zip' : '.xlsx');
        return new StreamResponse(
            $file,
            200,
            [
                'Content-Type' => $ct,
                'Content-Disposition' => 'attachment; filename="lab-papers-export-' . $name . '"',
                'Content-Length' => (string) filesize($file),
            ]
        );
    }
}
