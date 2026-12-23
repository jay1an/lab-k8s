<?php
declare(strict_types=1);

namespace OCA\PortalLink\AppInfo;

use OCA\PortalLink\Listener\PortalHeader;
use OCP\AppFramework\App;
use OCP\AppFramework\Bootstrap\IBootContext;
use OCP\AppFramework\Bootstrap\IBootstrap;
use OCP\AppFramework\Bootstrap\IRegistrationContext;
use OCP\AppFramework\Http\Events\BeforeTemplateRenderedEvent;

/** Keep the app menu link available even when the compact header is absent. */
final class Application extends App implements IBootstrap {
    public const APP_ID = 'portal_link';

    public function __construct() {
        parent::__construct(self::APP_ID);
    }

    public function register(IRegistrationContext $context): void {
        $context->registerEventListener(BeforeTemplateRenderedEvent::class, PortalHeader::class);
    }

    public function boot(IBootContext $context): void {}
}
