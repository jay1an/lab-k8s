<?php
declare(strict_types=1);

// W2 wiring example. Do NOT pass actor/name from request parameters; use the
// authenticated Nextcloud session and the stable Nextcloud UID only.
$directory = \OCP\Server::get(\OCA\LabPapers\Identity\Directory::class);
$session = \OCP\Server::get(\OCP\IUserSession::class);
$actor = $session->getUser()?->getUID();
if ($actor === null) {
    throw new \OCA\LabPapers\Identity\IdentityException('authentication_required', 'Sign in first', 401);
}

$profile = $directory->profile($actor);
$advisors = $directory->advisors($actor); // only the owner/admin/assigned teacher
$canReview = $directory->canReview($actor, $ownerUid, $paperAdvisorUid);

if ($profile['admin']) {
    $page = $directory->directoryPage($actor, 50, '', (string)$query);
    $bindings = $directory->bindings($actor, $studentUid);
    // Reassigning a paper to a teacher requires an existing bound candidate.
    if (!$directory->canAssignAdvisor($actor, $studentUid, $newAdvisorUid)) {
        throw new \OCA\LabPapers\Identity\IdentityException('advisor_not_bound', 'Advisor is not a current candidate', 409);
    }
    if ($directory->previewImport($actor, $rows)['valid']) {
        $directory->import($actor, $rows, 'new-student bulk assignment');
    }
    $directory->assign($actor, $studentUid, $advisorUids, 'advisor reassignment');
    $directory->revoke($actor, $studentUid, $oldAdvisorUid, 'advisor withdrawn');
    $history = $directory->audit($actor, 50);
}
