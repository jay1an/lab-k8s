<?php
return ['routes' => [
  ['name' => 'page#redirect', 'url' => '/', 'verb' => 'GET'],
  ['name' => 'picker#page', 'url' => '/pick/{purpose}/{ticket}', 'verb' => 'GET'],
  ['name' => 'picker#listFolder', 'url' => '/pick/list', 'verb' => 'POST'],
]];
