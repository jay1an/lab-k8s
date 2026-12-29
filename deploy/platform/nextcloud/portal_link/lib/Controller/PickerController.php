<?php
declare(strict_types=1);

namespace OCA\PortalLink\Controller;

use OCA\PortalLink\Service\ExperimentFolders;
use OCP\AppFramework\Controller;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\AppFramework\Http\JSONResponse;
use OCP\AppFramework\Http\TemplateResponse;
use OCP\Files\NotFoundException;
use OCP\IRequest;
use OCP\IUserSession;

final class PickerController extends Controller {
    public function __construct(
        string $appName,
        IRequest $request,
        private IUserSession $session,
        private ExperimentFolders $folders,
    ) {
        parent::__construct($appName, $request);
    }

    /** Only the shell is a GET. All directory reads use the user's Nextcloud CSRF protection. */
    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function page(string $purpose, string $ticket, string $drive = '', int $picker = 1,
                         string $sources = ''): TemplateResponse {
        $valid = in_array($purpose, ['project', 'input'], true)
            && preg_match('/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/D', $ticket);
        // Older portal tabs only understand paths relative to /exchange.
        $uid = $this->session->getUser()?->getUID();
        if ($picker === 2) {
            $choices = ['projects' => '我的项目', 'exchange' => '我的实验文件'];
            if ($purpose === 'input') {
                $choices += ['datasets' => '公共数据集', 'models' => '公共模型'];
            }
            // A Cloud library may be visible without a matching training
            // claim. Hints can hide tabs only. Never authorize reads here.
            if ($sources !== '') {
                $choices = array_intersect_key($choices, array_flip(explode(',', $sources)));
            }
            $available = $valid && $uid !== null
                ? array_filter($choices, fn($name) => $this->folders->hasDrive($uid, $name), ARRAY_FILTER_USE_KEY)
                : [];
            $page = new TemplateResponse('portal_link', 'picker', [
                'drives' => $available,
                'drive' => isset($available[$drive]) ? $drive : (array_key_first($available) ?? ''),
                'purpose' => $valid ? $purpose : '',
                'ticket' => $valid ? $ticket : '',
            ], 'user');
            $page->addHeader('Cache-Control', 'private, no-store');
            return $page;
        }
        $projects = $valid && $uid !== null && in_array($drive, ['projects', 'exchange'], true)
            && $this->folders->hasDrive($uid, 'projects');
        $exchange = $projects && $this->folders->hasDrive($uid, 'exchange');
        $page = new TemplateResponse('portal_link', 'picker', [
            'switchable' => $projects && $exchange,
            'drive' => $projects && (!$exchange || $drive === 'projects') ? 'projects' : 'exchange',
            'purpose' => $valid ? $purpose : '',
            'ticket' => $valid ? $ticket : '',
        ], 'user');
        $page->addHeader('Cache-Control', 'private, no-store');
        return $page;
    }

    #[NoAdminRequired]
    public function listFolder(string $purpose, string $path = '', string $query = '',
                               int $offset = 0, string $drive = 'exchange', int $picker = 1): JSONResponse {
        $headers = ['Cache-Control' => 'private, no-store'];
        $user = $this->session->getUser();
        if ($user === null) {
            return new JSONResponse([], 401, $headers);
        }
        try {
            $page = $this->folders->browse($user->getUID(), $purpose, $path, $query, $offset, $drive, $picker === 2);
            return new JSONResponse($page, 200, $headers);
        } catch (\InvalidArgumentException) {
            return new JSONResponse([], 400, $headers);
        } catch (NotFoundException | \OCP\Files\NotPermittedException) {
            return new JSONResponse([], 404, $headers);
        } catch (\Throwable) {
            return new JSONResponse([], 503, $headers);
        }
    }
}
