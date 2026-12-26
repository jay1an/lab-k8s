<?php
[$ca,$url,$user,$pass]=json_decode(stream_get_contents(STDIN),true);
function probe($path,$auth){
    global $ca;
    $c=curl_init($path);
    curl_setopt_array($c,[CURLOPT_PROXY=>'',CURLOPT_CONNECTTIMEOUT=>5,CURLOPT_TIMEOUT=>12,
        CURLOPT_CAINFO_BLOB=>$ca,CURLOPT_RETURNTRANSFER=>true,CURLOPT_HTTPHEADER=>['Depth: 0'],
        CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2,CURLOPT_CUSTOMREQUEST=>'PROPFIND']);
    if($auth!==null)curl_setopt($c,CURLOPT_USERPWD,$auth);
    curl_exec($c);
    return [curl_errno($c),curl_getinfo($c,CURLINFO_HTTP_CODE)];
}
$auth=$user.':'.$pass;
echo json_encode([probe($url,$auth),probe($url,null),probe($url,$user.':wrong'),
    probe(str_replace('/'.$user.'/','/other/',$url),$auth)]);
