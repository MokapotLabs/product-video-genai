<?php
declare(strict_types=1);

define('PROJECT_ROOT', dirname(__DIR__));
// Shared by every edition: pipeline.tpl, fixtures/, web/ and .env live one level up.
define('SHARED_ROOT', dirname(PROJECT_ROOT));
if (is_file(PROJECT_ROOT . '/vendor/autoload.php')) {
    require PROJECT_ROOT . '/vendor/autoload.php';
} else {
    spl_autoload_register(static function (string $class): void {
        $prefix = 'ProductVideo\\';
        if (str_starts_with($class, $prefix)) {
            require PROJECT_ROOT . '/src/' . str_replace('\\', '/', substr($class, strlen($prefix))) . '.php';
        }
    });
}
if (!defined('SKIP_DOTENV')) {
    foreach (@file(SHARED_ROOT . '/.env', FILE_IGNORE_NEW_LINES) ?: [] as $line) {
        if (preg_match('/\A([A-Z][A-Z0-9_]*)=(.*)\z/', trim($line), $pair) && getenv($pair[1]) === false) {
            putenv($pair[1] . '=' . trim($pair[2]));
        }
    }
}

function setting(string $key, string $default = ''): string
{
    $value = getenv($key);
    return $value === false ? $default : $value;
}
