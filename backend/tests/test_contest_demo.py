import os
from pathlib import Path
import secrets
import subprocess
import sys

from scripts.contest_catalog import catalog


def test_contest_catalog_is_synthetic_and_complete():
    data = catalog()
    restaurant_ids = {row["id"] for row in data["restaurants"]}
    assert len(data["restaurants"]) == len(restaurant_ids) == 120
    assert len(data["dishes"]) == len({row["id"] for row in data["dishes"]}) == 3000
    assert all(row["id"].startswith("SIMR") for row in data["restaurants"])
    assert all(row["id"].startswith("SIMD") and row["restaurant_id"] in restaurant_ids for row in data["dishes"])


def test_contest_smoke(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<body><div id='root'></div></body>", encoding="utf-8")
    script = r"""
from pathlib import Path
import secrets
import sys
from fastapi.testclient import TestClient
from scripts.run_contest_demo import contest_site

origin = 'https://twiggy-genie-contest-demo.onrender.com'
with contest_site(Path(sys.argv[1]), 10000, origin) as app:
    with TestClient(app, base_url=origin) as c:
        def call(method, path, status=200, payload=None):
            r = c.request(method, path, json=payload)
            assert r.status_code == status, (path, r.status_code, r.text)
            return r.json() if r.headers.get('content-type', '').startswith('application/json') else r.text
        assert call('GET', '/health')['database_backend'] == 'sqlite'
        assert 'Fictional catalog' in call('GET', '/orders')
        call('POST', '/api/eval/token', 404)
        account = {'email': 'sim@example.invalid', 'password': secrets.token_hex(16)}
        call('POST', '/api/auth/register', 201, {**account, 'profile': {'diet': 'veg', 'city': 'Bengaluru'}})
        c.headers['Authorization'] = 'Bearer ' + call('POST', '/api/auth/login', 200, account)['token']
        rows = call('GET', '/api/restaurants?city=Bengaluru&is_open=true&use_profile=true')
        assert len(rows) == 20
        menu = call('GET', '/api/restaurants/' + rows[0]['id'] + '/menu')
        assert len(menu['dishes']) == 25
        dish = next(d for d in menu['dishes'] if d['veg_type'] == 'veg')
        did = dish['id']
        cart = call('POST', '/api/cart/items', 201, {'dish_id': did, 'quantity': 3})
        dec = f'/api/cart/items/{did}/decrement'
        for qty in (2, 1, 0):
            prior = cart['cart_version']
            cart = call('POST', dec, 200, {'cart_version': prior})
            assert cart == call('GET', '/api/cart')
            assert cart['total'] == qty * dish['price']
            assert (cart['items'][0]['quantity'] if cart['items'] else 0) == qty
        call('POST', dec, 409, {'cart_version': prior})
        call('POST', '/api/addresses', 201, {'label': 'Demo', 'city': 'Bengaluru', 'address_text': 'Fictional Demo Lane'})
        call('POST', '/api/cart/items', 201, {'dish_id': did, 'quantity': 1})
        conv = call('POST', '/api/agent/conversations', 201)['conversation_id']
        reply = call('POST', f'/api/agent/conversations/{conv}/messages', 200, {'message': 'Show my cart'})
        assert any(t.get('tool') == 'view_cart' and t.get('status') == 'complete' for t in reply['traces'])
        assert not reply['usage']
        cid = call('POST', '/api/cart/preview')['confirmation_id']
        assert cid
        call('POST', '/api/orders', 409, {'confirmation_id': secrets.token_urlsafe(32)})
        order = call('POST', '/api/orders', 201, {'confirmation_id': cid})
        assert call('GET', '/api/orders/' + order['id'])['status'] == 'PLACED'
        call('POST', '/api/orders', 409, {'confirmation_id': cid})
        assert call('POST', '/api/orders/' + order['id'] + '/cancel')['status'] == 'CANCELLED'
"""
    subprocess.run([sys.executable, "-c", script, str(tmp_path)], check=True, timeout=60,
                   cwd=Path(__file__).resolve().parents[1], env=dict(os.environ))
