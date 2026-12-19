"""External-review batch 3: dynamic sitemap."""


def test_sitemap_xml(client):
    res = client.get('/sitemap.xml')
    assert res.status_code == 200
    assert 'application/xml' in res.content_type
    body = res.get_data(as_text=True)
    assert '<urlset' in body
    assert 'https://sahty-platform.vercel.app/doctors' in body
    assert '/login' not in body
