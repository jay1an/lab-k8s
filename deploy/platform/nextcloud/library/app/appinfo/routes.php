<?php
return ['routes' => [
    ['name' => 'page#datasets', 'url' => '/datasets', 'verb' => 'GET'],
    ['name' => 'page#models', 'url' => '/models', 'verb' => 'GET'],
    ['name' => 'api#initUpload', 'url' => '/api/init', 'verb' => 'POST'],
    ['name' => 'api#uploadChunk', 'url' => '/api/chunk', 'verb' => 'POST'],
    ['name' => 'api#completeUpload', 'url' => '/api/complete', 'verb' => 'POST'],
    ['name' => 'api#status', 'url' => '/api/status', 'verb' => 'GET'],
    ['name' => 'api#retry', 'url' => '/api/retry', 'verb' => 'POST'],
]];
