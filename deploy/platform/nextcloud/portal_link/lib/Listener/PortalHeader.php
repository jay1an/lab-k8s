<?php
declare(strict_types=1);

namespace OCA\PortalLink\Listener;

use OCA\PortalLink\AppInfo\Application;
use OCP\AppFramework\Http\Events\BeforeTemplateRenderedEvent;
use OCP\AppFramework\Http\TemplateResponse;
use OCP\EventDispatcher\Event;
use OCP\EventDispatcher\IEventListener;
use OCP\IUserSession;
use OCP\Util;

/** @implements IEventListener<BeforeTemplateRenderedEvent> */
final class PortalHeader implements IEventListener {
    public function __construct(private IUserSession $user) {}

    public function handle(Event $event): void {
        if (!$event instanceof BeforeTemplateRenderedEvent
            || $event->getResponse()->getRenderAs() !== TemplateResponse::RENDER_AS_USER
            || !$this->user->isLoggedIn()) {
            return;
        }

        Util::addStyle(Application::APP_ID, 'r61/header');
        Util::addScript(Application::APP_ID, 'r61/header');
    }
}
