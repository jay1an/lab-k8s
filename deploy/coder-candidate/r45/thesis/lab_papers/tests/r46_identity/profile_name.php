<?php
declare(strict_types=1);

use OCA\LabPapers\Identity\Directory;
require __DIR__ . '/../../lib/Identity/Directory.php';

function ok(bool $condition, string $message): void {
    if (!$condition) throw new RuntimeException($message);
}

foreach (['@learner-1 同学', '2026100299 同学', '教师@users.invalid', '老师', '1234', '  '] as $handle) {
    ok(!Directory::isPersonalName($handle), 'a login or title cannot sign a paper');
}
foreach (['林婉', '李明 老师', 'María L.', 'Nguyễn', '张三 同学'] as $person) {
    ok(Directory::isPersonalName($person), 'trusted personal names in different languages');
}
echo "PASS profile name eligibility\n";
