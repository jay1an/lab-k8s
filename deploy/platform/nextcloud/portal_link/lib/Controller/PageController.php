<?php
declare(strict_types=1);

namespace OCA\PortalLink\Controller;

use OCP\AppFramework\Controller;
use OCP\AppFramework\Http\Attribute\NoAdminRequired;
use OCP\AppFramework\Http\Attribute\NoCSRFRequired;
use OCP\AppFramework\Http\RedirectResponse;
use OCP\IConfig;
use OCP\IRequest;

/** 固定、配置化的门户返回地址；不接受查询参数或用户输入，避免开放重定向。 */
final class PageController extends Controller {
    public function __construct(string $appName, IRequest $request, private IConfig $config) {
        parent::__construct($appName, $request);
    }

    #[NoAdminRequired]
    #[NoCSRFRequired]
    public function redirect(): RedirectResponse {
        $portal = (string)$this->config->getSystemValue('lab_portal_url', 'https://coder.lab.apple1ab.site/lab/');
        $parts = parse_url($portal);
        if (!is_array($parts) || ($parts['scheme'] ?? '') !== 'https' || empty($parts['host'])) {
            $portal = 'https://coder.lab.apple1ab.site/lab/';
        }
        return new RedirectResponse($portal);
    }
}
