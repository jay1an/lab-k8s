"""Isolated failure and reporting checks. The payload belongs to the temporary QA instance."""
import hashlib
import io
import json
import subprocess
import sys
import time
import zipfile


def check_failure(queue, arc, paper, data, req, student, teacher, expect):
    folder = queue / paper['id'] / 'v1'
    payload = folder / 'files/01-论文材料/example.pdf'
    assert payload.read_bytes() == data
    digest = hashlib.sha256((folder / 'manifest.json').read_bytes()).hexdigest()
    time.sleep(1.2)  # Avoid ambiguity in the current PHP integer filemtime check.
    payload.write_bytes(b'damaged')
    try:
        cmd = [sys.executable, '-IB', 'deploy/platform/nextcloud/paper_archive/cli.py',
               '--queue-root', str(queue), '--archive-root', str(arc), '--cycle']
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        assert json.loads(result.stdout)['failed'] == 1, result.stdout
        failure = json.loads((arc / 'failures' / paper['id'] / 'v1.json').read_bytes())
        expect('failure linked to manifest', failure.get('manifestSha256') == digest)
        detail = req(student, '/papers/' + paper['id'])
        expect('failure visible', detail['state'] == 'failed')
        review = req(teacher, '/papers?scope=review')
        expect('failure in review', any(p['id'] == paper['id'] and p['state'] == 'failed'
                                        for p in review['items']))
    finally:
        payload.write_bytes(data)


def check_reports(paper, req, admin, base, expect):
    # Browser fixture and this paper provide at least two records.
    query = '/papers?scope=all&limit=1'
    page = req(admin, query)
    assert page['total'] > 1
    cursor = page.get('nextCursor')
    expect('list pagination for current UI', bool(cursor))
    if cursor:
        from urllib.parse import quote
        more = req(admin, query + '&cursor=' + quote(str(cursor), safe=''))
        expect('second page', more['items'][0]['id'] != page['items'][0]['id'])
    for key, value, present in [('year','2024',True), ('publicationStatus','planned',False)]:
        params = {key:value, 'title':'Sample'}
        records = req(admin, '/papers?scope=all&title=Sample&'+key+'='+value)
        expect('filter '+key, (paper['id'] in {r['id'] for r in records['items']}) == present)
        job = req(admin, '/exports', dict(params, type='ledger'))
        expect('ledger '+key, job['count'] == int(present))
    job = req(admin, '/exports', {'type':'ledger','title':'Sample'})
    response = admin.get(base+'/api/v2/exports/'+job['id']+'/download', timeout=20)
    response.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(response.content)) as xlsx:
        xml = xlsx.read('xl/worksheets/sheet1.xml')
        expect('publication year in XLSX', b'2024' in xml)
