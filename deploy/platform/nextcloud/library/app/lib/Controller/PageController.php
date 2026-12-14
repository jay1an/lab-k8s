<?php
namespace OCA\LabLibrary\Controller;

use OCP\AppFramework\Controller;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\AppFramework\Http\TemplateResponse;
use OCP\IConfig;
use OCP\IGroupManager;
use OCP\IRequest;
use OCP\IUserSession;

class PageController extends Controller {
    private IUserSession $userSession;
    private IGroupManager $groupManager;
    private IConfig $config;
    public function __construct(
        string $appName, IRequest $request, IUserSession $userSession,
        IGroupManager $groupManager, IConfig $config
    ) {
        parent::__construct($appName, $request);
        $this->userSession = $userSession;
        $this->groupManager = $groupManager;
        $this->config = $config;
    }

    private function page(string $library): TemplateResponse {
        $user = $this->userSession->getUser();
        $allowed = false;
        $uid = '';
        if ($user !== null) {
            $uid = $user->getUID();
            $student = $this->config->getAppValue('lab_library', 'student_group', hash('sha256', '1_0_/lab-students'));
            $admin = $this->config->getAppValue('lab_library', 'admin_group', 'lab-library-admins');
            $allowed = $this->groupManager->isInGroup($uid, $student) || $this->groupManager->isInGroup($uid, $admin);
        }
        return new TemplateResponse('lab_library', 'index', [
            'library' => $library,
            'allowed' => $allowed,
            'uid' => $uid,
            'title' => $library === 'datasets' ? '公共数据集' : '公共模型',
        ], 'user');
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function datasets(): TemplateResponse { return $this->page('datasets'); }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function models(): TemplateResponse { return $this->page('models'); }
}
