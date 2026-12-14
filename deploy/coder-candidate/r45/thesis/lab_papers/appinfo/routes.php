<?php
return ['routes' => [
  ['name' => 'page#index', 'url' => '/', 'verb' => 'GET'],
  ['name' => 'page#submit', 'url' => '/submit', 'verb' => 'POST'],
  ['name' => 'page#confirm', 'url' => '/confirm/{id}', 'verb' => 'POST'],
  ['name' => 'page#file', 'url' => '/file/{id}', 'verb' => 'GET'],
]];
