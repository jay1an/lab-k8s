<?php
declare(strict_types=1);

namespace OCA\PortalLink\AppInfo;

use OCP\AppFramework\App;

/** 仅声明应用；导航由 appinfo/info.xml 的受支持 navigation 扩展注册。 */
final class Application extends App {
    public const APP_ID = 'portal_link';

    public function __construct() {
        parent::__construct(self::APP_ID);
    }
}
