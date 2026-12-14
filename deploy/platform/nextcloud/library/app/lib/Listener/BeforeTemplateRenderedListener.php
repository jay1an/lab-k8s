<?php
namespace OCA\LabLibrary\Listener;

use OCP\AppFramework\Http\Events\BeforeTemplateRenderedEvent;
use OCP\AppFramework\Http\TemplateResponse;
use OCP\EventDispatcher\Event;
use OCP\EventDispatcher\IEventListener;
use OCP\Util;

class BeforeTemplateRenderedListener implements IEventListener {
    public function handle(Event $event): void {
        if (!($event instanceof BeforeTemplateRenderedEvent)) return;
        if ($event->getResponse()->getRenderAs() !== TemplateResponse::RENDER_AS_USER) return;
        if ($event->getResponse()->getApp() === 'files') {
            Util::addScript('lab_library', 'files');
        }
    }
}
