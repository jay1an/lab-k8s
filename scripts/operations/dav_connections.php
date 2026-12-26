<?php
$targets = [];
foreach (json_decode(stream_get_contents(STDIN), true) as $ip) {
    $address = strtoupper(bin2hex(strrev(inet_pton($ip)))) . ':20FB';
    $targets[] = $address;
    $targets[] = '0000000000000000FFFF0000' . $address;
}
$count = 0;
foreach (['tcp','tcp6'] as $family) {
    $rows = file('/proc/net/'.$family);
    if (!$rows) exit(2);
    foreach (array_slice($rows,1) as $line) {
        $fields = preg_split('/\s+/',trim($line));
        if (in_array($fields[2],$targets,true) && $fields[3] !== '06') $count++;
    }
}
echo $count;
