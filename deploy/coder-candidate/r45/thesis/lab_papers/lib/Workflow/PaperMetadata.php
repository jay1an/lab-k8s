<?php

declare(strict_types=1);

namespace OCA\LabPapers\Workflow;

/** Only the date of publication determines the publication year. ArchiveNumber owns archiveYear. */
final class PaperMetadata
{
    public const FOLDERS = [
        '01-论文材料',
        '02-原始数据',
        '03-处理后数据',
        '04-实验代码',
        '05-模型与参数',
        '06-实验结果',
        '07-投稿与录用材料',
        '08-其他材料',
    ];

    private const STATUSES = ['planned', 'submitted', 'accepted', 'published', 'withdrawn'];
    private const TEXT = ['title', 'venue', 'doi', 'project', 'notes'];

    private static function validDate(mixed $value): bool
    {
        return is_string($value)
            && preg_match('/^(\d{4})-(\d{2})-(\d{2})$/D', $value, $parts)
            && checkdate((int) $parts[2], (int) $parts[3], (int) $parts[1]);
    }

    private static function names(mixed $value): array
    {
        if (is_string($value)) {
            $value = preg_split('/[,，;；\r\n]+/u', $value);
        }
        if (!is_array($value) || !array_is_list($value)) {
            throw new \InvalidArgumentException('请按署名顺序填写作者');
        }
        $names = [];
        foreach ($value as $name) {
            if (!is_string($name)) {
                throw new \InvalidArgumentException('作者姓名须为文字');
            }
            if (trim($name) !== '') {
                $names[] = trim($name);
            }
        }
        return $names;
    }

    private static function reasons(mixed $value): array
    {
        if (!is_array($value) || !array_is_list($value)) {
            throw new \InvalidArgumentException('请分项填写缺项说明');
        }
        $reasons = [];
        foreach ($value as $item) {
            // Older clients sent an object with a reason field.
            $text = is_array($item) ? ($item['reason'] ?? null) : $item;
            if (!is_string($text)) {
                throw new \InvalidArgumentException('缺项说明须为文字');
            }
            $reasons[] = $text;
        }
        return $reasons;
    }

    /** Whitelist editable fields for creation and partial edits. A draft can lack authors or a date. */
    public static function draft(array $input, array $previous = []): array
    {
        $fields = [];
        foreach (self::TEXT as $key) {
            $value = array_key_exists($key, $input) ? $input[$key] : ($previous[$key] ?? '');
            if (!is_string($value)) {
                throw new \InvalidArgumentException('标题、刊物、DOI、项目编号和备注须为文字');
            }
            $fields[$key] = $value;
        }
        $fields['title'] = trim($fields['title']);
        if ($fields['title'] === '') {
            throw new \InvalidArgumentException('标题必填');
        }

        $current = $previous['publicationStatus'] ?? 'planned';
        $status = array_key_exists('publicationStatus', $input) ? $input['publicationStatus'] : $current;
        if (!in_array($status, self::STATUSES, true)) {
            throw new \InvalidArgumentException('请选择有效的发表状态');
        }
        $date = null;
        if ($status === 'published') {
            // A legacy non-published draft can contain a hidden date. Never revive it on transition.
            $date = array_key_exists('publishedAt', $input)
                ? $input['publishedAt']
                : ($current === 'published' ? ($previous['publishedAt'] ?? null) : null);
            if ($date === '') {
                $date = null;
            }
            if ($date !== null && !self::validDate($date)) {
                throw new \InvalidArgumentException('请填写有效的发表日期');
            }
        }
        $fields['publicationStatus'] = $status;
        $fields['publishedAt'] = $date;
        $authors = array_key_exists('authors', $input)
            ? $input['authors']
            : ($input['authors[]'] ?? $previous['authors'] ?? []);
        $reasons = array_key_exists('missingReasons', $input)
            ? $input['missingReasons']
            : ($previous['missingReasons'] ?? []);
        $fields['authors'] = self::names($authors);
        $fields['missingReasons'] = self::reasons($reasons);
        return $fields;
    }

    /** Read old documents without changing their version, evidence, or raw metadata. */
    public static function view(array $stored): array
    {
        $fields = [];
        foreach (self::TEXT as $key) {
            $fields[$key] = is_string($stored[$key] ?? null) ? $stored[$key] : '';
        }
        $status = $stored['publicationStatus'] ?? 'planned';
        $date = $stored['publishedAt'] ?? null;
        if ($status !== 'published' || !self::validDate($date)) {
            $date = null;
        }
        $fields['publicationStatus'] = in_array($status, self::STATUSES, true) ? $status : '';
        $fields['publishedAt'] = $date;
        $fields['year'] = $date === null ? null : (int) substr($date, 0, 4);
        try {
            $fields['authors'] = self::names($stored['authors'] ?? []);
        } catch (\InvalidArgumentException) {
            $fields['authors'] = [];
        }
        try {
            $fields['missingReasons'] = self::reasons($stored['missingReasons'] ?? []);
        } catch (\InvalidArgumentException) {
            $fields['missingReasons'] = [];
        }
        return $fields;
    }

    /** @return array{code:string,message:string}|null */
    public static function submissionIssue(array $paper): ?array
    {
        try {
            $fields = self::draft([], $paper);
        } catch (\InvalidArgumentException $error) {
            return ['code' => 'validation_failed', 'message' => $error->getMessage()];
        }
        if (!$fields['authors']) {
            return ['code' => 'validation_failed', 'message' => '请填写作者'];
        }
        if ($fields['publicationStatus'] === 'published' && $fields['publishedAt'] === null) {
            return ['code' => 'published_at_required', 'message' => '已发表论文必须填写有效发表日期'];
        }
        return null;
    }
}
