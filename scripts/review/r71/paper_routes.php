<?php
/** Check route discovery and access attributes without a local Nextcloud install. */
declare(strict_types=1);

namespace OCP\AppFramework {
    class Controller {}
}

namespace {
    use OCA\LabPapers\Controller\V2Controller;
    use OCP\AppFramework\Http\Attribute\NoAdminRequired;
    use OCP\AppFramework\Http\Attribute\NoCSRFRequired;

    $app = $argv[1];
    spl_autoload_register(static function (string $name) use ($app): void {
        $prefix = 'OCA\\LabPapers\\';
        if (str_starts_with($name, $prefix)) {
            $relative = str_replace('\\', '/', substr($name, strlen($prefix)));
            require $app . '/lib/' . $relative . '.php';
        }
    });
    $controller = new ReflectionClass(V2Controller::class);
    $routes = require $app . '/appinfo/routes.php';
    $actions = [];
    foreach ($routes['routes'] as $route) {
        if (!str_starts_with($route['name'], 'v2#')) {
            continue;
        }
        $name = substr($route['name'], 3);
        $verb = $route['verb'];
        if (isset($actions[$name]) || !in_array($verb, ['GET', 'POST'], true)) {
            throw new RuntimeException("Unexpected route for $name");
        }
        $actions[$name] = $verb;
        $method = $controller->getMethod($name);
        if (!$method->isPublic() || $method->isStatic() || $method->getName() !== $name) {
            throw new RuntimeException("Unreachable action $name");
        }

        // Roles are checked per action. Only read routes may omit a request token.
        $expected = [NoAdminRequired::class];
        if ($verb === 'GET') {
            $expected[] = NoCSRFRequired::class;
        }
        $attributes = array_map(static fn(ReflectionAttribute $a) => $a->getName(), $method->getAttributes());
        sort($attributes);
        sort($expected);
        if ($attributes !== $expected) {
            throw new RuntimeException("Unexpected access attributes on $name");
        }
        preg_match_all('/\{(\w+)\}/', $route['url'], $params);
        $args = array_map(static fn(ReflectionParameter $p) => $p->getName(), $method->getParameters());
        if ($args !== $params[1]) {
            throw new RuntimeException("Wrong route parameters for $name");
        }
    }

    if (!$actions) {
        throw new RuntimeException('Missing V2 routes');
    }
    foreach ($controller->getMethods(ReflectionMethod::IS_PUBLIC) as $method) {
        if (!$method->isConstructor() && !isset($actions[$method->getName()])) {
            throw new RuntimeException("Unregistered action {$method->getName()}");
        }
    }
    echo 'PASS ', count($actions), " paper actions, paths and access attributes\n";
}
